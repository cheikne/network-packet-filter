
import csv
import json
import math
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"
PROCESSED = ROOT / "results" / "processed"


def load_run_metadata():
    metadata = {}

    for path in sorted(RAW.glob("*/metadata.json")):
        data = json.loads(path.read_text())
        metadata[data["run_id"]] = data

    return metadata


def read_csv(path):
    if not path.exists():
        print(f"Missing input: {path.name}")
        return []

    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def numeric_values(rows, field):
    values = []

    for row in rows:
        value = row.get(field, "")

        if value in ("", None):
            continue

        try:
            number = float(value)

            if math.isfinite(number):
                values.append(number)

        except (ValueError, TypeError):
            continue

    return values


def mean_or_blank(values):
    return (
        round(statistics.mean(values), 4)
        if values else ""
    )


def std_or_blank(values):
    return (
        round(statistics.stdev(values), 4)
        if len(values) >= 2 else ""
    )


def add_duration(rows, metadata):
    for row in rows:
        run = metadata.get(row.get("run_id"), {})

        duration = (
            row.get("duration_s")
            or run.get("duration_s")
        )

        try:
            row["duration_s"] = str(float(duration))
        except (ValueError, TypeError):
            row["duration_s"] = "unknown"

    return rows


def aggregate(
    input_name,
    output_name,
    group_fields,
    metrics,
    metadata,
):
    rows = read_csv(PROCESSED / input_name)
    rows = add_duration(rows, metadata)

    groups = defaultdict(list)

    for row in rows:
        key = tuple(
            row.get(field, "")
            for field in group_fields
        )

        groups[key].append(row)

    output_rows = []

    for key, group in sorted(groups.items()):
        result = dict(zip(group_fields, key))

        result["runs"] = len({
            row["run_id"]
            for row in group
        })

        for source, name in metrics.items():
            values = numeric_values(group, source)

            result[f"mean_{name}"] = mean_or_blank(
                values
            )

            result[f"std_{name}"] = std_or_blank(
                values
            )

            result[f"n_{name}"] = len(values)

        output_rows.append(result)

    fields = list(group_fields) + ["runs"]

    for name in metrics.values():
        fields.extend([
            f"mean_{name}",
            f"std_{name}",
            f"n_{name}",
        ])

    output = PROCESSED / output_name

    with output.open("w", newline="") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=fields,
        )

        writer.writeheader()
        writer.writerows(output_rows)

    print(
        f"Aggregated {len(output_rows)} groups "
        f"from {input_name}"
    )

    print(f"Saved: {output}")


def main():
    PROCESSED.mkdir(parents=True, exist_ok=True)

    metadata = load_run_metadata()

    common_fields = [
        "configuration",
        "scenario",
        "duration_s",
    ]

    # 1. Traffic performance
    aggregate(
        input_name="summary.csv",
        output_name="aggregated.csv",
        group_fields=common_fields + [
            "traffic_type",
            "traffic_class",
        ],
        metrics={
            "total_events": "total_events",
            "successful_events": "successful_events",
            "failed_events": "failed_events",
            "success_rate": "success_rate",
            "failure_rate": "failure_rate",
            "events_per_second": "events_per_second",
            "avg_latency_ms": "latency_ms",
            "median_latency_ms": "median_latency_ms",
            "p95_latency_ms": "p95_latency_ms",
            "avg_success_latency_ms": (
                "success_latency_ms"
            ),
            "p95_success_latency_ms": (
                "p95_success_latency_ms"
            ),
            "avg_throughput_mbps": "throughput_mbps",
        },
        metadata=metadata,
    )

    # 2. Packet filtering effectiveness
    aggregate(
        input_name="packet_metrics.csv",
        output_name="packet_aggregated.csv",
        group_fields=common_fields + [
            "traffic_class",
            "capture_quality",
        ],
        metrics={
            "incoming_packets": "incoming_packets",
            "outgoing_packets": "outgoing_packets",
            "matched_packets": "matched_packets",
            "unmatched_incoming": "unmatched_incoming",
            "unmatched_outgoing": "unmatched_outgoing",
            "forwarding_rate_pct": "forwarding_rate_pct",
            "estimated_blocking_rate_pct": (
                "estimated_blocking_rate_pct"
            ),
            "m1_kernel_drops": "m1_kernel_drops",
            "m2_kernel_drops": "m2_kernel_drops",
        },
        metadata=metadata,
    )

    # 3. System-wide CPU utilization
    aggregate(
        input_name="cpu_metrics.csv",
        output_name="cpu_aggregated.csv",
        group_fields=common_fields,
        metrics={
            "avg_cpu_pct": "cpu_pct",
            "peak_cpu_pct": "peak_cpu_pct",
            "min_cpu_pct": "min_cpu_pct",
            "cpu_stddev_pct": "within_run_cpu_stddev_pct",
            "observed_duration_s": "observed_duration_s",
            "invalid_intervals": "invalid_intervals",
        },
        metadata=metadata,
    )

    # 4. Firewall rule counter snapshots
    aggregate(
        input_name="firewall_metrics.csv",
        output_name="firewall_aggregated.csv",
        group_fields=common_fields + [
            "family",
            "table",
            "chain",
            "rule_handle",
            "verdict",
            "counter_available",
            "status",
        ],
        metrics={
            "packets": "packets",
            "bytes": "bytes",
        },
        metadata=metadata,
    )


if __name__ == "__main__":
    main()
