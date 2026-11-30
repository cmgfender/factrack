# Contributing tracks

1. Make or edit a track, by hand or with [factrack-server](https://github.com/cmgfender/factrack-server).
2. For every note, open its proof link, find the quote, and confirm the note says only what the quote supports.
   Then set `"reviewed": true` on that note.
3. Watch each moment, or at least check the anchor line, so the note lands on the right scene.
4. Run `python tools/validate.py your-file.json`, put the file at the path in [SPEC.md](SPEC.md), and open a pull request.
   The same check runs automatically on every pull request and tells you exactly what to fix.

## The rules

- Every note has proof: a link to the exact page version and the passage, copied word for word.
- Notes are in your own words. Paste source text only into `quote`, never into `text`.
- No spoilers for anything that hasn't happened yet at that point in the film.
- Fewer solid notes beat many shaky ones.
