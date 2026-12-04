"""Where notes come from: community (default, no server), server only, or both."""
import json
import sys
import urllib.error
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "sdk" / "python" / "src"))
import factrack_client as f  # noqa: E402


def routes(monkeypatch, table, seen):
    def get(url, timeout=20):
        seen.append(url)
        for prefix, value in table.items():
            if url.startswith(prefix):
                if value == "down":
                    raise urllib.error.URLError("refused")
                return value
        return None
    monkeypatch.setattr(f, "_get_json", get)


def test_community_is_the_default(monkeypatch):
    seen = []
    routes(monkeypatch, {f.DIST: {"from": "community"}}, seen)
    assert f.fetch_track("tt1", level="light")["from"] == "community"
    assert seen == [f"{f.DIST}/movies/tt1/official-light.en.json"]


def test_server_only(monkeypatch):
    seen = []
    routes(monkeypatch, {"http://srv": {"from": "server"}}, seen)
    assert f.fetch_track("tt1", source="server", server="http://srv/")["from"] == "server"
    assert seen == ["http://srv/api/v1/tracks/movies/tt1?set=official&level=medium&lang=en&source=server"]
    with pytest.raises(ValueError):
        f.fetch_track("tt1", source="server")
    with pytest.raises(ValueError):
        f.fetch_track("tt1", source="nope", server="http://srv")
    routes(monkeypatch, {"http://srv": "down"}, [])
    with pytest.raises(urllib.error.URLError):
        f.fetch_bundle("tt1", source="server", server="http://srv")


def test_both_falls_back_to_the_community(monkeypatch):
    seen = []
    routes(monkeypatch, {"http://srv": {"from": "server"}}, seen)
    assert f.fetch_bundle("tt1", source="both", server="http://srv")["from"] == "server"
    assert seen == ["http://srv/api/v1/tracks/movies/tt1/bundle?source=both"]
    routes(monkeypatch, {"http://srv": "down", f.DIST: {"from": "community"}}, [])
    assert f.fetch_bundle("tt1", source="both", server="http://srv")["from"] == "community"
    routes(monkeypatch, {f.DIST: {"from": "community"}}, [])
    assert f.fetch_bundle("tt1", source="both", server="http://srv")["from"] == "community"


def _note(i, start, line):
    return {"id": i, "start_ms": start, "duration_ms": 5000, "anchor": {"text": line, "cue_start_ms": start},
            "lang": "en", "text": f"Note {i}.", "origin": "human", "reviewed": True}


def test_merge_fits_community_notes_to_your_copy():
    lines = ["The storm rolled in at dusk tonight.", "Light the lamp before the ship arrives.",
             "Nobody has kept this light for years."]
    community = {"reference": {"runtime_ms": 1_000_000}, "official": ["c1", "c2"],
                 "notes": [_note("c1", 100_000, lines[0]), _note("c2", 400_000, lines[2])]}
    own = {"reference": {"runtime_ms": 1_012_000}, "official": ["mine"], "notes": [_note("mine", 252_000, lines[1])]}
    cues = [{"start_ms": s, "end_ms": s + 3000, "text": t, "lines": [t]}
            for s, t in [(112_000, lines[0]), (252_000, lines[1]), (412_000, lines[2]), (1_009_000, "The end.")]]
    both = f.merge_bundles(own, community, cues)
    assert both["official"] == ["mine", "c1", "c2"]
    assert {n["id"]: n["start_ms"] for n in both["notes"]} == {"mine": 252_000, "c1": 112_000, "c2": 412_000}
    assert both["notes"][1]["anchor"]["cue_start_ms"] == 112_000  # anchors move with the note
    assert "sync" not in both["notes"][1]
    assert [n["id"] for n in f.merge_bundles(own, community)["notes"]] == ["mine"]  # no dialogue: nothing added
    assert f.merge_bundles(None, community) == community and f.merge_bundles(own, None) == own
    same = dict(own, reference=community["reference"])
    assert [n["id"] for n in f.merge_bundles(same, community)["notes"]] == ["mine", "c1", "c2"]


def test_extra_repositories_are_merged_without_a_server(monkeypatch):
    import json
    v = json.loads((Path(__file__).parent / "vectors" / "merge.json").read_text(encoding="utf-8"))
    case = v["merge_all"][0]  # two repositories timed on the same copy
    seen = []
    routes(monkeypatch, {f.DIST: case["bundles"][0], "https://raw.githubusercontent.com/friend/notes/dist": case["bundles"][1],
                         "https://down.example": "down"}, seen)
    assert f.fetch_bundle("tt1", extra=["friend/notes", "https://down.example/"]) == case["expected"]
    assert seen == [f"{f.DIST}/movies/tt1/bundle.json", "https://raw.githubusercontent.com/friend/notes/dist/movies/tt1/bundle.json",
                    "https://down.example/movies/tt1/bundle.json"]
    track = f.fetch_track("tt1", level="heavy", extra=["friend/notes"])
    assert track == f.compile_track(case["expected"], "official", "heavy", "en")


def test_fetch_track_with_cues_comes_back_fitted(monkeypatch):
    v = json.loads((Path(__file__).parent / "vectors" / "sync" / "01-logo-shift-split-and-reworded.json").read_text(encoding="utf-8"))
    monkeypatch.setattr(f, "_get_json", lambda url: json.loads(json.dumps(v["track"])))
    cues = f.parse_srt(v["dialogue_srt"])
    assert f.fetch_track("tt1", cues=cues) == v["expected"]["track"]
    assert f.fetch_track("tt1") == v["track"]
    s = f.open_session("tt1", level="light")
    assert not s.fitted and s.track == v["track"]
    s.add_cues(cues)
    assert s.fitted and s.stats == v["expected"]["stats"]
    assert s.change(level="heavy").fitted


def test_ratings_give_a_rate_link_per_note_and_never_break_anything(monkeypatch):
    url = "https://github.com/cmgfender/factrack/issues/9#issuecomment-1"
    seen = []
    routes(monkeypatch, {f.DIST: {"issue": "x", "notes": {"a": {"url": url, "up": 3, "down": 1}}}}, seen)
    r = f.fetch_ratings("tt1")
    assert seen == [f"{f.DIST}/movies/tt1/ratings.json"]
    assert f.rate_url("a", r) == url and f.rate_url("b", r) is None
    assert f.rate_url("a", {"notes": {"a": {"url": "javascript:alert(1)"}}}) is None
    routes(monkeypatch, {}, [])
    assert f.fetch_ratings("tt1") == {"notes": {}}
    routes(monkeypatch, {f.DIST: "down"}, [])
    assert f.fetch_ratings("tt1") == {"notes": {}}
    assert f.rate_url("a", None) is None


def test_files_too_big_to_be_real_are_refused(monkeypatch):
    """SPEC 12: a file over 16 MB, or a bundle of more than 10,000 notes, is refused, read no further than that."""
    import io

    class Answer(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    reads = []

    def answer(body):
        def urlopen(req, timeout=None):
            a = Answer(body)
            real = a.read
            a.read = lambda n=-1: reads.append(n) or real(n)
            return a
        monkeypatch.setattr(f.urllib.request, "urlopen", urlopen)

    answer(b" " * (f.MAX_FILE_BYTES + 10))
    with pytest.raises(OSError, match="16 MB"):
        f._get_json("https://example.org/bundle.json")
    assert reads == [f.MAX_FILE_BYTES + 1]
    answer(json.dumps({"notes": [{}] * (f.MAX_NOTES + 1)}).encode())
    with pytest.raises(OSError, match="10,000 notes"):
        f._get_json("https://example.org/bundle.json")
    answer(json.dumps({"notes": [{}] * 3}).encode())
    assert len(f._get_json("https://example.org/bundle.json")["notes"]) == 3


def test_kinds_of_notes_and_spoilers_from_any_source(monkeypatch):
    """fetch_track and open_session take categories and spoilers like compile_track (and the Swift library)."""
    bundle = {"format": "factrack-bundle/0.2", "title": "T", "ids": {"imdb": "tt1"}, "license": "CC-BY-SA-4.0",
              "official": ["a", "b", "c"],
              "notes": [dict(_note("a", 0, "x"), category="continuity"),
                        dict(_note("b", 400_000, "y"), category="cast", spoiler=True),
                        dict(_note("c", 800_000, "z"), category="music")]}
    seen = []
    routes(monkeypatch, {f"{f.DIST}/movies/tt1/bundle.json": bundle}, seen)
    t = f.fetch_track("tt1", categories=["goofs"])
    assert [n["id"] for n in t["notes"]] == ["a"] and t["selection"]["categories"] == f.expand_categories(["goofs"])
    assert seen == [f"{f.DIST}/movies/tt1/bundle.json"]  # the ready-made files hold every kind: pick here
    assert [n["id"] for n in f.fetch_track("tt1", spoilers=False)["notes"]] == ["a", "c"]
    with pytest.raises(ValueError):
        f.fetch_track("tt1", categories=["nope"])
    seen.clear()
    routes(monkeypatch, {"http://srv": {"from": "server"}}, seen)
    f.fetch_track("tt1", source="both", server="http://srv", categories=["goofs", "music"], spoilers=False)
    assert seen == ["http://srv/api/v1/tracks/movies/tt1?set=official&level=medium&lang=en"
                    "&categories=goofs,music&spoilers=false&source=both"]
    # A session keeps the choice when the level changes, and can drop it again.
    seen = []
    routes(monkeypatch, {f"{f.DIST}/movies/tt1/bundle.json": bundle, f.DIST: {"notes": []}}, seen)
    s = f.open_session("tt1", spoilers=False)
    assert [n["id"] for n in s.track["notes"]] == ["a", "c"]
    assert [n["id"] for n in s.change(level="heavy").track["notes"]] == ["a", "c"]
    assert [n["id"] for n in s.change(categories=["trivia"]).track["notes"]] == ["c"]  # b is trivia too, but a spoiler
    s.change(categories=[], spoilers=True)  # every kind again: back to the ready-made file
    assert seen[-1] == f"{f.DIST}/movies/tt1/official-heavy.en.json"
