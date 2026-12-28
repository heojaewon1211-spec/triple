#!/bin/bash
# evalgo.sh "message [tag]" [sed expression for eval.yml]: the released code with the evaluation on top, on the session's own branch
set -e
cd /home/user/triple; S=/tmp/claude-0/s/973531474718/scratchpad; W=$S/eval/wt; B=claude/funny-gates-xo3gsr
git fetch -q origin $B
[ -d $W ] || git worktree add -q --detach $W v2.8.1
cd $W; git checkout -q --detach v2.8.1; git reset -q --hard v2.8.1; git clean -fdq scripts .github
cp $S/eval/eval_*.py scripts/; cp $S/eval/eval.yml .github/workflows/eval.yml
[ -n "$2" ] && sed -i "$2" .github/workflows/eval.yml
git add -A; T=$(git write-tree)
C=$(printf '%s\n\nCo-Authored-By: Claude Opus 5.6 <noreply@anthropic.com>\nClaude-Session: https://claude.ai/code/session_01815eqaDciivEhDr2FboEZF\n' "$1" | git commit-tree $T -p origin/$B -p v2.8.1)
git reset -q --hard v2.8.1
git push -q origin $C:refs/heads/$B; sleep 8
gh api "repos/heojaewon1211-spec/triple/actions/runs?head_sha=$C&per_page=5" --jq '.workflow_runs[]|[.id,.name,.status]|@tsv'
