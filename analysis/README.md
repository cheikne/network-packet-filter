
# Role 4 — Experiment Results Analysis


# Experiment Analysis Pipeline

This directory contains the analysis and visualization
pipeline for evaluating Linux packet filtering policies
in a controlled network environment.

## Installation

Run the following commands from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r analysis/requirements.txt
```

## Usage

Run the complete analysis pipeline:

```bash
python analysis/run_analysis.py
```

Generate figures only for 60-second experiments:

```bash
python analysis/run_analysis.py --duration 60
```

The pipeline processes existing experiment results.
It does not start containers or execute new experiments.

## Analysis Scripts

| Script | Purpose |
|---|---|
| analyze_results.py | Analyze client traffic logs |
| analyze_packets.py | Compare M1 and M2 packet captures |
| analyze_cpu.py | Calculate system-wide CPU utilization |
| analyze_counters.py | Extract nftables rule counters |
| aggregate_results.py | Aggregate metrics across runs |
| generate_plots.py | Generate policy comparison figures |
| run_analysis.py | Execute the complete pipeline |

## Supported Configurations

- baseline
- p1
- p2
- p3_low
- p3_med
- p3_high
- p4

The pipeline supports legitimate-only, suspicious-only,
and mixed traffic scenarios.

## Input Data

Experiment results are loaded from:

    results/raw/<run_id>/

Supported input files include:

- metadata.json
- clients/**/*.json
- m1.pcap
- m2.pcap
- cpu.csv
- nft_counters.json

Older experiments without packet captures, CPU samples,
or firewall data are skipped by the corresponding scripts.

## Output Data

Processed CSV files are saved in results/processed/.

| File | Description |
|---|---|
| summary.csv | Per-run traffic metrics |
| packet_metrics.csv | Per-run packet filtering metrics |
| cpu_metrics.csv | Per-run CPU metrics |
| firewall_metrics.csv | Per-rule counter snapshots |
| aggregated.csv | Aggregated traffic metrics |
| packet_aggregated.csv | Aggregated packet metrics |
| cpu_aggregated.csv | Aggregated CPU metrics |
| firewall_aggregated.csv | Aggregated firewall counters |

Figures are organized by experiment duration and scenario:

    results/figures/<duration>s/<scenario>/

## Metrics

### Traffic Performance

- Total, successful, and failed events
- Success and failure rates
- Events per second
- Mean, median, and P95 latency
- Successful-request latency
- Download throughput

### Packet Filtering

Client-to-server packets are classified by source IP
and matched between M1 and M2 using packet header
fingerprints and multiset matching.

Forwarding rate is calculated as:

    matched packets / incoming packets * 100

Estimated blocking rate is calculated as:

    unmatched incoming packets / incoming packets * 100

Capture quality indicators are recorded alongside
packet filtering metrics.

### CPU Utilization

CPU utilization is calculated from differences between
consecutive cumulative CPU counter samples.

    CPU utilization = (total delta - idle delta)
                      / total delta * 100

Idle delta includes idle and iowait.

The sampler reads /proc/stat, so CPU measurements
represent system-wide utilization rather than isolated
firewall container utilization.

### Firewall Counters

The pipeline extracts available inline nftables rule
counters, including packet counts, byte counts,
rule handles, and rule verdicts.

Missing counters are recorded as unavailable rather
than zero.

## Aggregation

Results are grouped by configuration, scenario,
experiment duration, and applicable traffic or rule
categories.

The pipeline reports:

- Arithmetic mean across valid measurements
- Sample standard deviation
- Valid measurement count
- Unique run count

Standard deviation is unavailable when fewer than
two valid measurements exist.

Experiments with different durations are not combined.

## Validation

The pipeline was smoke-tested using baseline and P4
configurations under mixed traffic (Scenario C).

The analysis scripts successfully generated traffic,
packet, CPU, and firewall datasets, together with
aggregated CSV files and policy comparison figures.

These smoke tests validate pipeline functionality,
not final firewall effectiveness.

## Limitations

- Packet matching uses header fingerprints rather
  than complete payloads and timestamps.
- Estimated blocking rates are not exact firewall
  drop counts.
- Legitimate packet blocking is not equivalent to
  application-level failure.
- Suspicious SSH success represents TCP connection
  success, not successful authentication.
- Nmap exit codes do not indicate attack success.
- CPU measurements include other workloads sharing
  the Linux kernel.
- Firewall counters require explicit counter statements.
- Counter resets must be verified before treating
  snapshots as per-run counts.
- Default-policy drops are not automatically counted.
- Mean per-run P95 is not a pooled P95 percentile.
- Missing measurements are not treated as zero.
- Separate experiment batches with identical durations
  should be managed independently.
- Final policy comparisons require repeated experiments
  under consistent conditions.
