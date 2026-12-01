#!/usr/bin/env python3
"""Turn an "Add a trivia note" issue into a note file. Used by .github/workflows/note-from-issue.yml.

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
          "Spoiler": "spoiler"}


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


def main(event_path: str) -> int:
    event = json.loads(Path(event_path).read_text(encoding="utf-8"))
    issue = event["issue"]
    f = parse_form(issue.get("body") or "")
    args = [f.get("imdb", "").strip(), "--at", f.get("time", ""), "--line", f.get("line", ""),
            "--text", " ".join(f.get("text", "").split()), "--source", f.get("source", ""), "--url", f.get("url", ""),
            "--quote", " ".join(f.get("quote", "").split()), "--category", f.get("category") or "other",
            "--lang", (f.get("lang") or "en").strip(), "--author", issue["user"]["login"],
            "--origin", "ai" if (f.get("origin") or "").lower().startswith("an ai") else "human"]
    if (f.get("spoiler") or "").lower().startswith("yes"):
        args.append("--spoiler")
    ep = re.match(r"(?i)s(\d+)\s*e(\d+)", f.get("episode", "").strip())
    if ep:
        args += ["--season", ep.group(1), "--episode", ep.group(2)]
    if f.get("title"):
        args += ["--title", f["title"].strip()]
    if not re.fullmatch(r"tt\d{7,9}", args[0]):
        print(json.dumps({"ok": False, "problems": ["The IMDb ID should look like tt0111161."]}))
        return 1
    import contextlib
    import io
    buf = io.StringIO()
    try:
        with contextlib.redirect_stdout(buf):
            code = new_note.main(args)
    except (SystemExit, EOFError, ValueError) as e:  # a required answer was missing or unreadable
        print(json.dumps({"ok": False, "problems": [f"Couldn't read the form: {e}"]}))
        return 1
    lines = buf.getvalue().splitlines()
    path = next((x[len("Wrote "):] for x in lines if x.startswith("Wrote ")), None)
    problems = [x.strip()[2:] for x in lines if x.strip().startswith("✗")]
    print(json.dumps({"ok": code == 0, "path": path, "problems": problems}))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
