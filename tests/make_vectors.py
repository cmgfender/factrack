#!/usr/bin/env python3
"""Regenerate the compile and sync test vectors from the Python reference library.

Run only when the spec changes on purpose; then every library (Python, JavaScript, Dart) must match the new
files. Render vectors are hand-checked and are not regenerated here.
"""

import copy
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sdk" / "python" / "src"))
import factrack_client as fk  # noqa: E402

PROOF = [{"name": "Wikipedia: Example", "url": "https://en.wikipedia.org/w/index.php?oldid=1",
          "quote": "A passage from the source that is long enough to count."}]


def note(nid, start_s, text="A note about this scene.", reviewed=True, origin="human", anchor=None, **extra):
    n = {"id": nid, "start_ms": start_s * 1000, "duration_ms": 8000,
         "anchor": anchor or {"text": "line", "cue_start_ms": start_s * 1000}, "lang": "en", "text": text,
         "sources": PROOF, "origin": origin, "reviewed": reviewed}
    n.update(extra)
    return n


def bundle(notes, official, runtime=7_200_000):
    return {"format": "factrack-bundle/0.2", "title": "Example", "ids": {"imdb": "tt0000001"},
            "license": "CC-BY-SA-4.0", "reference": {"runtime_ms": runtime}, "official": official, "notes": notes}


COMPILE = {
    "01-levels-and-languages": bundle([
        note("a", 60), note("b", 400), note("c", 1000), note("d", 1030),
        note("e", 3000, reviewed=False, origin="ai"),
        note("f", 5000, translations={"es": {"text": "Una nota sobre esta escena.", "origin": "ai", "reviewed": False}}),
        note("g", 5004, text="Overlaps f on screen, ranked lower."),
        note("h", 6500, origin="ai"),
        note("i", 6400, lang="es", text="Escrita en español.", translations={"en": {"text": "Written in Spanish.", "origin": "human", "reviewed": True}}),
    ], ["b", "a", "c", "d", "f", "g", "zz-missing"]),
    "02-empty-master": bundle([note("x", 100, reviewed=False, origin="ai"), note("y", 50)], []),
    # Files from a newer 0.x version, or written by hand: unknown fields and categories are carried along and
    # ignored; a missing origin reads as "ai", anything but true as not reviewed; a malformed translation is skipped.
    "03-tolerant-reading": dict(bundle([
        note("t1", 100, category="a-future-category", future_field={"x": 1}, reviewed="yes"),
        {k: v for k, v in note("t2", 500).items() if k not in ("origin", "reviewed", "lang")},
        note("t3", 900, translations={"es": "not an object", "fr": {"text": "Une note.", "reviewed": 1}}),
        note("t4", 2000, reviewed="yes", origin="ai"),  # "yes" isn't true: ranks after t5, which is reviewed
        note("t5", 2010, origin="ai"),
        # Notes a reader can't use are skipped, never an error; the first note with an id wins.
        {k: v for k, v in note("u1", 3000).items() if k != "start_ms"},
        note("u2", 3100, duration_ms=True),
        dict(note("u3", 3200), start_ms="3200"),
        note("u4", 3300, text=""),
        "not a note",
        note("t1", 3400, text="A second note with the id t1: ignored."),
        note("t6", 4000, translations=["not", "an", "object"], lang=7),
        # Ids beyond the writer's pattern still sort by code point: U+FF61 before U+1F600 (UTF-16 order differs).
        note("z\U0001F600", 5000, text="Sorted second."), note("z\uFF61", 5000, text="Sorted first, so picked."),
    ], ["t1", "t2", "t1", 5, "t3"]), future_top_level=True),
    # A title with another cut (SPEC 3.1): tracks carry `editions` so a player without dialogue can use it (6.7).
    "04-editions": dict(bundle([note("a", 60), note("b", 400)], ["a", "b"]), editions=[
        {"edition": "Theatrical Cut", "runtime_ms": 6000000, "map": [[0, 300000, 0], [1500000, 7200000, -1200000]]}]),
}

LINES = [(8, "Welcome to Gull Rock, Mr. Hale."), (35, "The last keeper left in a hurry."),
         (70, "Nobody stays out here past October."), (110, "Light the lamp before the ferry comes in."),
         (150, "You hear that? The foghorn's off again."), (195, "My father built this tower in 1898."),
         (240, "Don't go down to the lower rooms."), (290, "The storm's coming in from the east."),
         (340, "I always knew the old map was a fake."), (395, "Get to the boat. Now!"),
         (450, "The light is still burning."), (520, "Some say he's still out there, keeping watch.")]


def srt(lines):
    return "\n".join(f"{i}\n{fk.fmt(s)} --> {fk.fmt(e)}\n{t}\n" for i, (s, e, t) in enumerate(lines, 1))


def ref_track():
    notes = []
    for k, (t, text) in enumerate(LINES):
        if k in (0, 3, 5, 7, 9, 11):
            near = [{"text": LINES[j][1], "cue_start_ms": LINES[j][0] * 1000} for j in (k - 1, k + 1) if 0 <= j < len(LINES)]
            notes.append(note(f"n{k:02}", t, f"Note at {text}", anchor={"text": text, "cue_start_ms": t * 1000, "near": near}))
    notes.append(note("n-unanchored", 215, "A note whose line no copy has.", anchor={"text": "zzz qqq xxx www", "cue_start_ms": 215000}))
    return fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=523200), "all", "heavy")


def copy_lines(shift=0, scale=1.0, insert_at=None, insert_ms=0, edits=None):
    out = []
    for k, (t, text) in enumerate(LINES):
        ms = int((t * 1000 + shift) * scale) + (insert_ms if insert_at is not None and k >= insert_at else 0)
        text = (edits or {}).get(k, text)
        if isinstance(text, tuple):  # one line split across two cues
            out += [(ms, ms + 1500, text[0]), (ms + 1600, ms + 3200, text[1])]
        else:
            out.append((ms, ms + 3200, text))
    return out


SYNC = {
    "01-logo-shift-split-and-reworded": copy_lines(12000, edits={
        0: ("Welcome to Gull Rock,", "Mr. Hale."), 3: "Light that lamp before the ferry gets in.",
        5: "Mine was the father who built this tower, 1898.", 4: "You hear that? The foghorn is off again."}),
    "02-scene-added": copy_lines(insert_at=6, insert_ms=45000),
    "03-pal-speedup": copy_lines(scale=0.96),
    "04-no-matches": [(s, e, "Bonjour tout le monde, ceci est une autre langue.") for s, e, _ in (
        (s + 7 * k * k * 100, e + 7 * k * k * 100, t) for k, (s, e, t) in enumerate(copy_lines(3000)))],
    # A copy missing its last scene: every other note agrees on one shift, but not a word of n11's scene is
    # there, so n11 is hidden instead of borrowing that shift.
    "07-last-scene-cut": copy_lines(12000)[:10],
}


# A short line said twice, 50 s apart, in a copy running 30 s late: the nearest "Zihuatanejo." to where the
# second one is expected is really the first one. The neighbours disagree with it, so the match is dropped.
REPEAT_LINES = [(40, "Hope is a good thing."), (100, "Zihuatanejo."), (150, "Zihuatanejo."),
                (200, "A little place on the Pacific."), (260, "Get busy living.")]


def repeat_case():
    notes = [note(f"r{k}", t, f"Note {k}", anchor={"text": text, "cue_start_ms": t * 1000})
             for k, (t, text) in enumerate(REPEAT_LINES) if k != 1]
    track = fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=263200), "all", "heavy")
    lines = [((t + 30) * 1000, (t + 30) * 1000 + 3200, text) for t, text in REPEAT_LINES]
    return track, srt(lines)


def drift_case():
    """Subtitles timed by a different hand drift a few seconds, unevenly (as in a real YIFY release). Every match
    is right and must be kept: drift is not a wrong line."""
    drift = [400, 200, -400, -1900, -4800, -3200, -5700, -6000, -5400, -5500, -6300, -6200]
    notes = [note(f"d{k:02}", t * 10, f"Drift note {k}", anchor={"text": text, "cue_start_ms": t * 10000})
             for k, (t, text) in enumerate(LINES)]
    track = fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=5_300_000), "all", "heavy")
    lines = [(t * 10000 + d, t * 10000 + d + 3200, text) for (t, text), d in zip(LINES, drift)]
    return track, srt(lines)


def wrong_scene_cases():
    """A note found on the wrong scene must not be shown there (SPEC 6.3). Modelled on a real miss: The Office,
    "Christmas Party", on a second subtitle release. Its neighbours drift ~2 s apart, as releases do."""
    party = [(100, "Let's get this party started, people."), (200, "Secret Santa is a time-honored tradition."),
             (300, "I wanted the teapot more than anything."), (476, "Whoa. Video iPod."),
             (520, "Who has the iPod right now?"), (600, "Merry Christmas, everybody, and drive safe.")]
    drift = {100: 600, 200: 1800, 300: -1015, 520: 1206, 600: 2000}

    def case(m_anchor, copy_extra, last_wrong=False):
        notes = []
        for k, (t, text) in enumerate(party):
            a = {"text": text, "cue_start_ms": t * 1000}
            if t == 476:
                a = m_anchor
            notes.append(note(f"o{k}", t, f"Party note {k}", anchor=a))
        track = fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=700_000), "all", "heavy")
        lines = [(t * 1000 + drift[t], t * 1000 + drift[t] + 3000, text) for t, text in party if t in drift]
        lines += [(476_000 + 1000, 476_000 + 3500, "A video iPod.")]  # the note's own line, worded differently
        lines += copy_extra
        return track, srt(sorted(lines))

    # 10: the note's line is worded differently in this copy, so the fitter falls back to its near lines. A
    # one-word one ("No!") would match the only "No." for 15 minutes around, 210 s early: near lines that short
    # are never tried, and every line the note has is missing here, so its scene counts as cut.
    short_near = case({"text": "Whoa. Video iPod.", "cue_start_ms": 476000,
                       "near": [{"text": "Ryan.", "cue_start_ms": 469000}, {"text": "No!", "cue_start_ms": 470000},
                                {"text": "Ho ho, wow, geez.", "cue_start_ms": 478000}]},
                      [(260_465, 261_500, "No.")])
    # 11: a longer line found once, 210 s early. Its neighbours differ by 2.2 s, more than AGREE but nothing next to
    # 210 s: the match is still wrong.
    drifting = case({"text": "Okay, who brought the eggnog?", "cue_start_ms": 476000},
                    [(266_000, 268_000, "Okay, who brought the eggnog?")])
    # 12: the last note, with neighbours on one side only. Its own line is worded differently here, and its near
    # line is found once, 200 s early. A near line found at either end is checked against the two matches next to
    # it; every other match agrees, so the note borrows their shift and is shown on its own scene.
    ending = [(40, "The ferry's late again."), (80, "Bring the lamp oil up."), (120, "Who left the door open?"),
              (160, "We should have left yesterday.")]
    notes = [note(f"e{k}", t, f"Ending note {k}", anchor={"text": text, "cue_start_ms": t * 1000})
             for k, (t, text) in enumerate(ending)]
    notes[-1]["anchor"]["near"] = [{"text": "Pack the boat before dark.", "cue_start_ms": 157_000}]
    end_track = fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=200_000), "all", "heavy")
    end_lines = [((t + 30) * 1000, (t + 30) * 1000 + 3000, text) for t, text in ending[:3]]
    end_lines += [(5_000, 7_000, "Pack the boat before dark."),  # said once, at the very start
                  (187_000, 189_500, "Get the boat packed."), (190_000, 192_500, "We ought to have gone yesterday.")]
    return {"10-short-near-line": short_near, "11-wrong-line-drifting-neighbours": drifting,
            "12-wrong-line-at-the-end": (end_track, srt(sorted(end_lines))),
            "13-untrusted-lines-and-dotted-i": untrusted_lines_case()}


def untrusted_lines_case():
    """Lines a Writer must never produce, and a letter libraries lowercase differently (SPEC 6.2, 6.3, 11.1).
    - t1: "İ" (U+0130) lowercases to i + U+0307, and the mark isn't a letter, so "İstanbul" is the words "i" and
      "stanbul". This copy writes plain "istanbul", which is not the same line: t1 isn't found by it, and borrows
      its neighbours' shift. A library that lowercases İ to a plain i would wrongly anchor it.
    - t2: its anchor isn't an object, so it has no line to look for.
    - t3: a near line whose time isn't a whole number, one whose text isn't a string and one that isn't an object
      are not lines; its real near line still finds it.
    - bad: not a usable note (4), so it is left out of the fit instead of stopping it."""
    lines = [(50, "The ferry leaves at dawn tomorrow."), (150, "İstanbul İzmir İstasyon."),
             (250, "Nobody told me about the bridge."), (350, "Keep the lantern lit tonight."),
             (450, "We are almost at the harbour.")]
    notes = [note(f"t{k}", t, f"Untrusted note {k}", anchor={"text": text, "cue_start_ms": t * 1000})
             for k, (t, text) in enumerate(lines)]
    notes[2]["anchor"] = "Nobody told me about the bridge."
    notes[3]["anchor"] = {"text": "A line this copy words differently.", "cue_start_ms": 350_000,
                          "near": [{"text": "Keep the lantern lit tonight.", "cue_start_ms": "352000"},
                                   {"text": 7, "cue_start_ms": 352_000}, "Keep the lantern lit tonight.",
                                   {"text": "Keep the lantern lit tonight.", "cue_start_ms": 352_000}]}
    track = fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=500_000), "all", "heavy")
    track["notes"].insert(2, {"id": "bad", "start_ms": "250000", "duration_ms": 8000, "text": "Not usable."})
    copy = [((t + 4) * 1000, (t + 4) * 1000 + 3000, text) for t, text in lines if t != 350]
    copy[1] = (154_000, 157_000, "istanbul izmir istasyon.")
    copy.append((356_000, 359_000, "Keep the lantern lit tonight."))
    return track, srt(sorted(copy))


def option_cases():
    notes = [note("p", 60, category="production", spoiler=True), note("c", 400, category="continuity"),
             note("m", 900, category="music"), note("e", 1400, category="easter-egg"), note("u", 2000),
             note("g", 2600, category="crew-visible", reviewed=False, origin="ai"), note("z", 3200, category="")]
    notes[4].pop("category", None)  # no category: counts as "other"
    b = bundle(notes, ["c", "p", "m", "e", "u"])
    out = []
    for cats in (["goofs"], ["music", "details"], ["trivia"], ["other"], ["continuity", "goofs"], []):
        for s in fk.SETS:
            args = {"set": s, "level": "heavy", "lang": "en", "categories": cats}
            out.append({"bundle": b, "args": args, "expected": fk.compile_track(b, s, "heavy", "en", cats)})
    # Spoilers: p gives away the ending. Left out only when the viewer asks for no spoilers.
    for cats in ([], ["trivia"]):
        for spoilers in (True, False):
            args = {"set": "official", "level": "heavy", "lang": "en", "categories": cats, "spoilers": spoilers}
            out.append({"bundle": b, "args": args,
                        "expected": fk.compile_track(b, "official", "heavy", "en", cats, spoilers=spoilers)})
    # Turning a kind off frees its moments: the goof x wins its moment over the location note y (they overlap) and
    # keeps the production note z out at Medium spacing; with goofs off, y takes its place and z follows at Heavy.
    clash = bundle([note("x", 1000, category="continuity"), note("y", 1004, category="location"),
                    note("z", 1100, category="production")], ["x", "y", "z"])
    for level, cats in (("medium", []), ("medium", ["trivia", "details", "other"]), ("heavy", []),
                        ("heavy", ["trivia", "details", "other"]), ("heavy", ["goofs"])):
        args = {"set": "official", "level": level, "lang": "en", "categories": cats}
        out.append({"bundle": clash, "args": args, "expected": fk.compile_track(clash, "official", level, "en", cats)})
    # Untrusted: a category that isn't a string counts as absent (SPEC 4), so it is "other" like u and z.
    odd = bundle(notes + [note("n", 3800, category=3), note("l", 4400, category=["music"])], ["c", "p", "m", "e", "u"])
    for cats in (["other"], ["music"]):
        args = {"set": "all", "level": "heavy", "lang": "en", "categories": cats}
        out.append({"bundle": odd, "args": args, "expected": fk.compile_track(odd, "all", "heavy", "en", cats)})
    return out


def contribute_cases():
    movie = {"title": "The Shawshank Redemption", "ids": {"imdb": "tt0111161"}, "episode": None}
    show = {"title": "Breaking Bad", "ids": {"imdb": "tt0903747"}, "episode": {"season": 1, "episode": 2},
            "language": "es"}
    a = note("rock-hammer", 1540.664, "Andy's first approach to Red, asking for a rock hammer, took nine hours to film.",
             anchor={"text": "I wonder if you might get me a rock hammer.", "cue_start_ms": 1540664}, category="production")
    b = note("long-ai", 3725.5, "Ünïcode & symbols: 🎬 \"quotes\", 100% + plus = equals; a long note that runs well past sixty characters in all.",
             origin="ai", anchor={"text": "Say my name.", "cue_start_ms": 3725500}, spoiler=True)
    b.pop("lang")  # a compiled track's note: the language comes from the track
    a["start_ms"], b["start_ms"] = 1540664, 3725500
    c = {"id": "bare", "start_ms": 0, "duration_ms": 5000, "text": "x", "origin": "human", "reviewed": False}
    out = []
    tmdb_movie = {"title": "A Film Without IMDb", "ids": {"tmdb": 550}, "episode": None}
    tvdb_show = {"title": "An Old Show", "ids": {"tvdb": 81189}, "episode": {"season": 2, "episode": 3}}
    for n, t in ((a, movie), (b, show), (c, movie), (a, tmdb_movie), (a, tvdb_show)):
        out.append({"note": n, "title": t, "params": [list(p) for p in fk.contribute_params(n, t)],
                    "url": fk.contribute_url(n, t)})
    return out


def merge_cases():
    """Several note repositories (merge_all) and a server plus the community (merge_bundles)."""
    def at(nid, k, shift_ms=0, text=None):
        t, line = LINES[k]
        near = [{"text": LINES[j][1], "cue_start_ms": LINES[j][0] * 1000 + shift_ms} for j in (k - 1, k + 1)
                if 0 <= j < len(LINES)]
        n = note(nid, 0, text or f"Note {nid} at {line}", anchor={"text": line, "cue_start_ms": t * 1000 + shift_ms,
                                                                "near": near})
        n["start_ms"] = t * 1000 + shift_ms
        return n
    ref = 523200
    default = bundle([at("a", 1), at("b", 5)], ["b", "a"], runtime=ref)
    same = bundle([at("b", 5, text="Another repository's wording; the default's wins."), at("c", 8)], ["c", "b"],
                  runtime=ref)
    later = bundle([at("d", 3, 5000), at("a", 1, 5000)], ["d"], runtime=ref + 5000)  # timed on a copy 5 s later
    cues = fk.parse_srt(srt(copy_lines(12000)))  # this viewer's copy: 12 s later than the default's
    cases = [
        {"name": "same copy: first to have an id wins, rankings follow in order",
         "bundles": [default, same], "srt": None},
        {"name": "different copies with this copy's dialogue: all fitted to it",
         "bundles": [default, same, later], "srt": srt(copy_lines(12000))},
        {"name": "different copies without dialogue: only those timed like the first add notes",
         "bundles": [default, later, same], "srt": None},
        {"name": "missing repositories are skipped", "bundles": [None, later, None], "srt": None},
        {"name": "untrusted: notes a reader can't use, repeated ids and odd master entries are ignored",
         "bundles": [default, bundle(["junk", {"id": "x"}, at("c", 8), at("c", 9, text="A second c: ignored."),
                                      at("e", 10)], ["e", 3, "e", "c", "nope"], runtime=ref)], "srt": None},
    ]
    # No runtime at all, and a null one, are the same thing (SPEC 7 step 3): these two don't differ, so the second
    # adds its note without any dialogue to fit it with.
    bare, null = bundle([at("a", 1)], ["a"]), bundle([at("c", 8)], ["c"])
    bare.pop("reference")
    null["reference"] = {"runtime_ms": None}
    cases.append({"name": "no runtime and a null runtime are the same: they don't differ",
                  "bundles": [bare, null], "srt": None})
    for c in cases:
        c["expected"] = fk.merge_all(c["bundles"], fk.parse_srt(c["srt"]) if c["srt"] else None)
    own = bundle([at("mine", 7, 12000)], ["mine"], runtime=cues[-1]["end_ms"])
    both = {"name": "a server's own notes plus the community's, fitted to the server's copy",
            "own": own, "community": default, "srt": srt(copy_lines(12000))}
    both["expected"] = fk.merge_bundles(own, default, cues)
    return {"merge_all": cases, "merge_bundles": [both]}


def render_cases():
    """Rendering vectors written from code (the older render/ vectors are hand-written)."""
    base = json.loads((ROOT / "tests" / "vectors" / "render" / "01-basic.json").read_text(encoding="utf-8"))
    def track(*notes):
        return dict(base, notes=[dict(base["notes"][0], id=i, start_ms=s, duration_ms=d, text=t) for i, s, d, t in notes])
    markup = track(("m1", 10000, 6000, "Players read <i>tags</i> and {\\an8} codes as styling; here they're just text."),
                   ("m2", 30000, 6000, "x<y and z>w"))
    combined = track(("c1", 9000, 8000, "The lighthouse in this scene is a real one on the coast of Maine, still working today."),
                     ("c2", 30000, 5000, "Short note."))
    dialogue = srt([(8000, 11000, "Welcome to Gull Rock, Mr. Hale."), (12000, 14500, "<i>The keeper's gone.</i>"),
                    (29000, 31000, "Light the lamp."), (31000, 34000, "Before the ferry comes in.")])
    wide = track(("w1", 10000, 9000, "この灯台は実際にメイン州の海岸にあり、今も現役で使われています。撮影には三週間かかりました。"),
                 ("w2", 30000, 8000, "这座灯塔真实存在，位于缅因州海岸，至今仍在使用。"),
                 ("w3", 50000, 8000, "「ショーシャンクの空に」は、Blu-ray版で約142分です。"))
    wide["language"] = "ja"
    # SPEC 8.1 step 2: AI-written notes no person has checked say so; reviewed or human-written notes don't.
    ai = track(("a1", 10000, 7000, "The lighthouse scenes took three weeks to film on the coast of Maine."),
               ("a2", 30000, 6000, "Checked by a person, so no label."),
               ("a3", 50000, 6000, "Written by a person, not reviewed yet: no label either."),
               ("a4", 70000, 6000, "No origin at all counts as AI."))
    ai["notes"][0].update(origin="ai", reviewed=False)
    ai["notes"][1].update(origin="ai", reviewed=True)
    ai["notes"][2].update(origin="human", reviewed=False)
    ai["notes"][3].pop("origin", None)
    ai["notes"][3]["reviewed"] = "true"  # only the JSON value true counts as reviewed
    # SPEC 8.1 step 2: control characters (NUL, escape codes, NEL, DEL, C1) never reach the file; tabs are spaces
    controls = track(("k1", 10000, 6000, "A stray\x00 NUL, an escape \x1b[31m code and a bell\x07 vanish."),
                     ("k2", 30000, 6000, "Tabs\tand\x0bvertical tabs are spaces; NEL\x85, DEL\x7f and \x9b C1 go."))
    combined_ai = track(("u1", 9000, 8000, "Written by AI and not checked yet."))
    combined_ai["notes"][0].update(origin="ai", reviewed=False)
    # Every character SPEC 2 calls whitespace is one, U+FEFF included and U+0085 (a control character) not: the space
    # left behind would count as text and move the page's end
    spaces = track(("s1", 1000, 9000, "\ufeff A byte order mark \ufeff in the text, with a no-break\u00a0space, a thin"
                                      "\u2009space and an ideographic\u3000space, runs on to a second page of it."))
    return ({"06-untrusted-markup": markup, "07-wide-scripts": wide, "08-unchecked-ai-untrusted": ai,
             "13-untrusted-control-characters": controls, "14-every-whitespace": spaces},
            {"01-overlaps": (combined, dialogue), "02-unchecked-ai": (combined_ai, dialogue)})


JA_LINES = [(10, "ようこそ、ガル・ロックへ。"), (60, "前の灯台守は急いで出て行った。"), (120, "フェリーが来る前に灯りをつけろ。"),
            (200, "この塔は父が1898年に建てたんだ。"), (300, "嵐が東から来るぞ。"), (420, "灯りはまだ燃えている。")]


def webvtt_case():
    """The copy's dialogue as WebVTT: a header, NOTE and STYLE blocks, cue settings, times without hours,
    voice and class tags, and character references."""
    notes = [note(f"v{k}", t, f"Note {k}", anchor={"text": text, "cue_start_ms": t * 1000})
             for k, (t, text) in enumerate(LINES) if k % 3 == 0]
    track = fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=523200), "all", "heavy")
    def t(ms):
        return f"{ms // 60000:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"
    out = ["WEBVTT - a release's dialogue", "", "NOTE made by hand for this test", "", "STYLE", "::cue { color: yellow }", ""]
    for k, (sec, text) in enumerate(LINES):
        ms = sec * 1000 + 7000
        text = text.replace("'", "&apos;").replace("Mr.", "Mr.&nbsp;").replace("Hale", "<v Keeper>Hale</v>")
        out += [f"cue-{k}", f"{t(ms)} --> {t(ms + 3200)} align:start position:10%", f"<c.dialogue>{text}</c>", ""]
    return track, "\n".join(out)


def japanese_case():
    """Japanese has no spaces between words: lines still match, even reworded, a character at a time."""
    notes = [note(f"j{k}", t, f"Note {k}", anchor={"text": text, "cue_start_ms": t * 1000})
             for k, (t, text) in enumerate(JA_LINES) if k % 2 == 0]
    track = fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=423200), "all", "heavy")
    copy = [((t + 8) * 1000, (t + 8) * 1000 + 3000, text) for t, text in JA_LINES]
    copy[2] = (128000, 131000, "フェリーが来る前に、灯りをつけるんだ。")  # reworded in this release's subtitles
    return track, srt(copy)


def vtt_segments(lines, seg_ms, header):
    """A copy's dialogue as HLS WebVTT segments of seg_ms each; a cue spanning a boundary is in both segments.
    header(start of segment) gives its X-TIMESTAMP-MAP line and the shift to subtract from its cue times."""
    def t(ms):
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02}.{ms % 1000:03}"
    segs, start, end = [], 0, max(e for _, e, _ in lines)
    while start < end:
        head, minus = header(start)
        out = ["WEBVTT", head, ""]
        for s, e, text in lines:
            if s < start + seg_ms and e > start:
                out += [f"{t(s - minus)} --> {t(e - minus)}", text, ""]
        segs.append("\n".join(out))
        start += seg_ms
    return segs


def session_cases():
    """SPEC 6.5: dialogue fed a piece at a time. expected[0] is before any dialogue, then one per feed."""
    plex = lambda start: ("X-TIMESTAMP-MAP=LOCAL:00:00:00.000,MPEGTS:900000", 0)
    # Each segment's times start again from 0 at LOCAL, and MPEGTS says where (90 kHz, from 900000).
    local = lambda start: (f"X-TIMESTAMP-MAP=MPEGTS:{900000 + start * 90},LOCAL:00:00:00.000", start)
    copy = copy_lines(12000)
    cases = {
        "01-plex-hls-segments": (ref_track(), vtt_segments(copy, 180000, plex)),
        "02-timestamp-map-per-segment": (ref_track(), vtt_segments(copy, 180000, local)),
        "03-whole-file-last-scene-cut": (ref_track(), [srt(copy_lines(12000)[:10])]),
        # The copy's cut is known (SPEC 6.7): shown moved to it until dialogue arrives, then fitted as usual.
        "04-cut-until-dialogue": (cut_track(), [srt(copy_lines(5000)[:6])], {"edition": "Theatrical Cut"}),
    }
    out = {}
    for name, (track, feeds, *rest) in cases.items():
        cut = rest[0] if rest else {}
        session = fk.Session(track, fk.TS_ZERO, None, cut.get("edition"), cut.get("duration_ms"))
        states = [{"track": session.track, "fitted": session.fitted, "stats": session.stats}]
        for f in feeds:
            session.add_subtitles(f)
            states.append({"track": session.track, "fitted": session.fitted, "stats": session.stats})
        out[name] = {"track": track, "ts_zero": fk.TS_ZERO, **cut, "feeds": feeds, "expected": states}
    return out


def parse_cases():
    """SPEC 6.1: X-TIMESTAMP-MAP in an HLS WebVTT segment, with the default and another ts_zero; and SubRip as people
    really write it (missing blank lines, a byte order mark, Windows line ends)."""
    seg = "WEBVTT\nX-TIMESTAMP-MAP=LOCAL:00:00:10.000,MPEGTS:2700000\n\n00:00:10.500 --> 00:00:12.000\nHello.\n\n" \
          "00:00:05.000 --> 00:00:06.000\nBefore the start.\n"
    early = seg.replace("LOCAL:00:00:10.000", "LOCAL:00:00:30.000")  # times before the copy's start become 0
    plain = "WEBVTT\n\n00:00:10.500 --> 00:00:12.000\nNo map, no shift.\n"
    return [{"text": seg, "ts_zero": 900000, "expected": fk.parse_srt(seg)},
            {"text": seg, "ts_zero": 0, "expected": fk.parse_srt(seg, 0)},
            {"text": plain, "ts_zero": 900000, "expected": fk.parse_srt(plain)},
            {"text": early, "ts_zero": 900000, "expected": fk.parse_srt(early)}] + [
        {"text": t, "ts_zero": 900000, "expected": fk.parse_srt(t)} for t in (
            # SubRip missing the blank lines between cues: each timing line starts a cue, its number goes with it
            "1\n00:00:01,000 --> 00:00:02,000\nFirst.\n2\n00:00:03,000 --> 00:00:04,000\nSecond.\n"
            "00:00:05,000 --> 00:00:06,000\nNo number.\n\n4\n00:00:07,000 --> 00:00:08,000\nIn 1984\n",
            # byte order mark, Windows line ends, tags, a block with no timing line
            "\ufeff1\r\n00:00:01,000 --> 00:00:02,000\r\n<i>Hi</i> {\\an8}there\r\n\r\njunk\r\n\r\n"
            "2\r\n00:00:03,5 --> 00:00:04,25\r\nShort fractions\r\n",
            # Windows line ends in a cue of two lines
            "1\r\n00:00:01,000 --> 00:00:02,000\r\nOne\r\ntwo\r\n\r\n2\r\n00:00:03,000 --> 00:00:04,000\r\nThree\r\n",
            # tags never closed stay as written, and a closed one of the other kind after them still goes
            "1\n00:00:01,000 --> 00:00:02,000\n1 < 2 {\\an8}and {\\ <i>so on</i>\n<<<\n<>\n{\\}x\n",
            # hours no video has, and more digits than a number holds
            "1\n1234567:00:01,000 --> 00:00:02,000\nNever\n\n2\n99999999999999999999:00:01,000 --> 00:00:02,000\n"
            "Never\n\n3\n00:00:03,000 --> 00:00:04,000\nKept\n",
            # character references that name no character stay as written
            "WEBVTT\n\n00:01.000 --> 00:02.000\n&#65;&#0;&#x110000;&#99999999999999999999;&#xD800;&#x000000000041;\n")]


TV_NFO = """<?xml version="1.0" encoding="UTF-8" standalone="yes" ?>
<tvshow>
  <title>Example Show</title>
  <uniqueid type="tvdb" default="true">81189</uniqueid>
  <uniqueid type="imdb">tt0903747</uniqueid>
</tvshow>
"""
MOVIE_NFO = """<?xml version="1.0" encoding="UTF-8"?>
<movie>
  <title>Heat</title>
  <tmdbid>949</tmdbid>
  <uniqueid type="imdb" default="true">tt0113277</uniqueid>
</movie>
"""
EPISODE_NFO = "<episodedetails><title>Pilot</title><season>1</season><episode>1</episode></episodedetails>"


def identify_cases():
    """SPEC Appendix D: paths as servers and players see them (Plex, Jellyfin, Emby, Kodi, Radarr/Sonarr naming)."""
    cases = [
        {"path": "Movies/The Shawshank Redemption (1994) {imdb-tt0111161}/The Shawshank Redemption (1994).mkv"},
        {"path": "Movies/Heat (1995) [tmdbid-949]/Heat (1995) - 1080p.mkv"},
        {"path": "/media/movies/Alien (1979) [imdbid-tt0078748] [tmdbid-348]/Alien.mkv"},
        {"path": "D:\\Films\\Fargo (1996) tt0116282.mkv"},
        {"path": "Movies/Heat (1995)/movie.mkv"},
        {"path": "Movies/Heat (1995)/Heat.mkv", "nfo": MOVIE_NFO},
        {"path": "Movies/Some Film/Some Film.mkv", "nfo": "https://www.themoviedb.org/movie/603-the-matrix"},
        {"path": "Blade.Runner.2049.2017.1080p.BluRay.x264-GROUP.mkv"},
        {"path": "2001.A.Space.Odyssey.1968.REMASTERED.mkv"},
        {"path": "1917 (2019).mp4"},
        {"path": "Charlotte's Web.avi"},
        {"path": "Mr. Smith Goes to Washington (1939).mkv"},
        {"path": "The_Thing_1982_DVDRip.avi"},
        {"path": "Home Videos/Christmas morning.mov"},
        {"path": "Movies/{imdb-tt0099785}/{imdb-tt0099785}.mkv"},
        {"path": "Movies/Bad Tag [imdbid-12345]/Bad Tag.mkv"},
        {"path": "TV/Breaking Bad (2008) [tvdbid-81189]/Season 01/Breaking Bad - S01E02 - Cat's in the Bag.mkv"},
        {"path": "TV/It's Always Sunny in Philadelphia {imdb-tt0472954}/Season 03/S03E04.mkv"},
        {"path": "TV/The Office (US)/Season 2/the.office.us.2x05.hdtv.avi"},
        {"path": "TV/The Office (US) (2005)/Season 02/The Office (US) - S02E01.mkv"},
        {"path": "TV/Shameless (US)/Season 1/S01E01.mkv"},
        {"path": "Movies/(500) Days of Summer (2009)/(500) Days of Summer (2009).mkv"},
        {"path": "Movies/[REC] (2007)/[REC].mkv"},
        {"path": "Movies/Heat (1995) - [1080p]/Heat (1995) - [1080p].mkv"},
        {"path": "TV/Example Show/Season 1/Example Show - s01e01.mkv", "show_nfo": TV_NFO},
        {"path": "TV/Example Show/Specials/Example Show S00E03 Behind the Scenes.mkv", "show_nfo": TV_NFO},
        {"path": "TV/Example Show/Season 1/Pilot.mkv", "nfo": EPISODE_NFO, "show_nfo": TV_NFO},
        {"path": "TV/Doctor Who (2005) {tmdb-57243}/Season 4/Doctor.Who.2005.S04E01E02.720p.mkv"},
        {"path": "TV/Daily Show/Season 2024/The Daily Show 2024-01-15.mkv"},
        {"path": "Shows/Twin Peaks/s1e1.mkv"},
        # shows named by date, and by a number with no season: episodes, though which one isn't known
        {"path": "TV/The Daily Show/The Daily Show - 2024-03-05 - A Guest.mkv"},
        {"path": "The.Daily.Show.2024.03.05.A.Guest.1080p.WEB.h264-GROUP.mkv"},
        {"path": "TV/Jeopardy! {tvdb-77075}/Season 2024/2024-03-05.mkv"},
        {"path": "TV/Example Show/Example Show 2024_03_05.mkv", "show_nfo": TV_NFO},
        {"path": "2024-03-05.mkv"},
        {"path": "Home Videos/Trip 2024-13-05.mov"},
        {"path": "Movies/Film.2012.10.10bit.mkv"},
        {"path": "Anime/One Piece/[SubsPlease] One Piece - 1071 (1080p) [ABCD1234].mkv"},
        {"path": "Anime/Naruto/Naruto - 012 - Enter Naruto.mkv"},
        {"path": "Anime/Bleach/[Group] Bleach - 12v2.mkv"},
        {"path": "Anime/Bleach/Bleach - 12.mkv"},
        {"path": "Anime/Example Show/Example Show - 12.mkv", "show_nfo": TV_NFO},
        {"path": "TV/Example Show {imdb-tt0903747}/Season 1/Example Show - 03.mkv"},
        {"path": "Movies/Zack Snyder - 300 (2006).mkv"},
        {"path": "Movies/Francois Truffaut - 400 Blows.mkv"},
        {"path": "Movies/Star Wars - 04 - A New Hope.mkv"},
        {"path": "Movies/Blade Runner - 2049.mkv"},
        {"path": "Anime/Show/[Group] - 05.mkv"},
        {"path": "TV/Example Show/Example Show - S01E02 - 2024-03-05.mkv"},
        {"path": "Resolution.1920x1080.Test.mkv"},
        {"path": ""},
    ]
    for c in cases:
        c["expected"] = fk.identify(c["path"], c.get("nfo"), c.get("show_nfo"))
    return cases


def follow_cases():
    """SPEC 10.2: a second screen following reports. Steps are a report (with what the clock did) or a look."""
    notes = [note(f"n{i}", s) for i, s in enumerate([60, 120, 300, 302, 600, 900], 1)]
    for n in notes:
        n["duration_ms"] = 10_000
    P = "plex-1/42764"

    def run(name, steps, ns=notes):
        f = fk.Follower(ns)
        out = []
        for st in steps:
            if "report" in st:
                r = st["report"]
                did = f.report(st["at"], r.get("item"), r["state"], r["position_ms"], r.get("rate", 1.0))
                out.append({"at": st["at"], "report": r, "did": did})
            else:
                out.append({"at": st["at"], "expected": f.at(st["at"])})
        return {"name": name, "notes": ns, "steps": out}

    def rep(at, pos, state="playing", item=P, **kw):
        return {"at": at, "report": {"item": item, "state": state, "position_ms": pos, **kw}}

    def look(at):
        return {"at": at}

    return [
        run("half speed, late report must not rewind", [rep(0, 100000, rate=0.5), rep(10000, 103600, rate=0.5),
                                                       look(10000), look(11000), look(12000), look(13000)], []),
        run("start partway, then play on", [rep(1_000, 65_000), look(1_000), look(5_000), look(25_000)]),
        run("small differences are eased, never jumped", [rep(0, 100_000), rep(10_000, 111_000), look(10_000),
                                                           look(11_000), look(12_000), look(20_000),
                                                           rep(30_000, 130_200), look(30_000), look(32_000)]),
        run("pause stops the clock, play starts it", [rep(0, 290_000), rep(5_000, 295_000, "paused"),
                                                      look(60_000), rep(61_000, 295_000), look(68_000),
                                                      look(73_000)]),
        run("seek forward skips, seek back forgets", [rep(0, 50_000), look(15_000), rep(20_000, 599_000),
                                                     look(20_000), look(22_000), rep(30_000, 110_000), look(30_000),
                                                     look(45_000)]),
        run("a lost screen stops, and comes back with a jump", [rep(0, 0), look(29_000), look(31_000),
                                                                 look(90_000), rep(100_000, 130_000),
                                                                 look(100_000)]),
        run("another title starts afresh, stop clears", [rep(0, 125_000), look(1_000),
                                                         rep(2_000, 5_000, item="plex-1/99"), look(2_000),
                                                         rep(3_000, 0, "stopped", item=None), look(3_000)]),
        run("buffering holds, double speed runs fast", [rep(0, 55_000, rate=2.0), look(5_000),
                                                         rep(6_000, 67_000, "buffering", rate=2.0),
                                                         look(9_000), rep(9_500, 67_000, rate=2.0), look(10_500)]),
        run("no notes is fine", [rep(0, 1_000), look(1_000)], ns=[]),
    ]


def pick_cases():
    def s(sid, player, state="playing", mine=True):
        return {"id": sid, "mine": mine, "state": state, "player": {"id": player, "name": player.title()}}

    cases = [
        {"sessions": [], "player": None},
        {"sessions": [s("a", "den", mine=False)], "player": None},
        {"sessions": [s("a", "den", mine=False), s("b", "living room")], "player": None},
        {"sessions": [s("a", "den"), s("b", "living room")], "player": None},
        {"sessions": [s("a", "den"), s("b", "living room")], "player": "living room"},
        {"sessions": [s("a", "den", "paused"), s("b", "living room")], "player": None},
        {"sessions": [s("a", "den", "paused"), s("b", "living room", "paused")], "player": "kitchen"},
    ]
    for c in cases:
        c["expected"] = fk.pick_session(c["sessions"], c["player"])
    return cases


def _pattern(n: int) -> bytes:
    return bytes((i * 31 + 7) & 255 for i in range(n))


def hash_cases():
    """SPEC Appendix D: file i-th byte is (i * 31 + 7) mod 256; head and tail are its first and last 64 KiB."""
    out = []
    for size in (0, 1, 13, 65536, 65541, 131072, 200003):
        data = _pattern(size)
        n = min(fk.HASH_CHUNK, size)
        out.append({"size": size, "expected": fk.hash_parts(size, data[:n], data[size - n:])})
    return out


# ---- Quality tiers (SPEC 3.8): the adversarial suite the rule was designed against. -------------------------
_QW = ("harbor violin glacier lantern meadow falcon copper willow thunder orchid canyon ember marble saddle pepper "
       "quartz ribbon tundra velvet walnut zephyr anchor bramble cobalt dahlia fennel garnet hollow indigo juniper").split()
M = 60_000


def _qtext(i):
    # distinct notes share no telling words, so none reads as a repeat of another
    return " ".join(f"{_QW[(i * 7 + k * 3) % len(_QW)]}{i}" for k in range(5)).capitalize() + "."


def _qnote(i, t, rev=True, sp=False, url="https://en.wikipedia.org/w/index.php?oldid=1", text=None, **extra):
    text = text or _qtext(i)
    n = {"id": f"n{i}", "start_ms": int(t), "duration_ms": 8000, "anchor": {"text": "x", "cue_start_ms": int(t)},
         "lang": "en", "text": text, "sources": [{"name": "W", "url": url, "quote": text + " says the source"}],
         "origin": "ai", "reviewed": rev}
    if sp:
        n["spoiler"] = True
    n.update(extra)
    return n


def _every(step_min, n, rt_min=120, start=0.5, **kw):
    return [_qnote(i, (start + i * step_min) * M, **kw) for i in range(n) if start + i * step_min < rt_min]


def _qtitle(notes, rt=120 * M, master=True, kit=False, quiet=None):
    b = {"format": "factrack-bundle/0.2", "title": "Example", "ids": {"imdb": "tt0000001"},
         "license": "CC-BY-SA-4.0", "notes": notes,
         "official": [n["id"] for n in notes if n["reviewed"] is True and not n.get("spoiler")] if master else []}
    if rt:
        b["reference"] = {"runtime_ms": int(rt)}
    if kit:
        b["checks"] = {"timing": {"checked": "2026-12-04", "runtime_ms": int(rt), "quiet": quiet or [],
                                  "notes": {n["id"]: n["start_ms"] for n in notes}},
                       "signoff": {"en": {"by": "reviewer", "checked": "2026-12-04",
                                          "notes": fk.master_fingerprint(b, "en")}}}
    return b


LIKED = {"people": {"up": 18, "down": 2}, "notes": {}}


def quality_cases():
    cases = []

    def case(name, b, ratings=LIKED, lang="en"):
        cases.append({"name": name, "bundle": b, "lang": lang, "ratings": ratings,
                      "expected": fk.quality(b, lang, ratings)})

    def moved(b):
        b["notes"][0]["start_ms"] += 1000
        return b

    def master_cut(b, k):
        b["official"] = b["official"][:k]
        return b

    case("empty track", _qtitle([]))
    case("one AI note", _qtitle([_qnote(0, M, rev=False)]))
    case("40 AI notes, none checked", _qtitle(_every(3, 40, rev=False), master=False))
    case("checked fact every 8 min, no master", _qtitle(_every(8, 15), master=False))
    case("every 4 min with master, plain Wikipedia links", _qtitle(_every(4, 30, url="https://en.wikipedia.org/wiki/T")))
    case("every 4 min with master, permanent links", _qtitle(_every(4, 30)))
    case("same plus 10 unchecked AI notes", _qtitle(_every(4, 30) + [_qnote(100 + i, (i * 12 + 2) * M, rev=False) for i in range(10)]))
    case("every 2 min, no timing check", _qtitle(_every(2, 60)))
    case("every 2 min, timing check and sign-off", _qtitle(_every(2, 60), kit=True))
    case("40 facts in the first 10 min, then one per 14 min", _qtitle([_qnote(i, i * 15000) for i in range(40)] + [_qnote(100 + i, (10 + 14 * i) * M) for i in range(8)]))
    case("the same fact 30 times in the master", _qtitle([_qnote(i, (i * 4 + 1) * M, text="Bruce Willis did his own stunts on the tower roof") for i in range(30)]))
    case("no running time", _qtitle(_every(2, 60), rt=None))
    case("last 30 min all spoilers, kept out of the master", _qtitle([_qnote(i, (0.5 + i * 2) * M, sp=i * 2 >= 90) for i in range(60)], kit=True))
    case("25-min silent opening, no timing check", _qtitle([n for n in _every(2, 60) if n["start_ms"] > 25 * M]))
    case("25-min silent opening, found by the timing check", _qtitle([n for n in _every(2, 60) if n["start_ms"] > 25 * M], kit=True, quiet=[[0, 25 * M]]))
    case("silent opening, but a note moved since the check", moved(_qtitle([n for n in _every(2, 60) if n["start_ms"] > 25 * M], kit=True, quiet=[[0, 25 * M]])))
    case("a note voted down 5 to 1", _qtitle(_every(2, 60), kit=True), dict(LIKED, notes={"n3": {"up": 1, "down": 5}}))
    case("2 down votes only", _qtitle(_every(2, 60), kit=True), dict(LIKED, notes={"n3": {"up": 0, "down": 2}}))
    case("down votes on a removed note", _qtitle(_every(2, 60), kit=True), dict(LIKED, notes={"gone": {"up": 0, "down": 9}}))
    case("raw down votes the ranking doesn't count", _qtitle(_every(2, 60), kit=True),
         dict(LIKED, notes={"n3": {"up": 0, "down": 6}}, counted={"n3": {"up": 1, "down": 1}}, voters=4))
    case("counted down votes on a master note", _qtitle(_every(2, 60), kit=True),
         dict(LIKED, notes={"n3": {"up": 1, "down": 2}}, counted={"n3": {"up": 1, "down": 4}}, voters=5))
    off = _qtitle(_every(2, 60), kit=True)
    off["official"] = [i for i in off["official"] if i != "n3"]  # voted off: published without it (3.9)
    off["checks"]["signoff"]["en"]["notes"] = fk.master_fingerprint(off, "en")  # signed off as published
    case("down votes on a note voted off the master", off, dict(LIKED, notes={"n3": {"up": 0, "down": 9}}))
    case("master changed after the sign-off", master_cut(_qtitle(_every(2, 60), kit=True), 59))
    case("nobody has rated it", _qtitle(_every(2, 60), kit=True), None)
    case("9 people rated it", _qtitle(_every(2, 60), kit=True), {"people": {"up": 9, "down": 0}})
    case("70% liked it", _qtitle(_every(2, 60), kit=True), {"people": {"up": 14, "down": 6}})
    case("one fact per 3 min: too few overall", _qtitle(_every(3, 40), kit=True))
    case("22-min episode, fact every 2.5 min", _qtitle(_every(2.5, 9, rt_min=22), rt=22 * M))
    case("20.5-min episode, last fact at 18.5 min", _qtitle(_every(2, 10, rt_min=20.5), rt=20.5 * M))
    case("5-min short, 3 facts, all else perfect", _qtitle(_every(1.5, 3, rt_min=5), rt=5 * M, kit=True))
    case("3-hour film, fact every 4 min", _qtitle(_every(4, 45, rt_min=180), rt=180 * M))
    case("master covers only the first hour", master_cut(_qtitle(_every(2, 60)), 30))
    case("fan-wiki proof", _qtitle(_every(4, 30, url="https://x.fandom.com/wiki/T")))
    case("a year the proof doesn't give", _qtitle([dict(n, text=n["text"] + " In 1987.") for n in _every(4, 30)]))
    case("reviewed is the string true", _qtitle([dict(n, reviewed="true") for n in _every(4, 30)], master=False))
    case("Spanish: checked words, unchecked fact", _qtitle([_qnote(i, (i * 4 + 1) * M, rev=False, translations={"es": {"text": f"hecho {i}", "origin": "human", "reviewed": True}}) for i in range(30)], master=False), lang="es")
    case("Spanish: fact and words checked", _qtitle([_qnote(i, (i * 4 + 1) * M, translations={"es": {"text": f"hecho numero {i}", "origin": "human", "reviewed": True}}) for i in range(30)]), lang="es")
    case("Spanish asked, English only", _qtitle(_every(4, 30)), lang="es")
    case("a note with no proof", _qtitle([dict(_qnote(0, M), sources=[])]))
    case("filler that people checked (the rule can't judge interest)", _qtitle([_qnote(i, (0.5 + i * 2) * M, text=f"This is scene number {i}.") for i in range(60)], kit=True))
    return cases


def long_cut_case():
    """A theatrical cut 25 minutes shorter than the director's cut the notes were timed on (SPEC 6.3 step 1): once
    the copy has lost more than the 15-minute search window, lines are looked for where the copy has been running,
    then anywhere. Notes in the cut scenes are hidden; the rest land on their own lines."""
    def word(k):  # made-up words, so no two lines share more than a word or two
        out = ""
        for _ in range(3):  # k written in syllables: every word is different
            out += "bdfgklmnprstvz"[k % 14] + "aeiou"[(k // 14) % 5]
            k //= 70
        return out
    lines = [(60 * k + 20, " ".join(word(k * 4 + j) for j in range(4)).capitalize() + ".") for k in range(70)]
    cut = range(12, 37)  # minutes 12 to 36 are not in this copy
    notes = []
    for k in range(2, 70, 4):
        t, text = lines[k]
        near = [{"text": lines[j][1], "cue_start_ms": lines[j][0] * 1000} for j in (k - 1, k + 1) if 0 <= j < 70]
        notes.append(note(f"m{k:02}", t, f"A note at minute {k}.", anchor={"text": text, "cue_start_ms": t * 1000,
                                                                              "near": near}))
    track = fk.compile_track(bundle(notes, [n["id"] for n in notes], runtime=70 * 60000), "all", "heavy")
    copy = [((t - (25 * 60 if k >= 37 else 0)) * 1000, (t - (25 * 60 if k >= 37 else 0)) * 1000 + 3000, text)
            for k, (t, text) in enumerate(lines) if k not in cut]
    return track, srt(copy)


def cut_track(editions=None, edition="Director's Cut"):
    """A track timed on a 3-hour director's cut, with a theatrical cut that drops 100-200 s and 400-450 s, and an
    extended edition 5 minutes longer."""
    track = ref_track()
    track["reference"] = {"runtime_ms": 10800000, "edition": edition, "release": "Example Blu-ray"}
    track["editions"] = editions if editions is not None else [
        {"edition": "Theatrical Cut", "runtime_ms": 8640000,
         "map": [[0, 100000, 5000], [200000, 400000, -95000], [450000, 530000, -145000]]},
        {"edition": "Extended Edition", "runtime_ms": 11100000, "map": [[0, 300000, 0], [300000, 530000, 37000]]}]
    track = {k: track[k] for k in ("format", "title", "ids", "episode", "reference", "editions", "license", "language",
                                    "selection", "notes") if k in track}
    return track


def cut_cases():
    """SPEC 6.7: a track moved to another cut by the copy's edition name or running time, without dialogue."""
    bad = [  # entries a Reader skips: each breaks a rule of 3.1
        {"edition": "", "runtime_ms": 8640000, "map": [[0, 100000, 0]]},
        {"edition": "Overlapping Cut", "runtime_ms": 8640000, "map": [[0, 100000, 0], [50000, 200000, 0]]},
        {"edition": "Backwards Cut", "runtime_ms": 8640000, "map": [[100000, 50000, 0]]},
        {"edition": "Before Zero Cut", "runtime_ms": 8640000, "map": [[0, 100000, -1]]},
        {"edition": "Empty Cut", "runtime_ms": 8640000, "map": []},
        {"edition": "Text Cut", "runtime_ms": "368200", "map": [[0, 100000, 0]]},
        {"edition": "Short Range Cut", "runtime_ms": 8640000, "map": [[0, 100000]]},
        {"edition": "Real Cut", "runtime_ms": 8640000, "map": [[0, 100000, 5000], [200000, 530000, -95000]]},
        "not an edition"]
    runs = [
        ("01-by-name", cut_track(), "Theatrical Cut", None),
        ("02-name-written-differently", cut_track(), "THEATRICAL version", None),
        ("03-reference-by-name", cut_track(), "Directors cut", 200000000),
        ("04-by-running-time", cut_track(), None, 8640000 + 420000),
        ("05-running-time-of-the-reference", cut_track(), None, 10800000 + 30000),
        ("06-ambiguous-running-time", cut_track(), None, 11160000),
        ("07-unknown-name-then-running-time", cut_track(), "Unrated", 8640000),
        ("08-name-matching-two-cuts", cut_track(edition="Theatrical Director's Cut"), "Theatrical", 8640000 + 1000),
        ("09-nothing-known", cut_track(), None, None),
        ("10-no-editions", cut_track(editions=[]), "Theatrical Cut", 8640000),
        ("11-untrusted-editions", cut_track(editions=bad), "Cut", 8640000),
        ("12-name-superset", cut_track(), "The Theatrical Cut (Remastered)", None),
        # A note ends with its scene in that cut (two ranges with one shift are one scene); a note whose scene ends
        # less than 2 s after it starts is hidden.
        ("13-scene-ends-at-the-cut", cut_track(editions=cut_track()["editions"] + [
            {"edition": "Broadcast Cut", "runtime_ms": 8000000,
             "map": [[0, 9000, 0], [100000, 200000, -50000], [200000, 300000, -50000], [300000, 400000, -40000]]}]),
         "Broadcast Cut", None),
    ]
    out = []
    for name, track, edition, duration in runs:
        moved, stats = fk.to_cut(track, edition, duration)
        out.append({"name": name, "track": track, "edition": edition, "duration_ms": duration,
                    "expected": {"track": moved, "stats": stats}})
        print(name, stats)
    return out


def timing_cases():
    """Copies that used to be placed wrongly: a whole film's dialogue, invented, with a note every few minutes."""
    rng = random.Random(1222)
    words = ("harbor lantern gravel copper willow engine marble thunder velvet cabin orchard signal timber window "
             "ferry castle barrel candle meadow anchor saddle pepper mirror tunnel").split()
    lines, at = [], 30_000
    while at < 6_000_000:
        lines.append((at, " ".join(w + str(rng.randrange(40)) for w in rng.sample(words, 5))))
        at += rng.randrange(2600, 9000, 10)
    notes = []
    for k in range(12):
        i = 20 + k * ((len(lines) - 40) // 11)
        notes.append({"id": f"t{k:02}", "text": "A note.", "start_ms": lines[i][0], "duration_ms": 6000,
                      "anchor": {"text": lines[i][1], "cue_start_ms": lines[i][0],
                                 "near": [{"text": lines[j][1], "cue_start_ms": lines[j][0]} for j in (i - 1, i + 1)]}})
    span = lines[-1][0] + 2000
    track = {"notes": notes, "reference": {"runtime_ms": span, "edition": "Extended Cut"},
             "editions": [{"edition": "Theatrical Cut", "runtime_ms": 4_500_000,
                           "map": [[0, 2_000_000, 0], [3_500_000, span, -1_500_000]]}]}

    def cues(f=lambda t: t, text=lambda t, x: x, keep=lambda t: True):
        return [{"start_ms": int(f(t)), "end_ms": int(f(t)) + 1900, "text": text(t, x)} for t, x in lines if keep(t)]

    def other(t, x):
        return "wort " + str(t // 10)

    def case(name, c, **copy_is):
        return dict({"name": name, "track": track, "cues": c}, **copy_is)
    pal = 24000 / 25025
    lone, last = notes[4]["anchor"], notes[10]
    twice = [d for c in cues(lambda t: t + 5000) for d in (c, dict(c, start_ms=c["start_ms"] + 40, end_ms=c["end_ms"] + 40))]
    dubbed = {n["anchor"]["cue_start_ms"] for n in notes[5:6]} | {x["cue_start_ms"] for x in notes[5]["anchor"]["near"]}
    film = cues(lambda t: t * 1.13 + 777, other)
    film[len(film) // 2]["text"] = lone["text"]
    forced = [c for c in cues(lambda t: t + 5000) if c["start_ms"] % 41 == 0][:20]
    forced[3]["text"] = lone["text"]
    early = cues(lambda t: t + 5000, keep=lambda t: t < 3_000_000)
    early[60]["text"] = last["anchor"]["text"]
    # Notes with no line but their anchor's, against subtitles that share a few of those by chance
    bare = dict(track, notes=[dict(n, anchor={k: n["anchor"][k] for k in ("text", "cue_start_ms")}) for n in notes])

    def shares(places, f=lambda t: t * 1.13 + 777):
        """Another film's subtitles, with the lines of the notes in `places` said at those times."""
        out = cues(f, other)
        out += [{"start_ms": int(at), "end_ms": int(at) + 1900, "text": notes[k]["anchor"]["text"]} for k, at in places.items()]
        return sorted(out, key=lambda c: c["start_ms"])

    def incomplete(end, again):
        """A subtitle file that stops at `end`, where the lines of the notes in `again` are also said earlier."""
        out = [c for c in cues(lambda t: t + 5000) if c["start_ms"] < end]
        for k, at in again.items():
            min(out, key=lambda c: abs(c["start_ms"] - at))["text"] = notes[k]["anchor"]["text"]
        return out
    ref = [n["start_ms"] for n in notes]

    def broken(speed=1):
        """The same speech in subtitles broken up another way, 5 s later. t03's line comes behind another in one cue:
        the lines beside it place it. Only the second half of t06's is matched, and nothing beside it: the notes around
        it place it. t00's is late the same way, with no note before it, and t08 and t09 are both 3 s later than the
        rest: those stay. So does t11, 2.5 s later with the lines beside it."""
        out, at = [], [lines.index((n["start_ms"], n["anchor"]["text"])) for n in notes]
        late = {at[8]: 3000, at[9]: 3000, **{j: 2500 for j in (at[11] - 1, at[11], at[11] + 1)}}
        silent = {j for k in (0, 6, 8, 9) for j in (at[k] - 1, at[k] + 1)}
        for i, (t, text) in enumerate(lines):
            start = int(t * speed) + 5000 + late.get(i, 0)
            cue = {"start_ms": start, "end_ms": start + 1900, "text": "[music]" if i in silent else text}
            if i == at[3]:
                out[-1].update(end_ms=cue["end_ms"], text=out[-1]["text"] + " " + text)
            elif i in (at[0], at[6]):
                words = text.split()
                out += [dict(cue, text=" ".join(words[:2])),
                        dict(cue, start_ms=start + 1800, end_ms=start + 3400, text=" ".join(words[2:]))]
            else:
                out.append(cue)
        return out
    return [
        case("lines-broken-up-another-way", broken()),
        case("lines-broken-up-another-way-pal", broken(pal)),
        case("every-cue-twice", twice),
        case("line-over-two-cues", [d for c in cues(lambda t: t + 5000) for d in (
            dict(c, end_ms=c["start_ms"] + 900, text=" ".join(c["text"].split()[:3])),
            dict(c, start_ms=c["start_ms"] + 950, text=" ".join(c["text"].split()[2:])))]),
        case("translated-12s-later", cues(lambda t: t + 12_000, other)),
        case("translated-pal-6s-later", cues(lambda t: t * pal + 6000, other)),
        case("translated-one-line-disagrees", cues(lambda t: t + 12_000, lambda t, x: other(t, x) if t != lines[400][0]
                                                   else lone["text"])),
        case("translated-90s-later-is-too-far", cues(lambda t: t + 90_000, other)),
        case("another-film-shares-one-line", film),
        case("forced-subtitles", forced),
        case("foreign-lines-left-untranslated", cues(lambda t: t + 5000, lambda t, x: "[speaking Elvish]" if t in dubbed else x)),
        case("late-line-heard-early-in-a-stream", early),
        case("scene-gone-from-a-long-cut", cues(lambda t: t if t < 2_000_000 else t - 1_500_000,
                                                keep=lambda t: not 2_000_000 <= t < 3_500_000)),
        case("translated-cut-by-name", cues(lambda t: t if t < 2_000_000 else t - 1_500_000, other,
                                            lambda t: not 2_000_000 <= t < 3_500_000), edition="Theatrical"),
        case("translated-cut-by-running-time", cues(lambda t: t if t < 2_000_000 else t - 1_500_000, other,
                                                    lambda t: not 2_000_000 <= t < 3_500_000), duration_ms=4_700_000),
        case("dialogue-beats-the-cut-name", cues(lambda t: t + 5000), edition="Theatrical"),
        case("second-half-only", cues(lambda t: t - 3_000_000, keep=lambda t: t >= 3_000_000)),
        case("logo-trimmed", cues(lambda t: t - ref[0] - 9000, keep=lambda t: t >= ref[0] + 9000)),
        case("stops-early-and-a-late-line-is-said-before", incomplete(ref[7], {7: ref[7] - 800_000})),
        case("stops-early-and-late-lines-are-said-long-before",
             incomplete(ref[2] - 1000, {9: ref[0] + 30_000, 10: ref[0] + 30_000 + ref[10] - ref[9]})),
        case("another-film-shares-three-lines", shares({2: ref[2] + 300_000, 5: ref[5] - 200_000, 9: ref[9] + 40_000}),
             track=bare),
        case("another-film-shares-two-lines-at-another-speed", shares({3: ref[3] * pal + 90_000, 8: ref[8] * pal + 90_000}),
             track=bare),
        case("two-lines-agree", shares({3: ref[3] + 90_000, 8: ref[8] + 90_000}), track=bare),
        case("another-film-shares-one-line-cut-by-name", shares({6: ref[6] + 70_000}), track=bare, edition="Theatrical"),
    ]


def live_cases():
    """The first pieces of a stream: one line is all there is to go by, and it says where the copy is (SPEC 6.5)."""
    track = next(c["track"] for c in timing_cases() if c["name"] == "another-film-shares-three-lines")
    line = track["notes"][9]
    at = line["start_ms"] + 64_000
    return [{"name": "one-line-so-far", "track": track, "feeds": [
        [{"start_ms": at, "end_ms": at + 2000, "text": line["anchor"]["text"]}],
        [{"start_ms": at + 3000, "end_ms": at + 5000, "text": "nothing any note knows"}]]}]


def fit_cases(path):
    """tests/vectors/fit.json: fitting cases with the dialogue given as cues, not text, so that cues no parser
    writes (blank, backwards, out of order, not cues at all) are covered. The inputs are kept; the expected
    results are worked out again from the reference library."""
    v = json.loads(path.read_text(encoding="utf-8"))
    ours = timing_cases()
    v["sync"] = [c for c in v["sync"] if c["name"] not in {o["name"] for o in ours}] + ours
    for c in v["sync"]:
        track, stats = fk.sync(c["track"], c["cues"], c.get("edition"), c.get("duration_ms"))
        c["expected"] = {"track": track, "stats": stats}
    for c in v["merge_bundles"]:
        c["expected"] = fk.merge_bundles(c["own"], c["community"], c["cues"])
    for c in v["merge_all"]:
        c["expected"] = fk.merge_all(c["bundles"], c["cues"])
    for c in v["fitting_cues"]:
        c["expected"] = fk.fitting_cues(c["cues"])
    for c in v["combined"]:
        c["expected_srt"] = fk.to_combined_srt(c["track"], c["cues"])
    live = live_cases()
    v["session"] = [c for c in v["session"] if c["name"] not in {x["name"] for x in live}] + live
    for c in v["session"]:
        s = fk.Session(c["track"])
        c["expected"] = [{"track": s.track, "fitted": s.fitted, "stats": s.stats}]
        for feed in c["feeds"]:
            s.add_cues(feed)
            c["expected"].append({"track": copy.deepcopy(s.track), "fitted": s.fitted, "stats": s.stats})
    return v


def main():
    vdir = ROOT / "tests" / "vectors"
    (vdir / "fit.json").write_text(json.dumps(fit_cases(vdir / "fit.json"), ensure_ascii=False,
                                              separators=(",", ":")) + "\n", encoding="utf-8")
    (vdir / "compile-categories.json").unlink(missing_ok=True)  # renamed: it holds every picking option now
    (vdir / "compile-options.json").write_text(json.dumps(option_cases(), indent=2, ensure_ascii=False) + "\n",
                                                  encoding="utf-8")
    plain_cases, combined_cases = render_cases()
    for f in sorted((vdir / "render").glob("*.json")):  # every render vector also as WebVTT
        if f.stem not in plain_cases:
            f.with_suffix(".vtt").write_text(fk.to_vtt(json.loads(f.read_text(encoding="utf-8"))), encoding="utf-8")
    for name, t in plain_cases.items():
        (vdir / "render" / f"{name}.json").write_text(json.dumps(t, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        (vdir / "render" / f"{name}.srt").write_text(fk.to_srt(t), encoding="utf-8")
        (vdir / "render" / f"{name}.vtt").write_text(fk.to_vtt(t), encoding="utf-8")
    (vdir / "render-combined").mkdir(exist_ok=True)
    for name, (t, dialogue) in combined_cases.items():
        (vdir / "render-combined" / f"{name}.json").write_text(json.dumps(
            {"track": t, "dialogue_srt": dialogue, "expected_srt": fk.to_combined_srt(t, fk.parse_srt(dialogue)),
             "expected_srt_no_italic": fk.to_combined_srt(t, fk.parse_srt(dialogue), italic=False)},
            indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (vdir / "quality.json").write_text(json.dumps(quality_cases(), ensure_ascii=False, separators=(",", ":")) + "\n",
                                       encoding="utf-8")
    (vdir / "cut.json").write_text(json.dumps(cut_cases(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (vdir / "merge.json").write_text(json.dumps(merge_cases(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (vdir / "identify.json").write_text(json.dumps(identify_cases(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (vdir / "follow.json").write_text(json.dumps({"follow": follow_cases(), "pick": pick_cases()}, indent=2,
                                                 ensure_ascii=False) + "\n", encoding="utf-8")
    (vdir / "hash.json").write_text(json.dumps(hash_cases(), indent=2) + "\n", encoding="utf-8")
    (vdir / "contribute.json").write_text(json.dumps(contribute_cases(), indent=2, ensure_ascii=False) + "\n",
                                          encoding="utf-8")
    for name, b in COMPILE.items():
        expected = {f"{s}-{lv}.{lang}": fk.compile_track(b, s, lv, lang)
                    for s in fk.SETS for lv in fk.LEVELS for lang in fk.languages(b)}
        (vdir / "compile").mkdir(parents=True, exist_ok=True)
        (vdir / "compile" / f"{name}.json").write_text(
            json.dumps({"bundle": b, "expected": expected}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (vdir / "session").mkdir(exist_ok=True)
    for name, case in session_cases().items():
        (vdir / "session" / f"{name}.json").write_text(json.dumps(case, indent=2, ensure_ascii=False) + "\n",
                                                        encoding="utf-8")
        print(name, [(st["fitted"], len(st["track"]["notes"])) for st in case["expected"]])
    (vdir / "parse-timestamp-map.json").write_text(json.dumps(parse_cases(), indent=2, ensure_ascii=False) + "\n",
                                                   encoding="utf-8")
    track = ref_track()
    for name, lines in SYNC.items():
        dialogue = srt(lines)
        fitted, stats = fk.sync(track, fk.parse_srt(dialogue))
        (vdir / "sync").mkdir(parents=True, exist_ok=True)
        (vdir / "sync" / f"{name}.json").write_text(json.dumps(
            {"track": track, "dialogue_srt": dialogue, "expected": {"track": fitted, "stats": stats}},
            indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(name, stats, [(n["id"], n["start_ms"], n["sync"]["method"]) for n in fitted["notes"]])
    for name, (track, dialogue) in {"05-repeated-line": repeat_case(), "06-uneven-drift": drift_case(),
                                    "14-editions-left-out": (cut_track(), srt(copy_lines(5000))),
                                    "15-long-cut": long_cut_case(),
                                    "08-japanese": japanese_case(), "09-webvtt-dialogue": webvtt_case(),
                                    **wrong_scene_cases()}.items():
        fitted, stats = fk.sync(track, fk.parse_srt(dialogue))
        (vdir / "sync" / f"{name}.json").write_text(json.dumps(
            {"track": track, "dialogue_srt": dialogue, "expected": {"track": fitted, "stats": stats}},
            indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        print(name, stats, [(n["id"], n["start_ms"], n["sync"]["method"]) for n in fitted["notes"]])


if __name__ == "__main__":
    main()
