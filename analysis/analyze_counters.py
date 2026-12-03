
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"
OUTPUT = ROOT / "results" / "processed" / "firewall_metrics.csv"


def extract_rules(data):
    rules = []

    for item in data.get("nftables", []):
        rule = item.get("rule")

        if not rule:
            continue

        expressions = rule.get("expr", [])
        verdict = "other"
        counters = []

        for expr in expressions:
            if "accept" in expr:
                verdict = "accept"
            elif "drop" in expr:
                verdict = "drop"
            elif "reject" in expr:
                verdict = "reject"

            counter = expr.get("counter")

            if isinstance(counter, dict):
                if "packets" in counter and "bytes" in counter:
                    counters.append(counter)

        # Only use a single inline counter per rule.
        # Multiple or named counters require separate handling.
        available = len(counters) == 1

        rules.append({
            "family": rule.get("family", ""),
            "table": rule.get("table", ""),
            "chain": rule.get("chain", ""),
            "rule_handle": rule.get("handle", ""),
            "verdict": verdict,
            "counter_available": available,
            "packets": counters[0]["packets"] if available else "",
            "bytes": counters[0]["bytes"] if available else "",
            "rule_expression": json.dumps(
                expressions,
                separators=(",", ":")
            ),
            "status": (
                "counter_available"
                if available
                else "counter_unavailable"
            ),
        })

    return rules


def main():
    rows = []

    for metadata_path in sorted(RAW.glob("*/metadata.json")):
        run_dir = metadata_path.parent
        counter_path = run_dir / "nft_counters.json"

        if not counter_path.exists():
            print(f"Skipping {run_dir.name}: missing firewall data")
            continue

        metadata = json.loads(metadata_path.read_text())
        data = json.loads(counter_path.read_text())

        print(f"Analyzing firewall rules: {run_dir.name}")

        base = {
            "run_id": metadata["run_id"],
            "configuration": metadata["configuration"],
            "scenario": metadata["scenario"],
            "repetition": metadata["repetition"],
        }

        rules = extract_rules(data)

        if not rules:
            rows.append({
                **base,
                "counter_available": False,
                "status": (
                    "baseline_no_rules"
                    if metadata["configuration"] == "baseline"
                    else "no_rules_found"
                ),
            })
            continue

        for rule in rules:
            rows.append({
                **base,
                **rule,
            })

    fields = [
        "run_id",
        "configuration",
        "scenario",
        "repetition",
        "family",
        "table",
        "chain",
        "rule_handle",
        "verdict",
        "counter_available",
        "packets",
        "bytes",
        "rule_expression",
        "status",
    ]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Processed {len(rows)} firewall metric records")
    print(f"Saved: {OUTPUT}")


if __name__ == "__main__":
    main()
