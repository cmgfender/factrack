# Factrack format, version 0.1 (draft)

One UTF-8 JSON file per movie or episode.

## Where files live

| Kind | Path |
| --- | --- |
| Movie | `tracks/movies/{imdb_id}.json`, e.g. `tracks/movies/tt0111161.json` |
| TV episode | `tracks/tv/{show_imdb_id}/s{season:02}e{episode:02}.json` |

A different edition of a movie (extended cut) adds a suffix: `tt0111161.extended.json`.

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
      "anchor": { "text": "exact subtitle line at this moment", "cue_start_ms": 512000 },
      "text": "The note shown on screen, under 240 characters.",
      "category": "production",
      "sources": [{ "name": "Wikipedia: The Shawshank Redemption", "url": "https://en.wikipedia.org/wiki/The_Shawshank_Redemption" }],
      "origin": "ai",
      "reviewed": false
    }
  ]
}
```

## Fields

| Field | Required | Meaning |
| --- | --- | --- |
| `format` | yes | `factrack/0.1` |
| `title` | yes | Human title |
| `ids` | yes | At least one of `imdb`, `tmdb`, `tvdb` |
| `episode` | TV only | `{ "season": 1, "episode": 2 }`; `null` for movies |
| `edition` | no | `theatrical`, `extended`, ... |
| `reference_runtime_ms` | no | Runtime of the copy the times were made on |
| `license` | yes | `CC-BY-SA-4.0` in this repo |
| `notes[].start_ms` / `duration_ms` | yes | When to show the note in the reference copy |
| `notes[].anchor.text` | yes | The subtitle line spoken at that moment |
| `notes[].text` | yes | The note, in the author's own words, at most 240 characters |
| `notes[].category` | no | `production`, `cast`, `music`, `location`, `reception`, `history`, `other` |
| `notes[].sources` | yes | At least one `{ name, url }` that supports the note |
| `notes[].origin` | yes | `ai` or `human` |
| `notes[].reviewed` | yes | `true` once a person has checked it against the source |

## Syncing to your copy

Different copies of a film drift (other cuts, frame rates, intros). Players should line notes up by matching each
`anchor.text` against the local subtitle file and using that line's time, falling back to `start_ms` when no
match is found. That's why anchors are required.

## Showing notes

- **Any player:** render the track as a subtitle file (factrack-server does this).
- **Native:** apps read the JSON and draw their own pop-up, so it can sit alongside normal subtitles.
  Players should show `origin` and `reviewed` (for example, a small "AI, unreviewed" marker).
