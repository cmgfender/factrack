"""Reading a title folder from this repo, plus the picking rules (which live in the Python library)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
from factrack_client import (DEFAULT_LANG, DEFAULT_LEVEL, DEFAULT_SET, LEVELS, SETS,  # noqa: E402,F401
                             compile_track, languages, note_text, rank, ranked)


def title_dirs(root: Path) -> list[Path]:
    """Every title folder under `root`: the ones that hold a title.json. A note can be called "title" as well, and
    notes/title.json is that note, not another title."""
    return sorted(p.parent for p in root.rglob("title.json") if p.parent.name not in ("notes", "facts"))


def load_bundle(title_dir: str | Path) -> dict:
    """Read tracks/.../{title}/title.json and every notes/*.json into one bundle."""
    d = Path(title_dir)
    bundle = json.loads((d / "title.json").read_text(encoding="utf-8"))
    bundle["format"] = "factrack-bundle/0.2"
    bundle["notes"] = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((d / "notes").glob("*.json"))]
    for n in bundle["notes"]:
        n.pop("format", None)
    return bundle


def read_ratings(path: str | Path) -> dict | None:
    """A title's ratings.json (Appendix C), or None when it's missing or unreadable."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def published(bundle: dict, ratings: dict | None = None) -> dict:
    """The bundle as this repository publishes it: its master ranked from proof, votes and the maintainers' order
    (SPEC 3.9). title.json's `official` is the maintainers' order; the published `official` is the result."""
    out = dict(bundle)
    out["official"] = rank(bundle, ratings)["master"]
    return out


def load_published(title_dir: str | Path, ratings: dict | None = None) -> dict:
    return published(load_bundle(title_dir), ratings)
