#!/usr/bin/env python3
"""Place facts waiting for a time automatically, from subtitles fetched from OpenSubtitles. Run nightly by
.github/workflows/place-facts.yml; each title it places gets a pull request that a maintainer checks.

    python tools/auto_place.py --max 5            # place facts for up to 5 titles, oldest waiting first
    python tools/auto_place.py --title tracks/movies/tt0085334 --subs copy.srt   # try it with a file you have

Needs OPENSUBTITLES_API_KEY (and OPENSUBTITLES_USERNAME / OPENSUBTITLES_PASSWORD for more downloads a day) unless
--subs is given. One subtitle download per title, whatever its number of facts. The subtitles are only read, never
written into the repository (they aren't ours to publish).

A fact is placed only when its moment is clear: the line its writer remembered is said exactly once in the copy
(near the time they gave, if any). Everything else stays waiting, and the pull request lists the best lines found
from its hints so a person can pick one.
Prints a JSON summary: [{"title", "placed": [{"id", "at", "line", "how"}], "left": [{"id", "options"}]}].
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import place  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
from factrack_client import parse_srt, similar  # noqa: E402

API = "https://api.opensubtitles.com/api/v1"
AGENT = "Factrack v0.2"  # OpenSubtitles asks every client to name itself; nothing about the person running it
NEAR_ABOUT_MS = 5 * 60_000  # "around 25:40" in the writer's copy: look this far either side first
SURE_COVER = 0.8  # the cue must say at least this much of the remembered line


class Quota(Exception):
    """OpenSubtitles says no more downloads today: stop, and try the rest tomorrow."""


class OpenSubtitles:
    def __init__(self, key: str, user: str = "", password: str = "", opener=urllib.request.urlopen):
        self.key, self.user, self.password, self.open, self.token, self.base = key, user, password, opener, None, API

    def _call(self, method: str, path: str, query: dict | None = None, body: dict | None = None, raw_url: str = ""):
        url = raw_url or self.base + path + ("?" + "&".join(f"{k}={v}" for k, v in sorted(query.items())) if query else "")
        headers = {"Api-Key": self.key, "User-Agent": AGENT, "Accept": "*/*"}
        if self.token and not raw_url:
            headers["Authorization"] = f"Bearer {self.token}"
        data = None
        if body is not None:
            data, headers["Content-Type"] = json.dumps(body).encode(), "application/json"
        req = urllib.request.Request(url, data=data, headers=headers if not raw_url else {"User-Agent": AGENT},
                                     method=method)
        try:
            with self.open(req, timeout=60) as r:
                payload = r.read()
        except urllib.error.HTTPError as e:
            if e.code in (406, 429) and path == "/download":
                raise Quota(f"OpenSubtitles download limit reached ({e.code})") from e
            raise
        return payload if raw_url else json.loads(payload or b"{}")

    def login(self) -> None:
        if self.user and self.password and not self.token:
            r = self._call("POST", "/login", body={"username": self.user, "password": self.password})
            self.token = r.get("token")
            if r.get("base_url"):
                self.base = f"https://{r['base_url']}/api/v1"

    def search(self, title: dict, lang: str) -> list[dict]:
        ids, ep = title.get("ids") or {}, title.get("episode")
        q = {"languages": lang.split("-")[0].lower(), "order_by": "download_count"}
        imdb = str(ids.get("imdb") or "")[2:].lstrip("0") if str(ids.get("imdb") or "").startswith("tt") else ""
        if ep:
            if imdb:
                q["parent_imdb_id"] = imdb
            elif ids.get("tmdb"):
                q["parent_tmdb_id"] = ids["tmdb"]
            else:
                return []
            q["season_number"], q["episode_number"] = ep["season"], ep["episode"]
        elif imdb:
            q["imdb_id"] = imdb
        elif ids.get("tmdb"):
            q["tmdb_id"] = ids["tmdb"]
        else:
            return []
        return (self._call("GET", "/subtitles", q) or {}).get("data") or []

    def download(self, file_id: int) -> str:
        r = self._call("POST", "/download", body={"file_id": file_id})
        if not r.get("link"):
            raise Quota(r.get("message") or "OpenSubtitles gave no download link")
        return self._call("GET", "", raw_url=r["link"]).decode("utf-8-sig", errors="replace")


def best_file(results: list[dict], reference: dict | None) -> tuple[int, str] | None:
    """The subtitle most likely to time well: made by a person, not for the hard of hearing (sound cues aren't
    dialogue), the release the notes were timed on when it says, then the most downloaded."""
    ref_release = str((reference or {}).get("release") or "").lower()

    def rank(a):
        rel = str(a.get("release") or "").lower()
        return (bool(a.get("machine_translated") or a.get("ai_translated")), bool(a.get("hearing_impaired")),
                not (ref_release and ref_release in rel), -int(a.get("download_count") or 0))
    files = [(rank(a), f["file_id"], str(a.get("release") or ""))
             for a in (x.get("attributes") or {} for x in results) for f in (a.get("files") or [])[:1]
             if isinstance(f.get("file_id"), int)]
    if not files:
        return None
    _, fid, rel = min(files)
    return fid, rel


def _cover(hint: str, line: str) -> float:
    """How much of the remembered line this cue says: shared words over the hint's words."""
    from factrack_client import normalize
    h, pool = normalize(hint), list(normalize(line))
    n = 0
    for w in h:
        if w in pool:
            pool.remove(w)
            n += 1
    return n / len(h) if h else 0.0


def decide(copy: place.Copy, fact: dict) -> tuple[int | None, str, list[int]]:
    """(cue to place on or None, "sure" or "", the best cues for a person to pick from).

    Only the line its writer remembered can place a fact on its own: scene words find the right topic far more often
    than the right moment (a "furnace" scene hint finds every furnace line), and a note on the wrong scene is worse
    than none. Those matches are only offered to a person."""
    where = fact.get("where") if isinstance(fact.get("where"), dict) else {}
    line = str(where.get("line") or "")
    about = where.get("about_ms") if isinstance(where.get("about_ms"), int) else None
    hinted = bool(line or where.get("scene") or about is not None)
    options = [i for i, _ in place.suggest(copy, fact, [])] if hinted else []
    if line:
        hits = [i for i, c in enumerate(copy.cues) if similar(line, c["text"])]
        if about is not None and len(hits) > 1:
            hits = [i for i in hits if abs(copy.cues[i]["start_ms"] - about) <= NEAR_ABOUT_MS] or hits
        full = [i for i in hits if _cover(line, copy.cues[i]["text"]) >= SURE_COVER]
        if len(full) == 1:
            return full[0], "sure", options
        if hits:
            return None, "", (full or hits)[:5]
    return None, "", options


def place_title(d: Path, cues: list[dict], release: str = "", lang: str | None = None) -> dict:
    title = json.loads((d / "title.json").read_text(encoding="utf-8"))
    copy = place.Copy(cues, title, place.notes(d))
    out = {"title": d.as_posix(), "name": title.get("title"), "release": release, "placed": [], "left": []}
    if not copy.cues or not copy.usable:
        out["skipped"] = "these subtitles don't match the copy this title's notes were timed on"
        return out
    became_reference = copy.reference and not (title.get("reference") or {}).get("runtime_ms")
    for _, fact in place.facts(d):
        if lang and str(fact.get("lang") or "en") != lang:
            continue  # subtitles in another language can't place it
        fid = fact.get("id")
        i, how, options = decide(copy, fact)
        if i is not None:
            text, ref, near = copy.anchor(i)
            path, problems = place.place(d, fid, ref, text, ref, near,
                                         runtime_ms=copy.cues[-1]["end_ms"] if copy.reference else None)
            if path:
                out["placed"].append({"id": fid, "at": ref, "line": text, "how": how,
                                      "before": copy.cues[i - 1]["text"] if i else "",
                                      "after": copy.cues[i + 1]["text"] if i + 1 < len(copy.cues) else ""})
                continue
            options = [i] + [o for o in options if o != i]
        out["left"].append({"id": fid, "text": fact.get("text"),
                            "options": [{"at": copy.to_ref(copy.cues[o]["start_ms"]), "line": copy.cues[o]["text"]}
                                        for o in options[:3]]})
    if became_reference and out["placed"] and release:
        t = json.loads((d / "title.json").read_text(encoding="utf-8"))
        if not (t.get("reference") or {}).get("release"):
            t["reference"] = dict(t.get("reference") or {}, release=release[:80])
            (d / "title.json").write_text(json.dumps(t, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return out


def fingerprint(d: Path) -> str:
    """What the bot could place in a title: its facts that have a remembered line, and those lines. A title tried with
    the same fingerprint before won't do better on a second try, so it isn't worth another download."""
    import hashlib
    items = sorted(f"{f.get('id')}|{(f.get('where') or {}).get('line')}" for _, f in place.facts(d)
                   if isinstance(f.get("where"), dict) and f["where"].get("line"))
    return hashlib.sha256("\n".join(items).encode()).hexdigest()[:16] if items else ""


def waiting(root: Path, skip: set[str], tried: dict | None = None) -> list[Path]:
    """Title folders with facts the bot could place (a remembered line) and hasn't tried as they are now, the ones
    waiting longest first (by the git date of their oldest fact)."""
    dirs = sorted({p.parent.parent for p in (root / "tracks").rglob("facts/*.json")})
    rel = lambda d: d.relative_to(root / "tracks").as_posix()  # noqa: E731
    dirs = [d for d in dirs if rel(d) not in skip and (fp := fingerprint(d)) and (tried or {}).get(rel(d)) != fp]

    def since(d: Path) -> int:
        try:
            out = subprocess.run(["git", "log", "--reverse", "--format=%ct", "--", str(d / "facts")], cwd=root,
                                 capture_output=True, text=True, timeout=30).stdout.split()
            return int(out[0]) if out else 0
        except (OSError, ValueError, subprocess.SubprocessError):
            return 0
    return sorted(dirs, key=lambda d: (since(d), d.as_posix()))


def markdown(r: dict) -> str:
    """The pull request's description: each placement with the lines around it, so it can be checked at a glance."""
    def at(ms):
        return place._at(ms)
    lines = [f"Placed {len(r['placed'])} of the facts waiting for a time in **{r['name']}** using subtitles from "
             "OpenSubtitles" + (f" ({r['release']})" if r.get("release") else "") + ".",
             "", "Check that each moment fits its fact, then merge. If one is wrong, fix its time in this branch, "
             "or close this pull request: the facts stay waiting, the bot won't try this title again until its "
             "facts change, and anyone can still place them by hand.", ""]
    for p in r["placed"]:
        lines += [f"- **{p['id']}** at {at(p['at'])}, on the line its writer remembered:",
                  f"  > {p['before']}  \n  > **{p['line']}**  \n  > {p['after']}"]
    if r["left"]:
        lines += ["", "Still waiting (no clear moment). Best lines found, for whoever places them:"]
        for f in r["left"]:
            opts = "; ".join(f"{at(o['at'])} “{o['line']}”" for o in f["options"]) or "no hint to go on"
            lines.append(f"- **{f['id']}**: {f['text']}  \n  {opts}")
    return "\n".join(lines) + "\n"


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--max", type=int, default=5, help="titles to try this run (each costs one download)")
    ap.add_argument("--title", help="only this title folder")
    ap.add_argument("--subs", help="use this subtitle file instead of OpenSubtitles (with --title)")
    ap.add_argument("--skip", default="", help="title paths to leave alone, space-separated (a pull request is open)")
    ap.add_argument("--state", help="JSON file of titles already tried ({path: fingerprint}); updated as it goes")
    a = ap.parse_args(argv)
    root = Path(__file__).resolve().parent.parent if not a.title else Path.cwd()
    if a.title:
        dirs = [Path(a.title)]
    else:
        base = Path.cwd() if (Path.cwd() / "tracks").is_dir() else root
        tried_before = {}
        if a.state and Path(a.state).is_file():
            try:
                tried_before = json.loads(Path(a.state).read_text(encoding="utf-8"))
            except ValueError:
                tried_before = {}
        dirs = waiting(base, set(a.skip.split()), tried_before)
    results = []
    if a.subs:
        results.append(place_title(dirs[0], parse_srt(Path(a.subs).read_text(encoding="utf-8-sig", errors="replace"))))
        print(json.dumps(results, ensure_ascii=False))
        return 0
    key = os.environ.get("OPENSUBTITLES_API_KEY", "")
    if not key:
        print(json.dumps([]))
        print("No OPENSUBTITLES_API_KEY: nothing to do.", file=sys.stderr)
        return 0
    api = OpenSubtitles(key, os.environ.get("OPENSUBTITLES_USERNAME", ""), os.environ.get("OPENSUBTITLES_PASSWORD", ""))
    try:
        api.login()
    except Exception as e:  # without a login the key still gets a few downloads
        print(f"OpenSubtitles login failed ({type(e).__name__}); going on without it.", file=sys.stderr)
    tried = 0
    for d in dirs:
        if tried >= a.max:
            break
        title = json.loads((d / "title.json").read_text(encoding="utf-8"))
        langs = sorted({str(f.get("lang") or "en") for _, f in place.facts(d)})
        for lang in langs[:1]:  # one download per title: the most common case is one language
            try:
                found = best_file(api.search(title, lang), title.get("reference"))
            except Exception as e:
                print(f"{d}: search failed ({type(e).__name__})", file=sys.stderr)
                continue
            if not found:
                print(f"{d}: no {lang} subtitles on OpenSubtitles", file=sys.stderr)
                continue
            tried += 1
            try:
                text = api.download(found[0])
            except Quota as e:
                print(str(e), file=sys.stderr)
                print(json.dumps(results, ensure_ascii=False))
                return 0
            except Exception as e:
                print(f"{d}: download failed ({type(e).__name__})", file=sys.stderr)
                continue
            if a.state and not a.title:  # a title is tried once per set of remembered lines
                tried_before[d.relative_to(base / "tracks").as_posix()] = fingerprint(d)
                Path(a.state).write_text(json.dumps(tried_before, indent=1, sort_keys=True), encoding="utf-8")
            r = place_title(d, parse_srt(text), found[1], lang)
            r["markdown"] = markdown(r)
            results.append(r)
    print(json.dumps(results, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
