# Factrack format, version 0.1 (draft)

A Factrack is one UTF-8 JSON file per movie or episode: timed trivia notes, each with proof.
Two rules matter more than anything else in this document:

1. **Every note carries its proof.** A note without a source link and the exact source passage that supports it is invalid.
2. **Every note converts to subtitles the same way everywhere.** The conversion rules below are exact, so any tool produces byte-identical `.srt` output, checked by the test files in [`tests/vectors/`](tests/vectors/).

## Where files live

There is exactly one track per movie or episode, whatever the release, cut or rip. Players fit it to their own copy
(see "Syncing to your copy"), so nobody ever has to pick between versions.

| Kind | Path |
| --- | --- |
| Movie | `tracks/movies/{imdb_id}.json`, e.g. `tracks/movies/tt0111161.json` |
| TV episode | `tracks/tv/{show_imdb_id}/s{season:02}e{episode:02}.json` |

## Example

```json
{
  "format": "factrack/0.1",
  "title": "The Shawshank Redemption",
  "ids": { "imdb": "tt0111161", "tmdb": 278 },
  "episode": null,
  "edition": null,
  "reference_runtime_ms": 8520000,
  "license": "CC-BY-SA-4.0",
  "notes": [
    {
      "id": "n01",
      "start_ms": 512000,
      "duration_ms": 9000,
      "anchor": { "text": "the subtitle line spoken at this moment", "cue_start_ms": 512000 },
      "text": "The note shown on screen, in the author's own words.",
      "category": "production",
      "sources": [{
        "name": "Wikipedia: The Shawshank Redemption",
        "url": "https://en.wikipedia.org/w/index.php?oldid=1234567890",
        "quote": "The exact sentence from that page that proves the note.",
        "retrieved": "2026-11-30"
      }],
      "origin": "ai",
      "reviewed": false
    }
  ]
}
```

## Fields

| Field | Required | Rule |
| --- | --- | --- |
| `format` | yes | `factrack/0.1` |
| `title` | yes | Human title |
| `ids` | yes | At least one of `imdb`, `tmdb`, `tvdb` |
| `episode` | TV only | `{ "season": 1, "episode": 2 }`; `null` for movies |
| `edition` | no | The cut the times were made on, e.g. `theatrical`, `extended` (information only; still one file per title) |
| `reference_runtime_ms` | no | Runtime of the copy the times were made on |
| `license` | yes | `CC-BY-SA-4.0` in this repo |
| `notes[].id` | yes | Unique in the file; letters, digits, `-`, `_` |
| `notes[].start_ms` | yes | When the note appears, in the reference copy |
| `notes[].duration_ms` | yes | 3,000 to 20,000, and slow enough to read: at most 20 characters per second |
| `notes[].anchor.text` | yes | The subtitle line spoken at that moment (used to re-sync other copies) |
| `notes[].text` | yes | One line of plain text, 1 to 200 characters, in the author's own words. No markup, braces, links or line breaks |
| `notes[].category` | no | `production`, `cast`, `music`, `location`, `reception`, `history`, `other` |
| `notes[].sources` | yes | At least one proof (below) |
| `notes[].origin` | yes | `ai` or `human` |
| `notes[].reviewed` | yes | `true` only once a person has checked the note against its proof |

Notes may not overlap on screen, and none may start after `reference_runtime_ms`.

## Proof

Each entry in `sources` is the proof for that note:

| Field | Required | Rule |
| --- | --- | --- |
| `name` | yes | What the source is, e.g. `Wikipedia: The Shawshank Redemption` |
| `url` | yes | A link to the exact version that was checked. For Wikipedia, a permanent `index.php?oldid=` link, so later edits to the article can't break the proof |
| `quote` | yes | The passage that supports the note, copied word for word (at least 25 characters) so anyone can find it on that page |
| `retrieved` | no | `YYYY-MM-DD` the source was read |

The note's `text` must be a rewrite, not a copy: if most of the note matches its quote word for word, it fails validation.
Copied trivia from sites that don't allow reuse (IMDb, for example) can still be a source, but only quoted as proof,
never as the note text.

## Rendering as subtitles

Any player can show a Factrack as a normal subtitle track. Converters must follow these steps exactly
(reference implementation: [`tools/factrack_render.py`](tools/factrack_render.py)):

1. Sort notes by `start_ms`, then by `id`.
2. Text = prefix + note text, then collapse every run of whitespace to one space and trim. The default prefix is `ⓘ ` (U+24D8 and a space).
3. Wrap greedily at **42 characters** per line, counting Unicode code points, breaking only at spaces. A word longer than the width gets its own line.
4. If that gives one line, the note is one page of one line. Otherwise it needs P = ceil(lines ÷ 2) pages. Re-wrap at the widest width from 42 down to 1 that gives exactly 2 × P lines (so every page has two similar lines and no page is left with a stray word); if no width gives exactly 2 × P lines, keep the 42-character wrap. Group the lines in pairs: each pair is one page, one subtitle cue.
5. Share the note's duration between its pages in proportion to their character counts (line lengths added, spaces between lines not counted). Page *k* starts at `start_ms + floor(duration_ms × chars_before_k / total_chars)`; the last page ends exactly at `start_ms + duration_ms`.
6. Number cues from 1. Times are `HH:MM:SS,mmm`. Each cue is `number`, `start --> end`, its lines, then a blank line between cues. UTF-8 without a byte-order mark, `\n` line endings.
7. Optional: `{\an8}` before a cue's text asks players that support it to show it at the top of the screen, away from dialogue subtitles. It's off by default because some players print it literally.

### Dialogue + trivia track (optional)

Because most players show one subtitle track at a time, a converter may also write a combined track holding the
copy's own dialogue and the trivia together:

1. Take every trivia page from the steps above and every dialogue cue from the copy's subtitles (tags removed, line breaks kept).
2. Cut the timeline at every start and end time. For each slice where anything is showing, the cue text is the trivia page's lines wrapped in `<i>…</i>` one per line, followed by the dialogue lines.
3. Join neighbouring slices whose text is identical. Cues never overlap, so every player shows both at once without positioning tags.

### Sidecar file names

Next to each video file (every version Plex has, each fitted to its own subtitles), as `Movie Name (Year).{lang}.srt`.
Recommended codes: `zxx` ("no linguistic content") for trivia only and `mis` for dialogue + trivia, so neither
is ever mistaken for the real subtitles. Converters must never read a file they wrote as the film's dialogue. Plex labels sidecar
subtitles by language only, so this code is how people find the track.

## Syncing to your copy

Copies of a film drift: extra studio logos, extended cuts, PAL speed-up. Before rendering, players fit the track to
their copy using its own dialogue subtitles:

1. For each note, look for its `anchor.text` among the copy's subtitle lines within 15 minutes of the expected time
   (scaled by the runtime ratio when it's between 0.9 and 1.1). Matching ignores case, punctuation and accents and
   tolerates small wording differences.
2. A matched note moves by the difference between the matched line's start and `anchor.cue_start_ms`.
3. An unmatched note takes its neighbours' shift only if the nearest matched notes before and after it agree within
   1.5 seconds (or, at either end of the film, if every matched note has the same shift). Otherwise its scene may not
   exist in this copy, so it is **hidden**. Showing a note on the wrong scene is worse than not showing it.
4. Only the rendered subtitles change. The track file itself stays as written.

## Showing notes natively

Apps that read the JSON directly can draw their own pop-up beside normal subtitles. They should show the proof on
request (the quote and a tappable link) and mark notes that aren't `reviewed`.

## Checking files

```bash
pip install jsonschema
python tools/validate.py tracks/movies/tt0111161.json
python tools/to_srt.py tracks/movies/tt0111161.json "Movie (1994).zxx.srt"
```
