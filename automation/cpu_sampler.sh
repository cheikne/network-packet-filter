#!/bin/sh
# CPU sampler, started by run_experiment.py inside fw.
# Writes one line per second with the kernel's total CPU counters (from the
# first line of /proc/stat, in clock ticks). The containers share one kernel,
# so these numbers are system-wide: they include the firewall's packet
# processing (mostly in "softirq").
# Usage: cpu_sampler.sh <output.csv>
OUT=$1
echo "time,user,nice,system,idle,iowait,irq,softirq,steal" > "$OUT"
while true; do
  # "cpu  user nice system idle iowait irq softirq steal ..."
  awk -v t="$(date +%s.%N)" '/^cpu /{print t","$2","$3","$4","$5","$6","$7","$8","$9; exit}' \
    /proc/stat >> "$OUT"
  sleep 1
done
