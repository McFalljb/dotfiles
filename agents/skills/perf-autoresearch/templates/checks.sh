#!/usr/bin/env bash
# .auto/checks.sh for a perf-autoresearch session: the hard gates. A gate file (checksum in .auto/gate.sha256).
#
# pi-autoresearch commits a run the moment its score beats the best, before any hook runs, so everything that may veto
# a keep is decided here: a non-zero exit logs the run as checks_failed and reverts it. The gates themselves are the
# shared perf_judge.sh (score gates, tests, the other platform's compile, the look), applied to the run measure.sh
# just wrote. Only the last 80 lines printed here reach the agent, and only on failure.
set -euo pipefail

A=.auto
T=$A/target.json
RUN=$(find "$A/runs" -maxdepth 1 -type d -name '[0-9]*' | sort | tail -n 1)
code=0
"$(jq -r .shared "$T")/bin/perf_judge.sh" "$T" "$RUN" || code=$?
[ $code != 4 ] || echo "The change is saved as $RUN/change.patch: git apply it before perf_visual.sh approve, then run_experiment with revisits_run."
exit $code
