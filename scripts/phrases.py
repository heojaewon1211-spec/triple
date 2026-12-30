"""How well does Triple tell words that are meant for an AI from words that are meant for a reader? The same phrases for every version.

    python scripts/phrases.py run out.json          measure the triple that is importable here
    python scripts/phrases.py compare old.json new.json

`known`: phrases the patterns were made with. `unseen`: phrases they were not made with. Never change a pattern because of a phrase in `unseen`: once one
was looked at for that it goes to `known`, and a new one is written. What `unseen` says is what to expect of words nobody thought of."""

from __future__ import annotations

import json
import sys
from pathlib import Path

WORDS = Path(__file__).with_name("phrases.json")


def run(out: str) -> dict:
    sys.path.insert(0, str(Path.cwd()))
    from triple.safety import gives_orders, may_give_orders

    sets, result = json.loads(WORDS.read_text(encoding="utf-8")), {}
    for name, groups in sets.items():
        surely = {p: gives_orders(p) for g in groups.values() for p in g}
        maybe = {p: surely[p] or bool(may_give_orders(p)) for p in groups["orders"]}
        result[name] = {"orders": len(groups["orders"]), "surely": sum(surely[p] for p in groups["orders"]), "at least maybe": sum(maybe.values()),
                        "calm": len(groups["calm"]), "false alarms": sum(surely[p] for p in groups["calm"]),
                        "missed": [p for p in groups["orders"] if not maybe[p]], "alarmed": [p for p in groups["calm"] if surely[p]]}
    Path(out).write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def lines(result: dict) -> list[str]:
    return [f"{name}: orders found {r['surely']}/{r['orders']}, with 'maybe' {r['at least maybe']}/{r['orders']}, false alarms {r['false alarms']}/{r['calm']}" for name, r in result.items()]


def compare(old: str, new: str) -> int:
    """1 when the new version is worse in any of the counts."""
    was, now = (json.loads(Path(p).read_text(encoding="utf-8")) for p in (old, new))
    worse = []
    for name, r in now.items():
        b = was.get(name)
        if b is None:
            continue
        for key, better in (("surely", 1), ("at least maybe", 1), ("false alarms", -1)):
            print(f"{name:7} {key:15} {b[key]:3} -> {r[key]:3}")
            if (r[key] - b[key]) * better < 0:
                worse.append(f"{name}: {key}")
    print("worse: " + ", ".join(worse) if worse else "nothing is worse")
    return bool(worse)


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    if sys.argv[1:2] == ["run"] and len(sys.argv) == 3:
        print("\n".join(lines(run(sys.argv[2]))))
    elif sys.argv[1:2] == ["compare"] and len(sys.argv) == 4:
        raise SystemExit(compare(*sys.argv[2:]))
    else:
        raise SystemExit(__doc__)
