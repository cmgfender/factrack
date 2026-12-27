#!/usr/bin/env python3
"""Who may vouch for a note (SPEC 3.8): the tiers rest on people checking notes, so CI makes sure a reviewer did.

    python tools/gate.py BASE_REF AUTHOR [APPROVER ...]

A pull request passes when it vouches for nothing new, or when its author or someone who approved it is a reviewer
(.github/factrack-reviewers.json). Vouching for something is any of:

- a note that is `reviewed` and is new, wasn't reviewed before, or changed what a reviewer checked (its words, proof,
  time, length, kind or spoiler flag), and the same for each reviewed translation;
- a change to a title's master (`official`) or its `checks` (timing check or sign-off);
and a sign-off must name its author or an approver, who must be a reviewer.

Adding unchecked notes, or facts, never needs a reviewer: that is how most people contribute.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from factrack_compile import title_dirs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CHECKED_PARTS = ("text", "sources", "start_ms", "duration_ms", "category", "spoiler", "lang", "anchor")


def reviewers(root: Path = ROOT) -> set[str]:
    try:
        got = json.loads((root / ".github" / "factrack-reviewers.json").read_text(encoding="utf-8"))
        return {str(x).lower() for x in got.get("reviewers", [])}
    except (OSError, ValueError, AttributeError):
        return set()


def _load(p: Path):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _titles(tracks: Path) -> dict[str, Path]:
    return {d.relative_to(tracks).as_posix(): d for d in title_dirs(tracks)}


def vouches(base: Path, head: Path) -> tuple[list[str], list[dict]]:
    """(what this change vouches for, in words; every sign-off it adds or changes)."""
    out, signoffs = [], []
    old_t, new_t = _titles(base), _titles(head)
    for rel, d in sorted(new_t.items()):
        od = old_t.get(rel)
        title, old_title = _load(d / "title.json") or {}, (_load(od / "title.json") if od else None) or {}
        if title.get("official") != old_title.get("official", [] if not od else None):
            if title.get("official") or old_title.get("official"):
                out.append(f"{rel}: changes the master")
        if title.get("checks") != old_title.get("checks"):
            nt, ot = title.get("checks") or {}, old_title.get("checks") or {}
            if nt.get("timing") != ot.get("timing"):
                out.append(f"{rel}: changes the timing check")
            for lang, s in (nt.get("signoff") or {}).items():
                if s != (ot.get("signoff") or {}).get(lang):
                    out.append(f"{rel}: signs off the master ({lang})")
                    signoffs.append(s if isinstance(s, dict) else {})
        for p in sorted((d / "notes").glob("*.json")):
            n = _load(p)
            if not isinstance(n, dict):
                continue
            o = _load(od / "notes" / p.name) if od else None
            o = o if isinstance(o, dict) else {}
            if n.get("reviewed") is True and (o.get("reviewed") is not True
                                              or any(n.get(k) != o.get(k) for k in CHECKED_PARTS)):
                out.append(f"{rel}: vouches for note {n.get('id')}")
            for lang, tr in (n.get("translations") or {}).items():
                was = (o.get("translations") or {}).get(lang) if isinstance(o.get("translations"), dict) else None
                was = was if isinstance(was, dict) else {}
                if isinstance(tr, dict) and tr.get("reviewed") is True and (
                        was.get("reviewed") is not True or tr.get("text") != was.get("text")):
                    out.append(f"{rel}: vouches for the {lang} words of note {n.get('id')}")
    return out, signoffs


def decide(found: list[str], signoffs: list[dict], author: str, approvers: list[str], allowed: set[str]) -> list[str]:
    """Problems; empty when the pull request may merge."""
    author = author.lower()
    approvers = [a.lower() for a in approvers if a.lower() != author]  # nobody approves their own work
    vouchers = ({author} | set(approvers)) & allowed
    problems = []
    if found and not vouchers:
        problems.append("This pull request vouches for notes or a master (below), so a reviewer must approve it: "
                        + ", ".join(sorted(allowed) or ["(no reviewers listed)"]) + ".")
    for s in signoffs:
        by = str(s.get("by") or "").lower()
        if by not in allowed:
            problems.append(f"A sign-off names {s.get('by')!r}, who isn't a reviewer.")
        elif by not in {author} | set(approvers):
            problems.append(f"A sign-off names {s.get('by')!r}, who neither opened nor approved this pull request.")
    return problems


def main(argv: list[str]) -> int:
    if len(argv) < 2:
        print(__doc__)
        return 2
    base, author, approvers = argv[0], argv[1], argv[2:]
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        got = subprocess.run(["git", "-C", str(ROOT), "archive", base, "tracks"], capture_output=True)
        if got.returncode == 0:
            subprocess.run(["tar", "-x", "-C", str(tmp)], input=got.stdout, check=True)
        found, signoffs = vouches(tmp / "tracks", ROOT / "tracks")
    problems = decide(found, signoffs, author, approvers, reviewers())
    for p in problems:
        print(f"  ✗ {p}")
    if found:
        print(f"Vouches for {len(found)} thing(s):")
        for f in found[:200]:
            print(f"  - {f}")
    if not problems:
        print("  ✓ Nothing here needs a reviewer." if not found else "  ✓ A reviewer opened or approved it.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
