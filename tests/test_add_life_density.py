"""add_life's town chickens stay near vanilla's flock density (pre-flight C5):
a flock every ~800 m at most, and a map-wide cap."""
import ast
from pathlib import Path

SRC = (Path(__file__).resolve().parents[1] / "tools" / "add_life.py").read_text(encoding="utf-8")


def _const(name):
    for node in ast.parse(SRC).body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", None) == name:
            return ast.literal_eval(node.value)
    raise AssertionError(name)


def test_chicken_spacing():
    step, gap, cap = _const("STEP"), _const("CHICKEN_GAP"), _const("CHICKEN_CAP")
    assert step * gap >= 750           # tiles (1 m) between town flocks
    assert cap <= 600
