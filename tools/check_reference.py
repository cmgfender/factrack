#!/usr/bin/env python3
"""Check a title's reference release against other releases before publishing it.

    python tools/check_reference.py tracks/tv/tt1610527/s04e07 ref.srt bluray.srt webdl.srt dvd.srt

The first subtitle file is the reference release the notes were timed on (title.json reference.release); give at
least three others, ideally from different sources (BluRay, WEB-DL, DVD, the most-downloaded file). For each it
matches lines that occur once in both files and prints the median offset (other minus reference) and how it moves
through the title. Notes play at the reference's times on a copy without subtitles, so the reference should agree
with most releases. The check fails (exit 1) when:

- the releases that agree with each other most (within 0.7 s) sit more than 0.7 s from the reference; or
- reference.release looks like a TV recording (HDTV, PDTV, DSR, TVRip...), whose ad breaks are often cut short so the
  timing drifts at every break; or it is an unnamed ".eng" file that doesn't say what it was timed to.

Subtitle files are only read, never stored.
"""

from __future__ import annotations

import json
import re
import statistics
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402

AGREE_MS = 700  # releases this close count as the same timing; a reference further from the majority fails
MIN_WORDS = 3  # shorter lines repeat too often to pair reliably
MIN_PAIRS = 20  # fewer shared lines than this says nothing about the offset
MIN_OTHERS = 3
SAME_MS = 50  # two files whose lines are this close everywhere are the same release

TV_RECORDING = re.compile(r"(?i)(?<![a-z])(a?hdtv(rip)?|pdtv|sdtv|dsr(ip)?|tvrip|satrip|dvbrip)(?![a-z])"
                          r"|(?<![A-Za-z])TV(?![A-Za-z])")
SOURCE = re.compile(r"(?i)(?<![a-z])(blu-?ray|bdrip|brrip|bd|remux|web-?dl|web-?rip|web|dvd(rip)?|amzn|nf|atvp|hmax|"
                    r"dsnp|hulu|itunes|uhd|hdtv|pdtv|dsr)(?![a-z])")
UNNAMED = re.compile(r"(?i)[ ._-](eng|en|english)$")


def release_problems(release: str) -> list[str]:
    """Why this reference.release can't be trusted as a timing source, in plain English (empty when it's fine)."""
    out = []
    if TV_RECORDING.search(release):
        out.append(f'"{release}" looks like a TV recording: its ad breaks are often cut short, so the timing drifts '
                   "at every break. Time the notes on a BluRay, WEB-DL or DVD release instead.")
    elif UNNAMED.search(release) and not SOURCE.search(release):
        out.append(f'"{release}" doesn\'t say what video it was timed to. Use a release named for its source '
                   "(BluRay, WEB-DL, DVD).")
    return out


def _key(text: str) -> str:
    return " ".join(fk.normalize(text))


def _lines(cues: list[dict]) -> dict[str, int]:
    """Each line said exactly once, by its normalized words, with its start time. A cue's lines count separately
    too ("- Go! - Again." is two lines), so files that split dialogue differently still pair up."""
    seen: dict[str, list[int]] = {}
    for c in cues:
        keys = {_key(c["text"])} | {_key(re.sub(r"^\s*-\s*", "", ln)) for ln in c.get("lines") or []}
        for k in keys:
            if len(k.split()) >= MIN_WORDS:
                seen.setdefault(k, []).append(c["start_ms"])
    return {k: v[0] for k, v in seen.items() if len(v) == 1}


def offsets(ref: list[dict], other: list[dict]) -> list[tuple[int, int]]:
    """(reference time, other minus reference) for every line both files say exactly once."""
    a, b = _lines(ref), _lines(other)
    return sorted((a[k], b[k] - a[k]) for k in a.keys() & b.keys())


def summary(pairs: list[tuple[int, int]], parts: int = 4) -> dict | None:
    if len(pairs) < MIN_PAIRS:
        return None
    offs = [o for _, o in pairs]
    q = statistics.quantiles(offs, n=4)
    end = pairs[-1][0] + 1
    by_part = []
    for i in range(parts):
        seg = [o for t, o in pairs if i * end / parts <= t < (i + 1) * end / parts]
        by_part.append(int(statistics.median(seg)) if seg else None)
    return {"pairs": len(pairs), "median_ms": int(statistics.median(offs)), "iqr_ms": [int(q[0]), int(q[2])],
            "by_part_ms": by_part}


def majority(medians: list[int]) -> list[int]:
    """The largest set of medians within AGREE_MS of one another (ties: the one nearest the reference)."""
    best: list[int] = []
    for m in medians:
        group = [x for x in medians if m <= x <= m + AGREE_MS]
        center = statistics.median(group)
        if len(group) > len(best) or (len(group) == len(best) and abs(center) < abs(statistics.median(best))):
            best = group
    return best


def same_timing(a: list[dict], b: list[dict]) -> bool:
    """Two files timed identically (one copied from the other, or the same file twice): they are one release."""
    r = summary(offsets(a, b))
    return r is not None and abs(r["median_ms"]) <= SAME_MS and r["iqr_ms"][1] - r["iqr_ms"][0] <= SAME_MS


def check(title: dict, ref_text: str, others: dict[str, str]) -> dict:
    """The report for a title's reference subtitles against the others ({name: subtitle text})."""
    ref = fk.parse_srt(ref_text, 0)
    parsed = {name: fk.parse_srt(text, 0) for name, text in others.items()}
    rows = {name: summary(offsets(ref, cues)) for name, cues in parsed.items()}
    # A release given twice (or a copy of another file) is counted once when finding the majority.
    distinct: list[str] = []
    for name, cues in parsed.items():
        if rows[name] is None:
            continue
        twin = next((d for d in distinct if same_timing(parsed[d], cues)), None)
        if twin is None:
            distinct.append(name)
        else:
            rows[name]["same_as"] = twin
    medians = [rows[d]["median_ms"] for d in distinct]
    usable = sum(1 for r in rows.values() if r)
    problems = release_problems(str((title.get("reference") or {}).get("release") or ""))
    group = majority(medians) if medians else []
    shift = int(statistics.median(group)) if group else None
    if usable < MIN_OTHERS:
        problems.append(f"Only {usable} other subtitle file(s) share enough lines with the reference; "
                        f"give at least {MIN_OTHERS}.")
    elif len(group) >= 2 and abs(shift) > AGREE_MS:
        way = "early" if shift > 0 else "late"
        problems.append(f"{len(group)} of {len(medians)} different releases agree with each other but not with the reference: "
                        f"notes would show about {abs(shift) / 1000:.1f} s {way} on them. Re-time the notes to one "
                        "of those releases.")
    return {"releases": rows, "majority_ms": shift, "problems": problems}


def _read(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def main(argv: list[str]) -> int:
    if len(argv) < 3:
        print(__doc__.strip().split("\n\n")[1])
        return 2
    folder, ref, *others = (Path(a) for a in argv)
    title = json.loads((folder / "title.json").read_text(encoding="utf-8"))
    print(f"Reference: {(title.get('reference') or {}).get('release', '(none)')}")
    report = check(title, _read(ref), {p.name: _read(p) for p in others})
    for name, r in report["releases"].items():
        if r is None:
            print(f"  {name}: too few lines in common to compare")
            continue
        parts = " ".join("-" if p is None else f"{p / 1000:+.1f}" for p in r["by_part_ms"])
        print(f"  {name}: {r['median_ms'] / 1000:+.2f} s (middle half {r['iqr_ms'][0] / 1000:+.1f} to "
              f"{r['iqr_ms'][1] / 1000:+.1f}; by quarter {parts}; {r['pairs']} lines)"
              + (f", same timing as {r['same_as']}" if r.get("same_as") else ""))
    for p in report["problems"]:
        print(f"! {p}")
    if not report["problems"]:
        print("The reference agrees with most releases.")
    return 1 if report["problems"] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
