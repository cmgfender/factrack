#!/usr/bin/env python3
"""Review a title's notes against their proof, and rank the best into the official master.

    python tools/review.py tracks/movies/tt0111161            # check the notes not reviewed yet
    python tools/review.py tracks/movies/tt0111161 --all      # check every note
    python tools/review.py tracks/movies/tt0111161 --rank     # choose the official master, best first

Review: for each note it shows the text, the line it's attached to, the proof quote and link. Open the link, find
the quote, and answer: y = the quote supports everything the note says (marks it reviewed), n = skip, q = stop.
Optionally paste a permanent link (Wikipedia: "Permanent link" in the Tools menu) to pin the proof.

Each note shows what tools/score.py found: ✗ a number or date its proof doesn't contain (fix it, or answer n),
? something worth checking. Notes come most promising first.

Rank: lists the reviewed notes, numbered, with the current master first, then a suggested master (your order kept,
new notes slotted in by score, flagged notes left out). Type the numbers of the notes for the master, best first
(e.g. 4 1 7), or s to take the suggestion. Light, Medium and Heavy all take notes from the top of this list, spaced
out, so put the most surprising, scene-specific notes first. --order id1,id2,... sets it without asking.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import score as scorer  # noqa: E402
import validate  # noqa: E402


def _at(ms: int) -> str:
    s = ms // 1000
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}"


def _load(p: Path) -> dict | None:
    try:
        n = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        print(f"  ✗ {p.name} isn't readable JSON. Run python tools/validate.py to see what's wrong.")
        return None
    return n if isinstance(n, dict) else None


def _title_dir(arg: str) -> Path | None:
    d = Path(arg)
    if d.name == "notes":
        d = d.parent
    if not (d / "title.json").is_file():
        print(f"  ✗ {arg} isn't a title folder. Give the folder that holds title.json, "
              "e.g. tracks/movies/tt0111161 or tracks/tv/tt0903747/s01e02.")
        return None
    return d


def review(d: Path, show_all: bool) -> int:
    files = sorted((d / "notes").glob("*.json")) + sorted((d / "facts").glob("*.json"))  # facts: proof only, no time yet
    notes = [(p, n) for p in files if (n := _load(p)) is not None]
    todo = [(p, n) for p, n in notes if show_all or n.get("reviewed") is not True]
    try:
        a = scorer.analyse(d)
    except Exception:  # the hints are a help; review works without them
        a = None
    if a:
        first = {i: k for k, i in enumerate(a["queue"])}
        todo.sort(key=lambda pn: first.get(pn[1].get("id"), len(first)))
    print(f"{len(todo)} of {len(files)} notes to review.\n")
    done = 0
    for p, n in todo:
        if p.parent.name == "facts":
            print(f"── {n.get('id')}  (no time yet: checking the proof now is still worth it)")
            print(f"   Fact:   {n.get('text')}")
        else:
            print(f"── {n.get('id')}  at {_at(int(n.get('start_ms') or 0))}")
            print(f"   Note:   {n.get('text')}")
            print(f"   Line:   “{(n.get('anchor') or {}).get('text', '')}”")
        for s in n.get("sources") or []:
            print(f"   Proof:  “{s.get('quote')}”")
            print(f"           {s.get('name')}  {s.get('url')}")
        i = n.get("id")
        if a and i in a["fix"]:
            for f in a["fix"][i]:
                print(f"   ✗ {f}. Fix the note or its quote first, or answer n.")
            for f in a["check"][i]:
                print(f"   ? {f}")
        if validate.only_trivia_sites(n.get("sources")):
            print(f"   ✗ Can't be reviewed: {validate.TRIVIA_PROOF}.\n")
            continue
        ans = input("   Supported? [y/n/q] ").strip().lower()
        if ans == "q":
            break
        if ans != "y":
            continue
        link = input("   Permanent link (Enter to keep the one above): ").strip()
        if link and n.get("sources"):
            n["sources"][0]["url"] = link
        n["reviewed"] = True
        p.write_text(json.dumps(n, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        done += 1
    print(f"\nMarked {done} reviewed.")
    if done:
        print(f"Next: python tools/review.py {d} --rank   to put the best into the official master.")
    print(f"Then: python tools/validate.py {d}   before committing.")
    return 0


def rank(d: Path, order: str | None) -> int:
    tpath = d / "title.json"
    title = _load(tpath)
    if title is None:
        return 1
    notes = {n["id"]: n for p in sorted((d / "notes").glob("*.json"))
             if (n := _load(p)) is not None and isinstance(n.get("id"), str)}
    reviewed = {i: n for i, n in notes.items() if n.get("reviewed") is True}
    current = [i for i in title.get("official") or [] if i in reviewed]
    rest = sorted((i for i in reviewed if i not in current), key=lambda i: (reviewed[i].get("start_ms") or 0, i))
    listed = current + rest
    if not listed:
        print("No reviewed notes yet. Review some first: python tools/review.py " + str(d))
        return 1
    if order is not None:
        chosen = [x.strip() for x in order.split(",") if x.strip()]
        unknown = [x for x in chosen if x not in reviewed]
        if unknown:
            print("  ✗ Not reviewed notes of this title: " + ", ".join(unknown))
            return 1
    else:
        print(f"Reviewed notes ({len(current)} in the master now, marked ★):\n")
        for k, i in enumerate(listed, 1):
            n = reviewed[i]
            print(f"{k:>3}. {'★' if i in current else ' '} {_at(int(n.get('start_ms') or 0))}  {n.get('text')}")
        try:
            a = scorer.analyse(d, scorer.load_votes(d, "community"))  # with the community's 👍/👎, when online
        except Exception:
            a = None
        suggested = a["suggested"] if a else []
        if a and suggested != current:
            print("\nSuggested (your order kept, new notes slotted in by score, flagged notes left out):")
            print("   " + " ".join(str(listed.index(i) + 1) for i in suggested if i in listed))
            for i in a["dropped"]:
                print(f"   leaves out {i}: " + "; ".join(a["fix"][i] + a["check"][i]))
            counts = ", ".join(f"{lv.capitalize()} {len(ids)}" for lv, ids in a["preview"].items())
            print(f"   viewers would see {counts} notes")
        for i, above in (a or {}).get("move_up", []):
            v, w = a["votes"][i], a["votes"].get(above) or {"up": 0, "down": 0}
            print(f"   The community suggests moving {i} (👍{v['up']} 👎{v['down']}) above {above} "
                  f"(👍{w['up']} 👎{w['down']})")
        print("\nType the numbers for the master, best first (e.g. 4 1 7)" +
              (", or s to take the suggestion" if a and suggested != current else "") + ". Enter keeps it as it is.")
        while True:
            raw = input("Master: ").strip()
            if raw.lower() == "s" and a and suggested != current:
                chosen = list(suggested)
                break
            ans = raw.replace(",", " ").split()
            if not ans:
                print("Unchanged.")
                return 0
            if all(a.isdigit() and 1 <= int(a) <= len(listed) for a in ans):
                chosen = [listed[int(a) - 1] for a in ans]
                break
            print(f"Use numbers from 1 to {len(listed)}, separated by spaces.")
    chosen = list(dict.fromkeys(chosen))  # each note once
    title["official"] = chosen
    tpath.write_text(json.dumps(title, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Saved the master: {len(chosen)} notes. Run python tools/validate.py {d} before committing.")
    return 0


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("title_dir", help="the title's folder, e.g. tracks/movies/tt0111161")
    ap.add_argument("--all", action="store_true", help="review every note, not just the ones not reviewed yet")
    ap.add_argument("--rank", action="store_true", help="choose the official master instead of reviewing")
    ap.add_argument("--order", help="with --rank: the master as note ids, best first, e.g. hammer,poster,bird")
    a = ap.parse_args(argv)
    d = _title_dir(a.title_dir)
    if d is None:
        return 1
    if a.rank or a.order is not None:
        return rank(d, a.order)
    return review(d, a.all)


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (KeyboardInterrupt, EOFError):
        print("\nStopped. Notes you already answered are saved.")
        sys.exit(130)
