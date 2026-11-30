"""One tool's block of zones in a map's objects.lua, between its two marker comments.

    objects = {
      { name = "", type = "TownZone", ... },        <- the compile's zones
      -- springfield-life
      { ... },
      { ... },
      -- /springfield-life
      -- springfield-lake-resort
      ...
    }

Each tool replaces its own block on every run and leaves the others. The comma that parts
one block from the next goes on the last zone before it, never on the line before it: that
line is the other block's end marker, a comment, and a comma there is no comma at all
(installed map 2026-11-22: two blocks ran together, objects.lua did not parse, and the game
loaded none of the map's zones - no parking stalls, town, zombie, ranch or forage zones).
Every such join in the file is closed on each run, so a file an older splice broke is mended.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

# A zone's closing brace, then (past comment lines) the next zone, with no comma between.
BARE_JOIN = re.compile(r"\}([ \t]*\n(?:[ \t]*--[^\n]*\n)*[ \t]*\{)")


def splice(path, begin: str, end: str, lines: list[str]) -> None:
    """Put `lines` (zone entries, no commas) between the `begin` and `end` marker lines of
    objects.lua, replacing the block that is there; no lines takes the block out."""
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    text = re.sub(rf"\n{re.escape(begin)}\n.*?\n{re.escape(end)},?", "", text, flags=re.S).rstrip()
    if not text.endswith("}"):
        raise SystemExit(f"{path} does not end with a zone table")
    body = text[: text.rfind("}")].rstrip()
    if lines:
        body += "\n" + begin + "\n" + "\n".join(lines) + "\n" + end
    body = BARE_JOIN.sub(r"},\1", body)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(body + "\n}\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


if __name__ == "__main__":
    # py -3 -I tools/zone_block.py <objects.lua> [--write]: zones with no comma before the next,
    # counted (exit 1 if any) or closed. For the copy the game reads (tools/install_metro.ps1).
    import sys
    target = Path(sys.argv[1])
    text, joins = BARE_JOIN.subn(r"},\1", target.read_text(encoding="utf-8"))
    if joins and "--write" in sys.argv:
        target.write_text(text, encoding="utf-8", newline="\n")
    print(f"{joins} joins with no comma {'closed' if '--write' in sys.argv else 'found'} in {target}")
    sys.exit(0 if "--write" in sys.argv or not joins else 1)
