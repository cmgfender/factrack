#!/usr/bin/env python3
"""Check Factrack files.

    python tools/validate.py                         # every title under tracks/
    python tools/validate.py tracks/movies/tt0111161 # one title folder
    python tools/validate.py some-note.json          # single files (note, title, bundle or track)

Needs `pip install jsonschema`. Prints plain-English problems and exits 1 if anything fails.
"""

from __future__ import annotations

import difflib
import json
import re
import sys
import unicodedata
from pathlib import Path

import jsonschema

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
from factrack_client import columns, cut_key  # noqa: E402

SCHEMAS = Path(__file__).resolve().parent.parent / "schema"
KINDS = {
    "factrack-note/0.2": "factrack-note-0.2",
    "factrack-fact/0.2": "factrack-fact-0.2",
    "factrack-title/0.2": "factrack-title-0.2",
    "factrack-bundle/0.2": "factrack-bundle-0.2",
    "factrack/0.2": "factrack-0.2",
    "factrack-index/0.2": "factrack-index-0.2",
    "factrack-listen/0.1": "factrack-listen-0.1",
}
MAX_CPS = 20  # characters per second a viewer can comfortably read


def normalize(s: str) -> str:
    """SPEC 3.4: decompose, drop accents, lowercase, keep only letters and digits (any script)."""
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.category(c).startswith("M")).lower()
    return re.sub(r" +", " ", "".join(c if c.isalnum() else " " for c in s)).strip()


def copied_from(text: str, quote: str) -> bool:
    a, b = normalize(text), normalize(quote)
    if columns(a) < 40:
        return False
    m = difflib.SequenceMatcher(None, a, b, autojunk=False)
    return m.find_longest_match(0, len(a), 0, len(b)).size >= 0.6 * len(a)


def schema_problems(obj: dict) -> list[str]:
    kind = KINDS.get(obj.get("format")) if isinstance(obj, dict) else None
    if kind is None:
        return [f"format must be one of: {', '.join(KINDS)}"]
    schema = json.loads((SCHEMAS / f"{kind}.schema.json").read_text(encoding="utf-8"))
    out = []
    for err in sorted(jsonschema.Draft202012Validator(schema).iter_errors(obj), key=lambda e: list(e.path)):
        where = "/".join(str(p) for p in err.path) or "(top level)"
        if err.validator == "pattern" and err.path and err.path[-1] == "url":
            continue  # note_problems says it in words
        out.append(f"{where}: {_plain(err)}")
    return out


def _plain(err) -> str:
    """A schema error in words a contributor can act on: never a regular expression or a long echo."""
    field = str(err.path[-1]) if err.path else ""
    v, inst = err.validator, err.instance
    short = lambda x: (lambda r: r if len(r) <= 40 else r[:37] + "…")(repr(x))  # noqa: E731
    if v == "maxLength":
        return f"too long: {err.validator_value} characters at most (this has {len(inst)})"
    if v == "minLength":
        return "is empty" if not inst else f"too short: at least {err.validator_value} characters"
    if v == "pattern":
        return {"text": "a note can't contain < > { }, tabs or line breaks",
                "lang": f"{short(inst)} isn't a language code like en or pt-BR",
                "id": f"{short(inst)} isn't a usable id (lowercase letters, digits and dashes)",
                "imdb": f"{short(inst)} isn't an IMDb id like tt0111161"}.get(field, f"{short(inst)} isn't in the right form")
    if v == "required":
        return err.message.replace("is a required property", "is missing")
    if v == "enum":
        return f"{short(inst)} isn't one of: {', '.join(map(str, err.validator_value))}"
    if v == "additionalProperties":
        return err.message.replace("Additional properties are not allowed", "not a field Factrack knows (check the spelling)")
    if v == "type":
        return f"{short(inst)} should be {'a ' if err.validator_value != 'array' else 'a list of '}{err.validator_value if err.validator_value != 'array' else 'items'}"
    return err.message if len(err.message) <= 200 else err.message[:200] + "…"


MAX_QUOTE = 400  # quotes are published with the note: keep them to what proves it
# Trivia sites aren't accepted as proof (CONTRIBUTING): their trivia is often unchecked, and the text isn't ours to copy
# (TV Tropes is CC BY-NC-SA, which can't be mixed into CC BY-SA notes). Copies of Wikipedia aren't either: link the
# Wikipedia article itself, at a permanent link.
TRIVIA_SITES = ("imdb.com", "imdb.to", "moviemistakes.com", "trivia.com", "mentalfloss.com", "tvtropes.org",
                "funtrivia.com", "factinate.com", "ranker.com", "cbr.com", "screenrant.com", "looper.com",
                "kiddle.co", "wikiwand.com", "dbpedia.org", "alchetron.com", "wikizero.com", "everybodywiki.com")


def trivia_site(url) -> bool:
    """True for a link to a trivia site (TRIVIA_SITES), or to one of its subdomains."""
    from urllib.parse import urlsplit
    try:
        host = (urlsplit(str(url or "").strip()).hostname or "").lower().rstrip(".")
    except ValueError:
        return False
    return any(host == d or host.endswith("." + d) for d in TRIVIA_SITES)


def only_trivia_sites(sources) -> bool:
    """True when a note has sources and every one links to a trivia site, so nothing accepted proves it."""
    links = [s.get("url") for s in sources or [] if isinstance(s, dict)]
    return bool(links) and all(trivia_site(u) for u in links)


TRIVIA_PROOF = ("its only proof is IMDb or another trivia site, which isn't accepted. Find the fact in Wikipedia, an "
                "interview, a news story or a book, and use that as the source")
TRIVIA_SOURCE = ("cites IMDb, another trivia site or a copy of Wikipedia, which isn't accepted as a source, even next to "
                 "others: its proof quote would republish their text. Remove that source, and if nothing else proves the "
                 "note, find the fact in Wikipedia, an interview, a news story or a book")


MAX_START_MS = 24 * 3600 * 1000  # nothing in the community repo runs longer than a day: a typo, not a time


def note_problems(n: dict, runtime: int | None = None) -> list[str]:
    """Rules a schema can't express, for one note."""
    out, nid = [], n.get("id")
    dur = n.get("duration_ms") or 0
    texts = [(n.get("lang", "en"), str(n.get("text", "")))]
    texts += [(lang, str(t.get("text", ""))) for lang, t in (n.get("translations") or {}).items() if isinstance(t, dict)]
    for lang, text in texts:
        if re.search(r"https?://", text):
            out.append(f"note {nid} ({lang}): put links in sources, not in the note text")
        width = columns(text)  # Chinese and Japanese characters count two: they take longer to read
        if dur and width * 1000 / dur > MAX_CPS:
            need = -(-width * 1000 // MAX_CPS) / 1000
            out.append(f"note {nid} ({lang}): too fast to read ({width} characters in {dur / 1000:g} s; "
                       f"allow at least {need:g} s)")
    for s in n.get("sources") or []:
        if not isinstance(s, dict):
            continue
        if len(str(s.get("quote", ""))) > MAX_QUOTE:
            out.append(f"note {nid}: the proof quote is longer than {MAX_QUOTE} characters; quote only the sentence or two that proves it")
        if s.get("url") and not re.match(r"https?://", str(s["url"])):
            out.append(f"note {nid}: a source link must start with https:// or http://")
        if copied_from(texts[0][1], str(s.get("quote", ""))):
            out.append(f"note {nid}: reword it; it copies the source sentence. Write the fact in your own words (never copy IMDb or other trivia text)")
    bad = [s.get("url") for s in n.get("sources") or [] if isinstance(s, dict) and trivia_site(s.get("url"))]
    if bad:
        out.append(f"note {nid} {TRIVIA_SOURCE} ({', '.join(map(str, bad))})")
    if (n.get("translations") or {}).get(n.get("lang", "en")):
        out.append(f"note {nid}: a translation can't be in the note's own language")
    if isinstance(n.get("start_ms"), int) and n["start_ms"] > MAX_START_MS:
        out.append(f"note {nid} starts more than 24 hours in: check its time")
    if runtime and isinstance(n.get("start_ms"), int) and n["start_ms"] > runtime:
        out.append(f"note {nid} starts after the end of the film")
    return out


def title_problems(title: dict, notes: dict[str, dict], facts: dict[str, dict] | None = None) -> list[str]:
    out = []
    for nid in title.get("official", []):
        if nid in (facts or {}) and nid not in notes:
            out.append(f"official list names {nid}, which has no time yet: place it first (tools/place.py)")
        elif nid not in notes:
            out.append(f"official list names note {nid}, which doesn't exist")
        elif not notes[nid].get("reviewed"):
            out.append(f"note {nid} is in the official list but isn't reviewed")
    return out


def expected_dir(title: dict) -> str | None:
    """SPEC 9.1: the IMDb id when there is one, else tmdb-{id} (or tvdb-{id} for a show)."""
    ids = title.get("ids") or {}
    ep = title.get("episode")
    key = ids.get("imdb") or (f"tmdb-{ids['tmdb']}" if ids.get("tmdb") else None) or (
        f"tvdb-{ids['tvdb']}" if ep and ids.get("tvdb") else None)
    if not key:
        return None
    return f"tv/{key}/s{ep['season']:02}e{ep['episode']:02}" if ep else f"movies/{key}"



def edition_problems(title: dict) -> list[str]:
    """Rules for `editions` (SPEC 3.1) that the schema can't express."""
    out = []
    ref = title.get("reference") or {}
    eds = title.get("editions")
    if not isinstance(eds, list):
        return out
    if eds and not ref.get("edition"):
        out.append("a title with editions should name its own cut in reference.edition")
    keys = [cut_key(ref.get("edition"))]
    for k, e in enumerate(eds):
        if not isinstance(e, dict) or not isinstance(e.get("map"), list):
            continue
        name = e.get("edition")
        if cut_key(name) in keys:
            out.append(f"editions[{k}] ({name}): another cut has the same name")
        keys.append(cut_key(name))
        end = 0
        for r in e["map"]:
            if not (isinstance(r, list) and len(r) == 3 and all(isinstance(x, int) for x in r)):
                break
            a, b, s = r
            if a < end or b <= a:
                out.append(f"editions[{k}] ({name}): ranges must be sorted and not overlap ({r})")
            elif a + s < 0:
                out.append(f"editions[{k}] ({name}): range {r} would start before 0")
            elif isinstance(e.get("runtime_ms"), int) and a + s > e["runtime_ms"]:
                out.append(f"editions[{k}] ({name}): range {r} starts after that cut's runtime")
            end = max(end, b)
    return out

def listen_problems(doc, runtime=None) -> list[str]:
    """SPEC 6.8: lines in time order, at least 5 s apart; codes in word order; no line past the reference's end."""
    if not isinstance(doc, dict) or not isinstance(doc.get("lines"), list):
        return []
    out, last = [], None
    for k, ln in enumerate(doc["lines"]):
        if not isinstance(ln, dict) or not isinstance(ln.get("t"), int):
            continue
        t = ln["t"]
        if last is not None and t - last < 5000:
            out.append(f"lines[{k}]: starts {t - last} ms after the line before (at least 5000)")
        if isinstance(runtime, int) and t > runtime:
            out.append(f"lines[{k}]: starts after the reference's runtime")
        js = [c[0] for c in ln.get("c") or [] if isinstance(c, list) and c and isinstance(c[0], int)]
        if js != sorted(js):
            out.append(f"lines[{k}]: codes must be in word order")
        last = t
    return out


def check_title_dir(d: Path) -> list[str]:
    """A title folder: title.json plus notes/{id}.json."""
    problems = []
    tpath = d / "title.json"
    try:
        title = json.loads(tpath.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return ["missing title.json"]
    except json.JSONDecodeError as e:
        return [f"title.json is not valid JSON: {e}"]
    problems += [f"title.json: {p}" for p in schema_problems(title)]
    parts = d.resolve().as_posix().split("/")
    if "tracks" in parts:
        rel = "/".join(parts[len(parts) - parts[::-1].index("tracks"):])
        exp = expected_dir(title)
        if exp and rel != exp:
            problems.append(f"folder should be tracks/{exp} (it's tracks/{rel})")
    notes = {}
    runtime = (title.get("reference") or {}).get("runtime_ms")
    problems += [f"title.json: {p}" for p in edition_problems(title)]
    for p in sorted((d / "notes").glob("*.json")):
        try:
            n = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"notes/{p.name}: not valid JSON: {e}")
            continue
        found = schema_problems(n) + note_problems(n, runtime)
        if isinstance(n, dict) and n.get("format") == "factrack-fact/0.2":
            found.append("this is a fact without a time: it goes in facts/, or give it a time with tools/place.py")
        if n.get("id") != p.stem:
            found.append(f"the file name must be the note id ({n.get('id')}.json)")
        problems += [f"notes/{p.name}: {x}" for x in found]
        notes[p.stem] = n
    facts = {}  # facts without a time yet (SPEC 3.7): checked like notes, never published as notes
    for p in sorted((d / "facts").glob("*.json")):
        try:
            n = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"facts/{p.name}: not valid JSON: {e}")
            continue
        found = schema_problems(n) + note_problems(n)
        if isinstance(n, dict) and n.get("format") != "factrack-fact/0.2":
            found.append("a file in facts/ must be a fact (format factrack-fact/0.2); a note with a time goes in notes/")
        if n.get("id") != p.stem:
            found.append(f"the file name must be the fact id ({n.get('id')}.json)")
        if p.stem in notes:
            found.append(f"a note called {p.stem} already exists: a placed fact moves to notes/ and leaves facts/")
        problems += [f"facts/{p.name}: {x}" for x in found]
        facts[p.stem] = n
    problems += title_problems(title, notes, facts)
    listens = set(d.glob("listen.*.json"))
    for p in sorted(listens):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
        except json.JSONDecodeError as e:
            problems.append(f"{p.name}: not valid JSON: {e}")
            continue
        problems += [f"{p.name}: {x}" for x in schema_problems(doc) + listen_problems(doc, runtime)]
        if isinstance(doc, dict) and p.name != f"listen.{doc.get('lang')}.json":
            problems.append(f"{p.name}: the file name must be listen.{{lang}}.json (lang is {doc.get('lang')!r})")
    for other in sorted(set(d.iterdir()) - {tpath, d / "notes", d / "facts"} - listens):
        problems.append(f"unexpected file {other.name}: a title folder holds title.json, notes/, facts/ and "
                        "listen.{lang}.json only")
    return problems


def check_file(path: Path) -> list[str]:
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        return [f"not valid JSON: {e}"]
    return check_file_obj(obj)


def check_file_obj(obj: dict) -> list[str]:
    problems = schema_problems(obj)
    if obj.get("format") in ("factrack-note/0.2", "factrack-fact/0.2"):
        problems += note_problems(obj)
    elif obj.get("format") == "factrack-listen/0.1":
        problems += listen_problems(obj)
    elif obj.get("format") in ("factrack-bundle/0.2", "factrack/0.2"):
        runtime = (obj.get("reference") or {}).get("runtime_ms")
        for n in obj.get("notes") or []:
            problems += note_problems(n, runtime)
        if obj.get("format") == "factrack-bundle/0.2":
            problems += title_problems(obj, {n.get("id"): n for n in obj.get("notes") or []})
    return problems


def title_dirs(root: Path) -> list[Path]:
    return sorted(p.parent for p in root.rglob("title.json"))


def main(argv: list[str]) -> int:
    targets = [Path(a) for a in argv] or title_dirs(Path("tracks"))
    failed = 0
    for t in targets:
        dirs = [t] if (t / "title.json").exists() else title_dirs(t) if t.is_dir() else None
        for item in dirs if dirs is not None else [t]:
            problems = check_title_dir(item) if item.is_dir() else check_file(item)
            print(("✗ " if problems else "✓ ") + str(item))
            for p in problems:
                print("    " + p)
            failed += bool(problems)
    print("\nAll good." if not failed else f"\n{failed} failed.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
