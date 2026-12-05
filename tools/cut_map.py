#!/usr/bin/env python3
"""Work out a title's map to another cut (SPEC 3.1 `editions`, 6.7) from two subtitle files, so apps can move its
notes to that cut when they have no dialogue to fit with.

    python tools/cut_map.py reference.srt other-cut.srt --edition "Theatrical Cut"
    python tools/cut_map.py reference.srt other-cut.srt --edition "Theatrical Cut" --title tracks/movies/tt0320661

`reference.srt` is a copy the title's notes are timed on (its last line should end at `reference.runtime_ms`) and
`other-cut.srt` a copy of the other cut. Every line of the reference is looked for in the other cut with the fitter
(SPEC 6); runs of lines found at the same shift become the map's ranges. Footage the other cut doesn't have falls
between ranges, so notes there are hidden on that cut. Prints the `editions` entry; with --title it also adds (or
replaces, by name) the entry in that title's title.json, and prints how the title's notes would move.
Subtitles are only read, never stored.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402

DRIFT_MS = 1500  # lines this close to a run's shift belong to the run (releases drift a second or two)
MIN_RUN = 2  # a line found alone at its shift may be a wrong match, not a scene
EDGE_MS = 2000  # a range reaches this far before its first line and after its last


def cut_map(ref: list[dict], other: list[dict]) -> tuple[list[list[int]], dict]:
    """Ranges [from_ms, to_ms, shift_ms] on the reference's clock, and a report."""
    notes = []
    for i, c in enumerate(ref):
        if len(fk.normalize(c["text"])) >= 2:
            notes.append({"id": f"c{i}", "start_ms": c["start_ms"], "duration_ms": 3000, "text": "-",
                          "anchor": {"text": c["text"], "cue_start_ms": c["start_ms"]}})
    # A matched line's fitted time is where the other cut says it, whatever speed the fitter settled on, so the
    # shifts below are real. A copy at another speed (PAL) drifts, and splits into many short ranges.
    fitted, stats = fk.sync({"format": "factrack/0.2", "notes": notes}, other)
    at = {n["id"]: n["start_ms"] for n in fitted["notes"] if n["sync"]["method"] == "anchor"}
    runs: list[list[tuple[int, int, int]]] = []  # (ref start, ref end, shift) of each matched line, in ref order
    for i, c in enumerate(ref):
        k = f"c{i}"
        if k not in at:
            continue
        line = (c["start_ms"], c["end_ms"], at[k] - c["start_ms"])
        if runs and abs(line[2] - statistics.median(x[2] for x in runs[-1][-8:])) <= DRIFT_MS:
            runs[-1].append(line)
        else:
            runs.append([line])
    runs = [r for r in runs if len(r) >= MIN_RUN]
    ranges: list[list[int]] = [[r[0][0], r[-1][1], int(statistics.median(x[2] for x in r))] for r in runs]
    # Lines of the reference the other cut doesn't say: where it lost footage, most likely.
    missing = [(c["start_ms"], c["end_ms"]) for i, c in enumerate(ref)
               if f"c{i}" not in at and len(fk.normalize(c["text"])) >= 2]
    # Between two runs lie lines the other cut doesn't say, or none (a battle, music). The change of shift says how
    # long a stretch the other cut lost there; leave out the stretch of that length that holds the most missing
    # lines (the middle one, when none do), and keep the rest. Before the first run the other cut starts at 0 with
    # nothing lost, and an opening with no missing lines (an overture, logos) is left out from its start.
    if ranges and ranges[0][2] < 0:
        ranges.insert(0, [0, 0, 0])
        opening = True
    else:
        opening = False
    for k, (prev, nxt) in enumerate(zip(ranges, ranges[1:])):
        lo, hi = prev[1], nxt[0]
        if hi <= lo:  # runs whose lines overlap: meet where the next one starts
            prev[1] = hi
            continue
        lost = prev[2] - nxt[2] if abs(prev[2] - nxt[2]) > DRIFT_MS else 0
        if lost <= 0:
            cut_at = (lo + hi) // 2, (lo + hi) // 2
        elif lost >= hi - lo:
            cut_at = min(lo + EDGE_MS, (lo + hi) // 2), max(hi - EDGE_MS, (lo + hi) // 2)
        else:
            inside = [m for m in missing if lo <= m[0] and m[1] <= hi]
            starts = {lo, hi - lost, (lo + hi - lost) // 2}
            starts |= {min(max(lo, m[0] - 500), hi - lost) for m in inside}
            starts |= {min(max(lo, m[1] + 500 - lost), hi - lost) for m in inside}
            mid = lo if opening and k == 0 else (lo + hi - lost) // 2
            x = max(starts, key=lambda x: (sum(x <= m[0] and m[1] <= x + lost for m in inside), -abs(x - mid)))
            cut_at = x, x + lost
        prev[1], nxt[0] = cut_at
    if opening:
        ranges.pop(0)
    elif ranges:
        ranges[0][0] = 0  # the other cut loses nothing before its first line: it starts with the reference
    for r in ranges:
        r[0] = max(0, r[0], -r[2])
    ranges = [r for r in ranges if r[1] > r[0]]
    if ranges:
        ranges[-1][1] = max(ranges[-1][1], ref[-1]["end_ms"] + EDGE_MS)  # to the end of the film
    kept = sum(b - a for a, b, _ in ranges)
    return ranges, {"lines": len(notes), "found": len(at), "ranges": len(ranges), "kept_ms": kept,
                    "speed": stats["speed"],
                    "dropped_lines": len(notes) - sum(len(r) for r in runs)}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("reference")
    ap.add_argument("other")
    ap.add_argument("--edition", required=True, help='the other cut\'s name, e.g. "Theatrical Cut"')
    ap.add_argument("--title", help="a title folder: add the entry to its title.json")
    a = ap.parse_args()
    read = lambda p: fk.parse_srt(Path(p).read_text(encoding="utf-8-sig", errors="replace"))  # noqa: E731
    ref, other = read(a.reference), read(a.other)
    ranges, rep = cut_map(ref, other)
    entry = {"edition": a.edition, "runtime_ms": other[-1]["end_ms"], "map": ranges}
    print(json.dumps(entry))
    print(f"{rep['found']} of {rep['lines']} reference lines found; {rep['ranges']} ranges covering "
          f"{fk.fmt(rep['kept_ms'])[:8]} of the reference", file=sys.stderr)
    if rep["speed"] != 1.0:
        print("warning: the other cut runs at another speed (PAL), so its map drifts: use a copy at the reference's"
              " speed", file=sys.stderr)
    if not a.title:
        return
    p = Path(a.title) / "title.json"
    title = json.loads(p.read_text())
    eds = [e for e in title.get("editions") or [] if e.get("edition") != a.edition] + [entry]
    keys = list(title)
    title["editions"] = eds
    order = keys[: keys.index("reference") + 1] + ["editions"] if "editions" not in keys and "reference" in keys else keys
    title = {k: title[k] for k in dict.fromkeys(order + list(title))}
    p.write_text(json.dumps(title, indent=2, ensure_ascii=False) + "\n")
    notes = [json.loads(f.read_text()) for f in sorted((p.parent / "notes").glob("*.json"))]
    moved, rep2 = fk.to_cut({"reference": title.get("reference"), "editions": eds, "notes": notes}, a.edition)
    print(f"{p}: {rep2['notes']} notes play on the {a.edition}, {len(rep2['hidden'])} hidden: "
          f"{', '.join(rep2['hidden'])}", file=sys.stderr)


if __name__ == "__main__":
    main()
