#!/usr/bin/env python3
"""Check Factrack files. Usage: python tools/validate.py tracks/movies/tt0111161.json [more files...]

Needs `pip install jsonschema`. Prints plain-English problems and exits 1 if any file fails.
"""

from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

import jsonschema

SCHEMA = Path(__file__).resolve().parent.parent / "schema" / "factrack-0.1.schema.json"
MAX_CPS = 20  # characters per second a viewer can comfortably read


def normalize(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]+", " ", s.lower())).strip()


def copied_from(text: str, quote: str) -> bool:
    a, b = normalize(text), normalize(quote)
    if len(a) < 40:
        return False
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return m.find_longest_match(0, len(a), 0, len(b)).size >= 0.6 * len(a)


def expected_path(track: dict) -> str | None:
    imdb = (track.get("ids") or {}).get("imdb")
    if not imdb:
        return None
    edition = track.get("edition")
    suffix = f".{edition}" if edition and edition != "theatrical" else ""
    ep = track.get("episode")
    if ep:
        return f"tv/{imdb}/s{ep['season']:02}e{ep['episode']:02}{suffix}.json"
    return f"movies/{imdb}{suffix}.json"


def check(track: dict, path: Path | None = None) -> list[str]:
    schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
    problems = []
    for err in sorted(jsonschema.Draft202012Validator(schema).iter_errors(track), key=lambda e: list(e.path)):
        where = "/".join(str(p) for p in err.path) or "(top level)"
        problems.append(f"{where}: {err.message}")
    notes = [n for n in track.get("notes") or [] if isinstance(n, dict)]
    ids = [n.get("id") for n in notes]
    dupes = sorted({str(i) for i in ids if ids.count(i) > 1})
    if dupes:
        problems.append("duplicate note ids: " + ", ".join(dupes))
    ordered = sorted((n for n in notes if isinstance(n.get("start_ms"), int)), key=lambda n: n["start_ms"])
    for a, b in zip(ordered, ordered[1:]):
        if a["start_ms"] + (a.get("duration_ms") or 0) > b["start_ms"]:
            problems.append(f"notes {a.get('id')} and {b.get('id')} overlap on screen")
    runtime = track.get("reference_runtime_ms")
    for n in ordered:
        nid, text, dur = n.get("id"), str(n.get("text", "")), n.get("duration_ms") or 0
        if runtime and n["start_ms"] > runtime:
            problems.append(f"note {nid} starts after the end of the film")
        if re.search(r"https?://", text):
            problems.append(f"note {nid}: put links in sources, not in the note text")
        if dur and len(text) * 1000 / dur > MAX_CPS:
            need = -(-len(text) * 1000 // MAX_CPS) / 1000
            problems.append(f"note {nid}: too fast to read ({len(text)} characters in {dur / 1000:g} s; allow at least {need:g} s)")
        for s in n.get("sources") or []:
            if isinstance(s, dict) and copied_from(text, str(s.get("quote", ""))):
                problems.append(f"note {nid}: reword it; it copies the source sentence")
    if path is not None:
        parts = path.resolve().as_posix().split("/")
        if "tracks" in parts:
            rel = "/".join(parts[len(parts) - parts[::-1].index("tracks"):])
            exp = expected_path(track)
            if exp and rel != exp:
                problems.append(f"file should be at tracks/{exp} (it's at tracks/{rel})")
    return problems


def main(argv: list[str]) -> int:
    files = [Path(a) for a in argv] or sorted(Path("tracks").rglob("*.json"))
    failed = 0
    for f in files:
        try:
            problems = check(json.loads(f.read_text(encoding="utf-8")), f)
        except json.JSONDecodeError as e:
            problems = [f"not valid JSON: {e}"]
        print(("✗ " if problems else "✓ ") + str(f))
        for p in problems:
            print("    " + p)
        failed += bool(problems)
    print(f"\n{len(files) - failed} of {len(files)} files passed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
