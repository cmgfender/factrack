"""Quality tiers (SPEC 3.8): the vectors, and properties that must hold for any title."""

import copy
import json
import random
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sdk" / "python" / "src"))
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "tests"))
import factrack_client as fk  # noqa: E402
import make_vectors as mv  # noqa: E402
import quality as qtool  # noqa: E402

CASES = json.loads((ROOT / "tests" / "vectors" / "quality.json").read_text(encoding="utf-8"))
RANK = {None: -1, "bronze": 0, "silver": 1, "gold": 2, "platinum": 3}


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["name"])
def test_quality_vectors(case):
    assert fk.quality(case["bundle"], case["lang"], case["ratings"]) == case["expected"]


def test_vectors_cover_every_tier_and_every_need():
    assert {c["expected"]["tier"] for c in CASES} == set(RANK)
    needs = {x["need"] for c in CASES for x in c["expected"]["next"]}
    assert needs >= {"notes", "coverage", "runtime", "master", "master-coverage", "gap", "proof", "repeats", "check",
                     "facts", "timing", "signoff", "voted-down", "people", "liked"}


def _random_title(r: random.Random) -> dict:
    rt = r.choice([5, 22, 45, 90, 120, 180]) * mv.M
    notes = [mv._qnote(i, r.randrange(0, rt - 9000), rev=r.random() < 0.75, sp=r.random() < 0.1,
                       url=r.choice(["https://en.wikipedia.org/w/index.php?oldid=1"] * 8
                                    + ["https://en.wikipedia.org/wiki/X", "https://a.fandom.com/x"]))
             for i in range(r.randint(1, 80))]
    b = mv._qtitle(notes, rt=rt, master=r.random() < 0.85, kit=r.random() < 0.5)
    if r.random() < 0.3:
        b["official"] = r.sample(b["official"], len(b["official"]) // 2)
    return b


LIKED = {"people": {"up": 30, "down": 1}, "notes": {}}


@pytest.mark.parametrize("seed", range(6))
def test_properties_hold_for_random_titles(seed):
    """What people will try, and what must never happen whatever the numbers are."""
    r = random.Random(seed)
    for _ in range(120):
        b = _random_title(r)
        t0 = fk.quality(b, "en", LIKED)["tier"]
        # Adding an unchecked AI note never costs a tier (Platinum needs every note checked, so at most to Gold).
        c = copy.deepcopy(b)
        c["notes"].append(mv._qnote(999, r.randrange(0, b["reference"]["runtime_ms"] - 9000), rev=False))
        if "checks" in c:
            c["checks"]["timing"]["notes"]["n999"] = c["notes"][-1]["start_ms"]
        assert RANK[fk.quality(c, "en", LIKED)["tier"]] >= min(RANK[t0], 2)
        # Checking a note that isn't in the master never costs a tier (it may change nothing but Platinum's list).
        todo = [n for n in b["notes"] if n["reviewed"] is not True]
        if todo:
            c = copy.deepcopy(b)
            next(n for n in c["notes"] if n["id"] == todo[0]["id"])["reviewed"] = True
            assert RANK[fk.quality(c, "en", LIKED)["tier"]] >= RANK[t0]
        # The order notes come in doesn't matter.
        c = copy.deepcopy(b)
        r.shuffle(c["notes"])
        assert fk.quality(c, "en", LIKED)["tier"] == t0
        # Votes: up votes never lower; down votes never raise; neither moves a title below Gold.
        up = fk.quality(b, "en", {"people": {"up": 99, "down": 0}, "notes": {n["id"]: {"up": 50, "down": 0} for n in b["notes"]}})["tier"]
        down = fk.quality(b, "en", {"people": {"up": 0, "down": 99}, "notes": {n["id"]: {"up": 0, "down": 50} for n in b["notes"]}})["tier"]
        assert RANK[down] <= RANK[t0] <= RANK[up]
        assert t0 == up == down or "gold" in (t0, up, down)
        # A translation added never changes English.
        c = copy.deepcopy(b)
        c["notes"][0]["translations"] = {"es": {"text": "hola amigos", "origin": "ai", "reviewed": False}}
        assert fk.quality(c, "en", LIKED)["tier"] == t0
        # Platinum is never given without a timing check and a sign-off.
        assert t0 != "platinum" or "checks" in b


def test_repository_files(tmp_path):
    """build.py then quality.py: quality.json per title, tiers in the index, and every tier the index states is
    the one the library gives for the published bundle."""
    import build
    out = tmp_path / "dist"
    build.build(ROOT / "tracks", out)
    assert qtool.write(out) > 0
    index = json.loads((out / "index.json").read_text(encoding="utf-8"))
    for e in index["titles"]:
        q = json.loads((out / e["path"] / "quality.json").read_text(encoding="utf-8"))
        bundle = json.loads((out / e["path"] / "bundle.json").read_text(encoding="utf-8"))
        assert set(q) == set(e["languages"])
        for lang, res in q.items():
            assert res == fk.quality(bundle, lang)
            assert e.get("quality", {}).get(lang) == res["tier"]
        for need in (x for res in q.values() for x in res["next"]):
            assert qtool.explain(need) and qtool.explain(need) != need["need"]


def test_bots_grade_the_published_master(tmp_path, monkeypatch):
    """Check timing and the Ratings people count grade a title as published (SPEC 3.9), not by title.json's hand
    order: a title whose maintainers never wrote an order still has a ranked master, and can reach Platinum."""
    import check_timing
    import ratings
    b = mv._qtitle(mv._every(2, 60), kit=False, master=False)  # no hand order at all
    d = tmp_path / "tracks" / "movies" / "tt0000001"
    (d / "notes").mkdir(parents=True)
    title = {k: v for k, v in b.items() if k not in ("notes", "format")}
    (d / "title.json").write_text(json.dumps(title), encoding="utf-8")
    for n in b["notes"]:
        (d / "notes" / f"{n['id']}.json").write_text(json.dumps(dict(n, format="factrack-note/0.2")), encoding="utf-8")
    assert check_timing.waiting(tmp_path, set()) == [d]
    # Everything but the people: the bot counts them for this title.
    published = dict(b, official=fk.rank(b)["master"])
    published["checks"] = {"timing": {"checked": "2026-12-04", "runtime_ms": 120 * mv.M, "quiet": [],
                                      "notes": {n["id"]: n["start_ms"] for n in b["notes"]}},
                           "signoff": {"en": {"by": "r", "checked": "2026-12-04",
                                              "notes": fk.master_fingerprint(published, "en")}}}
    t = {k: v for k, v in published.items() if k not in ("notes", "format", "official")}
    assert ratings._needs_people(t, b["notes"], {"notes": {}})
