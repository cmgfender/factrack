#!/usr/bin/env python3
"""A reviewer's sign-off on a title's master, one of Platinum's conditions (SPEC 3.8).

    python tools/signoff.py tracks/movies/tt0111161 --by YOUR_GITHUB_LOGIN [--lang en]

Sign off only after watching the title through with its master on (Heavy), and finding every note worth showing at
its moment: not filler, not a repeat, not mistimed. The sign-off records a fingerprint of the master as it is now,
so any later change to a master note (its words, time, length or rank) undoes it until someone signs off again.
CI accepts a sign-off only from a reviewer listed in .github/factrack-reviewers.json (tools/gate.py).
"""

from __future__ import annotations

import argparse
import datetime
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from factrack_compile import load_bundle, published  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402


def sign(d: Path, by: str, lang: str = "en", today: str | None = None, offline: bool = False) -> dict:
    tpath = d / "title.json"
    title = json.loads(tpath.read_text(encoding="utf-8"))
    # What viewers get: the master as published (SPEC 3.9), with the community's current votes.
    parts = d.resolve().parts
    ratings = None
    if "tracks" in parts and not offline:
        rel = "/".join(parts[len(parts) - parts[::-1].index("tracks"):])
        try:
            ratings = fk._get_json(f"{fk.DIST}/{rel}/ratings.json")
        except (OSError, ValueError):
            ratings = None
    bundle = published(load_bundle(d), ratings if isinstance(ratings, dict) else None)
    if not fk._master_ids(bundle):
        raise SystemExit("  ✗ This title has no master (official) to sign off on yet.")
    checks = title.setdefault("checks", {})
    checks.setdefault("signoff", {})[lang] = {
        "by": by, "checked": today or datetime.date.today().isoformat(), "notes": fk.master_fingerprint(bundle, lang)}
    tpath.write_text(json.dumps(title, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return checks["signoff"][lang]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("title_dir", type=Path)
    ap.add_argument("--by", required=True, help="your GitHub login")
    ap.add_argument("--lang", default="en")
    a = ap.parse_args(argv)
    s = sign(a.title_dir, a.by, a.lang)
    q = fk.quality(published(load_bundle(a.title_dir)), a.lang)
    print(f"  ✓ Signed off by {s['by']} ({s['notes']}). Tier now, without votes: {fk.TIER_NAMES.get(q['tier'], 'none')}.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
