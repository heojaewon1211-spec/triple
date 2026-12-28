#!/bin/bash
# the whole suite in 4 parallel parts, each with its own display
cd /home/user/triple; V=/tmp/claude-0/s/973531474718/scratchpad/venv/bin/python
for i in 0 1 2 3; do
  F=$(ls tests/test_*.py | awk "NR%4==$i")
  (xvfb-run -a $V -m pytest -q --maxfail=6 -p no:cacheprovider $F > /tmp/claude-0/s/973531474718/scratchpad/t$i.log 2>&1; grep -E "^(FAILED|ERROR|E  )|passed|failed" /tmp/claude-0/s/973531474718/scratchpad/t$i.log) &
done; wait
