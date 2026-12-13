#!/usr/bin/env bash
# Live demo for the presentation (about 1 minute).
#
# Round 1: Baseline (no filtering).  Round 2: P4 (stateful + rate limit).
# Each round runs the same traffic from the clients:
#   - susp:  Xmas stealth scan, then a SYN flood
#   - legit: HTTP requests while the flood is running
# "Blocked" uses the project definition: a packet seen on fw eth1 (M1)
# but not on fw eth2 (M2). Counted with nftables counters on fw
# (automation/demo_meter.nft): exact kernel counts, no capture loss.
#
# Usage: ./automation/demo.sh          (press Enter between rounds)
#        ./automation/demo.sh --auto   (no pauses, for rehearsal)
# The lab must be running (make up). fw is set back to Baseline at the end.
set -u

ROOT=$(cd "$(dirname "$0")/.." && pwd)
SERVER=10.0.2.10
SUSP=10.0.1.20
POLICY=p4_combined     # policy shown in round 2
SCAN_PORTS=1-1024
FLOOD_COUNT=3000       # SYN packets in the flood
FLOOD_GAP=u1000        # hping3 interval: 1000 us, about 1000 packets/s
HTTP_COUNT=15          # legitimate requests during the flood
AUTO=0; [ "${1:-}" = "--auto" ] && AUTO=1
TMP=$(mktemp -d)

# ---------- colors and small display helpers ----------
if [ -t 1 ]; then
  B=$'\e[1m'; D=$'\e[2m'; RED=$'\e[31m'; GRN=$'\e[32m'; YEL=$'\e[33m'
  CYN=$'\e[36m'; N=$'\e[0m'
  TAG_ATK=$'\e[1;97;41m'; TAG_LEG=$'\e[1;30;42m'; TAG_FW=$'\e[1;30;46m'
else
  B= D= RED= GRN= YEL= CYN= N= TAG_ATK= TAG_LEG= TAG_FW=
fi

cleanup() {
  "$ROOT/automation/apply_policy.sh" baseline >/dev/null 2>&1
  rm -rf "$TMP"
  tput cnorm 2>/dev/null   # show the cursor again
}
trap cleanup EXIT
trap 'echo; exit 130' INT

pause() {
  [ "$AUTO" = 1 ] && return
  printf "  ${D}press Enter ↵${N}"
  read -rs _
  printf "\r\033[K"
}

line() { printf "  ${CYN}━━━ ${B}%s${N}${CYN} %s${N}\n" "$1" "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"; }

# spin "label" command... : run a command with a spinner until it ends
FRAMES=(⠋ ⠙ ⠹ ⠸ ⠼ ⠴ ⠦ ⠧ ⠇ ⠏)
spin() {
  local label=$1; shift
  "$@" >/dev/null 2>&1 &
  local pid=$! i=0 start=$SECONDS
  tput civis 2>/dev/null
  while kill -0 "$pid" 2>/dev/null; do
    printf "\r     ${YEL}%s${N} ${D}%s  %ds${N}\033[K" "${FRAMES[i % 10]}" "$label" $((SECONDS - start))
    i=$((i + 1)); sleep 0.1
  done
  wait "$pid"
  printf "\r\033[K"
  tput cnorm 2>/dev/null
}

# bar <percent> : 20-cell bar, red when low, green when high
bar() {
  local n s="" i color
  n=$(awk -v p="$1" 'BEGIN { printf "%d", (p + 2.5) / 5 }')
  for ((i = 0; i < 20; i++)); do
    if [ "$i" -lt "$n" ]; then s+="█"; else s+="░"; fi
  done
  if [ "$n" -ge 18 ]; then color=$GRN; elif [ "$n" -ge 6 ]; then color=$YEL; else color=$RED; fi
  printf "%s%s%s" "$color" "$s" "$N"
}

pct() { awk -v a="$1" -v b="$2" 'BEGIN { if (b == 0) print "0.0"; else printf "%.1f", 100 * (b - a) / b }'; }

# ---------- counters on fw (automation/demo_meter.nft) ----------
meter_load()  { docker exec fw nft -f /project/automation/demo_meter.nft; }
meter_reset() { docker exec fw nft reset counters table inet demo >/dev/null; }
# get <counter name> : number of packets counted
get() { docker exec fw nft list counter inet demo "$1" | awk '/packets/ { print $2 }'; }

# ---------- traffic ----------
xmas_scan() {
  docker exec susp nmap -sX -Pn -n --max-retries 0 --min-rate 1000 --max-rate 3000 --host-timeout 10s \
    -p "$SCAN_PORTS" "$SERVER"
}
flood_and_legit() {
  docker exec susp hping3 -q -S -p 80 -i "$FLOOD_GAP" -c "$FLOOD_COUNT" "$SERVER" >/dev/null 2>&1 &
  local fpid=$!
  sleep 0.3
  docker exec legit sh -c "for i in \$(seq $HTTP_COUNT); do
      curl -s -o /dev/null --max-time 3 -w '%{http_code} %{time_total}\n' http://$SERVER/
      sleep 0.15
    done" > "$TMP/http.txt"
  wait "$fpid"
}

# ---------- one round ----------
# Results are kept per round (index 1 or 2) for the final scoreboard
SCAN_BLK=(); FLOOD_BLK=(); HTTP_OK=(); HTTP_MS=()

round() {
  local r=$1 policy=$2 title=$3 subtitle=$4 rules
  line "ROUND $r" ; printf "  ${B}%s${N}  ${D}%s${N}\n\n" "$title" "$subtitle"

  "$ROOT/automation/apply_policy.sh" "$policy" >/dev/null 2>&1
  docker exec fw conntrack -F >/dev/null 2>&1
  meter_load
  rules=$(docker exec fw nft list ruleset | grep -cE '(accept|drop)$')
  if [ "$rules" = 0 ]; then rules="no rules, everything is forwarded"; else rules="$rules rules, default drop"; fi
  printf "   ${TAG_FW} FIREWALL ${N}  policy ${B}%s${N}  ${D}(%s)${N}\n\n" "$policy" "$rules"

  # 1) Xmas stealth scan
  printf "   ${TAG_ATK} ATTACK ${N}  Xmas stealth scan · ports %s       ${D}susp → server${N}\n" "$SCAN_PORTS"
  meter_reset
  spin "scanning" xmas_scan
  local m1 m2 ans p
  m1=$(get m1_scan); m2=$(get m2_scan); ans=$(get replies)
  p=$(pct "$m2" "$m1"); SCAN_BLK[r]=$p
  printf "     reached server %6s / %-6s blocked %5s %%  %s\n" "$m2" "$m1" "$p" "$(bar "$p")"
  if [ "$ans" -gt 0 ]; then
    printf "     ${RED}✘ server answered %s probes → the attacker maps the host${N}\n\n" "$ans"
  else
    printf "     ${GRN}✔ no answer → the attacker learns nothing${N}\n\n"
  fi

  # 2) SYN flood with legitimate HTTP at the same time
  printf "   ${TAG_ATK} ATTACK ${N}  SYN flood · %s packets at ~1000/s      ${D}susp → server:80${N}\n" "$FLOOD_COUNT"
  printf "   ${TAG_LEG} LEGIT  ${N}  %s HTTP requests during the flood    ${D}legit → server:80${N}\n" "$HTTP_COUNT"
  meter_reset
  spin "flooding + browsing" flood_and_legit
  m1=$(get m1_syn); m2=$(get m2_syn)
  p=$(pct "$m2" "$m1"); FLOOD_BLK[r]=$p
  printf "     reached server %6s / %-6s blocked %5s %%  %s\n" "$m2" "$m1" "$p" "$(bar "$p")"

  local ok ms
  ok=$(awk '$1 == 200' "$TMP/http.txt" | wc -l | tr -d ' ')
  ms=$(awk '$1 == 200 { s += $2; n++ } END { if (n) printf "%.1f", 1000 * s / n; else print "-" }' "$TMP/http.txt")
  HTTP_OK[r]=$ok; HTTP_MS[r]=$ms
  if [ "$ok" = "$HTTP_COUNT" ]; then
    printf "     ${GRN}✔ legitimate user: %s/%s pages OK · avg %s ms${N}\n\n" "$ok" "$HTTP_COUNT" "$ms"
  else
    printf "     ${RED}✘ legitimate user: %s/%s pages OK · avg %s ms${N}\n\n" "$ok" "$HTTP_COUNT" "$ms"
  fi
}

# ---------- start ----------
for node in fw server legit susp; do
  if [ "$(docker inspect -f '{{.State.Running}}' "$node" 2>/dev/null)" != true ]; then
    echo "Node '$node' is not running. Start the lab first: make up"
    exit 1
  fi
done

# Quiet warm-up (ARP caches, nginx), so the first round is not slower
"$ROOT/automation/apply_policy.sh" baseline >/dev/null 2>&1
docker exec legit curl -s -o /dev/null --max-time 3 "http://$SERVER/"
docker exec susp curl -s -o /dev/null --max-time 3 "http://$SERVER/"

clear
printf "\n  ${B}${CYN}Packet Filtering Policies · Live Demo${N}   ${D}CPTS 555 · nftables on Linux${N}\n\n"
printf "    ${GRN}legit${N} 10.0.1.10 ──┐\n"
printf "                     ├──▶  ${B}${CYN}[ fw · nftables ]${N}  ──▶  ${B}server${N} 10.0.2.10\n"
printf "    ${RED}susp${N}  10.0.1.20 ──┘     ${D}M1 eth1      eth2 M2${N}       ${D}HTTP · HTTPS · DNS · SSH${N}\n\n"
printf "  ${D}Same traffic twice: once with no filtering, once with policy P4.${N}\n\n"
pause

round 1 baseline   "Baseline"  "no filtering (reference)"
pause
round 2 "$POLICY"  "P4"        "stateful + TCP flag checks + rate limit per source"
pause

# ---------- scoreboard ----------
line "RESULT"
printf "\n   %-24s %12s %12s\n" "" "Baseline" "P4"
printf "   %-24s %10s %% %10s %%\n" "Xmas scan blocked"  "${SCAN_BLK[1]}"  "${SCAN_BLK[2]}"
printf "   %-24s %10s %% %10s %%\n" "SYN flood blocked"  "${FLOOD_BLK[1]}" "${FLOOD_BLK[2]}"
printf "   %-24s %12s %12s\n" "Legit pages OK" "${HTTP_OK[1]}/$HTTP_COUNT" "${HTTP_OK[2]}/$HTTP_COUNT"
printf "   %-24s %9s ms %9s ms\n\n" "Legit avg latency" "${HTTP_MS[1]}" "${HTTP_MS[2]}"

good=$(awk -v s="${SCAN_BLK[2]}" -v f="${FLOOD_BLK[2]}" 'BEGIN { print (s >= 90 && f >= 90) ? 1 : 0 }')
if [ "$good" = 1 ] && [ "${HTTP_OK[2]}" = "$HTTP_COUNT" ]; then
  printf "   ${B}${GRN}✔ P4 stops the attacks and the legitimate user does not notice.${N}\n\n"
else
  printf "   ${YEL}Live numbers vary; the full results use 10 runs × 60 s per configuration.${N}\n\n"
fi
