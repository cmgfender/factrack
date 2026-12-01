"""Reading a title folder from this repo, plus the picking rules (which live in the Python library)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
from factrack_client import (DEFAULT_LANG, DEFAULT_LEVEL, DEFAULT_SET, LEVELS, SETS,  # noqa: E402,F401
                             compile_track, languages, note_text, ranked)


def load_bundle(title_dir: str | Path) -> dict:
    """Read tracks/.../{title}/title.json and every notes/*.json into one bundle."""
    d = Path(title_dir)
    bundle = json.loads((d / "title.json").read_text(encoding="utf-8"))
    bundle["format"] = "factrack-bundle/0.2"
    bundle["notes"] = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((d / "notes").glob("*.json"))]
    for n in bundle["notes"]:
        n.pop("format", None)
    return bundle
