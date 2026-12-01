# factrack-client (Python)

Timed movie trivia for Python apps and scripts. Standard library only; one file you can also copy.

```sh
pip install factrack-client
```

```python
import factrack_client as fk

track = fk.fetch_track("tt0111161", level="light")            # one GET, ready to play
track = fk.fetch_track("tt0111161", cues=fk.parse_srt(srt))    # already lined up with this copy

session = fk.open_session("tt0111161")                         # subtitles arriving while it plays
session.add_subtitles(segment_vtt)                             # then show session.track

bundle = fk.fetch_bundle("tt0111161")                          # or: every note + the official master
track = fk.compile_track(bundle, set="official", level="medium", lang="en")
track, stats = fk.sync(track, fk.parse_srt(open("Movie.en.srt", encoding="utf-8").read()))
fk.notes_at(track, position_ms)
open("Movie.zxx.srt", "w", encoding="utf-8").write(fk.to_srt(track))
```

This is the reference implementation of the spec; `tests/vectors` is generated from it.
