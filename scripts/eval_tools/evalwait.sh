#!/bin/bash
# evalwait.sh run...: ends when all runs are over
for r in "$@"; do until [ "$(gh api repos/heojaewon1211-spec/triple/actions/runs/$r --jq .status 2>/dev/null)" = completed ]; do sleep 20; done; echo "$r over $(date -u +%H:%M)"; done
