"""Every Translate/<LANG> folder: valid UTF-8 JSON (no BOM), the game's 29 languages,
the same files and keys as EN (some keys may be left to English, below), and the
same placeholders (%1, <br>, <RGB:..>, \\n, [tags]) as the English text.

    python -m pytest tests/test_translations.py
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]

TRANSLATE_DIRS = [ROOT / "tools" / "translate",
                  ROOT / "assets" / "legends" / "map_bundle" / "common" / "media" / "lua" / "shared" / "Translate"]
# Build 42's own languages (media/lua/shared/Translate in the game).
LANGS = {"AR", "CA", "CH", "CN", "CS", "DA", "DE", "EN", "ES", "ES_CL", "ES_MX", "FI", "FR", "HU", "ID",
         "IT", "JP", "KO", "NL", "NO", "PL", "PT", "PTBR", "RO", "RU", "STREW", "TH", "TR", "UA"}
# Keys a language may leave to English (the game falls back to EN for a missing key).
LEFT_TO_EN = [r".*:Print_(Media|Text)_.*_info"]  # article bodies and page layouts stay English
TOKEN = re.compile(r"%\d+|<br>|<[A-Z]+(?::[^>]*)?>|\\n|\[/?[a-z]+\]|<[a-z]+:[^>]*>")


def tokens(text: str) -> list[str]:
    return sorted(TOKEN.findall(text))


def load(path: Path) -> dict:
    raw = path.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf"), f"{path}: BOM"
    data = json.loads(raw.decode("utf-8"))
    assert isinstance(data, dict) and all(isinstance(v, str) for v in data.values()), path
    return data


CASES = [(d, lang) for d in TRANSLATE_DIRS for lang in sorted(LANGS - {"EN"})]


def test_every_game_language_is_there():
    for d in TRANSLATE_DIRS:
        assert {p.name for p in d.iterdir() if p.is_dir()} == LANGS, d


@pytest.mark.parametrize("folder,lang", CASES, ids=[l if len(TRANSLATE_DIRS) == 1 else f"{i}-{l}" for i, d in enumerate(TRANSLATE_DIRS) for l in sorted(LANGS - {"EN"})])
def test_language_matches_english(folder, lang):
    en_files = sorted(p.name for p in (folder / "EN").glob("*.json"))
    assert sorted(p.name for p in (folder / lang).glob("*.json")) == en_files
    for name in en_files:
        en, tr = load(folder / "EN" / name), load(folder / lang / name)
        extra = set(tr) - set(en)
        assert not extra, f"{lang}/{name}: keys not in EN: {sorted(extra)[:5]}"
        missing = {k for k in set(en) - set(tr) if not any(re.fullmatch(p, f"{lang}:{k}") for p in LEFT_TO_EN)}
        assert not missing, f"{lang}/{name}: missing {sorted(missing)[:5]}"
        for k, v in tr.items():
            assert v.strip(), f"{lang}/{name}: {k} is empty"
            assert tokens(v) == tokens(en[k]), f"{lang}/{name}: {k} placeholders {tokens(v)} != {tokens(en[k])}"


def test_lua_text_keys_exist_in_english():
    en = load(ROOT / "tools" / "translate" / "EN" / "IG_UI.json")
    sources = list((ROOT / "tools").glob("*.lua")) + list((ROOT / "assets" / "legends").rglob("*.lua"))
    used = {k for p in sources for k in re.findall(r'"(IGUI_SGF_\w*[A-Za-z0-9])"', p.read_text(encoding="utf-8", errors="replace"))}
    used |= {f"IGUI_SGF_Sign_{k}" for k in ("Gowrow", "Howler", "Snawfus", "BlueMan", "Ratman")}  # built as "IGUI_SGF_Sign_" .. key
    assert len(used) == len(en) and not used - set(en), sorted(used ^ set(en))
