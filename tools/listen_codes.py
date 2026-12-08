#!/usr/bin/env python3
"""Make a title's listen file (SPEC 6.8) from the subtitles of your own copy.

    python tools/listen_codes.py tracks/movies/tt0085334 --subs your-copy.srt [--lang en]

Writes tracks/{path}/listen.{lang}.json: codes that let a phone find where the film is from what it hears. It never
holds the film's words. Use subtitles that came with your own copy (the disc, or your media server's copy), never
subtitles downloaded from a subtitle site. Your copy doesn't have to be the reference: the notes' lines fit it to the
reference first (SPEC 6), and lines in stretches where the fit isn't sure (added or cut scenes) are left out.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402

MIN_ANCHORED = 3  # a copy fitted by fewer notes than this isn't trusted to be on the reference's clock


def title_path(d: Path) -> str:
    parts = d.resolve().as_posix().split("/")
    if "tracks" not in parts:
        sys.exit(f"{d} is not under a tracks/ folder")
    return "/".join(parts[len(parts) - parts[::-1].index("tracks"):])


def to_reference(title: dict, notes: list[dict], cues: list[dict]) -> list[dict]:
    """The copy's cues moved onto the reference's clock, using the notes the copy's dialogue places (SPEC 6.3)."""
    track = {"format": "factrack/0.2", "title": title.get("title", ""), "ids": title.get("ids", {}),
             "reference": title.get("reference", {}), "notes": notes}
    fitted, stats = fk.sync(track, cues)
    if stats["anchored"] < MIN_ANCHORED:
        sys.exit(f"only {stats['anchored']} notes found in these subtitles: are they for this title, in this language?")
    ref = {n["id"]: n["start_ms"] for n in notes}
    pairs = sorted((n["start_ms"], ref[n["id"]]) for n in fitted["notes"] if n["sync"]["method"] == "anchor")
    speed = stats["speed"]
    out = []
    for c in cues:
        before = max((p for p in pairs if p[0] <= c["start_ms"]), default=None)
        after = min((p for p in pairs if p[0] > c["start_ms"]), default=None)
        sides = [p for p in (before, after) if p]
        shifts = [copy - int(r * speed) for copy, r in sides]
        if len(shifts) == 2 and abs(shifts[0] - shifts[1]) > fk.AGREE_MS:
            continue  # the shift changes between these two notes: a scene was added or cut here
        start = round((c["start_ms"] - shifts[0]) / speed)
        if start >= 0:
            out.append({**c, "start_ms": start, "end_ms": start + c["end_ms"] - c["start_ms"]})
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("title_dir", type=Path)
    ap.add_argument("--subs", type=Path, required=True, help="your copy's dialogue subtitles (.srt or .vtt)")
    ap.add_argument("--lang", default=fk.DEFAULT_LANG, help="the subtitles' language (default en)")
    a = ap.parse_args(argv)
    title = json.loads((a.title_dir / "title.json").read_text(encoding="utf-8"))
    notes = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((a.title_dir / "notes").glob("*.json"))]
    cues = fk.parse_srt(a.subs.read_text(encoding="utf-8-sig", errors="replace"))
    path = title_path(a.title_dir)
    doc = fk.make_listen(path, to_reference(title, notes, cues), a.lang)
    out = a.title_dir / f"listen.{a.lang}.json"
    out.write_text(json.dumps(doc, separators=(",", ":")) + "\n", encoding="utf-8")
    spans = [b["t"] - x["t"] for x, b in zip(doc["lines"], doc["lines"][1:])]
    print(f"{out}: {len(doc['lines'])} lines"
          + (f", longest gap {max(spans) // 1000} s" if spans else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
