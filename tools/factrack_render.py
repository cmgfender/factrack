"""Reference Factrack -> SRT converter (spec section "Rendering as subtitles").

Standard library only, so it can be copied into any project. The same input always gives
byte-identical output; the test vectors in the factrack repo pin that down.
"""

from __future__ import annotations

import re

DEFAULT_PREFIX = "ⓘ "  # "ⓘ "
LINE_WIDTH = 42
LINES_PER_PAGE = 2


def fmt(ms: int) -> str:
    ms = max(0, int(ms))
    h, rem = divmod(ms, 3_600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def wrap(text: str, width: int = LINE_WIDTH) -> list[str]:
    """Greedy word wrap. A single word longer than the width gets a line of its own."""
    lines: list[str] = []
    line = ""
    for word in text.split(" "):
        if not line:
            line = word
        elif len(line) + 1 + len(word) <= width:
            line += " " + word
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def pages(text: str) -> list[list[str]]:
    """Split wrapped lines into on-screen pages of at most two lines."""
    lines = wrap(text)
    return [lines[i : i + LINES_PER_PAGE] for i in range(0, len(lines), LINES_PER_PAGE)] or [[""]]


def split_duration(start: int, duration: int, page_list: list[list[str]]) -> list[tuple[int, int]]:
    """Share the note's time between its pages in proportion to their characters.

    Page boundaries are rounded down to whole milliseconds; the last page always ends exactly
    at start + duration.
    """
    sizes = [sum(len(l) for l in p) for p in page_list]
    total = sum(sizes) or 1
    spans, acc = [], 0
    for i, size in enumerate(sizes):
        s = start + (duration * acc) // total
        acc += size
        e = start + duration if i == len(sizes) - 1 else start + (duration * acc) // total
        spans.append((s, e))
    return spans


def to_srt(track: dict, prefix: str = DEFAULT_PREFIX, position_top: bool = False) -> str:
    notes = sorted(track.get("notes", []), key=lambda n: (n["start_ms"], n["id"]))
    out: list[str] = []
    n_cue = 0
    for note in notes:
        text = clean(prefix + clean(note["text"])) if prefix.strip() else clean(note["text"])
        pl = pages(text)
        for (s, e), page in zip(split_duration(note["start_ms"], note["duration_ms"], pl), pl):
            n_cue += 1
            body = "\n".join(page)
            if position_top:
                body = "{\\an8}" + body
            out.append(f"{n_cue}\n{fmt(s)} --> {fmt(e)}\n{body}\n")
    return "\n".join(out)
