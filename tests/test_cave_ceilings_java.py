"""tools/savebuffer: which ceiling each underground room gets in Viewpoint (CaveCeilings.java)."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "tools" / "savebuffer" / "src" / "springfield" / "viewpoint" / "CaveCeilings.java"

CHECK = """
import springfield.viewpoint.CaveCeilings;
public class Check {
    static void is(Object want, Object got) {
        if (!java.util.Objects.equals(want, got)) throw new AssertionError(want + " != " + got);
    }
    public static void main(String[] a) {
        String dark = CaveCeilings.VIEWPOINT_ART;
        CaveCeilings.room("sgf_caveleg");
        is(null, CaveCeilings.take("ceilings_01_0"));          // another tile: nothing, and not used up
        is(CaveCeilings.ROCK, CaveCeilings.take(dark));
        is(null, CaveCeilings.take(dark));                     // once
        CaveCeilings.room("sgf_cheesecold");
        is(CaveCeilings.LIMESTONE, CaveCeilings.take(dark));
        CaveCeilings.room("sgf_cavern");
        CaveCeilings.room("livingroom");                       // a house's basement clears it
        is(null, CaveCeilings.take(dark));
        CaveCeilings.room("sgf_cheesebunker");
        is(null, CaveCeilings.take(dark));
        System.out.println("ok");
    }
}
"""


@pytest.mark.skipif(not (shutil.which("javac") and shutil.which("java")), reason="no JDK")
def test_art_by_room(tmp_path):
    (tmp_path / "Check.java").write_text(CHECK, encoding="utf-8")
    subprocess.run(["javac", "-d", str(tmp_path), str(SRC), str(tmp_path / "Check.java")], check=True, capture_output=True)
    out = subprocess.run(["java", "-cp", str(tmp_path), "Check"], capture_output=True, text=True)
    assert out.stdout.strip() == "ok", out.stderr[-800:]
