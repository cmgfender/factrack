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
             "url": ("javascript:alert(1)", "must start with https://")}
    for field, (value, words) in cases.items():
        r = one_form(**{field: value})
        assert not r["ok"] and any(words in p for p in r["problems"]), (field, r["problems"])
        assert not any("does not match" in p or "^" in p for p in r["problems"]), r["problems"]
    no_line = one_form(line="")  # a time but no line: kept as a fact waiting for its line (SPEC 3.7), not refused
    assert no_line["ok"] and "/facts/" in no_line["paths"][0], no_line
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


# ---- Many contributors at once ----

def _one_body(text, title="Test Film", at="10:00", runtime=None):
    return ("### IMDb ID\n\ntt0000007\n\n### Title\n\n" + title + "\n\n### When it appears\n\n" + at + "\n\n"
            "### Subtitle line at that moment\n\nWe should go now.\n\n### The note\n\n" + text + "\n\n"
            f"### Source name\n\n{SRC['name']}\n\n### Link to the exact version you read\n\n{SRC['url']}\n\n"
            f"### The sentence that proves it\n\n{SRC['quote']}\n\n### Kind of fact\n\nproduction\n\n"
            "### Language you wrote it in\n\n_No response_\n\n### Who wrote the words\n\nMe\n\n### Spoiler\n\nNo\n"
            + (f"\n### Running time of your copy\n\n{runtime}\n" if runtime else ""))


def test_the_one_note_form_refuses_a_note_that_is_already_in(repo):
    first = "Filming took under three weeks, all of it outdoors."
    a = _one_body(first)
    assert issue_to_note.one(issue_to_note.parse_form(a), {"user": {"login": "a"}, "body": a})["ok"]
    for again in (first, "The whole shoot was outdoors and took under three weeks of filming."):
        b = _one_body(again)
        r = issue_to_note.one(issue_to_note.parse_form(b), {"user": {"login": "b"}, "body": b})
        assert not r["ok"] and r["already"] and first in r["problems"][0], r
    assert notes_in(repo) == [first]  # no "-2" copy
    c = _one_body("The desert scenes used a single hand-held camera.", at="40:00")
    assert issue_to_note.one(issue_to_note.parse_form(c), {"user": {"login": "c"}, "body": c})["ok"]


def test_two_people_starting_the_same_title_dont_block_each_other(repo):
    """Each pull request is made from main as it was. Two people sending the first notes for one title both start
    its title.json (here with a different spelling and running time), so the second can't merge, and its reworded
    copy of the first one's note was never compared. When the first lands, the second is found and made again."""
    import subprocess

    def git(*a, check=True):
        return subprocess.run(["git", *a], cwd=repo, capture_output=True, text=True, check=check)
    git("init", "-q", "-b", "main")
    git("config", "user.name", "t"), git("config", "user.email", "t@example.com")
    (repo / "README.md").write_text("x")
    git("add", "-A"), git("commit", "-qm", "start")

    def pr(number, login, form):
        git("checkout", "-q", "main")
        git("checkout", "-q", "-B", f"note/issue-{number}")
        r = (issue_to_note.several if "notes" in issue_to_note.parse_form(form) else issue_to_note.one)(
            issue_to_note.parse_form(form), {"user": {"login": login}, "body": form, "number": number})
        if r["ok"]:
            git("add", "tracks"), git("commit", "-qm", f"Add notes from issue #{number}")
        git("checkout", "-q", "main")
        return r

    stale = lambda: issue_to_note.stale("main", "refs/heads/note/issue-")  # noqa: E731
    alice = _one_body("Filming took under three weeks, all of it outdoors.", runtime="1:38:55")
    bob = body([note("The whole shoot was outdoors and took under three weeks of filming."),
                note("The crew camped in the desert for the whole shoot.", "0:40:00")], film="Test film")
    carol = _one_body("The crew slept on site in the Mojave.", at="1:10:00").replace("tt0000007", "tt0000008")
    assert pr(101, "alice", alice)["ok"] and pr(102, "bob", bob)["count"] == 2 and pr(103, "carol", carol)["ok"]
    assert stale() == []  # nothing has landed yet

    git("merge", "-q", "--no-ff", "note/issue-101", "-m", "Merge #101")
    assert git("merge", "--no-commit", "--no-ff", "note/issue-102", check=False).returncode != 0  # the problem
    git("merge", "--abort")
    assert stale() == [102]  # bob's title changed under him; carol's (another film) didn't
    # Only issues whose pull request is still open: a closed or merged one's branch stays, and making it again on
    # every merge posted the same comment each time (issue #78 got 50).
    assert issue_to_note.stale("main", "refs/heads/note/issue-", open_prs={101, 103}) == []
    assert issue_to_note.stale("main", "refs/heads/note/issue-", open_prs={102}) == [102]

    r = pr(102, "bob", bob)  # what the workflow does for each: make it again from main
    assert r["ok"] and r["count"] == 1 and "under three weeks" in r["skipped"][0], r
    assert stale() == []
    git("merge", "-q", "--no-ff", "note/issue-102", "-m", "Merge #102")
    title = json.loads((repo / "tracks/movies/tt0000007/title.json").read_text())
    assert title["title"] == "Test Film" and title["reference"]["runtime_ms"] == 5_935_000  # the first one's, kept
    assert len(notes_in(repo)) == 2

    # A branch a maintainer has worked on is theirs: never made again over their commits.
    dave = _one_body("A second unit filmed the dunes at dawn.", at="1:20:00")
    assert pr(104, "dave", dave)["ok"]
    git("checkout", "-q", "note/issue-104")
    (repo / "tracks/movies/tt0000007/title.json").write_text(json.dumps(dict(title, official=[]), indent=2) + "\n\n")
    git("commit", "-qam", "maintainer edit"), git("checkout", "-q", "main")
    erin = _one_body("The dunes were filmed at dawn for the long shadows.", at="1:30:00")
    assert pr(105, "erin", erin)["ok"]
    git("merge", "-q", "--no-ff", "note/issue-105", "-m", "Merge #105")
    assert stale() == []


def test_one_person_cant_flood_the_queue():
    lim = issue_to_note.OPEN_LIMIT
    mine = list(range(1, 4 * lim))
    new = lambda n, who="NONE": {"number": n, "author_association": who}  # noqa: E731
    assert issue_to_note.over_limit(new(5), mine) is None and issue_to_note.over_limit(new(lim), mine) is None
    msg = issue_to_note.over_limit(new(lim + 1), mine)
    assert msg and "Nothing is lost" in msg and "<" not in msg
    assert issue_to_note.over_limit(new(lim + 1), [1, 2, lim + 1]) is None  # earlier ones merged: it goes ahead
    assert issue_to_note.over_limit(new(3 * lim, "OWNER"), mine) is None
    assert issue_to_note.over_limit(new(3 * lim, "COLLABORATOR"), mine) is None


def test_someone_over_the_limit_is_told_and_nothing_is_written(repo, monkeypatch, capsys):
    b = _one_body("Filming took under three weeks, all of it outdoors.")
    (repo / "event.json").write_text(json.dumps({"issue": {"number": 50, "user": {"login": "x"}, "body": b,
                                                           "author_association": "NONE"}}))
    monkeypatch.setenv("FACTRACK_OPEN_ISSUES", " ".join(map(str, range(1, 51))))
    assert issue_to_note.main(str(repo / "event.json")) == 1
    r = json.loads(capsys.readouterr().out)
    assert r["waiting"] and not r["ok"] and not (repo / "tracks").exists()
    monkeypatch.setenv("FACTRACK_OPEN_ISSUES", "48 49 50")
    assert issue_to_note.main(str(repo / "event.json")) == 0
