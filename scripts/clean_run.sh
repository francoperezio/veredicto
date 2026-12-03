#!/bin/sh
# H12.1: what a judge does on a clean machine, with a stopwatch. A new container, no .env, no keys:
# install the three prerequisites, git clone, `make demo-offline`, walk the flow up to the verdict, then the
# full regression. Writes docs/verification/h12-container.txt.
#   sh scripts/clean_run.sh [git url] [ref]
set -e
URL=${1:-https://github.com/francoperezio/veredicto.git}
REF=${2:-main}
OUT="$(cd "$(dirname "$0")/.." && pwd)/docs/verification/h12-container.txt"
docker run --rm -e URL="$URL" -e REF="$REF" python:3.12-slim sh -c '
set -e
T0=$(date +%s)
apt-get update -qq && apt-get install -y -qq --no-install-recommends git make curl ca-certificates nodejs npm >/dev/null
npm install -g -s pnpm@9 n >/dev/null && n -q 22 >/dev/null && hash -r
pip install -q uv
T1=$(date +%s)
git clone -q --branch "$REF" "$URL" /veredicto && cd /veredicto
test ! -e .env.local && test ! -e .keys
(make demo-offline > /tmp/server.log 2>&1 &)
until curl -sf localhost:8000/api/data/status >/dev/null; do sleep 2; done
T2=$(date +%s)
uv run python scripts/offline_flow.py http://localhost:8000 | tail -1
T3=$(date +%s)
echo "[h12 clean run] prerequisites $((T1-T0)) s, clone to serving $((T2-T1)) s, flow $((T3-T2)) s, clone to verdict $((T3-T1)) s (limit 600)"
test $((T3-T1)) -lt 600
RC=0; make verify-through H=11 > /tmp/verify.txt 2>&1 || RC=$?
grep -E "^Milestone|^H[0-9]+(\.[0-9]+)? " /tmp/verify.txt
echo "[h12 clean run] regression exit code $RC"
test $RC -eq 0
' | tee "$OUT"
