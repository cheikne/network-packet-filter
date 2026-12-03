
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ANALYSIS = ROOT / "analysis"

SCRIPTS = [
    "analyze_results.py",
    "analyze_packets.py",
    "analyze_cpu.py",
    "analyze_counters.py",
    "aggregate_results.py",
    "generate_plots.py",
]


def main():
    parser = argparse.ArgumentParser(
        description="Run the complete experiment analysis pipeline"
    )

    parser.add_argument(
        "--duration",
        type=float,
        default=None,
        help="Only generate plots for the selected duration",
    )

    args = parser.parse_args()

    for index, script in enumerate(SCRIPTS, start=1):
        print(
            f"\n[{index}/{len(SCRIPTS)}] Running {script}",
            flush=True,
        )

        command = [
            sys.executable,
            str(ANALYSIS / script),
        ]

        if script == "generate_plots.py":
            if args.duration is not None:
                command.extend([
                    "--duration",
                    str(args.duration),
                ])

        subprocess.run(
            command,
            cwd=ROOT,
            check=True,
        )

    print("\nAnalysis pipeline completed successfully.")
    print(f"Processed data: {ROOT / 'results' / 'processed'}")
    print(f"Figures: {ROOT / 'results' / 'figures'}")


if __name__ == "__main__":
    main()
