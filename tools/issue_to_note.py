#!/usr/bin/env python3
"""Turn an "Add a trivia note", "Add several notes" or "Give a fact its time" issue into note files. Used by .github/workflows/note-from-issue.yml.

    python tools/issue_to_note.py $GITHUB_EVENT_PATH   # writes the files, prints a JSON summary

The issue body is untrusted text: it is only parsed as data and written into JSON, never run.
"""

from __future__ import annotations

import json
import os
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import new_note  # noqa: E402
import place  # noqa: E402

FIELDS = {"IMDb ID": "imdb", "Title": "title", "Season and episode (TV only)": "episode", "When it appears": "time",
          "Subtitle line at that moment": "line", "The note": "text", "Source name": "source",
          "Link to the exact version you read": "url", "The sentence that proves it": "quote",
          "Kind of fact": "category", "Language you wrote it in": "lang", "Who wrote the words": "origin",
          "Spoiler": "spoiler", "Notes": "notes", "Running time of your copy": "runtime",
          "Which release": "release", "Where it happens": "scene", "Fact": "fact"}


def parse_form(body: str) -> dict[str, str]:
    out, key, buf = {}, None, []
    for line in body.replace("\r\n", "\n").split("\n") + ["### END"]:
        m = re.match(r"^### (.+)$", line)
        if m:
            if key:
                val = "\n".join(buf).strip()
                out[key] = "" if val == "_No response_" else val
            key, buf = FIELDS.get(m.group(1).strip()), []
        elif key:
            buf.append(line)
    return out


_FLAGS = {"--spoiler", "--no-time"}


def _joined(args: list) -> list[str]:
    """["--line", "-Why?"] as ["--line=-Why?"]: an answer that starts with a dash (a subtitle line, a title like
    "-30-") must reach new_note as an answer, never as an option."""
    out, i = [], 0
    while i < len(args):
        a = args[i]
        if isinstance(a, str) and a.startswith("--") and a not in _FLAGS and i + 1 < len(args):
            out.append(f"{a}={args[i + 1]}")
            i += 2
        else:
            out.append(str(a))
            i += 1
    return out


def _run(args: list[str]) -> tuple[int, str | None, list[str]]:
    """Run new_note with these answers; returns (exit code, file written, problems)."""
    import contextlib
    import io
    buf = io.StringIO()
    args = _joined(args)
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = new_note.main(args)
    except SystemExit:  # argparse refused an answer (a kind of fact it doesn't know)
        return 1, None, ["Kind of fact must be one of the choices in the form's list."]
    except (EOFError, ValueError, OverflowError) as e:  # a required answer was missing or unreadable
        msg = str(e)
        if msg.startswith("missing: "):
            return 1, None, [f"{msg[len('missing: '):]} is missing."]
        if "float" in msg or "time" in msg:  # parse_time
            return 1, None, ["When it appears should look like 25:40 or 1:02:03 (hours:minutes:seconds)."]
        return 1, None, [f"Couldn't read it: {msg}"]
    lines = buf.getvalue().splitlines()
    path = next((x[len("Wrote "):] for x in lines if x.startswith("Wrote ")), None)
    problems = [x.strip()[2:] for x in lines if x.strip().startswith("✗")]
    problems = ["Kind of fact must be one of the choices in the form's list."
                if "isn't a kind of fact" in p or p.startswith("Which kind of") else p
                for p in problems]
    return code, path, problems


_EPISODE = re.compile(r"(?i)s(\d{1,4})\s*e(\d{1,4})(?!\d)")  # S01E02; nothing has a five-digit season


def _common(f: dict[str, str], issue: dict) -> tuple[list[str], str | None]:
    """The answers every note in the issue shares (title, episode, author). Returns (args, problem)."""
    imdb = f.get("imdb", "").strip()
    if not re.fullmatch(r"tt\d{7,9}|tmdb-\d{1,12}|tvdb-\d{1,12}", imdb):
        return [], ("The IMDb ID should look like tt0111161 (from the film's IMDb address). A title with no IMDb page "
                    "can use its TMDB number as tmdb-550, or a show its TVDB number as tvdb-81189.")
    if imdb.startswith("tvdb-") and not _EPISODE.match(f.get("episode", "").strip()):
        return [], "A tvdb- ID is for TV shows: also fill in the season and episode, like S01E02."
    args = [imdb, "--author", issue["user"]["login"]]
    ep = _EPISODE.match(f.get("episode", "").strip())
    if f.get("episode", "").strip() and not ep:  # "Season 1 episode 2" must not be filed as a movie
        return [], "Season and episode should look like S01E02. Leave it empty for a movie."
    if ep:
        args += ["--season", ep.group(1), "--episode", ep.group(2)]
    if f.get("title"):
        args += ["--title", f["title"].strip()]
    rt = (f.get("runtime") or "").strip()
    if re.fullmatch(r"\d{1,2}:\d{2}:\d{2}(\.\d{1,3})?|\d+", rt):
        args += ["--runtime", rt if ":" in rt else f"0:00:{int(rt) / 1000:.3f}"]
    if (f.get("release") or "").strip():
        args += ["--release", " ".join(f["release"].split())[:80]]
    return args, None


def _note_dir(common: list[str]) -> Path:
    imdb = common[0]
    if "--season" in common:
        s, e = int(common[common.index("--season") + 1]), int(common[common.index("--episode") + 1])
        return Path("tracks") / "tv" / imdb / f"s{s:02}e{e:02}"
    return Path("tracks") / "movies" / imdb


def _flat(v) -> str:
    return " ".join(str(v or "").split())


_WORD = re.compile(r"[a-z0-9]+")
_COMMON = {"that", "this", "with", "from", "were", "was", "have", "been", "they", "their", "there", "which", "when",
           "what", "into", "about", "after", "before", "only", "also", "than", "then", "them", "film", "movie",
           "scene", "here", "made", "came", "many", "more", "most", "some", "used", "while"}
NEAR_MS = 5 * 60_000


def _words(text: str) -> set[str]:
    out = set()
    for w in _WORD.findall(text.lower().replace("'", "")):
        if len(w) > 3 and w not in _COMMON:
            out.add(w[:-1] if w.endswith("s") and len(w) > 4 else w)  # "giants" and "giant" are the same word
    return out


def same_fact(a: str, b: str, near: bool = False) -> bool:
    """Do two notes say the same thing? Most of the shorter note's telling words appear in the other; for two notes
    within five minutes of each other (near), a third of them is enough, which catches rewordings. The same rule
    factrack-server uses when it merges its own notes with the community's."""
    wa, wb = _words(a), _words(b)
    short = min(len(wa), len(wb))
    if short < 3:
        return False  # too few words to judge: treat as different
    shared = len(wa & wb)
    return (short >= 4 and shared / short >= 0.5) or (near and shared >= 3 and shared / short >= 0.3)


def _at_ms(t) -> int | None:
    try:
        return new_note.parse_time(str(t)) if t not in (None, "") else None
    except (ValueError, TypeError, OverflowError):
        return None


def _already_there(d: Path, text: str, at_ms: int | None = None) -> str | None:
    """The text of a note already in the repo that says the same thing (shared before, reworded, or twice in one
    issue), or None."""
    for p in sorted((d / "notes").glob("*.json")) + sorted((d / "facts").glob("*.json")):  # facts wait for a time
        try:
            n = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        other = _flat(n.get("text"))
        start = n.get("start_ms")
        near = at_ms is not None and isinstance(start, int) and abs(start - at_ms) <= NEAR_MS
        if other == text or same_fact(text, other, near):
            return other
    return None


def one(f: dict[str, str], issue: dict) -> dict:
    common, bad = _common(f, issue)
    if bad:
        return {"ok": False, "problems": [bad]}
    text = _flat(f.get("text"))
    twin = _already_there(_note_dir(common), text, _at_ms(f.get("time"))) if text else None
    if twin:  # the several-notes form leaves these out; here it is the only note, so say so
        return {"ok": False, "paths": [], "count": 0, "already": True, "problems": [
            "This note is already in the community repo" + (":" if twin == text else ", in other words:") + f" “{twin}”"]}
    args = common + ["--at", f.get("time", ""), "--line", f.get("line", ""), "--text", _flat(f.get("text")),
                     "--source", f.get("source", ""), "--url", f.get("url", ""), "--quote", _flat(f.get("quote")),
                     "--category", f.get("category") or "other", "--lang", (f.get("lang") or "en").strip(),
                     "--origin", "ai" if (f.get("origin") or "").lower().startswith("an ai") else "human"]
    if (f.get("spoiler") or "").lower().startswith("yes"):
        args.append("--spoiler")
    if _flat(f.get("scene")):
        args += ["--scene", _flat(f.get("scene"))[:200]]
    code, path, problems = _run(args)
    return {"ok": code == 0, "paths": [path] if path else [], "count": 1 if code == 0 else 0, "problems": problems,
            "what": _what([path] if path else [])}


def _what(paths: list[str]) -> str:
    """How the pull request and the bot's reply name what it adds: "note", "3 notes", "2 notes and 1 fact without a
    time"."""
    facts = sum("/facts/" in str(p) for p in paths)
    notes = len(paths) - facts
    parts = ([("note" if not facts else "1 note") if notes == 1 else f"{notes} notes"] if notes else []) + (
        [("fact without a time" if facts == 1 and not notes else f"{facts} fact{'s' if facts > 1 else ''} without a time")]
        if facts else [])
    return " and ".join(parts) or "note"


def place_one(f: dict[str, str], issue: dict) -> dict:
    """The "Give a fact its time" form: move facts/{id}.json to notes/ at the time and line given."""
    common, bad = _common(f, issue)
    if bad:
        return {"ok": False, "problems": [bad]}
    d = _note_dir(common)
    fid = _flat(f.get("fact")).lower()
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,47}", fid):
        return {"ok": False, "problems": ["Fact should be the fact's id, like old-man-gibberish-cursing (shown on the "
                                          "title's list of facts waiting for a time)."]}
    at = _at_ms(f.get("time"))
    if at is None:
        return {"ok": False, "problems": ["When it appears should look like 25:40 or 1:02:03 (hours:minutes:seconds)."]}
    if not (d / "facts" / f"{fid}.json").exists():
        done = (d / "notes" / f"{fid}.json").exists()
        return {"ok": False, "already": done, "problems": [
            f"{fid} already has its time: it's a note now." if done else
            f"There's no fact called {fid} waiting for a time for this title. Check the id and the IMDb ID."]}
    rt = (f.get("runtime") or "").strip()
    runtime = new_note.parse_time(rt) if re.fullmatch(r"\d{1,2}:\d{2}:\d{2}(\.\d{1,3})?", rt) else None
    path, problems = place.place(d, fid, at, _flat(f.get("line")), runtime_ms=runtime)
    return {"ok": path is not None, "paths": [str(path)] if path else [], "count": 1 if path else 0,
            "problems": problems, "what": "time for a fact", "placed": True}


def _notes_json(raw: str):
    raw = raw.strip()
    m = re.search(r"```(?:json)?\s*\n(.*?)```", raw, re.S)  # pasted with a chat's code block around it
    if m:
        raw = m.group(1)
    try:
        data = json.loads(raw)
    except RecursionError as e:
        raise ValueError("nested too deeply") from e
    if isinstance(data, dict):
        data = data.get("notes")
    if not isinstance(data, list) or not data:
        raise ValueError("expected a list of notes")
    return data


def several(f: dict[str, str], issue: dict) -> dict:
    """The "Add several notes" form: a JSON list of notes in the factrack-server paste format.
    All or nothing: if any note has a problem, nothing is written to the pull request."""
    common, bad = _common(f, issue)
    if bad:
        return {"ok": False, "problems": [bad]}
    try:
        notes = _notes_json(f.get("notes", ""))
    except ValueError as e:
        return {"ok": False, "problems": [f"The notes box isn't a list of notes in JSON ({e}). "
                                          "Paste what factrack-server's Share my notes filled in, unchanged."]}
    lang = (f.get("lang") or "en").strip() or "en"
    d = _note_dir(common)
    paths, problems, skipped = [], [], []
    for i, n in enumerate(notes, 1):
        label = f"Note {i}" + (f" (“{_flat(n.get('text'))[:40]}”)" if isinstance(n, dict) and n.get("text") else "")
        if not isinstance(n, dict):
            problems.append(f"{label}: isn't a note.")
            continue
        text = _flat(n.get("text"))
        twin = _already_there(d, text, _at_ms(n.get("time"))) if text else None
        if twin:
            skipped.append(text if twin == text else f"{text} (says the same as: {twin})")
            continue
        src = n.get("source") if isinstance(n.get("source"), dict) else {}
        t = n.get("time", "")
        args = common + ["--at", str(t) if t not in (None, "") else "", "--line", _flat(n.get("line")),
                         "--text", text, "--source", _flat(src.get("name")), "--url", _flat(src.get("url")),
                         "--quote", _flat(src.get("quote")), "--category", n.get("category") or "other",
                         "--lang", _flat(n.get("lang")) or lang,
                         "--origin", "ai" if n.get("origin") == "ai" else "human"]
        if n.get("spoiler") is True:
            args.append("--spoiler")
        if _flat(n.get("scene")):
            args += ["--scene", _flat(n.get("scene"))[:200]]
        code, path, probs = _run(args)
        if path:
            paths.append(path)
        problems += [f"{label}: {p}" for p in (probs or ([] if code == 0 else ["couldn't be read."]))]
    if problems:  # all or nothing: leave the checkout as it was
        for p in paths:
            Path(p).unlink(missing_ok=True)
    elif not paths:
        problems = ["Every note in this issue is already in the community repo. Nothing to add."]
    return {"ok": not problems, "paths": [] if problems else paths, "count": 0 if problems else len(paths),
            "skipped": skipped, "problems": problems, "what": _what([] if problems else paths)}


OPEN_LIMIT = 40  # factrack-server shares a title as several issues of 8 notes, so this is about ten titles
TRUSTED = {"OWNER", "MEMBER", "COLLABORATOR"}


def over_limit(issue: dict, open_numbers: list[int]) -> str | None:
    """One person can have OPEN_LIMIT note issues waiting at a time. Without a
    limit, one account (or a script) could start a check run and a pull request for every issue it opens. The
    oldest ones go ahead, so nothing is lost: the rest are picked up by editing them once earlier ones are in.
    Returns what to tell the contributor, or None to go ahead."""
    if issue.get("author_association") in TRUSTED:
        return None
    ahead = sorted(n for n in set(open_numbers) if isinstance(n, int) and n < issue["number"])
    if len(ahead) < OPEN_LIMIT:
        return None
    return (f"You have {len(ahead)} other note issues still waiting for a maintainer, and {OPEN_LIMIT} is the most "
            "that are worked on at once per person (each can hold several notes). Nothing is lost: when "
            "some of those are merged, edit this issue (any small change) and it becomes a pull request.")


def _git(*args: str) -> str:
    import subprocess
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def _title_dir(path: str) -> str | None:
    parts = path.split("/")
    if parts[0] != "tracks":
        return None
    for folder in ("notes", "facts"):
        if folder in parts:
            return "/".join(parts[:parts.index(folder)])
    return "/".join(parts[:-1]) if parts[-1] == "title.json" else None


def stale(main_ref: str = "origin/main", refs: str = "refs/remotes/origin/note/issue-",
          open_prs: set[int] | None = None) -> list[int]:
    """The issues whose pull request was made before main last changed their title. Two people sending the first
    notes for the same title each start its title.json, so the second pull request can't merge; and a note that
    says what a just-merged one says was only compared with main as it was then. Making those pull requests again
    from the issue fixes both. A branch a maintainer has added commits to is left alone, and so is one whose pull
    request is no longer open (`open_prs`: the issue numbers whose pull request is): its branch stays behind after a
    merge or close, and making it again on every merge told the contributor the same thing each time."""
    out = []
    for ref in _git("for-each-ref", "--format=%(refname)", refs + "*").split():
        number = ref[len(refs):]
        if not number.isdigit() or (open_prs is not None and int(number) not in open_prs):
            continue
        try:
            base = _git("merge-base", main_ref, ref).strip()
            if base == _git("rev-parse", main_ref).strip() or int(_git("rev-list", "--count", f"{base}..{ref}")) != 1:
                continue
            dirs = sorted({d for d in map(_title_dir, _git("diff", "--name-only", base, ref, "--", "tracks").split("\n")) if d})
            if dirs and _git("diff", "--name-only", base, main_ref, "--", *dirs).strip():
                out.append(int(number))
        except Exception:  # an unrelated or broken branch: not ours to rebuild
            continue
    return sorted(out)


def main(event_path: str) -> int:
    if event_path == "--stale":
        # FACTRACK_OPEN_PRS: issue numbers whose bot pull request is open (the workflow asks GitHub). Unset: all.
        got = os.environ.get("FACTRACK_OPEN_PRS")
        print(" ".join(map(str, stale(open_prs=None if got is None else {int(x) for x in got.split() if x.isdigit()}))))
        return 0
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    issue = event["issue"]
    f = parse_form(issue.get("body") or "")
    waiting = [int(n) for n in os.environ.get("FACTRACK_OPEN_ISSUES", "").split() if n.isdigit()]
    wait = over_limit(issue, waiting) if isinstance(issue.get("number"), int) else None
    if wait:
        print(json.dumps({"ok": False, "paths": [], "count": 0, "waiting": True, "problems": [wait]}, ensure_ascii=False))
        return 1
    try:
        result = place_one(f, issue) if "fact" in f else several(f, issue) if "notes" in f else one(f, issue)
    except Exception as e:  # never leave the contributor without an answer
        result = {"ok": False, "paths": [], "count": 0, "problems": [
            f"Something in this issue couldn't be read ({type(e).__name__}). Check each answer against the form's "
            "examples and edit the issue; a maintainer will look if it keeps happening."]}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
