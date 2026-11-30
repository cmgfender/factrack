# Factrack format, version 0.2 (draft)

Factrack is timed trivia for movies and TV. Two rules matter more than anything else here:

1. **Every note carries its proof**: a link to the exact source version and the passage that supports it.
2. **Every app gets the same result.** Picking notes, fitting them to a copy and rendering them as subtitles follow
   exact rules. The Python library in [`sdk/python`](sdk/python) is the reference; [`tests/vectors/`](tests/vectors/)
   pins its output, and every library must reproduce it exactly.

## The pieces

| Thing | Format | What it is |
| --- | --- | --- |
| **Note** | `factrack-note/0.2` | One fact, at one moment, with proof. One file each. |
| **Title** | `factrack-title/0.2` | A movie or episode, the copy its times were made on, and its **official master**: the note ids the community has checked and ranked, best first. |
| **Bundle** | `factrack-bundle/0.2` | A title plus all its notes in one file. What apps download to offer choices. |
| **Track** | `factrack/0.2` | What a player shows: the notes picked for one **set**, **level** and **language**, ready to play. |

Schemas: [`schema/`](schema/).

## Where files live

```
tracks/movies/{imdb}/title.json
tracks/movies/{imdb}/notes/{note id}.json
tracks/tv/{show imdb}/s{season:02}e{episode:02}/title.json
tracks/tv/{show imdb}/s{season:02}e{episode:02}/notes/{note id}.json
```

There is one title folder per movie or episode, whatever the release, cut or rip. Apps fit the notes to their own copy
(see "Fitting to a copy"), so nobody picks between versions.

Built from that on every change to `main`, on the `dist` branch:

```
{path}/bundle.json                   the bundle
{path}/{set}-{level}.{lang}.json     every ready-to-play track
index.json                           every title, its languages and note counts
```

### Where apps get notes

Apps choose a **source**: `community` (the files above; the default, nothing to set up), `server` (a viewer's own
factrack-server, at `{server}/api/v1/tracks/{path}` for a track and `{path}/bundle` for a bundle, each taking
`?set=&level=&lang=&source=`), or `both`. With `both` the server returns its own bundle plus every community note it
doesn't have: its notes and its ranking come first, then the community master's. When the two were timed on different
copies (different `reference.runtime_ms`), the community notes are first fitted to the server's copy with its dialogue
(see "Fitting to a copy"), and their anchor times move with them; notes whose scene that copy lacks are left out, and
without that copy's dialogue none are added. An app asking for `both` falls back to `community` when the server is
unreachable or has nothing for the title. `merge_bundles` in the reference library is the rule.

**Several repositories.** Anyone can run a community repository: a fork, a language group, a private set of notes.
A reader may read more than one, in an order the viewer chooses. They merge like `both`: each repository adds the
notes the ones before it don't have (the first to have a note id wins), and its ranking follows theirs. Notes timed on
a different copy are fitted first, exactly as above. The first repository is the **default**: shared notes are sent to
it (see "Proof" and the contribute link). `merge_all` in the reference library is the rule; `tests/vectors/merge.json`
pins it.

## A note

```json
{
  "format": "factrack-note/0.2",
  "id": "rock-hammer-nine-hours",
  "start_ms": 1540664,
  "duration_ms": 6000,
  "anchor": {
    "text": "I wonder if you might get me a rock hammer.",
    "cue_start_ms": 1540664,
    "near": [
      { "text": "I'm known to locate certain things from time to time.", "cue_start_ms": 1537160 },
      { "text": "A rock hammer.", "cue_start_ms": 1543959 }
    ]
  },
  "lang": "en",
  "text": "Andy's first approach to Red, asking for a rock hammer, took nine hours to film.",
  "category": "production",
  "sources": [{
    "name": "Wikipedia: The Shawshank Redemption",
    "url": "https://en.wikipedia.org/w/index.php?oldid=…",
    "quote": "the scene where Andy first approaches Red to procure a rock hammer took nine hours to film",
    "retrieved": "2026-11-30"
  }],
  "origin": "ai",
  "reviewed": false,
  "translations": { "es": { "text": "…", "origin": "human", "reviewed": false } }
}
```

| Field | Required | Rule |
| --- | --- | --- |
| `id` | yes | Lowercase letters, digits and `-`, up to 48 characters. Unique in the title; also the file name |
| `start_ms`, `duration_ms` | yes | Times in the title's reference copy. Duration 3,000 to 20,000, and at most 20 characters per second |
| `anchor.text`, `anchor.cue_start_ms` | yes | The subtitle line spoken at that moment and when it starts in the reference copy |
| `anchor.near` | no | Up to 4 nearby lines and their start times, used when another release words the anchor line differently |
| `lang` | yes | Language of `text` (ISO 639, e.g. `en`, `es`, `pt-BR`) |
| `text` | yes | One line of plain text, 1 to 200 characters, in the author's own words. No markup, braces, links or line breaks |
| `category` | no | What kind of fact it is (below). Missing means `other` |
| `sources` | yes | At least one proof (below) |
| `origin` | yes | `ai` or `human` |
| `reviewed` | yes | `true` only once a person has checked the note against its proof |
| `translations` | no | `{lang: {text, origin, reviewed}}`. Same text rules. The proof stays in the original language |
| `author` | no | Who wrote it, e.g. a GitHub username |

### Categories

Grouped so apps can offer a few switches (Trivia, Goofs, Details) or every category:

| Group | Categories |
| --- | --- |
| `trivia` | `production` (behind the scenes), `cast`, `music`, `location`, `adaptation` (changes from the book or source), `history` (the real events), `reception` (box office, awards) |
| `goofs` | `continuity`, `factual-error`, `crew-visible` (crew or equipment in shot), `anachronism`, `revealing-mistake` |
| `details` | `easter-egg` (hidden details), `reference` (homages and nods to other works), `quote` (about the line just spoken) |
| `other` | `other` |

A goof needs proof like any other note: a source that describes the mistake.

### Proof

| Field | Required | Rule |
| --- | --- | --- |
| `name` | yes | What the source is, e.g. `Wikipedia: The Shawshank Redemption` |
| `url` | yes | A link to the exact version that was checked. For Wikipedia, a permanent `index.php?oldid=` link |
| `quote` | yes | The passage that supports the note, copied word for word (at least 25 characters) |
| `retrieved` | no | `YYYY-MM-DD` |

The note's `text` must be a rewrite: if 60% or more of it matches its quote word for word, it fails validation.
Trivia from sites that don't allow reuse (IMDb, for example) can be a source, quoted only as proof.

## A title

```json
{
  "format": "factrack-title/0.2",
  "title": "The Shawshank Redemption",
  "ids": { "imdb": "tt0111161", "tmdb": 278 },
  "episode": null,
  "reference": { "runtime_ms": 8264797, "edition": "theatrical", "release": "Blu-ray" },
  "license": "CC-BY-SA-4.0",
  "official": ["rock-hammer-nine-hours", "ohio-state-reformatory", "freeman-glotzer"]
}
```

`official` is the official master, best first. In this repository every note in it must be `reviewed`.

## Picking notes

A track is picked from a bundle for one **set**, **level** and **language**:

| Set | Candidates, in order |
| --- | --- |
| `official` | The notes in `official`, in that order (ids with no note are skipped). If that leaves none (nobody has ranked this title yet), the set is `all` instead, and the track's `selection.set` says so |
| `all` | The `official` notes, then every other note sorted by: reviewed first, then `human` before `ai`, then `start_ms`, then `id` |

| Level | Least time between the starts of two picked notes |
| --- | --- |
| `light` | 720,000 ms (12 minutes) |
| `medium` | 300,000 ms (5 minutes) |
| `heavy` | 20,000 ms |

1. Go through the candidates in order. Skip a note with no text in the language (its `text` if `lang` matches,
   otherwise `translations[lang].text`).
2. Pick it unless its start is closer than the level's gap to an already-picked note's start, or it would be on
   screen at the same time as one (`s < c.start + c.duration` and `c.start < s + duration`).
3. Each picked note keeps every field except `lang`, `translations`, `author`; its `text`, `origin` and `reviewed`
   come from the chosen language, plus `translated_from` when that was a translation.
4. **Categories (optional).** An app may ask for some categories or groups only, e.g. `["goofs", "music"]`. Then step 1
   also skips every note whose `category` (or `other`, when it has none) isn't among them, and the track's
   `selection.categories` lists the categories asked for, expanded and sorted. An empty list means every category.
5. Sort picked notes by `start_ms`, then `id`. The track has `format: "factrack/0.2"`, the title fields, `language`,
   `selection: {set, level}` and `notes`.

Because the master is ranked, every level shows the best notes first, and the result scales on its own: a film with
six notes looks much the same at every level, and one with sixty shows a handful at Light and plenty at Heavy.

## Fitting to a copy

Copies drift: extra studio logos, extended cuts, PAL speed-up. Before showing a track, apps can fit it to their copy
using the copy's own dialogue subtitles. All times are integers in milliseconds.

**Words of a line.** Lowercase it; replace each accented Latin letter by its base letter, and final ς by σ (the exact
table is `FOLD_FROM`/`FOLD_TO` in the reference library); turn every character that isn't a Unicode letter or digit into a
space; split on spaces.

**Two lines say the same thing** when, with A the line with fewer words and B the other:
A's words equal B's; or A has at least 3 words and they appear as a run in B; or A has at least 3 words and, counting
each shared word as often as it occurs in both, `shared × 10 ≥ 9 × |A|` (A at least 4 words) or
`shared × 20 ≥ 8 × (|A| + |B|)`.

**Steps:**

1. Sort notes by `start_ms`, then `id`. For each note try its anchor line, then each `near` line, in order. Look among
   the copy's cues starting within 15 minutes of that line's `cue_start_ms` for those that say the same thing. If
   none does, look the same way among pairs of back-to-back cues (the second starting at most 1,500 ms after the
   first ends; text joined with a space, time of the first). A line found at exactly one start time gives the note
   its match. A line found at several ("Zihuatanejo.") is ambiguous: skip it and try the next line.
2. **Speed.** Try 1, 24000/25025 (a film released at PAL 25 fps) and 25025/24000. For each, the offset of a matched
   note is `copy time − floor(reference time × speed)`. Count jumps: neighbouring matched notes whose offsets differ by
   more than 1,500. Use the speed with the fewest jumps, then the smallest spread of offsets, then the earlier in that
   list. With no matches at all, use the speed within 0.01 of (copy's last cue end ÷ `reference.runtime_ms`), or 1.
3. **Wrong lines.** Going through matched notes in order, drop a match whose offset differs by more than 10,000 from
   both its neighbours' while those two differ from each other by at most 1,500 (decided on the offsets before any
   are dropped). It found the line said again somewhere else; the note is treated as unmatched.
4. A matched note's shift is its offset. An unmatched note takes the nearest matched notes before and after it: if
   both exist and differ by at most 1,500, the shift is their average rounded down; if only one exists and every
   matched note's offset is within 1,500 of every other's, it takes that one. Otherwise its scene may not exist in
   this copy, so it is **hidden**. With no matches at all, every shift is 0.
5. New start = `max(0, floor(start_ms × speed) + shift)`. Durations don't change.

Showing a note on the wrong scene is worse than not showing it. Only what's shown changes; the files stay as written.

## Rendering as subtitles

Any player can show a track as a normal subtitle file. Converters follow these steps exactly:

1. Sort notes by `start_ms`, then by `id`.
2. Text = prefix + note text, then collapse every run of whitespace to one space and trim. "Whitespace" is exactly
   JavaScript's `\s`: tab, LF, VT, FF, CR, space, U+00A0, U+1680, U+2000–U+200A, U+2028, U+2029, U+202F, U+205F,
   U+3000, U+FEFF (not U+0085). Every library uses this set wherever it trims, collapses or splits. The default prefix is `ⓘ ` (U+24D8 and a space).
3. Wrap greedily at **42 characters** per line, counting Unicode code points, breaking only at spaces. A word longer than the width gets its own line.
4. If that gives one line, the note is one page of one line. Otherwise it needs P = ceil(lines ÷ 2) pages. Re-wrap at the widest width from 42 down to 1 that gives exactly 2 × P lines; if none does, keep the 42-character wrap. Each pair of lines is one page, one cue.
5. Share the note's duration between its pages in proportion to their character counts. Page *k* starts at `start_ms + floor(duration_ms × chars_before_k / total_chars)`; the last page ends exactly at `start_ms + duration_ms`.
6. Number cues from 1. Times are `HH:MM:SS,mmm`. Each cue is `number`, `start --> end`, its lines, then a blank line between cues. UTF-8 without a byte-order mark, `\n` line endings.
7. Optional: `{\an8}` before a cue's text asks players that support it to show it at the top of the screen.

### Dialogue + trivia track (optional)

Most players show one subtitle track at a time, so a converter may also write one track holding the copy's dialogue
and the trivia together: cut the timeline at every start and end; for each slice where anything shows, the text is
the trivia page's lines wrapped in `<i>…</i>`, then the dialogue lines; join neighbouring slices with identical text.

### Sidecar file names

`Movie Name (Year).{code}.srt` next to each video file. Use `zxx` for trivia only and `mis` for dialogue + trivia so
neither is mistaken for real subtitles. Converters must never read a file they wrote as the film's dialogue.

## Versions and compatibility

Every file names its format and version in `format`, such as `factrack-note/0.2`. These rules let a file written
today be read by an app written years from now, and the other way round:

- **Readers are tolerant.** A reader keeps and ignores fields it doesn't know, treats an unknown category as
  `other`, skips a translation or note it can't use instead of refusing the whole title, and reads any `0.x` file of
  a kind it knows. `tests/vectors/compile/03-tolerant-reading` pins this.
- **Minor versions only add.** A `0.3` may add optional fields, categories or levels. It never removes a field,
  changes what one means, or changes the output of an existing vector. A file valid in `0.2` stays valid.
- **Breaking changes get a new major version** (`1.x`), a new schema file next to the old ones, and new vectors.
  The old schemas, vectors and the `dist` files built from them stay published, so old apps keep working.
- **Writers write the oldest version that can hold the data**, so older readers can read it.

Nothing here depends on a service staying up. The notes are plain JSON in a git repository, the ready-made files are
static files on any web host, and the libraries need nothing beyond their language's standard library (the Dart one
also uses the `http` package for downloads).

## Checking files

```bash
pip install jsonschema
python tools/validate.py                                  # everything
python tools/validate.py tracks/movies/tt0111161          # one title
python tools/to_srt.py tracks/movies/tt0111161 out.srt --level light
```
