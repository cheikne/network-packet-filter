
import csv
import json
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"
OUTPUT = ROOT / "results" / "processed" / "cpu_metrics.csv"

CPU_FIELDS = [
    "user",
    "nice",
    "system",
    "idle",
    "iowait",
    "irq",
    "softirq",
    "steal",
]


def read_cpu_samples(path):
    samples = []

    with path.open(newline="") as f:
        reader = csv.DictReader(f)

        for row in reader:
            try:
                sample = {
                    field: int(row[field])
                    for field in CPU_FIELDS
                }

                sample["time"] = float(row["time"])
                samples.append(sample)

            except (ValueError, KeyError, TypeError):
                continue

    return samples


def calculate_cpu_metrics(samples):
    utilizations = []
    total_ticks = 0
    total_busy_ticks = 0
    observed_seconds = 0
    invalid_intervals = 0

    for previous, current in zip(samples, samples[1:]):
        deltas = {
            field: current[field] - previous[field]
            for field in CPU_FIELDS
        }

        elapsed = current["time"] - previous["time"]

        if elapsed <= 0 or any(
            value < 0 for value in deltas.values()
        ):
            invalid_intervals += 1
            continue

        total_delta = sum(deltas.values())

        idle_delta = (
            deltas["idle"] + deltas["iowait"]
        )

        if total_delta <= 0:
            invalid_intervals += 1
            continue

        busy_delta = total_delta - idle_delta

        utilization = 100 * busy_delta / total_delta

        utilizations.append(utilization)

        total_ticks += total_delta
        total_busy_ticks += busy_delta
        observed_seconds += elapsed

    return {
        "sample_count": len(samples),
        "interval_count": len(utilizations),
        "invalid_intervals": invalid_intervals,
        "observed_duration_s": round(observed_seconds, 3),
        "avg_cpu_pct": (
            round(100 * total_busy_ticks / total_ticks, 4)
            if total_ticks else ""
        ),
        "peak_cpu_pct": (
            round(max(utilizations), 4)
            if utilizations else ""
        ),
        "min_cpu_pct": (
            round(min(utilizations), 4)
            if utilizations else ""
        ),
        "cpu_stddev_pct": (
            round(statistics.stdev(utilizations), 4)
            if len(utilizations) > 1 else ""
        ),
    }


def main():
    rows = []

    for metadata_path in sorted(RAW.glob("*/metadata.json")):
        run_dir = metadata_path.parent
        cpu_path = run_dir / "cpu.csv"

        if not cpu_path.exists():
            print(f"Skipping {run_dir.name}: missing CPU data")
            continue

        metadata = json.loads(metadata_path.read_text())

        print(f"Analyzing CPU: {run_dir.name}")

        samples = read_cpu_samples(cpu_path)
        metrics = calculate_cpu_metrics(samples)

        rows.append({
            "run_id": metadata["run_id"],
            "configuration": metadata["configuration"],
            "scenario": metadata["scenario"],
            "repetition": metadata["repetition"],
            **metrics,
        })

    fields = [
        "run_id",
        "configuration",
        "scenario",
        "repetition",
        "sample_count",
        "interval_count",
        "invalid_intervals",
        "observed_duration_s",
        "avg_cpu_pct",
        "peak_cpu_pct",
        "min_cpu_pct",
        "cpu_stddev_pct",
    ]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Processed {len(rows)} CPU metric records")
    print(f"Saved: {OUTPUT}")


if __name__ == "__main__":
    main()
