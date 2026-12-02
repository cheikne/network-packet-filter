#!/usr/bin/env bash
# Tests the P3 rate-limiting policies from both clients.
# Run on the host with fw, server, legit, and susp running:
#   bash infra/tests/p3_tests.sh
set -u

ROOT=$(cd "$(dirname "$0")/../.." && pwd)
SERVER=10.0.2.10
PASS=0
FAIL=0

# check "description" command... -> PASS if the command succeeds
check() {
  local desc=$1; shift
  if "$@" >/dev/null 2>&1; then echo "PASS  $desc"; PASS=$((PASS + 1))
  else echo "FAIL  $desc"; FAIL=$((FAIL + 1)); fi
}

# check_not "description" command... -> PASS if the command fails
check_not() {
  local desc=$1; shift
  if "$@" >/dev/null 2>&1; then echo "FAIL  $desc"; FAIL=$((FAIL + 1))
  else echo "PASS  $desc"; PASS=$((PASS + 1)); fi
}

RUNNING=$(docker ps --format '{{.Names}}')
for node in fw server legit susp; do
  if ! echo "$RUNNING" | grep -qx "$node"; then
    echo "Required container '$node' is not running. Start the lab with: make up"
    exit 1
  fi
done

# Always go back to the Baseline (no rules) when the test ends, even on failure
trap '"$ROOT/automation/apply_policy.sh" baseline >/dev/null' EXIT

for policy in p3_low p3_med p3_high; do
  echo "== Check and load $policy"
  if ! docker exec fw nft -c -f "/project/policies/$policy.nft"; then
    echo "$policy syntax check failed."
    exit 1
  fi
  "$ROOT/automation/apply_policy.sh" "$policy"

  for c in legit susp; do
    echo "== $policy: $c allowed services"
    check "$c: DNS over UDP" \
      docker exec "$c" sh -c "dig +short +time=2 +tries=1 @$SERVER server.lab | grep -qx $SERVER"
    check "$c: DNS over TCP" \
      docker exec "$c" sh -c "dig +tcp +short +time=2 +tries=1 @$SERVER server.lab | grep -qx $SERVER"
    check "$c: HTTP" \
      docker exec "$c" curl -sf --max-time 5 -o /dev/null "http://$SERVER/"
    check "$c: HTTPS" \
      docker exec "$c" curl -skf --max-time 5 -o /dev/null "https://$SERVER/"
    check "$c: SSH login" \
      docker exec "$c" sh -c 'timeout 10 sshpass -p "$LAB_SSH_PASSWORD" ssh \
        -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null \
        -o ConnectTimeout=5 "$LAB_SSH_USER@10.0.2.10" true'

    echo "== $policy: $c other traffic blocked by default"
    check_not "$c: ping is blocked" \
      docker exec "$c" ping -c 1 -W 2 "$SERVER"
  done
done

echo
echo "Result: $PASS passed, $FAIL failed"
[ "$FAIL" -eq 0 ]
