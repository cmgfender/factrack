import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import factrack_render  # noqa: E402
import validate  # noqa: E402

VECTORS = sorted((ROOT / "tests" / "vectors").glob("*.json"))


@pytest.mark.parametrize("vec", VECTORS, ids=lambda p: p.stem)
def test_vector_is_valid(vec):
    assert validate.check(json.loads(vec.read_text(encoding="utf-8"))) == []


@pytest.mark.parametrize("vec", VECTORS, ids=lambda p: p.stem)
def test_vector_renders_exactly(vec):
    expected = vec.with_suffix(".srt").read_bytes().decode("utf-8")
    assert factrack_render.to_srt(json.loads(vec.read_text(encoding="utf-8"))) == expected


def test_all_tracks_valid():
    files = sorted((ROOT / "tracks").rglob("*.json"))
    bad = {str(f): p for f in files if (p := validate.check(json.loads(f.read_text(encoding="utf-8")), f))}
    assert not bad, bad
