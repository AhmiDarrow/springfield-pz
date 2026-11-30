"""tools/lots_target.py: the main checkout is the workspace when the tools run from it.

Run from another checkout (a worktree), the whole main checkout is read only.
Run from the main checkout, only the old map's KnoxMap projects in it
(SpringfieldMO, Sgf*) are. The game folders are refused either way. Runs on any
OS: the checkouts are temporary folders patched into lots_target.
"""
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))

import lots_target as lt  # noqa: E402


def _layout(tmp: Path):
    main = tmp / "springfield-pz"
    knox = main / "tools" / "knoxmap" / "KnoxMap"
    for name in ("SpringfieldMO", "SgfNixa", "SpringfieldMetro"):
        (knox / "output" / name).mkdir(parents=True)
    worktree = tmp / "springfield-pz-metro"
    (worktree / "tools" / "knoxmap" / "KnoxMap" / "output").mkdir(parents=True)
    return main, worktree


def _as(repo: Path, main: Path):
    saved = (lt.REPO, lt.KNOX, lt.MAIN_CHECKOUT)
    lt.REPO, lt.KNOX, lt.MAIN_CHECKOUT = repo, repo / "tools" / "knoxmap" / "KnoxMap", main
    return saved


def _restore(saved):
    lt.REPO, lt.KNOX, lt.MAIN_CHECKOUT = saved


def test_from_the_main_checkout():
    with tempfile.TemporaryDirectory() as t:
        main, _ = _layout(Path(t))
        saved = _as(main, main)
        try:
            assert lt.running_from_main()
            knox_out = main / "tools" / "knoxmap" / "KnoxMap" / "output"
            for ok in (main / "output" / "metro" / "Springfield, Missouri",
                       knox_out / "SpringfieldMetro", main):
                assert lt.protected_why(ok) is None, ok
            for bad in (knox_out / "SpringfieldMO", knox_out / "SpringfieldMO" / "lots",
                        knox_out / "SgfNixa" / "x"):
                assert "old map" in (lt.protected_why(bad) or ""), bad
            # a name that only starts like the project is not inside it
            assert lt.protected_why(knox_out / "SpringfieldMO2") is None
        finally:
            _restore(saved)
    print("  - from main: the checkout is the workspace, the old map's projects stay read only")


def test_from_a_worktree():
    with tempfile.TemporaryDirectory() as t:
        main, worktree = _layout(Path(t))
        saved = _as(worktree, main)
        try:
            assert not lt.running_from_main()
            assert lt.protected_why(worktree / "output" / "metro") is None
            for bad in (main, main / "output" / "metro", main / "tools" / "knoxmap"):
                assert "main checkout" in (lt.protected_why(bad) or ""), bad
        finally:
            _restore(saved)
    print("  - from a worktree: the whole main checkout is read only")


def test_strict_guard_uses_it():
    env = {k: os.environ.pop(k) for k in ("SPRINGFIELD_REBUILD",) if k in os.environ}
    os.environ["SPRINGFIELD_REBUILD"] = "1"
    with tempfile.TemporaryDirectory() as t:
        main, _ = _layout(Path(t))
        saved = _as(main, main)
        try:
            assert lt.guard(main / "output" / "metro") == main / "output" / "metro"
            try:
                lt.guard(main / "tools" / "knoxmap" / "KnoxMap" / "output" / "SpringfieldMO")
            except SystemExit as exc:
                assert "REFUSED" in str(exc)
            else:
                raise AssertionError("old map project accepted")
        finally:
            _restore(saved)
            os.environ.pop("SPRINGFIELD_REBUILD", None)
            os.environ.update(env)
    print("  - guard: accepts the rebuild's folder in main, refuses the old project")


def main() -> int:
    test_from_the_main_checkout()
    test_from_a_worktree()
    test_strict_guard_uses_it()
    print("3/3 test groups passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
