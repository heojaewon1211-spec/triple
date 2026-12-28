#!/bin/bash
# evallog.sh <run> [grep]: logs of the finished jobs of a run, kept in eval/runs/<run>
R=repos/heojaewon1211-spec/triple; D=/tmp/claude-0/s/973531474718/scratchpad/eval/runs/$1; mkdir -p $D; cd $D
gh api "$R/actions/runs/$1/jobs?per_page=100" --jq '.jobs[]|[.id,.name,.status,.conclusion]|@tsv' > jobs.tsv; cut -f2- jobs.tsv | grep -v skipped
while IFS=$'\t' read -r id n st c; do f="$(echo "$n" | tr -d ' ()' | tr ',' '-').log"; [ "$st" = completed ] && [ "$c" != skipped ] && [ ! -s "$f" ] && { gh api $R/actions/jobs/$id/logs 2>/dev/null | sed 's/^[0-9T:.-]*Z //' > "$f"; }; done < jobs.tsv
python3 - <<'P'
import base64,glob
for f in glob.glob("*.log"):
    got=None
    for line in open(f,encoding="utf-8",errors="replace"):
        s=line.rstrip("\n")
        if s.startswith("BEGIN-PIC "): got=[]; name=s[10:].strip().replace("/","-"); continue
        if s.startswith("END-PIC") and got is not None: open(name+".jpg","wb").write(base64.b64decode("".join(x for x in got if x.isascii() and " " not in x)+"===")); got=None; continue
        if got is not None: got.append(s)
P
