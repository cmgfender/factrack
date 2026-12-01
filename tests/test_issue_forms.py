"""The issue forms: one note, or several pasted as JSON (what factrack-server's Share my notes fills in)."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import issue_to_note  # noqa: E402

SRC = {"name": "Wikipedia: Test Film", "url": "https://en.wikipedia.org/w/index.php?oldid=1",
       "quote": "Principal photography lasted nineteen days, entirely on location in the Mojave, with the crew camping on site."}


def note(text, time="0:10:00", **kw):
    return {"time": time, "line": "We should go now.", "text": text, "category": "production",
            "spoiler": False, "origin": "ai", "source": dict(SRC), **kw}


def body(notes, imdb="tt0000007", film="Test Film", fence=True):
    js = json.dumps(notes, indent=1)
    return (f"### IMDb ID\n\n{imdb}\n\n### Title\n\n{film}\n\n### Season and episode (TV only)\n\n_No response_\n\n"
            f"### Language you wrote it in\n\n_No response_\n\n### Notes\n\n" + (f"```json\n{js}\n```" if fence else js)
            + "\n\n### Fresh words\n\n- [X] These notes aren't copied\n")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def run(b):
    issue = {"user": {"login": "someone"}, "body": b}
    return issue_to_note.several(issue_to_note.parse_form(b), issue)


def notes_in(repo):
    return sorted(json.loads(p.read_text())["text"] for p in (repo / "tracks/movies/tt0000007/notes").glob("*.json"))


def test_several_notes_become_files(repo):
    r = run(body([note("Filming took under three weeks, all of it outdoors."),
                  note("Most of the crew camped on location the whole time.", time="0:20:00", spoiler=True)]))
    assert r["ok"], r
    assert r["count"] == 2
    assert len(notes_in(repo)) == 2
    first = json.loads(Path(r["paths"][1]).read_text())
    assert first["origin"] == "ai" and first["spoiler"] is True and first["author"] == "someone"
    assert first["lang"] == "en"


def test_all_or_nothing(repo):
    bad = note("This one has no proof at all here.")
    bad["source"] = {}
    r = run(body([note("Filming took under three weeks, all of it outdoors."), bad]))
    assert not r["ok"]
    assert any(p.startswith("Note 2") for p in r["problems"]), r["problems"]
    assert not list(repo.glob("tracks/movies/tt0000007/notes/*.json"))


def test_notes_already_shared_are_skipped(repo):
    run(body([note("Filming took under three weeks, all of it outdoors.")]))
    r = run(body([note("Filming took under three weeks, all of it outdoors."),
                  note("Most of the crew camped on location the whole time.", time="0:20:00")], fence=False))
    assert r["ok"] and r["count"] == 1 and len(r["skipped"]) == 1
    assert len(notes_in(repo)) == 2
    again = run(body([note("Filming took under three weeks, all of it outdoors.")]))
    assert not again["ok"] and "already" in again["problems"][0]


def test_reworded_notes_already_shared_are_skipped(repo):
    """The Odyssey, 2026-12-01: two notes reworded from ones already merged slipped past an exact-text check."""
    run(body([note("Giant performers were filmed on raised sets so they tower over the other actors.", time="1:01:00")]))
    r = run(body([note("To make the giants tower over everyone, those performers were filmed on raised sets.",
                       time="1:02:30"),
                  note("Most of the crew camped on location the whole time.", time="1:01:30")]))
    assert r["ok"] and r["count"] == 1, r
    assert len(r["skipped"]) == 1 and "says the same as" in r["skipped"][0]
    assert len(notes_in(repo)) == 2


def test_different_facts_at_the_same_moment_are_kept(repo):
    run(body([note("Filming took under three weeks, all of it outdoors.")]))
    r = run(body([note("Most of the crew camped on location the whole time.", time="0:10:30")]))
    assert r["ok"] and r["count"] == 1 and not r["skipped"]


def test_not_json_is_explained(repo):
    r = run(body("not json"[:0] or [], fence=True).replace("[]", "notes go here"))
    assert not r["ok"] and "JSON" in r["problems"][0]


def test_one_note_form_still_works(repo):
    b = ("### IMDb ID\n\ntt0000007\n\n### Title\n\nTest Film\n\n### When it appears\n\n10:00\n\n"
         "### Subtitle line at that moment\n\nWe should go now.\n\n### The note\n\nFilming took under three weeks, all of it outdoors.\n\n"
         f"### Source name\n\n{SRC['name']}\n\n### Link to the exact version you read\n\n{SRC['url']}\n\n"
         f"### The sentence that proves it\n\n{SRC['quote']}\n\n### Kind of fact\n\nproduction\n\n"
         "### Language you wrote it in\n\n_No response_\n\n### Who wrote the words\n\nMe\n\n### Spoiler\n\nNo\n")
    f = issue_to_note.parse_form(b)
    assert "notes" not in f
    r = issue_to_note.one(f, {"user": {"login": "someone"}, "body": b})
    assert r["ok"], r


def test_the_first_notes_record_the_copys_running_time(repo):
    b = body([note("Filming took under three weeks, all of it outdoors.")]).replace(
        "### Notes", "### Running time of your copy\n\n1:43:02.500\n\n### Which release\n\nBlu-ray 1080p\n\n### Notes")
    assert run(b)["ok"]
    t = json.loads((repo / "tracks/movies/tt0000007/title.json").read_text())
    assert t["reference"] == {"runtime_ms": 6_182_500, "release": "Blu-ray 1080p"}
    b2 = body([note("Most of the crew camped on location the whole time.", time="0:20:00")]).replace(
        "### Notes", "### Running time of your copy\n\n2:00:00\n\n### Notes")
    assert run(b2)["ok"]
    t = json.loads((repo / "tracks/movies/tt0000007/title.json").read_text())
    assert t["reference"]["runtime_ms"] == 6_182_500  # the first copy's stays
