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


def test_fitting_a_huge_or_repetitive_subtitle_file_stays_quick():
    """A server fits whatever dialogue a player sends (SPEC 10 /fit), so a 5 MB file of one line repeated must not
    tie it up: each dialogue line is read once, however many notes look at it."""
    import time
    notes = [dict(NOTE, id=f"n{i}", start_ms=i * 60_000, anchor={"text": "Get to the boat now", "cue_start_ms": i * 60_000})
             for i in range(30)]
    cues = [{"start_ms": i * 150, "end_ms": i * 150 + 100, "text": "Get to the boat now"} for i in range(40_000)]
    started = time.monotonic()
    fitted, stats = fk.sync({"notes": notes}, cues)
    assert time.monotonic() - started < 10  # was about 30 s
    assert stats["anchored"] == 0  # a line said everywhere pins no moment
    assert fk.normalize("Ça va, Zoë?") == ["ca", "va", "zoe"] and fk.normalize("你好") == ["你", "好"]


@pytest.mark.parametrize("line", ["<" * 200_000, "{\\" * 200_000, " " * 200_000 + "x", "\r" * 200_000 + "x",
                                  "1" * 200_000 + " --> 00:00:02,000", "&#" + "9" * 200_000 + ";"])
def test_a_junk_line_is_read_quickly(line):
    # Each took the square of its length: a megabyte of "<" kept an app or a server busy for a quarter of an hour.
    import time
    began = time.perf_counter()
    fk.parse_srt(f"WEBVTT\n\n00:00:01,000 --> 00:00:02,000\n{line}\n")
    assert time.perf_counter() - began < 2


def test_a_timestamp_with_an_absurd_hours_figure_is_skipped_not_an_error():
    # Python refuses to read a number over 4,300 digits: one such line used to raise instead of being skipped.
    bad = "1\n" + "9" * 5000 + ":00:01,000 --> 00:00:02,000\nnever\n\n2\n00:00:03,000 --> 00:00:04,000\nkept\n"
    assert [c["text"] for c in fk.parse_srt(bad)] == ["kept"]
    assert fk.parse_srt("1\n999999:00:01,000 --> 999999:00:02,000\nlong film\n")[0]["start_ms"] == 3_599_996_401_000
