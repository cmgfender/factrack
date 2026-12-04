"""tools/gate.py: what needs a reviewer (SPEC 3.8), and who counts as one."""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import gate  # noqa: E402


def write(root: Path, notes: list[dict], official=(), checks=None):
    d = root / "movies" / "tt0000001"
    (d / "notes").mkdir(parents=True, exist_ok=True)
    t = {"format": "factrack-title/0.2", "title": "T", "ids": {"imdb": "tt0000001"}, "license": "CC-BY-SA-4.0",
         "official": list(official)}
    if checks:
        t["checks"] = checks
    (d / "title.json").write_text(json.dumps(t))
    for p in (d / "notes").glob("*.json"):
        p.unlink()
    for n in notes:
        (d / "notes" / f"{n['id']}.json").write_text(json.dumps(n))


def note(i, reviewed=False, text="A fact.", **kw):
    return dict({"id": i, "start_ms": 1000, "duration_ms": 5000, "text": text, "reviewed": reviewed,
                 "sources": [{"url": "https://x", "quote": "q" * 30}]}, **kw)


def found(tmp_path, before, after):
    import tempfile
    tmp = Path(tempfile.mkdtemp(dir=tmp_path))
    base, head = tmp / "base", tmp / "head"
    write(base, *before) if before else base.mkdir()
    write(head, *after)
    return gate.vouches(base, head)


def test_adding_unchecked_notes_needs_nobody(tmp_path):
    assert found(tmp_path, ([note("a")],), ([note("a"), note("b")],)) == ([], [])


def test_vouching_is_seen_however_it_is_done(tmp_path):
    f, _ = found(tmp_path, ([note("a")],), ([note("a", reviewed=True)],))
    assert f == ["movies/tt0000001: vouches for note a"]
    f, _ = found(tmp_path, None, ([note("a", reviewed=True)],))  # a new title arriving already checked
    assert f == ["movies/tt0000001: vouches for note a"]
    # changing what was checked, keeping reviewed: true, is vouching again
    f, _ = found(tmp_path, ([note("a", reviewed=True)],), ([note("a", reviewed=True, text="Another fact.")],))
    assert f == ["movies/tt0000001: vouches for note a"]
    f, _ = found(tmp_path, ([note("a", reviewed=True)],), ([note("a", reviewed=True, start_ms=9000)],))
    assert f == ["movies/tt0000001: vouches for note a"]
    f, _ = found(tmp_path, ([note("a", reviewed=True)],), ([note("a", reviewed=True)], ["a"]))
    assert f == ["movies/tt0000001: changes the master"]
    f, _ = found(tmp_path, ([note("a")],), ([note("a", translations={"es": {"text": "x", "reviewed": True}})],))
    assert f == ["movies/tt0000001: vouches for the es words of note a"]
    f, s = found(tmp_path, ([note("a")],), ([note("a")], (), {"signoff": {"en": {"by": "rev", "checked": "2026-12-04", "notes": "0" * 16}}}))
    assert f == ["movies/tt0000001: signs off the master (en)"] and s[0]["by"] == "rev"
    f, _ = found(tmp_path, ([note("a")],), ([note("a")], (), {"timing": {"checked": "2026-12-04", "runtime_ms": 1, "notes": {}}}))
    assert f == ["movies/tt0000001: changes the timing check"]


def test_who_may_vouch():
    allowed = {"rev", "maint"}
    assert gate.decide([], [], "anyone", [], allowed) == []
    assert gate.decide(["x"], [], "anyone", [], allowed)  # nobody vouched for it
    assert gate.decide(["x"], [], "anyone", ["passerby"], allowed)  # an approval from someone who isn't a reviewer
    assert gate.decide(["x"], [], "anyone", ["REV"], allowed) == []
    assert gate.decide(["x"], [], "rev", [], allowed) == []  # a reviewer's own pull request
    assert gate.decide(["x"], [], "rev", ["rev"], {"rev"}) == []
    # a sign-off must be by a reviewer who opened or approved the pull request
    assert gate.decide(["x"], [{"by": "maint"}], "rev", [], allowed)
    assert gate.decide(["x"], [{"by": "maint"}], "rev", ["maint"], allowed) == []
    assert gate.decide(["x"], [{"by": "stranger"}], "stranger", ["rev"], allowed)
