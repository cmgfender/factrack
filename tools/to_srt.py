#!/usr/bin/env python3
"""Convert a Factrack file to SRT. Usage: python tools/to_srt.py track.json out.srt [--prefix "ⓘ "] [--top]"""

import argparse
import json
from pathlib import Path

from factrack_render import DEFAULT_PREFIX, to_srt

p = argparse.ArgumentParser()
p.add_argument("track")
p.add_argument("out")
p.add_argument("--prefix", default=DEFAULT_PREFIX)
p.add_argument("--top", action="store_true", help="add {\\an8} so players that support it show notes at the top")
a = p.parse_args()
track = json.loads(Path(a.track).read_text(encoding="utf-8"))
Path(a.out).write_text(to_srt(track, a.prefix, a.top), encoding="utf-8", newline="\n")
print(f"Wrote {a.out}")
