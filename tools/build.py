#!/usr/bin/env python3
"""Build the files apps download. Usage: python tools/build.py [out_dir=dist]

For every title folder under tracks/ it writes, at the same relative path under the output folder:

    bundle.json                        the title, its ranked master (SPEC 3.9) and every note (for apps that offer choices)
    {set}-{level}.{lang}.json          ready to play (for apps that just want the master)

and one dist/index.json listing every title, plus dist/highlights.json (SPEC 9.4): for each title and language, how
many of its master's notes are of each category and its first spoiler-free ones, so an app can let people find
titles by their facts without downloading every bundle. Facts waiting for a time (facts/) are never in either; the index
only counts them. A title with no notes yet isn't published. CI runs this on every push to main and publishes the result
to the `dist` branch.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from factrack_compile import LEVELS, SETS, compile_track, languages, load_bundle, published, ranked, read_ratings, title_dirs  # noqa: E402


def write(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


HIGHLIGHTS_TOP = 3


def text_in(note: dict, lang: str) -> str | None:
    """The note's words in `lang`: its own, or a translation; None when it has neither."""
    if note.get("lang") == lang:
        return note.get("text")
    t = (note.get("translations") or {}).get(lang)
    return t.get("text") if t else None


def highlights(bundle: dict) -> dict:
    """SPEC 9.4 for one published bundle: language -> {"kinds", "top"} from its ranked master, or, for a title
    nobody has ranked yet, from all its notes in the order the official set then plays them (SPEC 5)."""
    master = ranked(bundle, "official") or ranked(bundle, "all")
    out = {}
    for lang in languages(bundle):
        usable = [n for n in master if text_in(n, lang)]
        if not usable:
            continue
        kinds: dict[str, int] = {}
        for n in usable:
            c = n.get("category") or "other"
            kinds[c] = kinds.get(c, 0) + 1
        top = []
        for n in usable:
            if n.get("spoiler"):
                continue
            src = (n.get("sources") or [{}])[0]
            top.append({"id": n["id"], "text": text_in(n, lang), "category": n.get("category") or "other",
                        "start_ms": n["start_ms"], "source": src.get("name", "")})
            if len(top) == HIGHLIGHTS_TOP:
                break
        out[lang] = {"kinds": dict(sorted(kinds.items())), "top": top}
    return out


def rev(bundle: dict) -> str:
    """Changes with anything an app shows from a bundle (SPEC 3.6): the counts alone say nothing about a corrected fact,
    a better time or a new order. Not with `checks`, which only record what the maintainers did."""
    shown = {k: v for k, v in bundle.items() if k != "checks"}
    return hashlib.sha256(json.dumps(shown, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:12]


def build(src: Path, out: Path) -> dict:
    index = {"format": "factrack-index/0.2", "titles": []}
    found = {"format": "factrack-highlights/0.2", "titles": {}}
    about = src.parent / "repository.json"  # who publishes these notes, and where new ones go (SPEC 3.6)
    if about.exists():
        index["repository"] = json.loads(about.read_text(encoding="utf-8"))
    for d in title_dirs(src):
        rel = d.relative_to(src).as_posix()
        bundle = load_bundle(d)
        if not bundle["notes"]:  # only facts waiting for a time (SPEC 3.7): nothing an app can show yet
            continue
        # The published master is ranked (SPEC 3.9): proof, then the votes already in the output folder, then the
        # maintainers' order. Run again after tools/ratings.py read to rank with the new counts.
        bundle = published(bundle, read_ratings(out / rel / "ratings.json"))
        write(out / rel / "bundle.json", bundle)
        counts = {}
        for lang in languages(bundle):
            for which in SETS:
                for level in LEVELS:
                    t = compile_track(bundle, which, level, lang)
                    write(out / rel / f"{which}-{level}.{lang}.json", t)
                    counts[f"{which}-{level}.{lang}"] = len(t["notes"])
        index["titles"].append({"path": rel, "title": bundle["title"], "ids": bundle["ids"],
                                "episode": bundle.get("episode"), "languages": languages(bundle),
                                "notes": len(bundle["notes"]), "official": len(bundle["official"]),
                                "counts": counts, "rev": rev(bundle)})
        h = highlights(bundle)
        if h:
            found["titles"][rel] = h
        facts = len(list((d / "facts").glob("*.json")))
        if facts:
            index["titles"][-1]["facts"] = facts
    write(out / "index.json", index)
    write(out / "highlights.json", found)
    return index


if __name__ == "__main__":
    if len(sys.argv) > 2 or (len(sys.argv) == 2 and sys.argv[1].startswith("-")):
        sys.exit(__doc__)  # e.g. --help: say how to use it, rather than build into a folder called "--help"
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "dist")
    idx = build(Path(__file__).resolve().parent.parent / "tracks", out)  # this repository's notes, from any folder
    print(f"Built {len(idx['titles'])} titles into {out}/")
