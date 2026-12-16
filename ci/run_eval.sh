#!/usr/bin/env bash
# Evaluate the candidate policy on the CI benchmark and write exactly one log.
#
# Simulation only: pull requests from forks must never reach a real robot or an
# API secret. The gate reads the log this script writes and nothing else.
#
#   ./ci/run_eval.sh out/candidate
#   GATE_POLICY=random ./ci/run_eval.sh out/candidate   # a deliberately worse policy
#
# Environment:
#   GATE_POLICY     registered policy name (default: scripted)
#   GATE_TASK       registered task name (default: cubepick-reach)
#   GATE_SCENES     scenes for that task (default: 30, the gate's min_scenes)
#   GATE_BENCHMARK  run this registered benchmark instead of GATE_TASK
set -euo pipefail

out="${1:-out/candidate}"
policy="${GATE_POLICY:-scripted}"
task="${GATE_TASK:-cubepick-reach}"
scenes="${GATE_SCENES:-30}"

# The gate accepts a folder holding exactly one log, so the folder must start
# empty. It is a build artifact owned by this script; refuse anything else.
case "$out" in
  "" | "/" | "." | "..") echo "refusing to clean '$out'" >&2; exit 2 ;;
esac
rm -rf -- "$out"
mkdir -p -- "$out"

if [ -n "${GATE_BENCHMARK:-}" ]; then
  aegon-robots run \
    --benchmark "$GATE_BENCHMARK" \
    --policy "$policy" \
    --embodiment cubepick \
    --no-prompt \
    --log-dir "$out" \
    --seed 0
else
  # Fixed seeds, so an unchanged policy gives the same scores run to run.
  aegon-robots run \
    --task "$task" \
    -T "num_scenes=$scenes" \
    --policy "$policy" \
    --embodiment cubepick \
    --no-prompt \
    --log-dir "$out" \
    --seed 0
fi

echo "wrote the candidate log to $out"
