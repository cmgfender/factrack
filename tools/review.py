#!/usr/bin/env python3
"""Review a title's notes against their proof, one at a time.

    python tools/review.py tracks/movies/tt0111161            # notes not reviewed yet
    python tools/review.py tracks/movies/tt0111161 --all      # every note

For each note it shows the text, the line it's attached to, the proof quote and link. Open the link, find the
quote, and answer: y = the quote supports everything the note says (marks it reviewed), n = skip, q = stop.
Optionally paste a permanent link (Wikipedia: "Permanent link" in the Tools menu) to pin the proof.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    d, show_all = Path(argv[0]), "--all" in argv
    files = sorted((d / "notes").glob("*.json"))
    todo = [p for p in files if show_all or not json.loads(p.read_text(encoding="utf-8")).get("reviewed")]
    print(f"{len(todo)} of {len(files)} notes to review.\n")
    done = 0
    for p in todo:
        n = json.loads(p.read_text(encoding="utf-8"))
        ms = n["start_ms"] // 1000
        print(f"── {n['id']}  at {ms // 3600}:{ms // 60 % 60:02}:{ms % 60:02}")
        print(f"   Note:   {n['text']}")
        print(f"   Line:   “{n['anchor']['text']}”")
        for s in n["sources"]:
            print(f"   Proof:  “{s['quote']}”")
            print(f"           {s['name']}  {s['url']}")
        ans = input("   Supported? [y/n/q] ").strip().lower()
        if ans == "q":
            break
        if ans != "y":
            continue
        link = input("   Permanent link (Enter to keep the one above): ").strip()
        if link:
            n["sources"][0]["url"] = link
        n["reviewed"] = True
        p.write_text(json.dumps(n, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        done += 1
    print(f"\nMarked {done} reviewed. Run python tools/validate.py {d} before committing.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
