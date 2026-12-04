#!/usr/bin/env python3
"""Add one note to a title. Asks for anything you leave out, then writes and checks the file.

    python tools/new_note.py tt0111161 --at 25:40 --line "I wonder if you might get me a rock hammer." \\
        --text "Andy's first approach to Red took nine hours to film." \\
        --source "Wikipedia: The Shawshank Redemption" \\
        --url "https://en.wikipedia.org/w/index.php?oldid=1234567890" \\
        --quote "the scene where Andy first approaches Red to procure a rock hammer took nine hours to film"

TV: python tools/new_note.py tt0903747 --season 1 --episode 2 ...

Don't know when it happens? Leave out --at and --line (or answer Enter when asked) and it is saved as a fact
without a time, in facts/ instead of notes/. Say where it happens with --scene if you can. No app shows it until
someone gives it a time with tools/place.py.
The title folder (and its title.json) is created if it's the first note for that title.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import validate  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
from factrack_client import columns, CATEGORIES, CATEGORY_GROUPS  # noqa: E402  (the one list, shared with every library)


def parse_time(s: str) -> int:
    parts = [float(p) for p in s.replace(",", ".").split(":")]
    if len(parts) > 3 or not all(0 <= p < 1e7 for p in parts):  # also refuses nan and inf
        raise ValueError(f"not a time: {s!r} (use 25:40 or 1:02:03)")
    secs = 0.0
    for p in parts:
        secs = secs * 60 + p
    return int(round(secs * 1000))


def slug(text: str) -> str:
    words = re.sub(r"[^a-z0-9 ]+", "", text.lower()).split()
    return "-".join(words[:6])[:48].strip("-") or "note"


def ask(value, prompt: str, default: str | None = None) -> str:
    if not value and not sys.stdin.isatty() and default is None:
        raise ValueError(f"missing: {prompt}")
    while not value:
        value = input(f"{prompt}{f' [{default}]' if default else ''}: ").strip() or (default or "")
    return value


def pick_category(name: str) -> str:
    """A kind of fact from a kind or a group name (trivia, goofs, details), asking which kind when given a group."""
    name = (name or "other").strip().lower()
    group = {"goof": "goofs", "detail": "details"}.get(name, name)
    if name in CATEGORIES:
        return name
    if group not in CATEGORY_GROUPS:
        raise ValueError(f"{name!r} isn't a kind of fact. Use trivia, goofs or details (you'll be asked which kind), "
                         "or one kind: " + ", ".join(CATEGORIES) + ".")
    kinds = CATEGORY_GROUPS[group]
    if len(kinds) == 1:
        return kinds[0]
    listing = "\n".join(f"  {i}. {k} ({CATEGORIES[k].lower()})" for i, k in enumerate(kinds, 1))
    if not sys.stdin.isatty():
        raise ValueError(f"Which kind of {group}? Use --category with one of:\n{listing}")
    print(f"Which kind of {group}?\n{listing}")
    while True:
        ans = input("Number or name: ").strip().lower()
        if ans in kinds:
            return ans
        if ans.isdigit() and 1 <= int(ans) <= len(kinds):
            return kinds[int(ans) - 1]


def _tidy(d: Path, created: bool, ep) -> None:
    """Undo the title folder this run made, so a refused note leaves nothing behind."""
    if created:
        (d / "title.json").unlink(missing_ok=True)
        for empty in (d / "notes", d / "facts", d, *([d.parent] if ep else [])):
            try:
                empty.rmdir()
            except OSError:
                pass


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("imdb", help="IMDb id of the movie or show, e.g. tt0111161 (no IMDb id? tmdb-550, or tvdb-81189 for a show)")
    ap.add_argument("--season", type=int)
    ap.add_argument("--episode", type=int)
    ap.add_argument("--at", help="when the note appears, e.g. 25:40 or 1:02:03.5")
    ap.add_argument("--line", help="the subtitle line spoken at that moment, copied exactly")
    ap.add_argument("--text", help="the note, in your own words (200 characters at most)")
    ap.add_argument("--source", help="source name, e.g. 'Wikipedia: The Shawshank Redemption'")
    ap.add_argument("--url", help="link to the exact version you read (Wikipedia: the 'Permanent link')")
    ap.add_argument("--quote", help="the sentence on that page that proves the note, copied word for word")
    ap.add_argument("--category", default="other", metavar="KIND",
                    help="kind of fact. A group (" + ", ".join(CATEGORY_GROUPS) + ") asks which kind in it, or one "
                         "kind: " + ", ".join(f"{k} ({v.lower()})" for k, v in CATEGORIES.items()))
    ap.add_argument("--lang", default="en", help="language you wrote the note in (default en)")
    ap.add_argument("--id", help="short name for the note (default: made from the text)")
    ap.add_argument("--author", help="your GitHub username (optional)")
    ap.add_argument("--origin", choices=("human", "ai"), default="human",
                    help="who wrote the words: human (you) or ai (an AI wrote them and you checked them)")
    ap.add_argument("--title", help="title, only needed for the first note of a new title")
    ap.add_argument("--spoiler", action="store_true", help="the note gives away something that happens later")
    ap.add_argument("--scene", help="no time? describe the moment instead, e.g. 'when Andy asks Red for a rock hammer'")
    ap.add_argument("--no-time", action="store_true", help="save it as a fact without a time, to be placed later")
    ap.add_argument("--runtime", help="running time of the copy your times come from, e.g. 1:43:02 (recorded "
                                      "once per title, so other copies can tell how theirs differs)")
    ap.add_argument("--release", help="which release that copy is, e.g. 'Blu-ray 1080p' (recorded once per title)")
    a = ap.parse_args(argv)

    try:
        a.category = pick_category(a.category)
    except ValueError as e:
        print(f"  ✗ {e}")
        return 1

    ep = a.season is not None and a.episode is not None
    key = a.imdb.strip()
    if not re.fullmatch(r"tt\d{7,9}|tmdb-\d{1,12}" + (r"|tvdb-\d{1,12}" if ep else ""), key):
        print("  ✗ The ID should look like tt0111161 (from the IMDb address), or tmdb-550 for a title with no IMDb "
              "page" + (", or tvdb-81189 for a show." if ep else "."))
        return 1
    ids = {"imdb": key} if key.startswith("tt") else {key.split("-")[0]: int(key.split("-")[1])}
    d = Path("tracks") / ("tv" if ep else "movies") / key
    if ep:
        d = d / f"s{a.season:02}e{a.episode:02}"
    created = not (d / "title.json").exists()
    if created:
        title = {"format": "factrack-title/0.2", "title": ask(a.title, "Title"), "ids": ids,
                 "episode": {"season": a.season, "episode": a.episode} if ep else None,
                 "license": "CC-BY-SA-4.0", "official": []}
        (d / "notes").mkdir(parents=True, exist_ok=True)
        (d / "title.json").write_text(json.dumps(title, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(f"Started {d}/title.json")
    if a.runtime or a.release:  # what the times were made on: recorded by the first note that says so
        tpath = d / "title.json"
        title = json.loads(tpath.read_text(encoding="utf-8"))
        ref = dict(title.get("reference") or {})
        if a.runtime and not ref.get("runtime_ms"):
            ref["runtime_ms"] = parse_time(a.runtime)
        if a.release and not ref.get("release"):
            ref["release"] = a.release.strip()
        if ref != (title.get("reference") or {}):
            title["reference"] = ref
            tpath.write_text(json.dumps(title, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    at, line = (a.at or "").strip(), " ".join((a.line or "").split())
    if not a.no_time and not at and not line and sys.stdin.isatty():
        at = input("When does it appear (e.g. 25:40)? Press Enter if you don't know: ").strip()
    if at and not line and not a.no_time and sys.stdin.isatty():
        line = ask("", "Subtitle line spoken right then")
    timed = bool(at and line) and not a.no_time  # without both, it waits in facts/ for someone to place it
    about = parse_time(at) if at else None
    text = ask(a.text, "The note, in your own words")
    nid = a.id or slug(text)
    sources = [{"name": ask(a.source, "Source name"), "url": ask(a.url, "Link to the exact version"),
                "quote": ask(a.quote, "Sentence that proves it, copied word for word"),
                "retrieved": date.today().isoformat()}]
    if timed:
        duration = max(6000, min(16000, -(-columns(text) * 1000 // 15)))  # wide characters count two
        note = {
            "format": "factrack-note/0.2", "id": nid, "start_ms": about, "duration_ms": duration,
            "anchor": {"text": line, "cue_start_ms": about},
            "lang": a.lang, "text": text, "category": a.category, "sources": sources,
            "origin": a.origin, "reviewed": False,
        }
    else:
        scene = " ".join((a.scene or "").split())
        if not scene and not line and about is None and sys.stdin.isatty():
            scene = input("Where in the film does it happen, in a few words (Enter to skip): ").strip()
        where = {k: v for k, v in (("scene", scene), ("line", line), ("about_ms", about)) if v not in ("", None)}
        note = {"format": "factrack-fact/0.2", "id": nid, "lang": a.lang, "text": text, "category": a.category,
                "sources": sources, "origin": a.origin, "reviewed": False}
        if where:
            note["where"] = where
    if a.author:
        note["author"] = a.author
    if a.spoiler:
        note["spoiler"] = True
    if any(validate.trivia_site(x.get("url")) for x in note["sources"] if isinstance(x, dict)):
        print("Not saved. Fix this and run the same command again:")
        print(f"  ✗ The note {validate.TRIVIA_SOURCE}.")
        _tidy(d, created, ep)
        return 1
    folder = d / ("notes" if timed else "facts")
    taken = lambda i: (d / "notes" / f"{i}.json").exists() or (d / "facts" / f"{i}.json").exists()  # noqa: E731
    if taken(nid) and a.id:
        print(f"  ✗ A note called {nid} already exists for this title. Pick another --id.")
        return 1
    n = 2
    while taken(nid):  # another note was made from similar words: number this one
        nid = f"{nid[:48 - len(str(n)) - 1].rstrip('-')}-{n}" if n == 2 else f"{nid.rsplit('-', 1)[0]}-{n}"
        n += 1
    note["id"] = nid
    path = folder / f"{nid}.json"
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(note, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    # This note's own problems, plus any title-wide ones (not other notes' problems, which aren't yours to fix).
    problems = validate.check_file(path) + [p for p in validate.check_title_dir(d)
                                            if "official" not in p and not p.startswith(("notes/", "facts/"))]
    if problems:  # don't leave a file that fails the checks where it could be committed by mistake
        path.unlink()
        try:
            folder.rmdir()
        except OSError:
            pass
        _tidy(d, created, ep)
        print("Not saved. Fix this and run the same command again:")
        for p in problems:
            print("  ✗ " + p)
        return 1
    print(f"Wrote {path}")
    print("  ✓ Looks good. Commit this one file and open a pull request.")
    if not timed:
        print("  This fact has no time yet, so no app shows it. Anyone with the film's subtitles can place it:")
        print(f"  python tools/place.py {d} --subs your-copy.srt")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except ValueError as e:  # a required answer is missing and there's no one to ask
        print(f"  ✗ {str(e).replace('missing: ', '')} is missing. Add it to the command (see --help).")
        sys.exit(1)
