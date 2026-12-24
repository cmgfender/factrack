#!/usr/bin/env python3
"""Community ratings: viewers say which notes are good, with 👍 and 👎, and maintainers rank with that in view.

    python tools/ratings.py sync               # make sure every title has its "Rate the notes" issue, one comment per note
    python tools/ratings.py read OUT_DIR       # write OUT_DIR/{path}/ratings.json for every title (the dist branch)

Both need GH_TOKEN (sync: issues write; read: issues read) and GITHUB_REPOSITORY (owner/name).

How it works, with no accounts or servers of our own:

- Each title has one issue labelled `ratings`, found by a marker in its body. It has one comment per note (the note,
  its moment, its proof, and a link to report it if it's wrong), found by a marker too. The bot keeps them in step
  with the notes on main: new notes get a comment, changed text is updated, removed notes say so.
- Anyone with a GitHub account reacts 👍 or 👎 on a note's comment. GitHub keeps one of each per person, so
  nothing else is needed to stop double votes. Reactions don't notify anyone, so voting never floods a maintainer.
- `read` turns the reaction counts into `{path}/ratings.json` next to each title's files on the dist branch:
  `{"issue": url, "notes": {id: {"url": comment url, "up": n, "down": n}}}`. Apps link a note's "Rate this
  note" button (or QR code) to its `url`. tools/score.py shows the counts. For notes that have votes it also writes
  `counted` (the votes the ranking uses: accounts at least 30 days old, minus anyone voting down most of the
  title's notes) and `voters`; tools/build.py then ranks each title's master with them (SPEC 3.9).

Votes are opinions about which true notes are best. They never decide what's true: a wrong note is reported with
the "Report a wrong note" form, and only a maintainer's review makes a note a contender for the master.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from factrack_compile import title_dirs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LABEL = "ratings"
BOT = "github-actions[bot]"  # who writes the comments in CI; FACTRACK_RATINGS_AUTHOR overrides it for a hand run
ISSUE_MARK = "<!-- factrack-ratings: {path} -->"
NOTE_MARK = "<!-- factrack-note: {id} -->"
_ISSUE_RE = re.compile(r"<!-- factrack-ratings: (\S+) -->")
_NOTE_RE = re.compile(r"<!-- factrack-note: ([a-z0-9-]+) -->")


class GitHub:
    """The few REST calls this needs. `request` is swapped out in tests."""

    def __init__(self, repo: str, token: str, api: str = "https://api.github.com"):
        self.repo, self.token, self.api = repo, token, api
        self.left: int | None = None  # requests GitHub will still answer this hour, once it has said

    def spent(self, keep: int) -> bool:
        """Is the hour's allowance down to the last `keep` requests? (A workflow's token gets 1,000 an hour.)"""
        return self.left is not None and self.left < keep

    def request(self, method: str, path: str, body: dict | None = None):
        req = urllib.request.Request(
            self.api + path, method=method, data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.token}", "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "factrack-ratings"})
        for attempt in range(4):
            try:
                with urllib.request.urlopen(req, timeout=30) as r:
                    left = r.headers.get("X-RateLimit-Remaining") or ""
                    self.left = int(left) if left.isdigit() else self.left
                    raw = r.read()
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as e:
                if e.code in (403, 429, 502, 503) and attempt < 3:  # secondary rate limit or a hiccup: wait, retry
                    time.sleep(int(e.headers.get("Retry-After") or 20 * (attempt + 1)))
                    continue
                raise

    def pages(self, path: str):
        sep = "&" if "?" in path else "?"
        for page in range(1, 100):
            got = self.request("GET", f"{path}{sep}per_page=100&page={page}") or []
            yield from got
            if len(got) < 100:
                return


def titles(root: Path = ROOT) -> list[tuple[str, dict, list[dict]]]:
    """(path like movies/tt0111161, title.json, notes in time order) for every title folder."""
    out = []
    for d in title_dirs(root / "tracks"):
        try:
            title = json.loads((d / "title.json").read_text(encoding="utf-8"))
            notes = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((d / "notes").glob("*.json"))]
        except (OSError, ValueError):
            continue
        notes = [n for n in notes if isinstance(n, dict) and isinstance(n.get("id"), str)]
        if not notes:  # only facts waiting for a time: nothing to rate until one is placed
            continue
        out.append((d.relative_to(root / "tracks").as_posix(), title, sorted(
            notes, key=lambda n: (n.get("start_ms") if isinstance(n.get("start_ms"), int) else 0, n["id"]))))
    return out


STEP = 300


def in_turn(items: list, turn: int) -> list:
    """The same list, starting further along each run. Every title costs at least one request to look at, and a
    workflow's token gets 1,000 an hour: past a few hundred titles one run can't visit them all, so each run takes
    up where an earlier one would have stopped and all of them are visited over a few runs."""
    k = (turn * STEP) % len(items) if items else 0
    return items[k:] + items[:k]


def _turn() -> int:
    n = os.environ.get("GITHUB_RUN_NUMBER", "")
    return int(n) if n.isdigit() else 0


def _at(ms) -> str:
    s = (ms if isinstance(ms, int) else 0) // 1000
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}"


def _name(title: dict) -> str:
    ep = title.get("episode") if isinstance(title.get("episode"), dict) else None
    name = str(title.get("title") or "?")
    return f"{name} S{ep.get('season', 0):02}E{ep.get('episode', 0):02}" if ep else name


def _plain(text) -> str:
    """Note text is plain (SPEC 3.2 has no <, >, {, }); keep Markdown from reading anything into it."""
    return re.sub(r"([\\`*_\[\]#|~!])", r"\\\1", str(text or ""))


def issue_body(path: str, title: dict) -> str:
    return (f"{ISSUE_MARK.format(path=path)}\n"
            f"**Rate the notes for {_plain(_name(title))}.** Each comment below is one note. React 👍 if it's a "
            "great one, 👎 if it isn't worth showing. Maintainers see the counts when they rank the notes, so the best "
            "ones show first at Light and Medium.\n\n"
            "Please don't reply here: the bot keeps these comments in step with the notes. If a note is wrong (not "
            "true, the wrong moment, a spoiler), use its **Report it** link instead; votes don't fix facts.\n\n"
            "---\n_Kept up to date by the Factrack bot (tools/ratings.py)._")


def note_body(note: dict, title: dict, repo: str) -> str:
    key = str((title.get("ids") or {}).get("imdb") or "")
    src = (note.get("sources") or [{}])[0] if isinstance((note.get("sources") or [{}])[0], dict) else {}
    report = f"https://github.com/{repo}/issues/new?" + urllib.parse.urlencode(
        [("template", "wrong-note.yml"), ("title", "Wrong note: " + str(note.get("text") or "")[:50]),
         ("imdb", key), ("note", note["id"])])
    status = "checked" if note.get("reviewed") is True else "not checked yet"
    proof = f" · [proof]({src['url']})" if str(src.get("url") or "").startswith(("https://", "http://")) else ""
    return (f"{NOTE_MARK.format(id=note['id'])}\n"
            f"**{_at(note.get('start_ms'))}** · {note.get('category') or 'other'} · {status}{proof}\n\n"
            f"> {_plain(note.get('text'))}\n\n"
            f"React 👍 or 👎 · [Report it]({report}) if it's wrong")


GONE = "This note was removed. Its votes no longer count."
CHANGED = "This note was reworded, so its votes were reset: vote on the new wording below."
_QUOTED = re.compile(r"\n> (.*)\n")
AGED_DAYS = 30  # only accounts at least this old count toward a title's people (SPEC 3.8)


def find_issues(gh: GitHub) -> dict[str, dict]:
    out = {}
    for i in gh.pages(f"/repos/{gh.repo}/issues?labels={LABEL}&state=all"):
        m = _ISSUE_RE.search(i.get("body") or "")
        if m and "pull_request" not in i and (i.get("user") or {}).get("login") == os.environ.get("FACTRACK_RATINGS_AUTHOR", BOT):
            out.setdefault(m.group(1), i)
    return out


def note_comments(gh: GitHub, number: int) -> dict[str, dict]:
    """The bot's comment for each note id. Only the bot's own comments count, so someone pasting a marker into a
    reply of their own can't take over a note's votes."""
    bot = os.environ.get("FACTRACK_RATINGS_AUTHOR", BOT)
    out = {}
    for c in gh.pages(f"/repos/{gh.repo}/issues/{number}/comments"):
        m = _NOTE_RE.search(c.get("body") or "")
        if m and (c.get("user") or {}).get("login") == bot:
            out.setdefault(m.group(1), c)
    return out


def sync(gh: GitHub, root: Path = ROOT, pause: float = 1.0, turn: int | None = None, keep: int = 500) -> dict:
    """Make the issues and comments match the notes. Returns what changed, for the log. Stops while `keep` requests
    are left this hour (the counts are read next, and need them); titles not reached wait for the next run, new
    titles going first."""
    done = {"issues": 0, "added": 0, "updated": 0, "removed": 0}
    try:
        gh.request("POST", f"/repos/{gh.repo}/labels",
                   {"name": LABEL, "color": "f2a33a", "description": "Vote on a title's notes with 👍 and 👎"})
    except urllib.error.HTTPError as e:
        if e.code != 422:  # 422: the label is there already
            raise
    issues = find_issues(gh)
    every = in_turn(titles(root), _turn() if turn is None else turn)
    every = [t for t in every if t[0] not in issues] + [t for t in every if t[0] in issues]
    for at, (path, title, notes) in enumerate(every):
        if gh.spent(keep):
            done["waiting"] = len(every) - at
            break
        issue = issues.get(path)
        if issue is None:
            if not notes:
                continue
            issue = gh.request("POST", f"/repos/{gh.repo}/issues", {
                "title": f"Rate the notes: {_name(title)}", "body": issue_body(path, title), "labels": [LABEL]})
            done["issues"] += 1
            time.sleep(pause)
        have = note_comments(gh, issue["number"])
        ids = {n["id"] for n in notes}
        for n in notes:
            body = note_body(n, title, gh.repo)
            c = have.get(n["id"])
            if c is None:
                gh.request("POST", f"/repos/{gh.repo}/issues/{issue['number']}/comments", {"body": body})
                done["added"] += 1
                time.sleep(pause)  # GitHub limits how fast content is created
            elif c.get("body") != body:
                old, new = _QUOTED.search(c.get("body") or ""), _QUOTED.search(body)
                if old and new and old.group(1) != new.group(1):
                    # Reworded: votes were for the old words. Retire that comment (it loses its marker) and start
                    # the new wording at zero, so an old 👎 never sticks to a fixed note.
                    gh.request("PATCH", f"/repos/{gh.repo}/issues/comments/{c['id']}",
                               {"body": CHANGED + "\n\n~~" + old.group(1) + "~~"})
                    gh.request("POST", f"/repos/{gh.repo}/issues/{issue['number']}/comments", {"body": body})
                    done["reset"] = done.get("reset", 0) + 1
                    time.sleep(pause)
                else:  # only its time, kind or checked state changed: the votes still stand
                    gh.request("PATCH", f"/repos/{gh.repo}/issues/comments/{c['id']}", {"body": body})
                    done["updated"] += 1
        for i, c in have.items():
            if i not in ids and GONE not in (c.get("body") or ""):
                gh.request("PATCH", f"/repos/{gh.repo}/issues/comments/{c['id']}",
                           {"body": NOTE_MARK.format(id=i) + "\n" + GONE})
                done["removed"] += 1
    return done


def counts(gh: GitHub, root: Path = ROOT, turn: int | None = None, keep: int = 50) -> dict[str, dict]:
    """{path: ratings.json contents} for every title with a ratings issue: as many as this hour's requests allow,
    starting where the turn says. The files of titles not reached are left as they were."""
    issues = find_issues(gh)
    out = {}
    aged: dict[str, bool] = {}
    for path, title, notes in in_turn(titles(root), _turn() if turn is None else turn):
        issue = issues.get(path)
        if issue is None:
            continue
        if gh.spent(keep):
            break
        ids = {n["id"] for n in notes}
        have = note_comments(gh, issue["number"])
        out[path] = {"issue": issue.get("html_url"), "notes": {
            i: {"url": c.get("html_url"), "up": int((c.get("reactions") or {}).get("+1") or 0),
                "down": int((c.get("reactions") or {}).get("-1") or 0)}
            for i, c in sorted(have.items()) if i in ids}}
        voted = {i: c for i, c in have.items() if i in ids and _reacted(c)}
        if voted and not gh.spent(keep):
            # Who voted, so the ranking (SPEC 3.9) counts each person fairly: only accounts at least AGED_DAYS
            # old, and nobody who votes down most of a title's notes. A request per voted note, per run.
            out[path]["counted"], out[path]["voters"] = counted(gh, voted, len(ids), aged)
        if _needs_people(title, notes, out[path]):
            out[path]["people"] = people(gh, [c for i, c in have.items() if i in ids], aged)
    return out


def _reacted(c: dict) -> bool:
    r = c.get("reactions") or {}
    return bool(r.get("+1") or r.get("-1"))


def by_person(gh: GitHub, voted: dict[str, dict]) -> dict[str, dict[str, int]]:
    """{login: {note id: 1 for 👍, -1 for 👎}} from the reactions on each note's comment. Someone who left both on
    one note counts as neither there."""
    out: dict[str, dict[str, int]] = {}
    for i, c in sorted(voted.items()):
        for r in gh.pages(f"/repos/{gh.repo}/issues/comments/{c['id']}/reactions"):
            who = (r.get("user") or {}).get("login")
            if who and r.get("content") in ("+1", "-1"):
                mine = out.setdefault(who, {})
                mine[i] = mine.get(i, 0) + (1 if r["content"] == "+1" else -1)
    return out


GRUDGE_LEAST = 4  # someone who votes down at least this many of a title's notes, and more than half of them,
                  # isn't judging notes: their votes on that title don't count


def counted(gh: GitHub, voted: dict[str, dict], n_notes: int, aged: dict[str, bool],
            now: float | None = None) -> tuple[dict, int]:
    """({note id: {"up", "down"}}, voters): the votes the ranking uses (SPEC 3.9). Only aged people's votes count,
    and not those of someone voting down most of the title's notes."""
    out: dict[str, dict] = {}
    voters = 0
    for who, votes in sorted(by_person(gh, voted).items()):
        votes = {i: v for i, v in votes.items() if v}
        downs = sum(1 for v in votes.values() if v < 0)
        if not votes or (downs >= GRUDGE_LEAST and downs * 2 > n_notes) or not _aged(gh, who, aged, now):
            continue
        voters += 1
        for i, v in votes.items():
            o = out.setdefault(i, {"up": 0, "down": 0})
            o["up" if v > 0 else "down"] += 1
    return dict(sorted(out.items())), voters


def _aged(gh: GitHub, who: str, aged: dict[str, bool], now: float | None = None) -> bool:
    """Is this a person's account at least AGED_DAYS old? Asked once per run per account."""
    from datetime import datetime
    now = time.time() if now is None else now
    if who not in aged:
        u = gh.request("GET", f"/users/{urllib.parse.quote(who)}") or {}
        try:
            made = datetime.fromisoformat(str(u.get("created_at")).replace("Z", "+00:00")).timestamp()
        except ValueError:
            made = now
        aged[who] = now - made >= AGED_DAYS * 86400 and u.get("type") == "User"
    return aged[who]


def _needs_people(title: dict, notes: list[dict], data: dict) -> bool:
    """Counting people costs a request per note and per voter, so it's done only where it can matter: a title that
    meets every Platinum condition in some language except how many people rated it and liked it."""
    import factrack_client as fk
    bundle = dict(title, notes=notes)
    # Graded as published (SPEC 3.9): the master ranked with these votes, as tools/quality.py grades it. title.json's
    # own order is often empty, and grading that never found a title one step from Platinum.
    bundle["official"] = fk.rank(bundle, data)["master"]
    for lang in fk.languages(bundle):
        q = fk.quality(bundle, lang, data)
        if q["tier"] == "gold" and {x["need"] for x in q["next"]} <= {"people", "liked"}:
            return True
    return False


def people(gh: GitHub, comments: list[dict], aged: dict[str, bool], now: float | None = None) -> dict:
    """{"up": n, "down": n}: people (GitHub accounts at least AGED_DAYS old) whose votes on this title come out
    for it or against it. One person counts once however many notes they vote on; even votes count as neither."""
    now = time.time() if now is None else now
    net: dict[str, int] = {}
    for c in comments:
        if not ((c.get("reactions") or {}).get("+1") or (c.get("reactions") or {}).get("-1")):
            continue
        for r in gh.pages(f"/repos/{gh.repo}/issues/comments/{c['id']}/reactions"):
            who = (r.get("user") or {}).get("login")
            if who and r.get("content") in ("+1", "-1"):
                net[who] = net.get(who, 0) + (1 if r["content"] == "+1" else -1)
    out = {"up": 0, "down": 0}
    for who, v in sorted(net.items()):
        if v == 0:
            continue
        if _aged(gh, who, aged, now):
            out["up" if v > 0 else "down"] += 1
    return out


def read(gh: GitHub, out_dir: Path, root: Path = ROOT, turn: int | None = None, keep: int = 50) -> int:
    n = 0
    for path, data in counts(gh, root, turn, keep).items():
        p = out_dir / path / "ratings.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        n += 1
    return n


def main(argv: list[str]) -> int:
    if not argv or argv[0] not in ("sync", "read") or (argv[0] == "read" and len(argv) != 2):
        print(__doc__)
        return 1
    repo, token = os.environ.get("GITHUB_REPOSITORY", ""), os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN", "")
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo) or not token:
        print("  ✗ Set GITHUB_REPOSITORY (owner/name) and GH_TOKEN.")
        return 1
    gh = GitHub(repo, token)
    if argv[0] == "sync":
        done = sync(gh)
        print("Ratings issues:", json.dumps(done))
        if done.get("waiting"):
            print(f"{done['waiting']} titles wait for the next run: GitHub allows 1,000 requests an hour.")
    else:
        print(f"Wrote ratings for {read(gh, Path(argv[1]))} titles" + (
            "; the rest keep the counts they had (GitHub allows 1,000 requests an hour)." if gh.spent(50) else "."))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
