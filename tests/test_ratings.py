"""tools/ratings.py: one "Rate the notes" issue per title, a bot comment per note, counts published for apps."""
import datetime
import json
import urllib.parse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import ratings  # noqa: E402
import score  # noqa: E402
from test_score import note, title_dir  # noqa: E402

BOT = {"login": "github-actions[bot]", "type": "Bot"}


class FakeGitHub(ratings.GitHub):
    """Issues and comments in memory, answering the REST calls ratings.py makes."""

    def __init__(self):
        super().__init__("o/r", "t")
        self.issues, self.comments, self.calls, self.n, self.reactions = [], {}, [], 100, {}

    def request(self, method, path, body=None):
        self.calls.append((method, path.split("?")[0]))
        base = "/repos/o/r"
        if method == "POST" and path == f"{base}/labels":
            return {}
        if method == "GET" and path.startswith(f"{base}/issues?"):
            return self.issues if "page=1" in path else []
        if method == "POST" and path == f"{base}/issues":
            self.n += 1
            i = dict(body, number=self.n, html_url=f"https://github.com/o/r/issues/{self.n}", user=BOT)
            self.issues.append(i)
            self.comments[self.n] = []
            return i
        if path.startswith(f"{base}/issues/") and path.split("?")[0].endswith("/comments"):
            num = int(path.split("/")[5])
            if method == "GET":
                return self.comments[num] if "page=1" in path else []
            self.n += 1
            c = {"id": self.n, "body": body["body"], "user": BOT, "reactions": {"+1": 0, "-1": 0},
                 "html_url": f"https://github.com/o/r/issues/{num}#issuecomment-{self.n}"}
            self.comments[num].append(c)
            return c
        if method == "GET" and "/issues/comments/" in path and path.split("?")[0].endswith("/reactions"):
            cid = int(path.split("?")[0].split("/")[-2])
            return [{"user": {"login": u}, "content": c} for u, c in self.reactions.get(cid, [])] \
                if "page=1" in path else []
        if method == "GET" and path.startswith("/users/"):
            u = urllib.parse.unquote(path.rsplit("/", 1)[1])
            return {"login": u, "type": "Bot" if u.endswith("[bot]") else "User",
                    "created_at": (datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ") if u.startswith("new") else "2015-01-01T00:00:00Z"}
        if method == "PATCH" and "/issues/comments/" in path:
            cid = int(path.rsplit("/", 1)[1])
            for cs in self.comments.values():
                for c in cs:
                    if c["id"] == cid:
                        c["body"] = body["body"]
                        return c
        raise AssertionError((method, path))


def repo(tmp_path, notes):
    title_dir(tmp_path, notes, [n["id"] for n in notes])
    return tmp_path


def test_sync_makes_one_issue_per_title_and_one_comment_per_note(tmp_path):
    root = repo(tmp_path, [note("a", 60_000, "The hallway was a real corridor.", "the hallway was a real corridor"),
                           note("b", 600_000, "The tower took nine days to build.", "the tower took nine days")])
    gh = FakeGitHub()
    assert ratings.sync(gh, root, pause=0) == {"issues": 1, "added": 2, "updated": 0, "removed": 0}
    (issue,) = gh.issues
    assert issue["labels"] == ["ratings"] and "movies/tt0000001" in issue["body"]
    bodies = [c["body"] for c in gh.comments[issue["number"]]]
    assert "> The hallway was a real corridor." in bodies[0] and "0:01:00" in bodies[0]
    assert "template=wrong-note.yml" in bodies[0] and "note=a" in bodies[0]
    # Nothing changed: nothing written. A changed note is updated; a removed one says so.
    assert ratings.sync(gh, root, pause=0) == {"issues": 0, "added": 0, "updated": 0, "removed": 0}
    p = root / "tracks/movies/tt0000001/notes/a.json"
    n = json.loads(p.read_text())
    p.write_text(json.dumps(dict(n, text="The hallway was a real prison corridor.")))
    (root / "tracks/movies/tt0000001/notes/b.json").unlink()
    # Reworded: the old comment is retired (its votes were for other words) and the new wording starts at zero.
    assert ratings.sync(gh, root, pause=0) == {"issues": 0, "added": 0, "updated": 0, "removed": 1, "reset": 1}
    cs = gh.comments[issue["number"]]
    assert ratings.CHANGED in cs[0]["body"] and "factrack-note" not in cs[0]["body"]
    assert ratings.GONE in cs[1]["body"]
    assert "> The hallway was a real prison corridor." in cs[2]["body"] and "factrack-note: a" in cs[2]["body"]
    # Only checked state or time changed: the same comment is updated and its votes stand.
    p.write_text(json.dumps(dict(json.loads(p.read_text()), reviewed=False)))
    assert ratings.sync(gh, root, pause=0) == {"issues": 0, "added": 0, "updated": 1, "removed": 0}


class PeopleGitHub(FakeGitHub):
    """Adds reactions with their people, and accounts of various ages."""

    def __init__(self, votes, made):
        super().__init__()
        self.votes, self.made = votes, made

    def request(self, method, path, body=None):
        if method == "GET" and "/reactions" in path:
            cid = int(path.split("/")[6])
            return [{"content": c, "user": {"login": u}} for u, c in self.votes.get(cid, [])] if "page=1" in path else []
        if method == "GET" and path.startswith("/users/"):
            u = urllib.parse.unquote(path.split("/")[2])
            return {"login": u, "type": "Bot" if u.endswith("[bot]") else "User", "created_at": self.made[u]}
        return super().request(method, path, body)


def test_people_count_once_each_and_only_aged_accounts():
    comments = [{"id": 1, "reactions": {"+1": 3, "-1": 1}}, {"id": 2, "reactions": {"+1": 1, "-1": 2}},
                {"id": 3, "reactions": {"+1": 0, "-1": 0}}]
    votes = {1: [("ann", "+1"), ("bob", "+1"), ("new", "+1"), ("cat", "-1")],
             2: [("ann", "+1"), ("bob", "-1"), ("cat", "-1"), ("x[bot]", "-1")]}
    made = {"ann": "2015-01-01T00:00:00Z", "bob": "2015-01-01T00:00:00Z", "cat": "2020-01-01T00:00:00Z",
            "new": "2026-12-01T00:00:00Z", "x[bot]": "2015-01-01T00:00:00Z"}
    gh = PeopleGitHub(votes, made)
    now = 1796400000.0  # 2026-12-04
    # ann +2 (for), bob +1 -1 (even: neither), cat -2 (against), new is 3 days old, x[bot] is not a person
    assert ratings.people(gh, comments, {}, now) == {"up": 1, "down": 1}
    assert not any("/comments/3/reactions" in p for _, p in gh.calls)  # nobody voted on it: no request


def test_counts_come_only_from_the_bots_comments(tmp_path):
    root = repo(tmp_path, [note("a", 60_000, "The hallway was a real corridor.", "the hallway was a real corridor")])
    gh = FakeGitHub()
    ratings.sync(gh, root, pause=0)
    num = gh.issues[0]["number"]
    gh.comments[num][0]["reactions"] = {"+1": 5, "-1": 1}
    # someone pastes the bot's marker into a reply of their own, hoping to take over the note's votes
    gh.comments[num].insert(0, {"id": 1, "body": "<!-- factrack-note: a -->", "user": {"login": "someone"},
                                "reactions": {"+1": 99, "-1": 0}, "html_url": "https://github.com/o/r/x"})
    out = tmp_path / "dist"
    assert ratings.read(gh, out, root) == 1
    data = json.loads((out / "movies/tt0000001/ratings.json").read_text())
    assert data["notes"]["a"]["up"] == 5 and data["notes"]["a"]["down"] == 1
    assert data["notes"]["a"]["url"].startswith("https://github.com/o/r/issues/")
    assert data["issue"] == gh.issues[0]["html_url"]


def test_note_text_cant_turn_into_markdown(tmp_path):
    n = note("a", 0, "Look at *this* [link](https://evil.example) `code`", "q" * 30)
    body = ratings.note_body(n, {"ids": {"imdb": "tt1"}}, "o/r")
    assert "[link](" not in body and "\\*this\\*" in body


def test_votes_show_in_the_score_and_suggest_moves_but_never_reorder(tmp_path):
    notes = [note("a", 60_000, "The hallway was a real corridor.", "the hallway was a real corridor"),
             note("b", 1_200_000, "The tower took nine days to build.", "the tower took nine days to build")]
    d = title_dir(tmp_path, notes, ["a", "b"])
    plain = score.analyse(d)
    votes = {"b": {"up": 6, "down": 0, "url": "u"}, "a": {"up": 0, "down": 1, "url": "u"}}
    a = score.analyse(d, votes)
    assert a["suggested"] == ["a", "b"]  # the maintainer's order stands
    assert a["move_up"] == [("b", "a")]
    assert a["score"]["b"] == min(100, plain["score"]["b"] + 15)
    assert score.analyse(d, {"b": {"up": 2, "down": 0}})["move_up"] == []  # too few votes to mean anything
    dist = tmp_path / "dist" / "movies" / "tt0000001"
    dist.mkdir(parents=True)
    (dist / "ratings.json").write_text(json.dumps({"notes": votes}))
    assert score.load_votes(d, str(tmp_path / "dist"))["b"]["up"] == 6
    assert score.load_votes(d, str(tmp_path / "nowhere")) == {}
    text = score.report(d, votes=votes)
    assert "move b (👍6 👎0) above a (👍0 👎1)" in text


def test_more_titles_than_one_hours_requests_are_visited_over_several_runs(tmp_path):
    """A workflow's token gets 1,000 requests an hour and each title costs at least one. Past a few hundred titles
    the whole run used to fail on the limit, so nobody's votes were published. Now each run does what the hour
    allows and the next takes up further along; counts already published are left alone."""
    n = 40
    for i in range(n):
        d = tmp_path / f"tracks/movies/tt{i:07}"
        (d / "notes").mkdir(parents=True)
        (d / "title.json").write_text(json.dumps({"format": "factrack-title/0.2", "title": f"Film {i}",
                                                  "ids": {"imdb": f"tt{i:07}"}, "official": ["a"]}))
        (d / "notes/a.json").write_text(json.dumps(note("a", 60_000, "The hallway was a real corridor.",
                                                        "the hallway was a real corridor")))

    class Metered(FakeGitHub):
        def request(self, method, path, body=None):
            if self.left is not None:
                assert self.left > 0, "asked GitHub for more than the hour allows"
                self.left -= 1
            return super().request(method, path, body)

    gh = Metered()
    ratings.sync(gh, tmp_path, pause=0)  # no limit known: everything, as before
    assert len(gh.issues) == n
    out = tmp_path / "dist"
    (out / "movies/tt0000039").mkdir(parents=True)
    (out / "movies/tt0000039/ratings.json").write_text('{"kept": true}')

    seen = set()
    old_step, ratings.STEP = ratings.STEP, 10
    try:
        for turn in range(4):
            gh.left = 16  # this hour: 1 to list the issues, then 15 titles before the last one is kept back
            got = ratings.counts(gh, tmp_path, turn=turn, keep=1)
            assert 0 < len(got) < n
            seen |= set(got)
            if turn == 0:
                gh.left = 16
                assert ratings.read(gh, out, tmp_path, turn=0, keep=1) == len(got)
                assert json.loads((out / "movies/tt0000039/ratings.json").read_text()) == {"kept": True}
        assert len(seen) == n  # every title's votes are read within a few runs

        gh.left = 30
        done = ratings.sync(gh, tmp_path, pause=0, turn=0, keep=10)
        assert done["waiting"] > 0 and gh.left >= 9  # stopped with requests left for reading the counts
    finally:
        ratings.STEP = old_step
    assert ratings.in_turn([], 3) == [] and ratings.in_turn([1, 2, 3], 0) == [1, 2, 3]


def test_counted_votes_leave_out_new_accounts_and_grudges(tmp_path):
    notes = [note(i, (k + 1) * 60_000, f"Fact number {k} about the hallway set.", f"fact number {k} about the hallway set")
             for k, i in enumerate("abcdef")]
    root = repo(tmp_path, notes)
    gh = FakeGitHub()
    ratings.sync(gh, root, pause=0)
    num = gh.issues[0]["number"]
    cid = {c["body"].split("factrack-note: ")[1].split(" ")[0]: c["id"] for c in gh.comments[num]}
    grudge = [("troll", "-1")]
    for i in "bcde":  # troll votes down 5 of 6 notes, all but their own favourite "a"
        gh.reactions[cid[i]] = list(grudge)
    gh.reactions[cid["a"]] = [("troll", "+1"), ("ann", "+1"), ("newbie", "+1")]
    gh.reactions[cid["f"]] = [("troll", "-1"), ("ann", "-1"), ("bob", "+1"), ("bob", "-1")]
    for c in gh.comments[num]:
        r = gh.reactions.get(c["id"], [])
        c["reactions"] = {"+1": sum(x == "+1" for _, x in r), "-1": sum(x == "-1" for _, x in r)}
    out = tmp_path / "dist"
    ratings.read(gh, out, root)
    data = json.loads((out / "movies/tt0000001/ratings.json").read_text())
    assert data["notes"]["a"]["up"] == 3  # the raw counts stay as GitHub shows them
    # troll (grudge) and newbie (3 days old) don't count; bob's 👍 and 👎 on f cancel out
    assert data["counted"] == {"a": {"up": 1, "down": 0}, "f": {"up": 0, "down": 1}}
    assert data["voters"] == 1
