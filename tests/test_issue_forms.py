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


def one_form(**change):
    f = {"imdb": "tt0000007", "title": "Test Film", "time": "10:00", "line": "We should go now.",
         "text": "Filming took under three weeks, all of it outdoors.", "source": SRC["name"], "url": SRC["url"],
         "quote": SRC["quote"], "category": "production", "origin": "Me", "spoiler": "No", **change}
    return issue_to_note.one(f, {"user": {"login": "someone"}})


def test_titles_without_an_imdb_page_can_be_contributed(repo):
    r = one_form(imdb="tmdb-550")
    assert r["ok"], r
    assert json.loads((repo / "tracks/movies/tmdb-550/title.json").read_text())["ids"] == {"tmdb": 550}
    assert one_form(imdb="tvdb-81189", episode="S02E03")["ok"]
    assert json.loads((repo / "tracks/tv/tvdb-81189/s02e03/title.json").read_text())["ids"] == {"tvdb": 81189}
    assert "season and episode" in one_form(imdb="tvdb-81189")["problems"][0]


def test_contributors_get_plain_answers_never_patterns_or_crashes(repo):
    cases = {"imdb": ("../../.github", "should look like tt0111161"),
             "time": ("yesterday", "should look like 25:40"),
             "category": ("'; rm -rf /", "Kind of fact must be one of"),
             "text": ("<b>Bold</b> claim about the shoot in the desert.", "can't contain < > { }"),
             "url": ("javascript:alert(1)", "must start with https://"),
             "line": ("", "is missing")}
    for field, (value, words) in cases.items():
        r = one_form(**{field: value})
        assert not r["ok"] and any(words in p for p in r["problems"]), (field, r["problems"])
        assert not any("does not match" in p or "^" in p for p in r["problems"]), r["problems"]
    deep = run("### IMDb ID\n\ntt0000007\n\n### Notes\n\n" + "[" * 100000)  # would overflow Python's JSON reader
    assert not deep["ok"] and "isn't a list of notes" in deep["problems"][0]


def test_share_links_the_form_and_the_bot_agree_on_every_field():
    """A note shared from an app (contribute_params, also used by the server) must fill the issue form's own fields,
    with values its dropdowns offer, and every field the form shows must be one the bot reads."""
    import yaml
    sys.path.insert(0, str(ROOT / "sdk" / "python" / "src"))
    import factrack_client as fk
    sys.path.insert(0, str(ROOT / "tools"))
    import issue_to_note

    form = yaml.safe_load((ROOT / ".github/ISSUE_TEMPLATE/note.yml").read_text(encoding="utf-8"))
    fields = {b["id"]: b for b in form["body"] if b.get("id")}
    for b in fields.values():
        label = b["attributes"]["label"]
        assert b["type"] == "checkboxes" or label in issue_to_note.FIELDS, f"the bot doesn't read the form's {label!r}"
    note = {"id": "x", "start_ms": 61000, "duration_ms": 8000, "text": "A note.", "anchor": {"text": "A line."},
            "sources": [{"name": "Wikipedia: X", "url": "https://en.wikipedia.org/w/index.php?oldid=1", "quote": "q"}],
            "lang": "en"}
    titles = [{"title": "T", "ids": {"imdb": "tt0000001"}},
              {"title": "S", "ids": {"tvdb": 81189}, "episode": {"season": 1, "episode": 2}}]
    for category in fk.CATEGORIES:
        for origin in ("human", "ai"):
            for spoiler in (False, True):
                for title in titles:
                    n = dict(note, category=category, origin=origin, spoiler=spoiler)
                    params = dict(fk.contribute_params(n, title))
                    for k, v in params.items():
                        if k in ("template", "labels", "title"):
                            continue
                        assert k in fields, f"share links fill {k!r}, which the form doesn't have"
                        opts = fields[k]["attributes"].get("options")
                        if fields[k]["type"] == "dropdown":
                            assert v in opts, f"share links set {k}={v!r}, which the form's list doesn't offer"
