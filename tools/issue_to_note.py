#!/usr/bin/env python3
"""Turn an "Add a trivia note" or "Add several notes" issue into note files. Used by .github/workflows/note-from-issue.yml.

    python tools/issue_to_note.py $GITHUB_EVENT_PATH   # writes the files, prints a JSON summary

The issue body is untrusted text: it is only parsed as data and written into JSON, never run.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import new_note  # noqa: E402

FIELDS = {"IMDb ID": "imdb", "Title": "title", "Season and episode (TV only)": "episode", "When it appears": "time",
          "Subtitle line at that moment": "line", "The note": "text", "Source name": "source",
          "Link to the exact version you read": "url", "The sentence that proves it": "quote",
          "Kind of fact": "category", "Language you wrote it in": "lang", "Who wrote the words": "origin",
          "Spoiler": "spoiler", "Notes": "notes", "Running time of your copy": "runtime",
          "Which release": "release"}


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


def _run(args: list[str]) -> tuple[int, str | None, list[str]]:
    """Run new_note with these answers; returns (exit code, file written, problems)."""
    import contextlib
    import io
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            code = new_note.main(args)
    except SystemExit:  # argparse refused an answer (a kind of fact it doesn't know)
        return 1, None, ["Kind of fact must be one of the choices in the form's list."]
    except (EOFError, ValueError) as e:  # a required answer was missing or unreadable
        msg = str(e)
        if msg.startswith("missing: "):
            return 1, None, [f"{msg[len('missing: '):]} is missing."]
        if "float" in msg:  # parse_time
            return 1, None, ["When it appears should look like 25:40 or 1:02:03 (hours:minutes:seconds)."]
        return 1, None, [f"Couldn't read it: {msg}"]
    lines = buf.getvalue().splitlines()
    path = next((x[len("Wrote "):] for x in lines if x.startswith("Wrote ")), None)
    problems = [x.strip()[2:] for x in lines if x.strip().startswith("✗")]
    problems = ["Kind of fact must be one of the choices in the form's list." if "isn't a kind of fact" in p else p
                for p in problems]
    return code, path, problems


def _common(f: dict[str, str], issue: dict) -> tuple[list[str], str | None]:
    """The answers every note in the issue shares (title, episode, author). Returns (args, problem)."""
    imdb = f.get("imdb", "").strip()
    if not re.fullmatch(r"tt\d{7,9}|tmdb-\d{1,12}|tvdb-\d{1,12}", imdb):
        return [], ("The IMDb ID should look like tt0111161 (from the film's IMDb address). A title with no IMDb page "
                    "can use its TMDB number as tmdb-550, or a show its TVDB number as tvdb-81189.")
    if imdb.startswith("tvdb-") and not re.match(r"(?i)s(\d+)\s*e(\d+)", f.get("episode", "").strip()):
        return [], "A tvdb- ID is for TV shows: also fill in the season and episode, like S01E02."
    args = [imdb, "--author", issue["user"]["login"]]
    ep = re.match(r"(?i)s(\d+)\s*e(\d+)", f.get("episode", "").strip())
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
    except (ValueError, TypeError):
        return None


def _already_there(d: Path, text: str, at_ms: int | None = None) -> str | None:
    """The text of a note already in the repo that says the same thing (shared before, reworded, or twice in one
    issue), or None."""
    for p in sorted((d / "notes").glob("*.json")):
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
    args = common + ["--at", f.get("time", ""), "--line", f.get("line", ""), "--text", _flat(f.get("text")),
                     "--source", f.get("source", ""), "--url", f.get("url", ""), "--quote", _flat(f.get("quote")),
                     "--category", f.get("category") or "other", "--lang", (f.get("lang") or "en").strip(),
                     "--origin", "ai" if (f.get("origin") or "").lower().startswith("an ai") else "human"]
    if (f.get("spoiler") or "").lower().startswith("yes"):
        args.append("--spoiler")
    code, path, problems = _run(args)
    return {"ok": code == 0, "paths": [path] if path else [], "count": 1 if code == 0 else 0, "problems": problems}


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
            "skipped": skipped, "problems": problems}


def main(event_path: str) -> int:
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    issue = event["issue"]
    f = parse_form(issue.get("body") or "")
    try:
        result = several(f, issue) if "notes" in f else one(f, issue)
    except Exception as e:  # never leave the contributor without an answer
        result = {"ok": False, "paths": [], "count": 0, "problems": [
            f"Something in this issue couldn't be read ({type(e).__name__}). Check each answer against the form's "
            "examples and edit the issue; a maintainer will look if it keeps happening."]}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
