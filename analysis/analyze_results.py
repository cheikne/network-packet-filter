
import csv
import json
import math
import statistics
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"
OUTPUT = ROOT / "results" / "processed" / "summary.csv"


def numeric_values(records, field):
    """Extract valid numeric measurements."""
    return [
        r[field]
        for r in records
        if isinstance(r.get(field), (int, float))
        and not isinstance(r.get(field), bool)
        and math.isfinite(r[field])
        and r[field] >= 0
    ]


def percentile(values, percent):
    """Calculate a percentile using linear interpolation."""
    if not values:
        return ""

    ordered = sorted(values)

    if len(ordered) == 1:
        return round(ordered[0], 3)

    position = (len(ordered) - 1) * percent / 100
    lower = math.floor(position)
    upper = math.ceil(position)

    if lower == upper:
        return round(ordered[lower], 3)

    fraction = position - lower

    result = (
        ordered[lower]
        + fraction * (ordered[upper] - ordered[lower])
    )

    return round(result, 3)


def average(values):
    return round(statistics.mean(values), 3) if values else ""


def analyze_traffic(path, metadata):
    data = json.loads(path.read_text())
    records = data.get("records", [])

    traffic_type = data.get("traffic_type", path.stem)

    traffic_class = {
        "legit": "legitimate",
        "susp": "suspicious",
    }.get(path.parent.name, "unknown")

    successes = [
        r["success"]
        for r in records
        if isinstance(r.get("success"), bool)
    ]

    measured_events = len(successes)
    successful_events = sum(successes)
    failed_events = measured_events - successful_events

    latencies = numeric_values(records, "latency_ms")
    throughputs = numeric_values(records, "throughput_mbps")

    successful_records = [
        r for r in records
        if r.get("success") is True
    ]

    successful_latencies = numeric_values(
        successful_records,
        "latency_ms"
    )

    returncodes = [
        r["returncode"]
        for r in records
        if isinstance(r.get("returncode"), int)
        and not isinstance(r.get("returncode"), bool)
    ]

    duration = metadata.get("duration_s")

    return {
        "run_id": metadata["run_id"],
        "configuration": metadata["configuration"],
        "scenario": metadata["scenario"],
        "repetition": metadata["repetition"],
        "duration_s": duration,
        "traffic_type": traffic_type,
        "traffic_class": traffic_class,

        "total_events": len(records),
        "measured_events": measured_events,

        "successful_events": (
            successful_events if measured_events else ""
        ),

        "failed_events": (
            failed_events if measured_events else ""
        ),

        "success_rate": (
            round(successful_events / measured_events, 4)
            if measured_events else ""
        ),

        "failure_rate": (
            round(failed_events / measured_events, 4)
            if measured_events else ""
        ),

        "events_per_second": (
            round(len(records) / duration, 4)
            if isinstance(duration, (int, float))
            and duration > 0 else ""
        ),

        "latency_samples": len(latencies),
        "avg_latency_ms": average(latencies),

        "median_latency_ms": (
            round(statistics.median(latencies), 3)
            if latencies else ""
        ),

        "p95_latency_ms": percentile(latencies, 95),

        "max_latency_ms": (
            round(max(latencies), 3)
            if latencies else ""
        ),

        "successful_latency_samples": len(
            successful_latencies
        ),

        "avg_success_latency_ms": average(
            successful_latencies
        ),

        "p95_success_latency_ms": percentile(
            successful_latencies, 95
        ),

        "avg_throughput_mbps": average(throughputs),

        "returncode_samples": len(returncodes),

        "returncode_zero_events": (
            sum(code == 0 for code in returncodes)
            if returncodes else ""
        ),
    }


def main():
    rows = []

    for metadata_path in sorted(RAW.glob("*/metadata.json")):
        run_dir = metadata_path.parent
        metadata = json.loads(metadata_path.read_text())

        print(f"Analyzing traffic: {run_dir.name}")

        for path in sorted(
            (run_dir / "clients").rglob("*.json")
        ):
            rows.append(analyze_traffic(path, metadata))

    fields = [
        "run_id",
        "configuration",
        "scenario",
        "repetition",
        "duration_s",
        "traffic_type",
        "traffic_class",
        "total_events",
        "measured_events",
        "successful_events",
        "failed_events",
        "success_rate",
        "failure_rate",
        "events_per_second",
        "latency_samples",
        "avg_latency_ms",
        "median_latency_ms",
        "p95_latency_ms",
        "max_latency_ms",
        "successful_latency_samples",
        "avg_success_latency_ms",
        "p95_success_latency_ms",
        "avg_throughput_mbps",
        "returncode_samples",
        "returncode_zero_events",
    ]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Processed {len(rows)} traffic logs")
    print(f"Saved: {OUTPUT}")


if __name__ == "__main__":
    main()
