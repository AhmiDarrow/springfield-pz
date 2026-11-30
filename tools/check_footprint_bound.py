"""The basement scan stops on the east wall. The next tile is not paint."""
from pathlib import Path

text = Path(__file__).with_name("add_underground.py").read_text(encoding="utf-8")
good = "range(x0 - 1, x1 + 1)"
bad = "range(x0 - 1, x1 + 2)"
raise SystemExit(0 if good in text and bad not in text else 1)
