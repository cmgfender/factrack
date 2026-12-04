#!/usr/bin/env python3
"""Give a fact its time, so it becomes a note that apps show. Facts are notes sent without a time (SPEC 3.7);
they wait in a title's facts/ folder, and no app shows them until they're placed.

    python tools/place.py tracks/movies/tt0111161                       # list the facts waiting for a time
    python tools/place.py tracks/movies/tt0111161 --subs my-copy.srt    # place them, with suggestions from the subtitles
    python tools/place.py tracks/movies/tt0111161 --fact some-id --at 25:40 --line "I wonder if you might get me a rock hammer."

With --subs, it reads your copy's subtitles, suggests the lines that fit each fact best (from the scene and line the
writer gave, and the fact's own words), and you pick one: a number, a time like 25:40 (the line spoken then), or
/words to search the subtitles. s skips a fact, q stops. The note is anchored to that line and the lines around it,
so other copies can find the same moment.

Your copy doesn't have to be the one the title's notes were timed on: if the title already has notes, their lines
are found in your subtitles and the times are converted (as apps do when they fit notes, SPEC 6). If none of them
can be found, it stops rather than guess, because a note on the wrong scene is worse than none.

Without --subs, --at and --line give the time and the subtitle line in your copy, as the note form does.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import new_note  # noqa: E402
import validate  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
from factrack_client import SPEEDS, columns, parse_srt, similar, sync, usable  # noqa: E402

NEAR_LINES = 2  # lines kept on each side of the anchor (SPEC 3.2 allows 4 in all)
CROWDED_MS = 20_000  # the Heavy gap: a note this close to another may not show at every level


def _at(ms: int) -> str:
    s = ms // 1000
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}"


def _read(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(p: Path, obj) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def facts(d: Path) -> list[tuple[Path, dict]]:
    return [(p, f) for p in sorted((d / "facts").glob("*.json")) if isinstance(f := _read(p), dict)]


def notes(d: Path) -> list[dict]:
    return [n for p in sorted((d / "notes").glob("*.json")) if usable(n := _read(p))]


def duration_for(text: str) -> int:
    return max(6000, min(16000, -(-columns(text) * 1000 // 15)))  # as tools/new_note.py: wide characters count two


def to_note(fact: dict, start_ms: int, line: str, cue_start_ms: int | None = None, near=None) -> dict:
    """The note a fact becomes once it has a time: every member kept, `where` dropped, timing added."""
    note = {"format": "factrack-note/0.2", "id": fact.get("id"), "start_ms": start_ms,
            "duration_ms": duration_for(str(fact.get("text", ""))),
            "anchor": {"text": " ".join(str(line).split()),
                       "cue_start_ms": start_ms if cue_start_ms is None else cue_start_ms}}
    if near:
        note["anchor"]["near"] = near[:4]
    for k, v in fact.items():
        if k not in ("format", "id", "where"):
            note[k] = v
    return note


def place(d: Path, fact_id: str, start_ms: int, line: str, cue_start_ms: int | None = None, near=None,
          runtime_ms: int | None = None) -> tuple[Path | None, list[str]]:
    """Turn facts/{fact_id}.json into notes/{fact_id}.json at start_ms (reference copy time). All or nothing: on any
    problem the fact is left as it was. Returns (note file, problems)."""
    src = d / "facts" / f"{fact_id}.json"
    fact = _read(src)
    if not isinstance(fact, dict):
        return None, [f"There is no fact called {fact_id} waiting for a time in {d}."]
    if not str(line or "").strip():
        return None, ["The subtitle line spoken at that moment is missing."]
    dst = d / "notes" / f"{fact_id}.json"
    if dst.exists():
        return None, [f"A note called {fact_id} already exists."]
    tpath = d / "title.json"
    title_before = tpath.read_text(encoding="utf-8")
    title = json.loads(title_before)
    if runtime_ms and not (title.get("reference") or {}).get("runtime_ms"):
        title["reference"] = dict(title.get("reference") or {}, runtime_ms=runtime_ms)  # these times now define it
        _write(tpath, title)
    _write(dst, to_note(fact, start_ms, line, cue_start_ms, near))
    src.unlink()
    problems = validate.check_file(dst) + [p for p in validate.check_title_dir(d)
                                           if p.startswith(f"notes/{fact_id}.json") or p.startswith("title.json")]
    problems = list(dict.fromkeys(problems))
    if problems:  # put everything back
        dst.unlink()
        _write(src, fact)
        tpath.write_text(title_before, encoding="utf-8")
        return None, problems
    try:
        (d / "facts").rmdir()  # the last fact placed: an empty folder isn't committed anyway
    except OSError:
        pass
    return dst, []


# ---------------------------------------------------------------- reading a copy's subtitles

class Copy:
    """A copy's subtitles, and how its times map onto the reference copy the title's notes were timed on."""

    def __init__(self, cues: list[dict], title: dict, existing: list[dict]):
        self.cues = [c for c in cues if c["text"].strip()]
        self.speed, self.offsets, self.reference = 1.0, [], not existing
        if existing:
            track = {"reference": title.get("reference"), "notes": existing}
            fitted, stats = sync(track, self.cues)
            self.speed = min(SPEEDS, key=lambda sp: abs(sp - stats["speed"]))  # the report rounds it
            ref = {n["id"]: n["start_ms"] for n in existing}
            # (time in this copy, its shift) for every note found by its own lines: the copy's map
            self.offsets = sorted((n["start_ms"], n["start_ms"] - int(ref[n["id"]] * self.speed))
                                  for n in fitted["notes"] if (n.get("sync") or {}).get("method") == "anchor")

    @property
    def usable(self) -> bool:
        return self.reference or bool(self.offsets)

    def to_ref(self, copy_ms: int) -> int:
        """A time in this copy, as a time in the reference copy: the shift of the nearest note found."""
        if self.reference:
            return copy_ms
        _, shift = min(self.offsets, key=lambda o: abs(o[0] - copy_ms))
        return max(0, round((copy_ms - shift) / self.speed))

    def anchor(self, i: int) -> tuple[str, int, list[dict]]:
        """The line at cue i (text, reference time) and the lines around it (SPEC 3.2 near)."""
        c = self.cues[i]
        around = self.cues[max(0, i - NEAR_LINES):i] + self.cues[i + 1:i + 1 + NEAR_LINES]
        near = [{"text": x["text"], "cue_start_ms": self.to_ref(x["start_ms"])} for x in around
                if len(x["text"].split()) >= 2]
        return c["text"], self.to_ref(c["start_ms"]), near

    def at(self, copy_ms: int) -> int:
        """The cue spoken at that time in this copy, else the nearest one."""
        return min(range(len(self.cues)), key=lambda i: (0 if self.cues[i]["start_ms"] <= copy_ms <= self.cues[i]["end_ms"]
                                                         else 1, abs(self.cues[i]["start_ms"] - copy_ms)))


_SMALL = {"the", "and", "that", "this", "with", "from", "were", "was", "have", "been", "they", "their", "there",
          "which", "when", "what", "into", "about", "after", "before", "only", "also", "than", "then", "them",
          "film", "movie", "scene", "here", "made", "for", "his", "her", "she", "you", "are", "but", "not"}


def _keywords(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", text.lower()) if len(w) > 2 and w not in _SMALL}


def suggest(copy: Copy, fact: dict, taken: list[int], k: int = 5) -> list[tuple[int, str]]:
    """The cues that fit this fact best, as (cue index, why)."""
    where = fact.get("where") if isinstance(fact.get("where"), dict) else {}
    line, scene = str(where.get("line") or ""), str(where.get("scene") or "")
    about = where.get("about_ms") if isinstance(where.get("about_ms"), int) else None
    words = _keywords(scene + " " + str(fact.get("text", "")))
    scored = []
    for i, c in enumerate(copy.cues):
        s, why = 0.0, []
        if line and similar(line, c["text"]):
            s, why = s + 10, why + ["the line they remembered"]
        shared = words & _keywords(c["text"])
        if shared:
            s, why = s + len(shared), why + ["says " + ", ".join(sorted(shared)[:3])]
        if about is not None and abs(c["start_ms"] - about) <= 120_000:
            s, why = s + 2 - abs(c["start_ms"] - about) / 60_000, why + ["near the time they gave"]
        if s > 0:
            scored.append((s, i, "; ".join(why)))
    if not scored:  # nothing to go on: the middle of the longest stretches with no note, where a fact helps most
        edges = sorted([0, *taken, copy.cues[-1]["end_ms"]])
        gaps = sorted(zip(edges, edges[1:]), key=lambda g: g[0] - g[1])[:k]
        return [(copy.at((a + b) // 2), f"middle of a {round((b - a) / 60_000)}-minute stretch with no note")
                for a, b in gaps]
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [(i, why) for _, i, why in scored[:k]]


def interactive(d: Path, copy: Copy, todo: list[tuple[Path, dict]]) -> int:
    placed = 0
    for _, fact in todo:
        fid = fact.get("id")
        where = fact.get("where") if isinstance(fact.get("where"), dict) else {}
        print(f"\n── {fid}\n   Fact:   {fact.get('text')}")
        if where.get("scene"):
            print(f"   Scene:  {where['scene']}")
        if where.get("line"):
            print(f"   Line:   “{where['line']}” (as they remember it)")
        if isinstance(where.get("about_ms"), int):
            print(f"   Around: {_at(where['about_ms'])} in their copy")
        taken = [n["start_ms"] for n in notes(d)]  # close enough to this copy's times to find long empty stretches
        options = suggest(copy, fact, taken)
        while True:
            for k, (i, why) in enumerate(options, 1):
                print(f"   {k}. {_at(copy.cues[i]['start_ms'])}  “{copy.cues[i]['text']}”  ({why})")
            ans = input("   Number, a time like 25:40, /words to search, s skip, q stop: ").strip()
            if ans.lower() == "q":
                return placed
            if ans.lower() == "s" or not ans:
                break
            if ans.startswith("/"):
                q = ans[1:].strip()
                hits = [i for i, c in enumerate(copy.cues) if q and (q.lower() in c["text"].lower() or similar(q, c["text"]))]
                options = [(i, "matches your search") for i in hits[:9]] or options
                if not hits:
                    print("   No line says that. Try fewer words.")
                continue
            if ans.isdigit() and 1 <= int(ans) <= len(options):
                i = options[int(ans) - 1][0]
            else:
                try:
                    i = copy.at(new_note.parse_time(ans))
                except ValueError:
                    print("   Type a number from the list, a time like 25:40, /words, s or q.")
                    continue
            c = copy.cues[i]
            ctx = copy.cues[max(0, i - 1):i + 2]
            print("   " + "\n   ".join(("→ " if x is c else "  ") + f"{_at(x['start_ms'])}  “{x['text']}”" for x in ctx))
            if input("   Put it on this line? [y/n] ").strip().lower() != "y":
                continue
            text, ref, near = copy.anchor(i)
            path, problems = place(d, fid, ref, text, ref, near,
                                   runtime_ms=copy.cues[-1]["end_ms"] if copy.reference else None)
            if problems:
                print("   Not placed:\n" + "\n".join(f"   ✗ {p}" for p in problems))
                break
            close = [n for n in notes(d) if n["id"] != fid and abs(n["start_ms"] - ref) < CROWDED_MS]
            print(f"   ✓ Placed at {_at(ref)}: {path}")
            if close:
                print(f"   ? {close[0]['id']} is within 20 seconds; Light and Medium show only one of them.")
            placed += 1
            break
    return placed


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("title", help="the title folder, e.g. tracks/movies/tt0111161 or tracks/tv/tt0903747/s01e02")
    ap.add_argument("--subs", help="your copy's subtitles (.srt or .vtt): suggests where each fact goes")
    ap.add_argument("--fact", help="place only this fact (its id, the file name in facts/ without .json)")
    ap.add_argument("--at", help="when it happens in your copy, e.g. 25:40")
    ap.add_argument("--line", help="the subtitle line spoken then (with --subs, found in your subtitles if left out)")
    a = ap.parse_args(argv)

    d = Path(a.title)
    if d.name in ("facts", "notes"):
        d = d.parent
    if not (d / "title.json").is_file():
        print(f"  ✗ {a.title} isn't a title folder. Give the folder that holds title.json, "
              "e.g. tracks/movies/tt0111161.")
        return 1
    todo = [(p, f) for p, f in facts(d) if not a.fact or f.get("id") == a.fact]
    if not todo:
        print(f"  ✗ There's no fact called {a.fact} waiting for a time here." if a.fact
              else "No facts here are waiting for a time.")
        return 1 if a.fact else 0
    title = json.loads((d / "title.json").read_text(encoding="utf-8"))

    if not a.subs:
        if not (a.fact and a.at and a.line):
            print(f"{len(todo)} facts waiting for a time in {d}:")
            for _, f in todo:
                w = f.get("where") if isinstance(f.get("where"), dict) else {}
                hint = w.get("scene") or (f"“{w['line']}”" if w.get("line") else "") or "no hint"
                print(f"  {f.get('id')}: {f.get('text')}  [{hint}]")
            print("\nPlace them with your copy's subtitles: python tools/place.py "
                  f"{d} --subs your-copy.srt\nor one at a time: --fact ID --at 25:40 --line \"the line spoken then\"")
            return 0
        try:
            at = new_note.parse_time(a.at)
        except ValueError:
            print("  ✗ --at should look like 25:40 or 1:02:03.")
            return 1
        path, problems = place(d, a.fact, at, a.line)
        for p in problems:
            print(f"  ✗ {p}")
        if path:
            print(f"Wrote {path}\n  ✓ Placed. Commit it (the fact's file in facts/ is gone) and open a pull request.")
        return 0 if path else 1

    try:
        cues = parse_srt(Path(a.subs).read_text(encoding="utf-8-sig", errors="replace"))
    except OSError as e:
        print(f"  ✗ Couldn't read {a.subs}: {e.strerror or e}")
        return 1
    if not cues:
        print(f"  ✗ {a.subs} has no subtitle lines Factrack can read (it takes .srt and .vtt).")
        return 1
    existing = notes(d)
    copy = Copy(cues, title, existing)
    if not copy.usable:
        print(f"  ✗ None of this title's {len(existing)} notes could be found in {a.subs}, so its times can't be "
              "converted to the copy the notes were timed on. Use subtitles for the same film (and language), "
              "or give the time with --at and --line instead.")
        return 1
    if not copy.reference:
        print(f"Your subtitles match {len(copy.offsets)} of the {len(existing)} notes already here; "
              "times are converted to the copy they were timed on.")
    if a.fact and (a.at or a.line):
        if a.line:
            hits = [i for i, c in enumerate(copy.cues) if similar(a.line, c["text"])]
            if a.at:
                t = new_note.parse_time(a.at)
                hits.sort(key=lambda i: abs(copy.cues[i]["start_ms"] - t))
            if not hits:
                print(f"  ✗ Your subtitles don't have the line “{a.line}”.")
                return 1
            i = hits[0]
        else:
            i = copy.at(new_note.parse_time(a.at))
        text, ref, near = copy.anchor(i)
        path, problems = place(d, a.fact, ref, text, ref, near,
                               runtime_ms=copy.cues[-1]["end_ms"] if copy.reference else None)
        for p in problems:
            print(f"  ✗ {p}")
        if path:
            print(f"Wrote {path} at {_at(ref)} on “{text}”")
        return 0 if path else 1
    if not sys.stdin.isatty():
        print("  ✗ Placing with suggestions asks questions: run it in a terminal, or give --fact with --at or --line.")
        return 1
    n = interactive(d, copy, todo)
    print(f"\nPlaced {n} of {len(todo)}." + (f" Check them: python tools/validate.py {d}, then commit and open a pull "
                                            "request." if n else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
