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
#    Here: two seconds into each of the first three notes, and a minute after the first, between notes.
moments = [n["start_ms"] + 2000 for n in track["notes"][:3]]
for ms in sorted(moments + [moments[0] + 60000]):
    notes = factrack.notes_at(track, ms)
    print(f"At {ms // 60000}:{ms // 1000 % 60:02}: {notes[0]['text'] if notes else '(nothing on screen)'}")
