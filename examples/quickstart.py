# The whole integration, no server and no account: python examples/quickstart.py
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "python" / "src"))  # or: pip install factrack-client
import factrack_client as factrack

# 1. Get the notes for a film by its IMDb id (here The Shawshank Redemption).
track = factrack.fetch_track("tt0111161", level="medium")
if track is None:
    sys.exit("Nobody has written notes for this title yet")

# 2. Whenever your player's position changes, ask which note to show.
for minutes in (2.2, 10, 40):
    notes = factrack.notes_at(track, int(minutes * 60000))
    print(f"At {minutes} min: {notes[0]['text'] if notes else '(nothing on screen)'}")
