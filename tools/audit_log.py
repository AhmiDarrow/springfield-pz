"""Group the errors and warnings of a Project Zomboid debug log by kind.

    py -3 -I tools/audit_log.py [LOG]     default: newest log that loaded Springfield

Numbers, coordinates and file names are blanked so the same problem counts
once per kind; the first example of each kind is kept. Writes
output/audit/log_errors.json.
"""
from __future__ import annotations

import json
import re
import sys
from collections import Counter
from pathlib import Path

LOGS = Path.home() / "Zomboid" / "Logs"
OUT = Path(__file__).resolve().parents[1] / "output" / "audit"
LINE = re.compile(r"^\[[^\]]+\]\s+(ERROR|WARN)\s*:\s*(\w+)\s+f:\d+>?\s*(?:at\s+([\w.$]+)\s*>)?\s*(.*)$")


def newest_springfield() -> Path:
    logs = sorted(LOGS.rglob("*DebugLog*.txt"), key=lambda q: q.stat().st_mtime, reverse=True)
    for log in logs:
        with log.open(encoding="utf-8", errors="replace") as f:
            if "Springfield, Missouri" in f.read(4_000_000) and "game loading took" in log.read_text(
                    encoding="utf-8", errors="replace"):
                return log
    raise SystemExit("no log that loaded Springfield")


def shape(text: str) -> str:
    text = re.sub(r"[A-Za-z]:[\\/][^ ,]+", "<path>", text)
    text = re.sub(r"-?\d+(\.\d+)?", "#", text)
    return text[:150]


def main(argv: list[str]) -> int:
    log = Path(argv[0]) if argv else newest_springfield()
    kinds: Counter = Counter()
    example = {}
    for raw in log.open(encoding="utf-8", errors="replace"):
        m = LINE.match(raw.strip())
        if not m:
            continue
        level, area, where, text = m.groups()
        key = f"{level} {area} {where or ''} | {shape(text)}"
        kinds[key] += 1
        example.setdefault(key, raw.strip()[:300])
    OUT.mkdir(parents=True, exist_ok=True)
    rows = [{"count": c, "kind": k, "example": example[k]} for k, c in kinds.most_common()]
    (OUT / "log_errors.json").write_text(json.dumps({"log": str(log), "kinds": rows}, indent=1), encoding="utf-8")
    print(log)
    for r in rows[:40]:
        print(f"{r['count']:6}  {r['kind'][:170]}")
    print(f"{len(rows)} kinds, {sum(kinds.values())} lines")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
