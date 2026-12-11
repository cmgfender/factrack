#!/usr/bin/env python3
"""Make a trivia subtitle file.

    python tools/to_srt.py tracks/movies/tt0111161 "Movie (1994).zxx.srt" [--set official|all] [--level light|medium|heavy] [--lang en]
    python tools/to_srt.py official-medium.en.json "Movie (1994).zxx.srt"

Times are those of the reference copy. Use factrack-server to fit them to your own copy. A title folder is
read as the repository publishes it (SPEC 3.9: its master ranked from proof and the maintainers' order).
"""

import argparse
import json
from pathlib import Path

from factrack_compile import compile_track, load_published
from factrack_render import DEFAULT_PREFIX, to_srt

ap = argparse.ArgumentParser()
ap.add_argument("source")
ap.add_argument("out")
ap.add_argument("--set", default="official", choices=["official", "all"])
ap.add_argument("--level", default="medium", choices=["light", "medium", "heavy"])
ap.add_argument("--lang", default="en")
ap.add_argument("--prefix", default=DEFAULT_PREFIX)
ap.add_argument("--top", action="store_true", help="add {\\an8} so players that support it show notes at the top")
a = ap.parse_args()
src = Path(a.source)
obj = load_published(src) if src.is_dir() else json.loads(src.read_text(encoding="utf-8"))
if obj.get("format") == "factrack-bundle/0.2":
    obj = compile_track(obj, a.set, a.level, a.lang)
Path(a.out).write_text(to_srt(obj, a.prefix, a.top), encoding="utf-8", newline="\n")
print(f"Wrote {len(obj['notes'])} notes to {a.out}")
