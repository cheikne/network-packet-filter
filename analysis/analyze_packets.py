
import csv
import json
from collections import Counter
from pathlib import Path

from scapy.all import IP, TCP, UDP, PcapReader

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "results" / "raw"
OUTPUT = ROOT / "results" / "processed" / "packet_metrics.csv"

CLIENTS = {
    "10.0.1.10": "legitimate",
    "10.0.1.20": "suspicious",
}

DEFAULT_TARGET = "10.0.2.10"


def packet_key(packet):
    """Build a packet fingerprint that survives normal IP forwarding."""
    if IP not in packet:
        return None

    ip = packet[IP]

    # Ignore TTL, IP checksum and Ethernet addresses because
    # these may change when packets cross the firewall.
    base = (
        ip.src,
        ip.dst,
        int(ip.proto),
        int(ip.id),
        int(ip.len),
        int(ip.frag),
        int(ip.flags),
    )

    if TCP in packet:
        tcp = packet[TCP]

        return base + (
            "TCP",
            int(tcp.sport),
            int(tcp.dport),
            int(tcp.seq),
            int(tcp.ack),
            int(tcp.flags),
        )

    if UDP in packet:
        udp = packet[UDP]

        return base + (
            "UDP",
            int(udp.sport),
            int(udp.dport),
            int(udp.len),
            int(udp.chksum),
        )

    return base


def read_capture(path, target):
    """Count client-to-server packet fingerprints."""
    counters = {
        label: Counter()
        for label in CLIENTS.values()
    }

    with PcapReader(str(path)) as reader:
        for packet in reader:
            if IP not in packet:
                continue

            ip = packet[IP]

            if ip.src not in CLIENTS or ip.dst != target:
                continue

            key = packet_key(packet)

            if key is not None:
                counters[CLIENTS[ip.src]][key] += 1

    return counters


def calculate_metrics(incoming, outgoing):
    """Match packet fingerprints while preserving duplicates."""
    total_in = sum(incoming.values())
    total_out = sum(outgoing.values())

    matched = sum((incoming & outgoing).values())
    unmatched_in = total_in - matched
    unmatched_out = total_out - matched

    return {
        "incoming_packets": total_in,
        "outgoing_packets": total_out,
        "matched_packets": matched,
        "unmatched_incoming": unmatched_in,
        "unmatched_outgoing": unmatched_out,
        "forwarding_rate_pct": (
            round(100 * matched / total_in, 4)
            if total_in else ""
        ),
        "estimated_blocking_rate_pct": (
            round(100 * unmatched_in / total_in, 4)
            if total_in else ""
        ),
    }


def main():
    rows = []

    for metadata_path in sorted(RAW.glob("*/metadata.json")):
        run_dir = metadata_path.parent

        m1 = run_dir / "m1.pcap"
        m2 = run_dir / "m2.pcap"

        if not m1.exists() or not m2.exists():
            print(f"Skipping {run_dir.name}: missing PCAP files")
            continue

        metadata = json.loads(metadata_path.read_text())
        target = metadata.get("target", DEFAULT_TARGET)

        captures = metadata.get("captures", {})
        m1_loss = captures.get("m1", {}).get("dropped_by_kernel")
        m2_loss = captures.get("m2", {}).get("dropped_by_kernel")

        print(f"Analyzing {run_dir.name}...")

        incoming = read_capture(m1, target)
        outgoing = read_capture(m2, target)

        for traffic_class in CLIENTS.values():
            metrics = calculate_metrics(
                incoming[traffic_class],
                outgoing[traffic_class],
            )

            quality = (
                "no_reported_kernel_loss"
                if m1_loss == 0 and m2_loss == 0
                else "capture_loss_or_unknown"
            )

            if metrics["unmatched_outgoing"] > 0:
                quality += ";unmatched_outgoing"

            rows.append({
                "run_id": metadata["run_id"],
                "configuration": metadata["configuration"],
                "scenario": metadata["scenario"],
                "repetition": metadata["repetition"],
                "traffic_class": traffic_class,
                **metrics,
                "m1_kernel_drops": m1_loss,
                "m2_kernel_drops": m2_loss,
                "capture_quality": quality,
            })

    fields = [
        "run_id",
        "configuration",
        "scenario",
        "repetition",
        "traffic_class",
        "incoming_packets",
        "outgoing_packets",
        "matched_packets",
        "unmatched_incoming",
        "unmatched_outgoing",
        "forwarding_rate_pct",
        "estimated_blocking_rate_pct",
        "m1_kernel_drops",
        "m2_kernel_drops",
        "capture_quality",
    ]

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)

    with OUTPUT.open("w", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Processed {len(rows)} packet metric records")
    print(f"Saved: {OUTPUT}")


if __name__ == "__main__":
    main()
