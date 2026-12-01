"""Subtitle rendering (lives in the Python library; kept here so older scripts keep working)."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))
from factrack_client import DEFAULT_PREFIX, pages, to_combined_srt, to_srt, wrap  # noqa: E402,F401
