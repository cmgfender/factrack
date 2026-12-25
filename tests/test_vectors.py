import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build  # noqa: E402
import factrack_compile as fc  # noqa: E402
import factrack_render  # noqa: E402
import validate  # noqa: E402

sys.path.insert(0, str(ROOT / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402

VEC = ROOT / "tests" / "vectors"
VECTORS = sorted((VEC / "render").glob("*.json"))


@pytest.mark.parametrize("vec", sorted((VEC / "compile").glob("*.json")), ids=lambda p: p.stem)
def test_compile_vectors(vec):
    v = json.loads(vec.read_text(encoding="utf-8"))
    for key, want in v["expected"].items():
        (which, level), lang = key.split(".")[0].split("-"), key.split(".")[1]
        assert fk.compile_track(v["bundle"], which, level, lang) == want, key


@pytest.mark.parametrize("vec", sorted((VEC / "sync").glob("*.json")), ids=lambda p: p.stem)
def test_sync_vectors(vec):
    v = json.loads(vec.read_text(encoding="utf-8"))
    track, stats = fk.sync(v["track"], fk.parse_srt(v["dialogue_srt"]))
    assert track == v["expected"]["track"] and stats == v["expected"]["stats"]


FIT = json.loads((VEC / "fit.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("c", FIT["sync"], ids=lambda c: c["name"])
def test_fit_sync_vectors(c):
    track, stats = fk.sync(c["track"], c["cues"], c.get("edition"), c.get("duration_ms"))
    assert stats == c["expected"]["stats"] and track == c["expected"]["track"]


def test_fit_merge_cue_combined_and_session_vectors():
    for c in FIT["merge_bundles"]:
        assert fk.merge_bundles(c["own"], c["community"], c["cues"]) == c["expected"], c["name"]
    for c in FIT["merge_all"]:
        assert fk.merge_all(c["bundles"], c["cues"]) == c["expected"], c["name"]
    for c in FIT["fitting_cues"]:
        assert fk.fitting_cues(c["cues"]) == c["expected"], c["name"]
    for c in FIT["combined"]:
        assert fk.to_combined_srt(c["track"], c["cues"]) == c["expected_srt"], c["name"]
    for c in FIT["session"]:
        s = fk.Session(c["track"])
        states = [{"track": s.track, "fitted": s.fitted, "stats": s.stats}]
        for feed in c["feeds"]:
            s.add_cues(feed)
            states.append({"track": s.track, "fitted": s.fitted, "stats": s.stats})
        assert states == c["expected"], c["name"]


def test_an_unranked_title_shows_every_note_rather_than_none():
    exp = json.loads((VEC / "compile" / "02-empty-master.json").read_text(encoding="utf-8"))["expected"]
    assert exp["official-heavy.en"]["selection"]["set"] == "all" and len(exp["official-heavy.en"]["notes"]) == 2


def test_sync_vectors_say_what_they_claim():
    get = lambda name: json.loads((VEC / "sync" / f"{name}.json").read_text(encoding="utf-8"))["expected"]["stats"]
    assert get("01-logo-shift-split-and-reworded")["hidden"] == [] and get("01-logo-shift-split-and-reworded")["anchored"] == 6
    assert get("02-scene-added")["hidden"] == ["n-unanchored"]
    assert get("03-pal-speedup")["speed"] == 0.959 and get("03-pal-speedup")["hidden"] == []
    assert get("04-no-matches")["anchored"] == 0
    rep = json.loads((VEC / "sync" / "05-repeated-line.json").read_text(encoding="utf-8"))["expected"]["track"]
    assert {n["id"]: n["start_ms"] for n in rep["notes"]}["r2"] == 180000  # the second "Zihuatanejo.", not the first
    assert get("06-uneven-drift")["anchored"] == 12 and get("06-uneven-drift")["hidden"] == []
    assert get("07-last-scene-cut")["hidden"] == ["n11"]
    # A note's line found on the wrong scene is never shown there (The Office, "Christmas Party").
    assert get("10-short-near-line")["hidden"] == ["o3"]
    assert get("11-wrong-line-drifting-neighbours")["hidden"] == ["o3"]
    end = json.loads((VEC / "sync" / "12-wrong-line-at-the-end.json").read_text(encoding="utf-8"))["expected"]["track"]
    assert {n["id"]: (n["start_ms"], n["sync"]["method"]) for n in end["notes"]}["e3"] == (190000, "neighbour")


@pytest.mark.parametrize("vec", VECTORS, ids=lambda p: p.stem)
def test_vector_is_valid(vec):
    if "untrusted" in vec.stem:  # deliberately invalid input: renderers must cope with files from anywhere
        assert validate.check_file(vec) != []
        return
    assert validate.check_file(vec) == []


@pytest.mark.parametrize("vec", VECTORS, ids=lambda p: p.stem)
def test_vector_renders_exactly(vec):
    expected = vec.with_suffix(".srt").read_bytes().decode("utf-8")
    assert factrack_render.to_srt(json.loads(vec.read_text(encoding="utf-8"))) == expected


def test_all_titles_valid():
    dirs = validate.title_dirs(ROOT / "tracks")
    bad = {str(d): p for d in dirs if (p := validate.check_title_dir(d))}
    assert not bad, bad


# ---- picking notes ----

def _note(nid, start_s, text="A note about this scene.", reviewed=True, origin="human", **extra):
    n = {"id": nid, "start_ms": start_s * 1000, "duration_ms": 8000,
         "anchor": {"text": "line", "cue_start_ms": start_s * 1000}, "lang": "en", "text": text,
         "sources": [{"name": "S", "url": "https://example.org/x", "quote": "A passage long enough to count."}],
         "origin": origin, "reviewed": reviewed}
    n.update(extra)
    return n


BUNDLE = {
    "format": "factrack-bundle/0.2", "title": "T", "ids": {"imdb": "tt0000001"}, "license": "CC-BY-SA-4.0",
    "reference": {"runtime_ms": 7_200_000},
    # master, best first
    "official": ["b", "a", "c", "d"],
    "notes": [
        _note("a", 60), _note("b", 400), _note("c", 1000), _note("d", 1030),
        _note("e", 3000, reviewed=False, origin="ai"),
        _note("f", 5000, translations={"es": {"text": "Una nota.", "origin": "ai", "reviewed": False}}),
    ],
}


def ids(track):
    return [n["id"] for n in track["notes"]]


def test_bundle_is_valid():
    assert validate.schema_problems(BUNDLE) == []


def test_levels_follow_master_rank_and_spacing():
    # light: 12 min apart. b first; a (5m33s from b) too close; c (10 min from b) too close; d too close.
    assert ids(fc.compile_track(BUNDLE, "official", "light")) == ["b"]
    # medium: 5 min apart. b, a (340 s) ok, c ok (600 s from b), d too close to c
    assert ids(fc.compile_track(BUNDLE, "official", "medium")) == ["a", "b", "c"]
    # heavy: 20 s apart and no overlap: all four
    assert ids(fc.compile_track(BUNDLE, "official", "heavy")) == ["a", "b", "c", "d"]


def test_all_adds_community_notes_after_the_master():
    assert ids(fc.compile_track(BUNDLE, "all", "heavy")) == ["a", "b", "c", "d", "e", "f"]
    assert "e" not in ids(fc.compile_track(BUNDLE, "official", "heavy"))


def test_languages():
    es = fc.compile_track(BUNDLE, "all", "heavy", "es")
    assert ids(es) == ["f"] and es["notes"][0]["text"] == "Una nota." and es["language"] == "es"
    assert es["notes"][0]["translated_from"] == "en" and es["notes"][0]["reviewed"] is False
    assert fc.languages(BUNDLE) == ["en", "es"]


def test_compiled_track_is_valid_and_renders():
    t = fc.compile_track(BUNDLE, "all", "heavy")
    assert validate.check_file_obj(t) == []
    assert factrack_render.to_srt(t).startswith("1\n00:01:00,000 --> ")


def test_title_folder_and_build(tmp_path):
    d = tmp_path / "tracks" / "movies" / "tt0000001"
    (d / "notes").mkdir(parents=True)
    title = {k: v for k, v in BUNDLE.items() if k != "notes"} | {"format": "factrack-title/0.2"}
    (d / "title.json").write_text(json.dumps(title))
    for n in BUNDLE["notes"]:
        (d / "notes" / f"{n['id']}.json").write_text(json.dumps({"format": "factrack-note/0.2"} | n))
    assert validate.check_title_dir(d) == []
    idx = build.build(tmp_path / "tracks", tmp_path / "dist")
    # published master is ranked (SPEC 3.9): the checked note f joins b, a, c, d after them
    assert json.loads((tmp_path / "dist/movies/tt0000001/bundle.json").read_text())["official"] == ["b", "a", "c", "d", "f"]
    assert idx["titles"][0]["counts"]["official-medium.en"] == 4
    assert (tmp_path / "dist/movies/tt0000001/official-medium.en.json").exists()
    assert (tmp_path / "dist/movies/tt0000001/all-heavy.es.json").exists()
    # rev (SPEC 3.6): the counts stay the same after a corrected fact, a better time or a new order; it doesn't
    bundle = json.loads((tmp_path / "dist/movies/tt0000001/bundle.json").read_text())
    rev = idx["titles"][0]["rev"]
    assert rev == build.rev(bundle) == build.rev(dict(bundle, checks={"timing": {"checked": "2026-12-25"}}))
    notes = bundle["notes"]
    for changed in (dict(bundle, official=bundle["official"][::-1]),
                    dict(bundle, notes=[dict(notes[0], start_ms=notes[0]["start_ms"] + 1), *notes[1:]]),
                    dict(bundle, notes=[dict(notes[0], text=notes[0]["text"] + "!"), *notes[1:]])):
        assert build.rev(changed) != rev
    validate.jsonschema.validate(idx, json.loads((ROOT / "schema/factrack-index-0.2.schema.json").read_text()))
    # highlights (SPEC 9.4): per language, the master's kinds and its first spoiler-free notes
    hl = json.loads((tmp_path / "dist/highlights.json").read_text())
    assert hl["format"] == "factrack-highlights/0.2"
    en, es = hl["titles"]["movies/tt0000001"]["en"], hl["titles"]["movies/tt0000001"]["es"]
    assert sum(en["kinds"].values()) == 5 and [t["id"] for t in en["top"]] == ["b", "a", "c"]
    assert set(en["top"][0]) == {"id", "text", "category", "start_ms", "source"}
    assert [t["id"] for t in es["top"]] == ["f"] and es["top"][0]["text"] == "Una nota."
    # a title nobody has ranked yet still has highlights: from all its notes, as the official set plays them (SPEC 5)
    plain = dict(json.loads((tmp_path / "dist/movies/tt0000001/bundle.json").read_text()), official=[])
    unranked = build.highlights(plain)["en"]
    assert sum(unranked["kinds"].values()) == len([n for n in plain["notes"] if build.text_in(n, "en")])
    assert [t["id"] for t in unranked["top"]] == [n["id"] for n in fk.ranked(plain, "all")
                                                  if not n.get("spoiler") and build.text_in(n, "en")][:3]
    # a note named wrongly, and a master that names an unreviewed note
    shutil.copy(d / "notes" / "a.json", d / "notes" / "zz.json")
    title["official"].append("e")
    (d / "title.json").write_text(json.dumps(title))
    problems = validate.check_title_dir(d)
    assert any("file name must be the note id" in p for p in problems)
    assert any("e is in the official list but isn't reviewed" in p for p in problems)


def test_contribute_vectors():
    import urllib.parse
    for case in json.loads((VEC / "contribute.json").read_text(encoding="utf-8")):
        assert [list(p) for p in fk.contribute_params(case["note"], case["title"])] == case["params"]
        url = fk.contribute_url(case["note"], case["title"])
        assert url == case["url"]
        assert urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query, keep_blank_values=True) == [tuple(p) for p in case["params"]]


def test_category_vectors():
    cases = json.loads((VEC / "compile-options.json").read_text(encoding="utf-8"))
    for c in cases:
        a = c["args"]
        assert fk.compile_track(c["bundle"], a["set"], a["level"], a["lang"], a["categories"],
                                spoilers=a.get("spoilers", True)) == c["expected"]
    spoil = {(tuple(c["args"]["categories"]), c["args"]["spoilers"]): [n["id"] for n in c["expected"]["notes"]]
             for c in cases if "spoilers" in c["args"]}
    assert "p" in spoil[((), True)] and "p" not in spoil[((), False)] and spoil[(("trivia",), False)] == ["m"]
    odd = [c for c in cases if any(n.get("id") == "n" for n in c["bundle"]["notes"])]  # the untrusted-category cases
    got = {tuple(c["args"]["categories"]): [n["id"] for n in c["expected"]["notes"]] for c in odd}
    assert got == {("other",): ["u", "z", "n", "l"], ("music",): ["m"]}  # a non-string category counts as "other"
    clash = [c for c in cases if c["bundle"]["notes"][0]["id"] == "x"]  # turning a kind off frees its moments
    got = {(c["args"]["level"], tuple(c["args"]["categories"])): [n["id"] for n in c["expected"]["notes"]] for c in clash}
    no_goofs = ("trivia", "details", "other")
    assert got == {("medium", ()): ["x"], ("medium", no_goofs): ["y"], ("heavy", ()): ["x", "z"],
                   ("heavy", no_goofs): ["y", "z"], ("heavy", ("goofs",)): ["x"]}
    cases = [c for c in cases if "spoilers" not in c["args"] and c not in odd and c not in clash]
    ids = {(tuple(c["args"]["categories"]), c["args"]["set"]): [n["id"] for n in c["expected"]["notes"]] for c in cases}
    assert ids[(("goofs",), "all")] == ["c", "g"] and ids[(("goofs",), "official")] == ["c"]
    assert ids[(("other",), "official")] == ["u"]  # a note without a category counts as other
    assert ids[(("other",), "all")] == ["u", "z"]  # and so does an empty one
    assert ids[(("music", "details"), "official")] == ["m", "e"]
    with pytest.raises(ValueError):
        fk.compile_track(cases[0]["bundle"], categories=["bloopers"])


def test_tolerant_reading_vector():
    exp = json.loads((VEC / "compile" / "03-tolerant-reading.json").read_text(encoding="utf-8"))["expected"]
    notes = exp["all-heavy.en"]["notes"]
    # t4's reviewed: "yes" doesn't count, so reviewed t5 wins their overlap; u1-u4 can't be used; t6's broken
    # translations and lang are ignored; the second t1 is ignored.
    assert [n["id"] for n in notes] == ["t1", "t2", "t3", "t5", "t6", "z\uff61"]
    assert notes[0]["start_ms"] == 100_000
    assert exp["official-heavy.en"]["notes"][0]["category"] == "a-future-category"


def test_merge_vectors():
    import json
    v = json.loads((VEC / "merge.json").read_text(encoding="utf-8"))
    for case in v["merge_all"]:
        cues = fk.parse_srt(case["srt"]) if case["srt"] else None
        assert fk.merge_all(case["bundles"], cues) == case["expected"], case["name"]
    for case in v["merge_bundles"]:
        assert fk.merge_bundles(case["own"], case["community"], fk.parse_srt(case["srt"])) == case["expected"], case["name"]


def test_combined_vectors():
    for f in sorted((VEC / "render-combined").glob("*.json")):
        v = json.loads(f.read_text(encoding="utf-8"))
        cues = fk.parse_srt(v["dialogue_srt"])
        assert fk.to_combined_srt(v["track"], cues) == v["expected_srt"], f.name
        assert fk.to_combined_srt(v["track"], cues, italic=False) == v["expected_srt_no_italic"], f.name


@pytest.mark.parametrize("vec", VECTORS, ids=lambda p: p.stem)
def test_vector_renders_webvtt_exactly(vec):
    assert fk.to_vtt(json.loads(vec.read_text(encoding="utf-8"))) == vec.with_suffix(".vtt").read_text(encoding="utf-8")


@pytest.mark.parametrize("vec", sorted((VEC / "session").glob("*.json")), ids=lambda p: p.stem)
def test_session_vectors(vec):
    v = json.loads(vec.read_text(encoding="utf-8"))
    s = fk.Session(v["track"], v["ts_zero"], None, v.get("edition"), v.get("duration_ms"))
    states = [{"track": s.track, "fitted": s.fitted, "stats": s.stats}]
    for feed in v["feeds"]:
        s.add_subtitles(feed)
        states.append({"track": s.track, "fitted": s.fitted, "stats": s.stats})
    assert states == v["expected"]


def test_timestamp_map_vectors():
    for c in json.loads((VEC / "parse-timestamp-map.json").read_text(encoding="utf-8")):
        assert fk.parse_srt(c["text"], c["ts_zero"]) == c["expected"]


def _pattern(n: int) -> bytes:
    return bytes((i * 31 + 7) & 255 for i in range(n))


def test_identify_vectors():
    for case in json.loads((VEC / "identify.json").read_text(encoding="utf-8")):
        assert fk.identify(case["path"], case.get("nfo"), case.get("show_nfo")) == case["expected"], case["path"]


def test_hash_vectors(tmp_path):
    for case in json.loads((VEC / "hash.json").read_text(encoding="utf-8")):
        data, n = _pattern(case["size"]), min(fk.HASH_CHUNK, case["size"])
        assert fk.hash_parts(case["size"], data[:n], data[case["size"] - n:]) == case["expected"]
        f = tmp_path / "v.bin"
        f.write_bytes(data)
        assert fk.file_hash(f) == (case["expected"], case["size"])


def test_cut_vectors():
    for c in json.loads((VEC / "cut.json").read_text(encoding="utf-8")):
        track, stats = fk.to_cut(c["track"], c["edition"], c["duration_ms"])
        assert {"track": track, "stats": stats} == c["expected"], c["name"]


def test_follow_vectors():
    v = json.loads((VEC / "follow.json").read_text(encoding="utf-8"))
    for case in v["follow"]:
        f = fk.Follower(case["notes"])
        for st in case["steps"]:
            if "report" in st:
                r = st["report"]
                assert f.report(st["at"], r.get("item"), r["state"], r["position_ms"], r.get("rate", 1.0)) == st["did"], \
                    (case["name"], st["at"])
            else:
                assert f.at(st["at"]) == st["expected"], (case["name"], st["at"])
    for case in v["pick"]:
        assert fk.pick_session(case["sessions"], case["player"]) == case["expected"]


def test_follower_clock_never_runs_backwards_while_easing():
    f = fk.Follower([])
    f.report(0, "x", "playing", 100_000)
    f.report(10_000, "x", "playing", 108_600)  # 1.4 s behind: eased, not jumped
    seen = [f.at(t)["position_ms"] for t in range(10_000, 14_000, 50)]
    assert seen == sorted(seen) and seen[0] == 110_000 and seen[-1] == 108_600 + 3_950
