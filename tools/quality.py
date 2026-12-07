#!/usr/bin/env python3
"""Quality tiers (SPEC 3.8): Bronze, Silver, Gold and Platinum for each title, in each language.

    python tools/quality.py OUT_DIR                 # after build.py and ratings.py: OUT_DIR/{path}/quality.json,
                                                    # and each title's "quality" in OUT_DIR/index.json
    python tools/quality.py --report [PATH ...]     # each title's tier and what it needs next (all titles if none)
    python tools/quality.py --diff BASE [PATH ...]  # how a change moves tiers, against git ref BASE (CI posts it)

The rule itself is factrack_client.quality, in the Python library, with its test vectors (tests/vectors/quality.json):
this file only feeds it this repository's titles and votes, and writes the results.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from factrack_compile import languages, load_bundle, published  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TRACKS = ROOT / "tracks"


def _ms(ms) -> str:
    s = int(ms) // 1000
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def explain(need: dict) -> str:
    """One line a contributor can act on."""
    n = need.get("need")
    if n == "notes":
        return "no notes in this language yet"
    if n == "coverage":
        what = "checked facts" + (" that aren't spoilers" if need.get("spoilers") is False else "")
        line = (f"{what} in {need['have']:.0%} of its {need['window_ms'] // 60000}-minute stretches; "
                f"needs {need['want']:.0%}")
        if need.get("gap"):
            line += f" (the longest stretch without one is {_ms(need['gap'][0])} to {_ms(need['gap'][1])})"
        return line
    if n == "runtime":
        return "no reference running time (reference.runtime_ms)"
    if n == "master":
        return "no ranked master (official) yet"
    if n == "master-coverage":
        return f"the master has facts in {need['have']:.0%} of 5-minute stretches; needs {need['want']:.0%}"
    if n == "gap":
        return (f"no fact from {_ms(need['from_ms'])} to {_ms(need['to_ms'])}"
                + (" with spoilers hidden" if need.get("spoilers") is False else "")
                + f"; at most {need['longest_ms'] // 60000} minutes")
    if n == "proof":
        words = {"weak-source": "links a copy of another site", "not-permanent": "Wikipedia link isn't permanent",
                 "unproven-number": "states a number its quote doesn't"}
        return "master notes need better proof: " + "; ".join(
            f"{i} ({', '.join(words[w] for w in ws)})" for i, ws in list(need["notes"].items())[:8]) + (
            f" and {len(need['notes']) - 8} more" if len(need["notes"]) > 8 else "")
    if n == "repeats":
        return "the master says the same fact twice: " + ", ".join(f"{a} / {b}" for a, b in need["notes"][:8])
    if n == "check":
        return f"{len(need['notes'])} notes not checked by a person yet"
    if n == "facts":
        return f"{need['have']} checked facts; needs {need['want']}"
    if n == "timing":
        return f"timing not confirmed against subtitles for {len(need['notes'])} notes (tools/check_timing.py)"
    if n == "timing-runtime":
        return "the subtitles checked don't match the reference running time"
    if n == "signoff":
        return "no reviewer has watched the master through since it changed (tools/signoff.py)"
    if n == "voted-down":
        return "notes voted down: " + ", ".join(need["notes"])
    if n == "people":
        return f"{need['have']} people have rated it; needs {need['want']}"
    if n == "liked":
        return f"{need['have']:.0%} of people liked it; needs {need['want']:.0%}"
    return n or "?"


def grade(d: Path, ratings: dict | None = None) -> dict:
    """{lang: {"tier", "next"}} for a title folder."""
    bundle = published(load_bundle(d), ratings)  # graded as published: the ranked master (SPEC 3.9)
    return {lang: fk.quality(bundle, lang, ratings) for lang in languages(bundle)}


def _ratings(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write(out: Path, root: Path = TRACKS) -> int:
    """quality.json next to each published title, and the tiers in index.json. Returns titles graded."""
    index_path = out / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    for entry in index.get("titles", []):
        d = root / entry["path"]
        if not (d / "title.json").exists():
            continue
        q = grade(d, _ratings(out / entry["path"] / "ratings.json"))
        (out / entry["path"] / "quality.json").write_text(
            json.dumps(q, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tiers = {lang: r["tier"] for lang, r in q.items() if r["tier"]}
        if tiers:
            entry["quality"] = tiers
        else:
            entry.pop("quality", None)
    index_path.write_text(json.dumps(index, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(index.get("titles", []))


def _dirs(paths: list[str], root: Path = TRACKS) -> list[Path]:
    if not paths:
        return sorted(p.parent for p in root.rglob("title.json"))
    out = []
    for p in paths:
        p = Path(p)
        p = p if p.is_absolute() or p.parts[:1] == ("tracks",) else Path("tracks") / p
        p = ROOT / p if not p.is_absolute() else p
        out += [p] if (p / "title.json").exists() else sorted(x.parent for x in p.rglob("title.json"))
    return out


def _live_ratings(rel: str) -> dict | None:
    try:
        return fk._get_json(f"{fk.DIST}/{rel}/ratings.json")
    except (OSError, ValueError):
        return None


def report(paths: list[str]) -> str:
    lines = []
    for d in _dirs(paths):
        rel = d.relative_to(TRACKS).as_posix()
        title = json.loads((d / "title.json").read_text(encoding="utf-8")).get("title", rel)
        for lang, r in grade(d, _live_ratings(rel)).items():
            tier = fk.TIER_NAMES.get(r["tier"], "No tier")
            lines.append(f"{title} ({rel}, {lang}): {tier}")
            for need in r["next"]:
                lines.append(f"  - {explain(need)}")
    return "\n".join(lines)


def diff(base: str, paths: list[str]) -> str:
    """Markdown: each title whose tier this change moves, and what its next tier needs now."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        archive = subprocess.run(["git", "-C", str(ROOT), "archive", base, "tracks"], capture_output=True)
        if archive.returncode == 0:
            subprocess.run(["tar", "-x", "-C", str(tmp)], input=archive.stdout, check=True)
        rows = []
        for d in _dirs(paths):
            rel = d.relative_to(TRACKS).as_posix()
            ratings = _live_ratings(rel)
            now = grade(d, ratings)
            old_d = tmp / "tracks" / rel
            was = grade(old_d, ratings) if (old_d / "title.json").exists() and (old_d / "notes").exists() else {}
            title = json.loads((d / "title.json").read_text(encoding="utf-8")).get("title", rel)
            for lang in sorted(set(now) | set(was)):
                a = (was.get(lang) or {}).get("tier")
                b = (now.get(lang) or {}).get("tier")
                name = lambda t: fk.TIER_NAMES.get(t, "no tier")  # noqa: E731
                move = f"{name(a)} → **{name(b)}**" if a != b else f"stays {name(b)}"
                nxt = "; ".join(explain(x) for x in (now.get(lang) or {}).get("next", [])[:3])
                rows.append(f"| {title} | {lang} | {move} | {nxt or 'nothing: top tier'} |")
    if not rows:
        return ""
    return ("### Quality tiers\n\n| Title | Language | Tier | For the next tier |\n| --- | --- | --- | --- |\n"
            + "\n".join(rows) + "\n")


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 2
    if argv[0] == "--report":
        print(report(argv[1:]))
        return 0
    if argv[0] == "--diff":
        if len(argv) < 2:
            print(__doc__)
            return 2
        print(diff(argv[1], argv[2:]))
        return 0
    n = write(Path(argv[0]))
    print(f"Graded {n} titles into {argv[0]}/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
