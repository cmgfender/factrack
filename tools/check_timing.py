#!/usr/bin/env python3
"""Confirm a title's note times against a real subtitle file: one of Platinum's conditions (SPEC 3.8). Run nightly by
.github/workflows/check-timing.yml; each title checked gets a pull request that a reviewer merges.

    python tools/check_timing.py --max 5                                          # titles nearest Platinum first
    python tools/check_timing.py --title tracks/movies/tt0111161 --subs copy.srt  # with a file you have

A note's time is confirmed when the fitter (SPEC 6) finds its own anchor line in the file, at the note's time plus the
shift most notes agree on (a release with a longer logo is fine). The check also records the file's running time
and its stretches of five minutes or more without dialogue, where no note can sit. Notes it can't confirm are left
out, and the title stays below Platinum until they are fixed and checked again. One download per title; the
subtitles are only read, never stored here.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import auto_place  # noqa: E402
from factrack_compile import languages, load_bundle, published  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402

AGREE_MS = 1000  # a confirmed note is this close to where the shared shift puts it
QUIET_MS = 5 * 60_000  # a stretch this long without a subtitle is silent: no note can sit there


def check(bundle: dict, cues: list[dict], file: dict | None = None, today: str | None = None) -> dict:
    """The `checks.timing` record for these subtitles."""
    notes = [n for n in bundle.get("notes") or [] if fk.usable(n)]
    track = {"format": "factrack/0.2", "notes": sorted(notes, key=lambda n: (n["start_ms"], n["id"]))}
    fitted, _ = fk.sync(track, cues)
    by_id = {n["id"]: n for n in notes}
    shifts = {n["id"]: n["start_ms"] - by_id[n["id"]]["start_ms"] for n in fitted["notes"]
              if (n.get("sync") or {}).get("method") == "anchor"}
    shift = int(statistics.median(shifts.values())) if shifts else 0
    confirmed = {i: by_id[i]["start_ms"] for i, s in sorted(shifts.items()) if abs(s - shift) <= AGREE_MS}
    cues = sorted((c for c in cues if isinstance(c.get("start_ms"), int)), key=lambda c: c["start_ms"])
    end = max((c["end_ms"] for c in cues), default=0) - shift
    quiet, last = [], 0
    for c in cues:
        at = c["start_ms"] - shift
        if at - last >= QUIET_MS:
            quiet.append([max(0, last), at])
        last = max(last, c["end_ms"] - shift)
    rec = {"checked": today or datetime.date.today().isoformat(), "runtime_ms": max(1, end), "notes": confirmed,
           "quiet": quiet}
    if file:
        rec["subtitles"] = file
    return rec


def write(d: Path, rec: dict) -> None:
    p = d / "title.json"
    title = json.loads(p.read_text(encoding="utf-8"))
    title.setdefault("checks", {})["timing"] = rec
    p.write_text(json.dumps(title, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def waiting(root: Path, skip: set[str]) -> list[Path]:
    """Titles whose timing check would matter, nearest Platinum first: Gold titles missing only a few things."""
    out = []
    for t in sorted((root / "tracks").rglob("title.json")):
        d = t.parent
        rel = d.relative_to(root / "tracks").as_posix()
        if rel in skip:
            continue
        # Graded as published (SPEC 3.9): the ranked master, not title.json's hand order, which many titles leave
        # empty. Grading the hand order called those titles master-less, so they were never checked.
        b = published(load_bundle(d))
        for lang in languages(b):
            q = fk.quality(b, lang)
            needs = {x["need"] for x in q["next"]}
            if q["tier"] == "gold" and "timing" in needs:
                out.append((len(needs), rel, d))
                break
    return [d for _, _, d in sorted(out)]


def markdown(name: str, rec: dict, bundle: dict) -> str:
    total = len([n for n in bundle["notes"] if fk.usable(n)])
    sub = rec.get("subtitles") or {}
    lines = [f"Confirmed the times of **{len(rec['notes'])} of {total}** notes in **{name}** against subtitles from "
             "OpenSubtitles" + (f" ({sub['release']})" if sub.get("release") else "") + ".", ""]
    missing = sorted(n["id"] for n in bundle["notes"] if fk.usable(n) and n["id"] not in rec["notes"])
    if missing:
        lines += ["Not confirmed (their line wasn't found where expected; check their time or anchor): "
                  + ", ".join(f"`{i}`" for i in missing[:40]) + (" and more" if len(missing) > 40 else ""), ""]
    if rec["quiet"]:
        lines += ["Stretches with no dialogue: " + ", ".join(
            f"{fk.fmt(a)[:8]}–{fk.fmt(b)[:8]}" for a, b in rec["quiet"]), ""]
    lines.append("A reviewer merges this once the release looks right for the reference copy.")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--max", type=int, default=5)
    ap.add_argument("--title")
    ap.add_argument("--subs")
    ap.add_argument("--skip", default="")
    a = ap.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    if a.title and a.subs:
        d = Path(a.title)
        rec = check(load_bundle(d), fk.parse_srt(Path(a.subs).read_text(encoding="utf-8-sig", errors="replace")))
        write(d, rec)
        print(f"Confirmed {len(rec['notes'])} notes; wrote {d / 'title.json'}")
        return 0
    key = os.environ.get("OPENSUBTITLES_API_KEY", "")
    if not key:
        print(json.dumps([]))
        print("No OPENSUBTITLES_API_KEY: nothing to do.", file=sys.stderr)
        return 0
    api = auto_place.OpenSubtitles(key, os.environ.get("OPENSUBTITLES_USERNAME", ""),
                                   os.environ.get("OPENSUBTITLES_PASSWORD", ""))
    try:
        api.login()
    except Exception as e:
        print(f"OpenSubtitles login failed ({type(e).__name__}); going on without it.", file=sys.stderr)
    dirs = [Path(a.title)] if a.title else waiting(root, set(a.skip.split()))
    results = []
    for d in dirs[:a.max]:
        title = json.loads((d / "title.json").read_text(encoding="utf-8"))
        bundle = load_bundle(d)
        lang = (languages(bundle) or ["en"])[0]
        try:
            found = auto_place.best_file(api.search(title, lang), title.get("reference"))
            if not found:
                continue
            text = api.download(found[0])
        except auto_place.Quota as e:
            print(str(e), file=sys.stderr)
            break
        except Exception as e:
            print(f"{d}: {type(e).__name__}", file=sys.stderr)
            continue
        rec = check(bundle, fk.parse_srt(text), {"source": "opensubtitles", "file_id": found[0], "release": found[1]})
        write(d, rec)
        ep = title.get("episode") if isinstance(title.get("episode"), dict) else None
        name = str(title.get("title") or "") + (f" S{ep['season']:02}E{ep['episode']:02}" if ep else "")
        results.append({"title": str(d.relative_to(root)), "name": name, "markdown": markdown(name, rec, bundle)})
    print(json.dumps(results, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
