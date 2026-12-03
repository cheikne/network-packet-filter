
import argparse
import math
from pathlib import Path

import pandas as pd
import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent.parent
PROCESSED = ROOT / "results" / "processed"
FIGURES = ROOT / "results" / "figures"

CONFIG_ORDER = [
    "baseline",
    "p1",
    "p2",
    "p3_low",
    "p3_med",
    "p3_high",
    "p4",
]

CONFIG_LABELS = {
    "baseline": "Baseline",
    "p1": "P1 Basic",
    "p2": "P2 Stateful",
    "p3_low": "P3 Low",
    "p3_med": "P3 Medium",
    "p3_high": "P3 High",
    "p4": "P4 Combined",
}


def load_data(filename):
    path = PROCESSED / filename

    if not path.exists():
        print(f"Skipping missing input: {filename}")
        return pd.DataFrame()

    df = pd.read_csv(path)

    if "duration_s" in df.columns:
        df["duration_s"] = pd.to_numeric(
            df["duration_s"],
            errors="coerce",
        )

    return df


def plot_metric(
    df,
    metric,
    title,
    ylabel,
    filename,
    category=None,
    scale=1,
    percentage=False,
):
    mean_col = f"mean_{metric}"
    std_col = f"std_{metric}"
    n_col = f"n_{metric}"

    if df.empty or mean_col not in df.columns:
        print(f"Skipping {filename}: no data")
        return

    data = df.dropna(
        subset=[mean_col, "duration_s"]
    ).copy()

    if data.empty:
        print(f"Skipping {filename}: no valid measurements")
        return

    for (scenario, duration), group in data.groupby(
        ["scenario", "duration_s"]
    ):
        configs = [
            config for config in CONFIG_ORDER
            if config in group["configuration"].values
        ]

        if not configs:
            continue

        categories = (
            sorted(group[category].dropna().unique())
            if category else [None]
        )

        if not categories:
            continue

        fig, ax = plt.subplots(figsize=(10, 5.5))

        width = 0.8 / len(categories)
        x = list(range(len(configs)))

        for index, label in enumerate(categories):
            subset = (
                group[group[category] == label]
                if category else group
            )

            positions = []
            values = []
            errors = []
            counts = []

            for i, config in enumerate(configs):
                selected = subset[
                    subset["configuration"] == config
                ]

                if selected.empty:
                    continue

                if len(selected) != 1:
                    raise ValueError(
                        f"Duplicate aggregate rows: "
                        f"{config}, {scenario}, "
                        f"{duration}, {label}"
                    )

                row = selected.iloc[0]
                value = row[mean_col]

                if pd.isna(value):
                    continue

                position = (
                    i
                    + (
                        index
                        - (len(categories) - 1) / 2
                    ) * width
                )

                positions.append(position)
                values.append(float(value) * scale)

                error = row.get(std_col)

                errors.append(
                    float(error) * scale
                    if pd.notna(error)
                    else None
                )

                count = row.get(n_col, row["runs"])
                counts.append(int(count))

            if not values:
                continue

            bars = ax.bar(
                positions,
                values,
                width=width * 0.9,
                label=str(label).upper()
                if label is not None else None,
            )

            for bar, position, value, error, count in zip(
                bars,
                positions,
                values,
                errors,
                counts,
            ):
                if error is not None and math.isfinite(error):
                    ax.errorbar(
                        position,
                        value,
                        yerr=error,
                        fmt="none",
                        ecolor="black",
                        capsize=3,
                    )

                ax.annotate(
                    f"n={count}",
                    (
                        position,
                        value + (
                            error if error is not None else 0
                        ),
                    ),
                    xytext=(0, 4),
                    textcoords="offset points",
                    ha="center",
                    fontsize=8,
                )

        ax.set_xticks(x)

        ax.set_xticklabels(
            [CONFIG_LABELS[c] for c in configs],
            rotation=15,
            ha="right",
        )

        ax.set_ylabel(ylabel)

        ax.set_title(
            f"{title}\n"
            f"Scenario {scenario} | {duration:g}s runs"
        )

        ax.set_ylim(bottom=0)

        if percentage:
            ax.set_ylim(
                0,
                max(115, ax.get_ylim()[1]),
            )
        else:
            ax.margins(y=0.18)

        ax.grid(axis="y", alpha=0.2)
        ax.set_axisbelow(True)

        if category:
            ax.legend()

        fig.text(
            0.5,
            0.01,
            "Bars: mean across runs. "
            "Error bars: sample SD when available. "
            "n: valid measurements.",
            ha="center",
            fontsize=8,
        )

        fig.tight_layout(rect=[0, 0.05, 1, 1])

        output_dir = (
            FIGURES
            / f"{duration:g}s"
            / str(scenario)
        )

        output_dir.mkdir(
            parents=True,
            exist_ok=True,
        )

        output = output_dir / filename

        fig.savefig(output, dpi=200)
        plt.close(fig)

        print(f"Saved: {output}")


def main():
    parser = argparse.ArgumentParser(
        description="Generate firewall policy comparisons"
    )

    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Only plot experiments with this duration",
    )

    args = parser.parse_args()

    traffic = load_data("aggregated.csv")
    packets = load_data("packet_aggregated.csv")
    cpu = load_data("cpu_aggregated.csv")

    if args.duration is not None:
        datasets = [traffic, packets, cpu]

        for i, df in enumerate(datasets):
            if not df.empty:
                datasets[i] = df[
                    df["duration_s"] == args.duration
                ].copy()

        traffic, packets, cpu = datasets

    # Legitimate application performance
    if not traffic.empty:
        legitimate = traffic[
            traffic["traffic_class"] == "legitimate"
        ]

        services = legitimate[
            legitimate["traffic_type"].isin(
                ["http", "dns", "ssh"]
            )
        ]

        plot_metric(
            legitimate,
            "success_rate",
            "Legitimate Traffic Success Rate",
            "Success Rate (%)",
            "success_rate.png",
            category="traffic_type",
            scale=100,
            percentage=True,
        )

        plot_metric(
            services,
            "latency_ms",
            "Average Legitimate Traffic Latency",
            "Latency (ms)",
            "latency.png",
            category="traffic_type",
        )

        plot_metric(
            services,
            "p95_latency_ms",
            "Mean Per-Run P95 Latency",
            "Latency (ms)",
            "p95_latency.png",
            category="traffic_type",
        )

        downloads = legitimate[
            legitimate["traffic_type"] == "download"
        ]

        plot_metric(
            downloads,
            "throughput_mbps",
            "Average Download Throughput",
            "Throughput (Mbps)",
            "throughput.png",
        )

        ssh_attempts = traffic[
            (traffic["traffic_class"] == "suspicious")
            & (traffic["traffic_type"] == "sshbrute")
        ]

        plot_metric(
            ssh_attempts,
            "success_rate",
            "Suspicious SSH Connection Success",
            "TCP Connection Success (%)",
            "ssh_connection_success.png",
            scale=100,
            percentage=True,
        )

    # Packet filtering effectiveness
    if not packets.empty:
        valid_packets = packets[
            packets["capture_quality"]
            == "no_reported_kernel_loss"
        ]

        plot_metric(
            valid_packets,
            "forwarding_rate_pct",
            "Packet Forwarding Rate",
            "Forwarding Rate (%)",
            "packet_forwarding.png",
            category="traffic_class",
            percentage=True,
        )

        suspicious = valid_packets[
            valid_packets["traffic_class"]
            == "suspicious"
        ]

        plot_metric(
            suspicious,
            "estimated_blocking_rate_pct",
            "Estimated Suspicious Packet Blocking",
            "Estimated Blocking Rate (%)",
            "suspicious_blocking.png",
            percentage=True,
        )

        legitimate_packets = valid_packets[
            valid_packets["traffic_class"]
            == "legitimate"
        ]

        plot_metric(
            legitimate_packets,
            "estimated_blocking_rate_pct",
            "Estimated Legitimate Packet Blocking",
            "Estimated Blocking Rate (%)",
            "legitimate_blocking.png",
            percentage=True,
        )

    # System-wide CPU utilization
    if not cpu.empty:
        plot_metric(
            cpu,
            "cpu_pct",
            "Average System-wide CPU Utilization",
            "CPU Utilization (%)",
            "cpu_usage.png",
            percentage=True,
        )

        plot_metric(
            cpu,
            "peak_cpu_pct",
            "Mean Per-Run Peak System CPU",
            "CPU Utilization (%)",
            "cpu_peak.png",
            percentage=True,
        )

    print("Plot generation completed.")


if __name__ == "__main__":
    main()
