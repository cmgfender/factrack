"""Odd inputs a player meets in the wild must not crash the reference library (SPEC 6.1, 9.1)."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402

NOTE = {"id": "a", "start_ms": 1000, "duration_ms": 5000, "text": "Hello"}


@pytest.mark.parametrize("track", [None, {}, {"notes": None}, {"notes": [None, 3, {"id": "x"}]}])
def test_a_title_without_notes_shows_nothing_instead_of_crashing(track):
    assert fk.notes_at(track, 2000) == []
    assert fk.to_srt(track) == ""


@pytest.mark.parametrize("ms", [None, "2000", float("nan"), True])
def test_a_position_that_isnt_a_number_shows_nothing(ms):
    assert fk.notes_at({"notes": [NOTE]}, ms) == []


def test_note_shows_from_its_start_until_just_before_its_end():
    t = {"notes": [NOTE]}
    assert [len(fk.notes_at(t, ms)) for ms in (999, 1000, 5999, 6000)] == [0, 1, 1, 0]


@pytest.mark.parametrize("args", [("../etc/passwd",), ("tt0111161/../x",), ("",), (None,), ("tt1", 1, None),
                                  ("tt1", None, 2), ("tt1", -1, 2), ("tt1", "1", 2)])
def test_title_paths_only_accept_real_ids(args):
    with pytest.raises(ValueError):
        fk.title_path(*args)


def test_title_paths():
    assert fk.title_path("tt0111161") == "movies/tt0111161"
    assert fk.title_path("tmdb-42") == "movies/tmdb-42"
    assert fk.title_path("tt0903747", 1, 2) == "tv/tt0903747/s01e02"
    assert fk.title_path("tvdb-81189", 0, 1) == "tv/tvdb-81189/s00e01"  # a show by its TVDB id; specials are season 0
    assert fk.title_path("tt0903747", 1, 100) == "tv/tt0903747/s01e100"
    with pytest.raises(ValueError):
        fk.title_path("tvdb-81189")  # TVDB ids name shows, not movies


@pytest.mark.parametrize("text", [None, b"1\n00:00:01,000 --> 00:00:02,000\nA\n", "", "WEBVTT\n", "\x00 -->"])
def test_odd_subtitle_input_parses_to_cues_or_nothing(text):
    cues = fk.parse_srt(text)
    assert isinstance(cues, list)


def test_fitting_ignores_missing_or_broken_dialogue():
    t = {"notes": [dict(NOTE, anchor={"text": "Hello", "cue_start_ms": 1000})]}
    for cues in (None, [], [None, {}, {"start_ms": "x", "text": "Hello"}]):
        fitted, stats = fk.sync(t, cues)
        assert stats["anchored"] == 0 and fitted["notes"][0]["start_ms"] == 1000
