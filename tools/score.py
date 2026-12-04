#!/usr/bin/env python3
"""A first-pass score for a title's notes: what to review first, where new notes fit in the master, and what to fix.

    python tools/score.py tracks/movies/tt0111161             # the report: flags, review queue, suggested master
    python tools/score.py tracks/movies/tt0111161 --new a,b    # the same, pointing out notes a and b (the bot uses it)
    python tools/score.py --all                               # flags for every title (what CI prints)

Nothing here is a rule of the format: SPEC.md leaves ranking to each repository's maintainers, and this only
suggests. A score is never stored in a note.

**Flags** come first, because a note must be accurate before it is ranked:

- *Not in the proof*: a number, date or name in the note that no proof quote contains. Either the quote needs to
  cover it, or the note shouldn't say it. A note with this flag is left out of the suggested master.
- *Likely repeat*: says the same fact as another note of this title (the bot's same-fact rule). Only the
  better-scored one is suggested.
- *Crowded*: more than CROWD_MAX notes start within CROWD_MS of each other. Light, Medium and Heavy space notes out
  on their own, so this costs viewers nothing, but each extra note there is review work that may never be shown.
- *Weak source*: a copy of another site (a Wikipedia mirror, a fan wiki) rather than the source itself.
- *Not a permanent link*: a Wikipedia link that isn't an `oldid=` permanent link (SPEC 3.4).

**The score** (0 to 100) only orders notes that passed review. It can't tell how surprising a fact is; that stays
the maintainer's call, so the suggestion keeps the current master's order and only slots new notes in.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from factrack_compile import LEVELS, compile_track, load_bundle  # noqa: E402
from issue_to_note import NEAR_MS, _words, same_fact  # noqa: E402

CROWD_MS = 2 * 60_000
CROWD_MAX = 6
VOTES_MIN = 3  # votes a note needs before the community's view is shown as a suggestion
DIST = "https://raw.githubusercontent.com/cmgfender/factrack/dist"
ROOM_MS = 5 * 60_000  # a stretch this long with no note is listed as room for more (Maximalist players fill them)

# How tied a kind of fact is to the moment it shows at. Goofs and hidden details only make sense on that frame;
# box office and awards could show anywhere.
SCENE = {
    "continuity": 1.0, "factual-error": 1.0, "crew-visible": 1.0, "anachronism": 1.0, "revealing-mistake": 1.0,
    "easter-egg": 1.0, "quote": 0.9, "reference": 0.8, "location": 0.8, "music": 0.7, "production": 0.6,
    "adaptation": 0.6, "history": 0.5, "cast": 0.4, "other": 0.4, "reception": 0.2,
}
# Copies of other sites, or sites anyone can edit without review. Proof should point at the source itself.
WEAK = ("kiddle.co", "fandom.com", "fandomwire.com", "tvtropes.org", "wikiwand.com", "everybodywiki.com",
        "dbpedia.org", "alchetron.com")
HOOK = re.compile(r"\b(first|only|never|last|real|really|actually|original(ly)?|record|nearly|almost|instead)\b",
                  re.I)

_NUM_WORDS = {w: str(i) for i, w in enumerate(  # not "one": "one of the" is rarely a count
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split(), start=2)}
_NUM_WORDS.update({"thirty": "30", "forty": "40", "fifty": "50", "sixty": "60", "seventy": "70", "eighty": "80",
                   "ninety": "90", "hundred": "100", "thousand": "1000"})
_MONTHS = {"january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"}
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_CAP = re.compile(r"(?<![\w'’])([A-Z][\w'’-]+)")


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s)
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def _numbers(text: str) -> set[str]:
    """Every number in the text, digits only ("1,200" and "1200" match; "$16" is 16), plus number words."""
    out = {m.replace(",", "") for m in _NUMBER.findall(text)}
    out |= {_NUM_WORDS[w] for w in re.findall(r"[a-z]+", _fold(text)) if w in _NUM_WORDS}
    return {n[:-2] if n.endswith(".0") else n for n in out}


def _name_runs(text: str) -> list[list[str]]:
    """Runs of capitalised words that aren't just starting a sentence: people, places, titles, months.
    "Tim Robbins" is one run, so a quote that says "Robbins" covers it."""
    runs: list[list[str]] = []
    last_end = -2
    for m in _CAP.finditer(text):
        before = text[:m.start()].rstrip()
        word = re.sub(r"['’]s$", "", _fold(m.group(1))).strip("'’-")
        if not before or before[-1] in ".!?:\"“(":
            last_end = -2
            continue  # starts a sentence or a quotation: any word is capitalised there
        if runs and text[last_end:m.start()].strip() == "":
            runs[-1].append(word)
        else:
            runs.append([word])
        last_end = m.end()
    return runs


def _in(word: str, folded: str) -> bool:
    """The word, or its plural or possessive, starts a word somewhere in folded text."""
    stem = word[:-1] if word.endswith("s") and len(word) > 4 else word
    return re.search(rf"(?<![a-z]){re.escape(stem)}", folded) is not None


def unsupported(note: dict, known: str = "") -> tuple[list[str], list[str]]:
    """What in a note no proof quote contains: (numbers, names). A number or date the proof doesn't give is the
    likeliest way for a note to be wrong, so it must be fixed. A name may just be a character's (`known` is text a
    viewer already sees: the title and dialogue), so names are only for checking."""
    quotes = " ".join(str(s.get("quote") or "") for s in note.get("sources") or [] if isinstance(s, dict))
    text = str(note.get("text") or "")
    have = _numbers(quotes)
    nums = [n for n in sorted(_numbers(text) - have, key=lambda x: (len(x), x))
            if not any(h.startswith(n) and len(n) >= 3 for h in have)]  # "1990s" holds 1990
    seen = _fold(quotes + " " + known)
    names = []
    for run in _name_runs(text):
        if not any(len(w) >= 3 and _in(w, seen) for w in run):
            names += [w.capitalize() for w in run if len(w) >= 3]
    return nums, names


def _host(url: str) -> str:
    m = re.match(r"https?://([^/]+)", url or "")
    return m.group(1).lower() if m else ""


def flags(note: dict, known: str = "") -> tuple[list[str], list[str]]:
    """(fix, check): what must change before the note can be in the master, and what a reviewer should look at."""
    fix, check = [], []
    nums, names = unsupported(note, known)
    if nums:
        fix.append("not in the proof: " + ", ".join(nums))
    if names:
        check.append("names the proof doesn't mention (fine if they're characters): " + ", ".join(names))
    weak = plain = False
    for s in note.get("sources") or []:
        if not isinstance(s, dict):
            continue
        host = _host(str(s.get("url") or ""))
        if any(host == w or host.endswith("." + w) for w in WEAK):
            weak = True
        elif host.endswith("wikipedia.org") and "oldid=" not in str(s.get("url")):
            plain = True
    if weak:
        check.append("weak source: a copy of another site; link the original")
    if plain:
        check.append("not a permanent link: use Wikipedia's \"Permanent link\" (oldid=)")
    return fix, check


def score(note: dict, known: str = "") -> int:
    """0 to 100. Proof (40): sources that are originals, pinned, and cover what the note says. Scene (35): how tied
    the kind of fact is to this moment, plus words it shares with the line on screen. Hook (25): concrete detail."""
    srcs = [s for s in note.get("sources") or [] if isinstance(s, dict)]
    proof = 0.0
    for s in srcs:
        host = _host(str(s.get("url") or ""))
        weak = any(host == w or host.endswith("." + w) for w in WEAK)
        pinned = "oldid=" in str(s.get("url")) or not host.endswith("wikipedia.org")
        proof = max(proof, 0.3 if weak else (1.0 if pinned else 0.75))
    proof = min(1.0, proof + 0.1 * max(0, len(srcs) - 1))
    if unsupported(note, known)[0]:
        proof *= 0.25
    anchor = note.get("anchor") if isinstance(note.get("anchor"), dict) else {}
    lines = " ".join([str(anchor.get("text") or "")] + [str(x.get("text") or "") for x in anchor.get("near") or []
                                                         if isinstance(x, dict)])
    shared = len(_words(str(note.get("text") or "")) & _words(lines))
    scene = 0.75 * SCENE.get(note.get("category") or "other", 0.4) + 0.25 * min(1.0, shared / 2)
    text = str(note.get("text") or "")
    hook = 0.5 * bool(_numbers(text) - {"1"}) + 0.5 * bool(HOOK.search(text))
    return round(100 * (0.40 * proof + 0.35 * scene + 0.25 * hook))


def _at(ms: int) -> str:
    s = ms // 1000
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}"


def load_votes(d: Path, where: str | None) -> dict[str, dict]:
    """{note id: {"up", "down", "url"}} from the title's ratings.json (tools/ratings.py): a folder holding the dist
    files, a URL to them, or "community" for the community's. Missing or unreadable: no votes, never an error."""
    if not where:
        return {}
    root = Path(__file__).resolve().parent.parent / "tracks"
    try:
        path = d.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        path = f"{d.parent.name}/{d.name}"
    base = DIST if where == "community" else where.rstrip("/")
    try:
        if base.startswith(("https://", "http://")):
            import urllib.request
            with urllib.request.urlopen(f"{base}/{path}/ratings.json", timeout=10) as r:
                data = json.loads(r.read())
        else:
            data = json.loads((Path(base) / path / "ratings.json").read_text(encoding="utf-8"))
    except Exception:
        return {}
    notes = data.get("notes") if isinstance(data, dict) else None
    return {i: {"up": int(v.get("up") or 0), "down": int(v.get("down") or 0), "url": v.get("url")}
            for i, v in (notes or {}).items() if isinstance(v, dict)}


def _net(v: dict | None) -> int:
    return (v or {}).get("up", 0) - (v or {}).get("down", 0)


def _lines(note: dict) -> str:
    anchor = note.get("anchor") if isinstance(note.get("anchor"), dict) else {}
    return " ".join([str(anchor.get("text") or "")] +
                    [str(x.get("text") or "") for x in anchor.get("near") or [] if isinstance(x, dict)])


def analyse(d: Path, votes: dict[str, dict] | None = None) -> dict:
    """Everything the report shows, as data (tests and the bot use this). `votes`: see load_votes."""
    votes = votes or {}
    bundle = load_bundle(d)
    notes: dict[str, dict] = {}
    for n in bundle["notes"]:
        if isinstance(n, dict) and isinstance(n.get("id"), str):
            notes.setdefault(n["id"], n)
    # Text a viewer already sees: the title and every dialogue line the notes are tied to (character names).
    known = str(bundle.get("title") or "") + " " + " ".join(_lines(n) for n in notes.values())
    # The community's votes move a score by up to 15 either way, once a note has VOTES_MIN of them.
    sc = {i: max(0, min(100, score(n, known) + (max(-15, min(15, 5 * _net(votes.get(i))))
                                                if sum((votes.get(i) or {}).get(k, 0) for k in ("up", "down"))
                                                >= VOTES_MIN else 0)))
          for i, n in notes.items()}
    fix, check = {}, {}
    for i, n in notes.items():
        fix[i], check[i] = flags(n, known)
    # Likely repeats: of each pair, the lower score (then the later id) is the repeat.
    ids = sorted(notes)
    repeat_of: dict[str, str] = {}
    for x, a in enumerate(ids):
        for b in ids[x + 1:]:
            na, nb = notes[a], notes[b]
            near = abs(int(na.get("start_ms") or 0) - int(nb.get("start_ms") or 0)) <= NEAR_MS
            if same_fact(str(na.get("text") or ""), str(nb.get("text") or ""), near):
                keep, drop = (a, b) if sc[a] >= sc[b] else (b, a)
                repeat_of.setdefault(drop, keep)
    for drop, keep in repeat_of.items():
        check[drop].append(f"likely repeat of {keep}")
    # Crowding: stretches where more than CROWD_MAX notes start within CROWD_MS.
    starts = sorted((int(n.get("start_ms") or 0), i) for i, n in notes.items())
    crowded: list[list[int]] = []
    j = 0
    for k, (s, _) in enumerate(starts):
        while starts[j][0] < s - CROWD_MS:
            j += 1
        if k - j + 1 > CROWD_MAX:
            if crowded and crowded[-1][1] >= starts[j][0]:
                crowded[-1][1] = s
            else:
                crowded.append([starts[j][0], s])
    for lo, hi in crowded:
        for s, i in starts:
            if lo <= s <= hi:
                check[i].append(f"crowded: {sum(lo <= t <= hi for t, _ in starts)} notes between {_at(lo)} and "
                                f"{_at(hi)}; Light, Medium and Heavy show only a few of them")
    ok = [i for i in ids if notes[i].get("reviewed") is True and not fix[i] and i not in repeat_of]
    current = [i for i in dict.fromkeys(x for x in bundle.get("official") or [] if isinstance(x, str))
               if i in notes]
    kept = [i for i in current if i in ok]
    order = list(kept)
    for i in sorted((i for i in ok if i not in kept), key=lambda i: (-sc[i], i)):
        # Slot a new note in just above the first kept note it outscores; the maintainer's order stays as it is.
        pos = next((k for k, o in enumerate(order) if o in kept and sc[i] > sc[o]), len(order))
        order.insert(pos, i)
    queue = sorted((i for i in ids if notes[i].get("reviewed") is not True),
                   key=lambda i: (bool(fix[i]), i in repeat_of, -sc[i], i))
    preview = {}
    for level in LEVELS:
        track = compile_track(dict(bundle, official=order), set="official", level=level)
        preview[level] = [n["id"] for n in track["notes"]] if order else []
    # Room for more: the longest stretches with no note, leaving out the first and last minute (logos, credits).
    end = int((bundle.get("reference") or {}).get("runtime_ms") or max((s for s, _ in starts), default=0))
    marks = [60_000] + [s for s, _ in starts if 60_000 < s < end - 60_000] + [end - 60_000]
    room = sorted(((a, b) for a, b in zip(marks, marks[1:]) if b - a >= ROOM_MS), key=lambda g: (g[0] - g[1], g[0]))
    # The community's view of the order: a note with clearly more net 👍 than the note just above it (and enough
    # votes to mean something) is suggested for a move up. Only a suggestion: the maintainer's order stands.
    def total(i):
        return sum((votes.get(i) or {}).get(k, 0) for k in ("up", "down"))
    move_up = [(i, above) for above, i in zip(order, order[1:])
               if total(i) >= VOTES_MIN and _net(votes.get(i)) >= _net(votes.get(above)) + VOTES_MIN]
    return {"title": str(bundle.get("title") or ""), "notes": notes, "room": room, "votes": votes, "move_up": move_up, "score": sc, "fix": fix, "check": check,
            "repeat_of": repeat_of, "crowded": crowded, "current": current, "suggested": order,
            "dropped": [i for i in current if i not in ok], "queue": queue, "preview": preview}


def report(d: Path, new: list[str] | None = None, markdown: bool = False, brief: bool = False,
           votes: dict[str, dict] | None = None) -> str:
    """The maintainer's report, or with `new` the bot's comment on a pull request adding those notes."""
    a = analyse(d, votes)
    notes, sc, fix, check = a["notes"], a["score"], a["fix"], a["check"]
    b = "**" if markdown else ""
    out = [f"{b}{a['title']}{b}: {len(notes)} notes, {len(a['current'])} in the master."]
    waiting = len(list((d / "facts").glob("*.json")))
    if waiting:  # SPEC 3.7: not scored, since a fact has no moment yet
        out.append(f"{waiting} fact{'s' if waiting > 1 else ''} waiting for a time: python tools/place.py {d} --subs your-copy.srt")

    def line(i: str) -> str:
        n = notes[i]
        v = a["votes"].get(i)
        tally = f"  👍{v['up']} 👎{v['down']}" if v and (v["up"] or v["down"]) else ""
        return f"{_at(int(n.get('start_ms') or 0))}  score {sc[i]:>3}{tally}  {i}: {str(n.get('text') or '')[:80]}"

    def marks(i: str, pad: str) -> str:
        return "".join(f"\n{pad}✗ {f}" for f in fix[i]) + "".join(f"\n{pad}? {f}" for f in check[i])

    if new:
        for i in [x for x in new if x in notes]:
            pos = a["suggested"].index(i) + 1 if i in a["suggested"] else None
            if fix[i]:
                where = "needs a fix before it can go in the master"
            elif pos:
                where = f"suggested #{pos} of {len(a['suggested'])} in the master"
            elif i in a["repeat_of"]:
                where = "probably not needed"
            else:
                where = "can go in the master once it's reviewed"
            out.append(f"- `{i}`: score {sc[i]}, {where}" + marks(i, "  - "))
    else:
        must = [i for i in sorted(notes, key=lambda i: int(notes[i].get("start_ms") or 0)) if fix[i]]
        if must:
            out.append(f"\n{b}Fix first{b} ({len(must)}): a number or date in the note isn't in its proof.")
            out += ["- " + line(i) + "".join(f"\n    ✗ {f}" for f in fix[i]) for i in must]
        if not brief:
            soft = [i for i in sorted(notes, key=lambda i: int(notes[i].get("start_ms") or 0))
                    if check[i] and not fix[i]]
            if soft:
                out.append(f"\n{b}Worth a look{b} ({len(soft)}):")
                out += ["- " + line(i) + "".join(f"\n    ? {f}" for f in check[i]) for i in soft]
            if a["queue"]:
                out.append(f"\n{b}Review next{b} ({len(a['queue'])} not reviewed, most promising first):")
                out += ["- " + line(i) for i in a["queue"][:10]]
            if a["room"]:
                out.append(f"\n{b}Room for more{b} (no note for {ROOM_MS // 60_000}+ minutes; notes here help most):")
                out += [f"- {_at(lo)} to {_at(hi)} ({(hi - lo) // 60_000} minutes)" for lo, hi in a["room"][:5]]
            if a["move_up"]:
                out.append(f"\n{b}The community suggests{b} (votes; your order still decides):")
                def t(i):
                    v = a["votes"].get(i) or {"up": 0, "down": 0}
                    return f"👍{v['up']} 👎{v['down']}"
                out += [f"- move {i} ({t(i)}) above {above} ({t(above)})" for i, above in a["move_up"]]
            if a["dropped"]:
                out.append(f"\n{b}Take out of the master{b} (flagged above): " + ", ".join(a["dropped"]))
            if a["suggested"] != a["current"]:
                out.append(f"\n{b}Suggested master{b} (★ already in it; your order is kept, new notes slot in "
                           "by score):")
                out += [f"{k:>3}. " + ("★ " if i in a["current"] else "  ") + line(i)
                        for k, i in enumerate(a["suggested"], 1)]
    counts = ", ".join(f"{lv.capitalize()} {len(ids)}" for lv, ids in a["preview"].items())
    out.append(f"\nWith the suggested master, viewers would see {counts} notes.")
    return "\n".join(out)


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("title_dir", nargs="*", help="the title's folder, e.g. tracks/movies/tt0111161 (with --all: "
                                                 "only these titles, in the same brief form)")
    ap.add_argument("--new", help="note ids to report on, comma-separated (the bot's pull request comment)")
    ap.add_argument("--all", action="store_true", help="what must be fixed, for every title under tracks/")
    ap.add_argument("--markdown", action="store_true", help="GitHub-flavoured output")
    ap.add_argument("--json", action="store_true", help="the analysis as JSON")
    ap.add_argument("--votes", nargs="?", const="community", metavar="WHERE",
                    help="show the community's 👍/👎 (tools/ratings.py): the community's by default, or a folder or "
                         "URL holding the dist files")
    a = ap.parse_args(argv)
    root = Path(__file__).resolve().parent.parent
    dirs = ([Path(d) for d in a.title_dir] if a.title_dir else
            [p.parent for p in sorted((root / "tracks").rglob("title.json"))] if a.all else [])
    if a.all and a.title_dir:  # a pull request's titles: one that was deleted has nothing to score
        dirs = [d for d in dirs if (d / "title.json").is_file()]
        if not dirs:
            return 0
    if not dirs:
        ap.print_usage()
        return 1
    for d in dirs:
        if d.name == "notes":
            d = d.parent
        if not (d / "title.json").is_file():
            print(f"  ✗ {d} isn't a title folder (no title.json).")
            return 1
        votes = load_votes(d, a.votes)
        if a.json:
            r = analyse(d, votes)
            r.pop("notes")
            print(json.dumps(r, ensure_ascii=False, indent=2))
            continue
        new = [x.strip() for x in a.new.split(",") if x.strip()] if a.new else None
        print(report(d, new, a.markdown, brief=a.all, votes=votes))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
