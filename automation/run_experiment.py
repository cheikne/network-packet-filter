#!/usr/bin/env python3
"""Run experiments: apply a policy, run a scenario's traffic, save the results.

Each run creates results/raw/<run_id>/ with:
  metadata.json       configuration, scenario, repetition, times, commands, files
  m1.pcap             capture on fw eth1 (client side, all traffic reaching fw)
  m2.pcap             capture on fw eth2 (server side, traffic that passed)
  m1_tcpdump.log      tcpdump messages, including packets dropped by the capture
  m2_tcpdump.log
  nft_counters.json   fw ruleset with its counters at the end of the run
  cpu.csv             system CPU counters, one line per second (includes softirq)
  clients/<node>/     logs written by the traffic scripts (Role 2)
  server_logs/        nginx, dnsmasq, and sshd logs from this run only

Captures keep only the first 96 bytes of each packet (the headers).

Usage (from the repository root, with the lab running):
  python3 automation/run_experiment.py --config baseline --scenario A --reps 1
  python3 automation/run_experiment.py --config all --scenario all
"""
import argparse
import json
import platform
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
PLAN_FILE = ROOT / "automation" / "config" / "experiments.yaml"
TARGET = "10.0.2.10"
SNAPLEN = 96                      # bytes kept per captured packet
CAPTURES = {"m1": "eth1", "m2": "eth2"}
FW_TMP = "/tmp/run"               # work folder inside fw
SERVER_LOGS = "/var/log/lab"


def sh(node, command, check=True):
    """Run a shell command inside a node and return its output."""
    out = subprocess.run(["docker", "exec", node, "sh", "-c", command],
                         capture_output=True, text=True)
    if check and out.returncode != 0:
        raise RuntimeError(f"{node}: '{command}' failed: {out.stderr.strip()}")
    return out.stdout


def git_commit():
    """Short commit hash of the code used for the run (for reproducibility)."""
    out = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                         capture_output=True, text=True)
    return out.stdout.strip() or "unknown"


def prepare(policy):
    """Put fw and server in a clean state before a run."""
    # Loading the policy flushes the old rules, so the counters start at 0
    subprocess.run([str(ROOT / "automation" / "apply_policy.sh"), policy],
                   check=True, stdout=subprocess.DEVNULL)
    # Forget connections from the previous run
    sh("fw", "conntrack -F 2>/dev/null || true")
    # Empty the server logs, so they only contain this run
    sh("server", f"for f in {SERVER_LOGS}/*; do : > \"$f\"; done")
    sh("fw", f"rm -rf {FW_TMP} && mkdir -p {FW_TMP}")


def start_measurements():
    """Start the M1/M2 captures and the CPU sampler on fw, in the background."""
    for name, iface in CAPTURES.items():
        subprocess.run(["docker", "exec", "-d", "fw", "sh", "-c",
                        f"tcpdump -n -i {iface} -s {SNAPLEN} -w {FW_TMP}/{name}.pcap "
                        f"2> {FW_TMP}/{name}_tcpdump.log"], check=True)
    subprocess.run(["docker", "exec", "-d", "fw",
                    "/project/automation/cpu_sampler.sh", f"{FW_TMP}/cpu.csv"], check=True)
    # Wait until both captures are really listening, so no packet is missed
    for _ in range(50):
        ready = sh("fw", f"grep -l 'listening on' {FW_TMP}/m*_tcpdump.log 2>/dev/null",
                   check=False).split()
        if len(ready) == len(CAPTURES):
            return
        time.sleep(0.1)
    raise RuntimeError("tcpdump did not start on fw")


def stop_measurements():
    """Stop the captures (so they write everything) and the CPU sampler."""
    sh("fw", "pkill -INT -x tcpdump; pkill -f cpu_sampler.sh", check=False)
    for _ in range(50):
        if not sh("fw", "pgrep -x tcpdump", check=False).strip():
            return
        time.sleep(0.1)
    sh("fw", "pkill -KILL -x tcpdump", check=False)


def capture_stats(log_text):
    """Read the 'N packets captured / dropped by kernel' lines of tcpdump."""
    stats = {}
    for key in ("captured", "received by filter", "dropped by kernel"):
        found = re.search(rf"(\d+) packets? {key}", log_text)
        if found:
            stats[key.replace(" ", "_")] = int(found.group(1))
    return stats


def collect(run_dir):
    """Copy everything measured on fw and server into the run folder."""
    (run_dir / "nft_counters.json").write_text(sh("fw", "nft -j list ruleset"))
    # m1.pcap, m2.pcap, the tcpdump logs, and cpu.csv
    subprocess.run(["docker", "cp", f"fw:{FW_TMP}/.", str(run_dir)], check=True)
    subprocess.run(["docker", "cp", f"server:{SERVER_LOGS}/.",
                    str(run_dir / "server_logs")], check=True)
    return {name: capture_stats((run_dir / f"{name}_tcpdump.log").read_text())
            for name in CAPTURES}


def run_one(plan, config, scenario, rep, duration):
    """Do one run and return its result folder."""
    start = datetime.now().astimezone()
    run_id = f"{start:%Y%m%d-%H%M%S}_{config}_{scenario}_r{rep:02d}"
    run_dir = ROOT / "results" / "raw" / run_id
    run_dir.mkdir(parents=True)
    (run_dir / "server_logs").mkdir()

    policy = plan["configurations"][config]
    prepare(policy)
    start_measurements()
    try:
        # Start all traffic commands at the same time, then wait for all of them
        traffic_start = datetime.now().astimezone()
        running = []
        for step in plan["scenarios"][scenario]:
            output = f"/project/results/raw/{run_id}/clients/{step['node']}"
            cmd = step["cmd"].format(target=TARGET, duration=duration, output=output)
            proc = subprocess.Popen(["docker", "exec", step["node"], "sh", "-c",
                                     f"mkdir -p {output} && {cmd}"])
            running.append((step, cmd, proc))
        commands = [{"node": step["node"], "cmd": cmd, "exit_code": proc.wait()}
                    for step, cmd, proc in running]
        traffic_end = datetime.now().astimezone()
        time.sleep(1)  # let the last replies cross fw before stopping the captures
    finally:
        stop_measurements()
    captures = collect(run_dir)

    metadata = {
        "run_id": run_id,
        "configuration": config,
        "policy": policy,
        "scenario": scenario,
        "repetition": rep,
        "duration_s": duration,
        "target": TARGET,
        "start_time": traffic_start.isoformat(timespec="milliseconds"),
        "end_time": traffic_end.isoformat(timespec="milliseconds"),
        "commands": commands,
        "captures": {name: dict(interface=CAPTURES[name], snaplen=SNAPLEN, **stats)
                     for name, stats in captures.items()},
        "files": sorted(str(p.relative_to(run_dir)) for p in run_dir.rglob("*")
                        if p.is_file()),
        "git_commit": git_commit(),
        "host": f"{platform.system()} {platform.machine()}",
    }
    (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")

    for c in commands:
        if c["exit_code"] != 0:
            print(f"  warning: {c['node']} command exited with {c['exit_code']}")
    for name, stats in captures.items():
        if stats.get("dropped_by_kernel"):
            print(f"  warning: {name} capture lost {stats['dropped_by_kernel']} packets")
    return run_dir


def main():
    plan = yaml.safe_load(PLAN_FILE.read_text())

    parser = argparse.ArgumentParser(description="Run packet filtering experiments.")
    parser.add_argument("--config", required=True,
                        choices=list(plan["configurations"]) + ["all"])
    parser.add_argument("--scenario", required=True,
                        choices=list(plan["scenarios"]) + ["all"])
    parser.add_argument("--reps", type=int, default=plan["repetitions"],
                        help="number of repetitions (default from experiments.yaml)")
    parser.add_argument("--duration", type=int, default=plan["duration"],
                        help="seconds per run (default from experiments.yaml)")
    args = parser.parse_args()

    configs = list(plan["configurations"]) if args.config == "all" else [args.config]
    scenarios = list(plan["scenarios"]) if args.scenario == "all" else [args.scenario]
    for s in scenarios:
        if not plan["scenarios"][s]:
            sys.exit(f"Scenario {s} has no commands yet in {PLAN_FILE.name}.")

    total = len(configs) * len(scenarios) * args.reps
    done = 0
    try:
        for config in configs:
            for scenario in scenarios:
                for rep in range(1, args.reps + 1):
                    if done:
                        time.sleep(plan.get("cooldown", 5))
                    done += 1
                    print(f"Run {done}/{total}: {config} / {scenario} / rep {rep} "
                          f"({args.duration} s)")
                    run_dir = run_one(plan, config, scenario, rep, args.duration)
                    print(f"  saved {run_dir.relative_to(ROOT)}")
    finally:
        # Leave the lab without filtering
        subprocess.run([str(ROOT / "automation" / "apply_policy.sh"), "baseline"],
                       stdout=subprocess.DEVNULL)


if __name__ == "__main__":
    main()
