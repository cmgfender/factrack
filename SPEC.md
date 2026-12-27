# The Factrack format

**Version 0.2 · Draft standard · [Change process](GOVERNANCE.md) · [Conformance tests](tests/vectors/README.md)**

Factrack is an open format for timed trivia: short notes that appear at the right moment while someone watches a
movie or an episode, each one carrying the proof that it's true. This document defines the files, how a player picks
and shows notes, how notes are fitted to any copy of a film, how they become subtitles, and how a server offers them.
Anyone may implement it, without permission or payment.

Two promises shape every rule here:

1. **Every note carries its proof**: a link to the exact version of a source, and the passage that supports it.
2. **Every implementation gives the same result.** Given the same files, two conforming apps show the same notes at
   the same moments, in the same words.

## Contents

1. [Conformance](#1-conformance)
2. [Conventions](#2-conventions)
3. [Files](#3-files)
4. [Picking notes](#4-picking-notes)
5. [Showing notes](#5-showing-notes)
6. [Fitting to a copy](#6-fitting-to-a-copy)
7. [Merging sources](#7-merging-sources)
8. [Subtitles](#8-subtitles)
9. [Repositories](#9-repositories)
10. [Server API](#10-server-api)
11. [Versions and compatibility](#11-versions-and-compatibility)
12. [Security and privacy](#12-security-and-privacy)
13. [Licensing and credit](#13-licensing-and-credit)
14. [Out of scope](#14-out-of-scope-informative)

Appendices: [A. Contribute links](#appendix-a-contribute-links) · [B. Reference implementations](#appendix-b-reference-implementations) · [C. Ratings](#appendix-c-ratings) · [D. Finding the title of a video file](#appendix-d-finding-the-title-of-a-video-file)

## 1. Conformance

The key words **MUST**, **MUST NOT**, **SHOULD**, **SHOULD NOT** and **MAY** are to be read as described in
[RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174) when, and
only when, they appear in bold capitals. Sections and passages marked *(informative)* explain; everything else is
normative.

An implementation claims one or more **conformance classes**. Each class names the sections it must follow and the
[test vectors](tests/vectors/README.md) it must reproduce exactly:

| Class | Does | Sections | Vectors |
| --- | --- | --- | --- |
| **Player** | Shows a ready-made track | 3.5, 5 | none (behaviour only) |
| **Reader** | Reads bundles and picks a track | 3, 4, 5 | `compile/`, `compile-options.json` |
| **Fitter** | Fits a track to a copy's dialogue, or moves it to another cut | 6 | `sync/`, `session/`, `fit.json`, `parse-timestamp-map.json`, `cut.json` |
| **Merger** | Combines bundles from several sources | 7 | `merge.json` |
| **Renderer** | Writes subtitle files | 8 | `render/` (`.srt` and `.vtt`), `render-combined/` |
| **Writer** | Creates or edits notes and titles | 3, 13 | every file it writes passes `schema/` and 3.3–3.4 |
| **Repository** | Publishes notes for others to read | 9 | its `index.json` and files pass `schema/` |
| **Matcher** | Finds the title a video file is | Appendix D | `identify.json`, `hash.json` |
| **Grader** | Works out a title's quality tier | 3.8 | `quality.json` |
| **Second screen** | Shows notes beside playback on another device | 10.2, plus Player | `follow.json` |
| **Server** | Offers notes over HTTP | 10, plus Reader and Merger | as Reader and Merger |

The prose of this document and the test vectors are both normative. If they disagree, that is a defect in this
document: report it (see [GOVERNANCE.md](GOVERNANCE.md)). Until it is resolved, implementations **MUST** follow the
vectors, so that every app keeps giving the same result.

## 2. Conventions

- **JSON.** Every file is a JSON object ([RFC 8259](https://www.rfc-editor.org/rfc/rfc8259)) encoded as UTF-8
  without a byte-order mark. Object member names are unique. Writers **SHOULD** indent with two spaces and end the
  file with a newline; readers **MUST NOT** depend on formatting or member order.
- **Text.** Strings **SHOULD** be in Unicode Normalization Form C. A *character* is one Unicode code point; lengths
  count code points, and widths on screen count columns (below).
- **Times** are non-negative integers, in milliseconds from the start of the video.
- **Integer arithmetic.** `floor(x)` rounds toward negative infinity; for the non-negative values in this document it
  equals truncation. Speeds (6.3) are IEEE 754 binary64 values computed as the quotients written there.
- **Ordering.** "Sorted by `id`" and every other string ordering compares Unicode code points, not locale rules.
- **Languages** are tags of the form `ll`, `lll`, `ll-RR` or `lll-RR` (a [BCP 47](https://www.rfc-editor.org/info/bcp47)
  subset: an ISO 639 language in lowercase, optionally an ISO 3166 region in uppercase). Tags are compared exactly.
- **Whitespace** means exactly these code points, the set JavaScript's `\s` matches: U+0009–U+000D, U+0020, U+00A0,
  U+1680, U+2000–U+200A, U+2028, U+2029, U+202F, U+205F, U+3000, U+FEFF. (U+0085 is not whitespace here.)
  *Trimming* removes whitespace from both ends; *collapsing* replaces each run of whitespace with one U+0020.
- **Wide characters** are those in U+2E80–U+2FFF, U+3001–U+303F, U+3040–U+31FF, U+3400–U+4DBF, U+4E00–U+9FFF,
  U+F900–U+FAFF, U+FE30–U+FE4F, U+FF00–U+FFEF and U+20000–U+3FFFF: Chinese, Japanese and their punctuation, which are
  written without spaces between words and take two columns on screen. **Double-width characters** are the wide
  characters plus Korean Hangul (U+1100–U+115F, U+A960–U+A97F, U+AC00–U+D7A3) and emoji (U+1F300–U+1F64F,
  U+1F680–U+1F6FF, U+1F900–U+1F9FF, U+1FA70–U+1FAFF): they also take two columns, but Korean is written with spaces
  between words, so only wide characters change where a line may break (8.1). The **columns** of a string are its
  characters, counting each double-width character twice.
- **Title keys.** A movie is identified by its IMDb id (`tt` and 7 to 9 digits), or if it has none by `tmdb-` and its
  TMDB id. An episode is identified by its show's key (IMDb id, else `tmdb-` or `tvdb-` and the show's id) plus its
  season and episode numbers.

## 3. Files

Six kinds of file, each with a JSON Schema in [`schema/`](schema/):

| Kind | `format` | Schema | What it is |
| --- | --- | --- | --- |
| Note | `factrack-note/0.2` | `factrack-note-0.2` | One fact, at one moment, with proof |
| Title | `factrack-title/0.2` | `factrack-title-0.2` | A movie or episode, the copy its times were made on, and its official master |
| Bundle | `factrack-bundle/0.2` | `factrack-bundle-0.2` | A title and all its notes, in one file |
| Track | `factrack/0.2` | `factrack-0.2` | The notes picked for one set, level and language, ready to play |
| Index | `factrack-index/0.2` | `factrack-index-0.2` | Every title a repository publishes |
| Fact | `factrack-fact/0.2` | `factrack-fact-0.2` | A note without a time yet: one fact with proof, waiting to be placed (3.7). Never shown |

Writers **MUST** produce files that validate against their schema and follow the rules below that a schema can't
express. Readers follow 11.1, which is more forgiving.

### 3.1 Title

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

| Member | Required | Type | Rule |
| --- | --- | --- | --- |
| `format` | yes | string | `factrack-title/0.2` |
| `title` | yes | string | The movie's title, or for an episode the show's title |
| `ids` | yes | object | At least one of `imdb` (string), `tmdb` (integer), `tvdb` (integer). For an episode these identify the show |
| `episode` | no | object or null | `{"season": n, "episode": n}`, integers ≥ 0, for an episode; absent or null for a movie |
| `reference` | no | object | The copy the notes' times were made on: `runtime_ms` (integer, the end of its last subtitle or its running time), `edition`, `release` (free text), and optionally `hash` and `size`, that file's hash and size in bytes (Appendix D) |
| `editions` | no | array | Other cuts of the title that the notes can be moved to without dialogue (below, 6.7) |
| `license` | yes | string | An [SPDX](https://spdx.org/licenses/) identifier. Community repositories use `CC-BY-SA-4.0` (13) |
| `official` | yes | array of strings | The **official master**: note ids, best first, each at most once. May be empty. A repository that ranks its masters (3.9) keeps its maintainers' order here and publishes the ranked master in the bundle |
| `checks` | no | object | The timing check and reviewers' sign-offs a quality tier rests on (3.8) |

### 3.2 Note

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
    "url": "https://en.wikipedia.org/w/index.php?oldid=1188000123",
    "quote": "the scene where Andy first approaches Red to procure a rock hammer took nine hours to film",
    "retrieved": "2026-11-30"
  }],
  "origin": "ai",
  "reviewed": false,
  "translations": { "es": { "text": "…", "origin": "human", "reviewed": false } }
}
```

| Member | Required | Type | Rule |
| --- | --- | --- | --- |
| `format` | in a note file | string | `factrack-note/0.2`. Omitted inside bundles and tracks |
| `id` | yes | string | `[a-z0-9][a-z0-9-]{0,47}`. Unique within the title, and the note file's name |
| `start_ms` | yes | integer | When the note appears, in the reference copy |
| `duration_ms` | yes | integer | 3,000 to 20,000, and at least 50 ms per column of `text` (at most 20 columns a second, so 10 Chinese, Japanese or Korean characters) |
| `anchor` | yes | object | The dialogue line spoken at `start_ms`: `text` (non-empty) and `cue_start_ms` (when that line starts in the reference copy) |
| `anchor.near` | no | array | Up to 4 nearby lines, `{"text", "cue_start_ms"}`, used when another release words the anchor line differently |
| `lang` | yes | string | Language of `text` |
| `text` | yes | string | 1 to 200 characters of plain text in the writer's own words (3.4). No line breaks, tabs or other control characters (U+0000–U+001F, U+007F–U+009F), `<`, `>`, `{`, `}` or links (put those in `sources`) |
| `category` | no | string | One of the categories in 3.3. Absent means `other` |
| `spoiler` | no | boolean | `true` if the note gives away something that happens later in the film or show (a twist, an ending, who survives). Absent means `false` |
| `sources` | yes | array | At least one proof (3.4) |
| `origin` | yes | string | `ai` if a machine wrote the words, `human` if a person did |
| `reviewed` | yes | boolean | `true` only once a person has checked the note against its proof |
| `translations` | no | object | Language tag → `{"text", "origin", "reviewed", "author"?}`, with the same text rules. The proof stays in the original language |
| `author` | no | string | Who wrote it, e.g. a username |

**Cuts.** A title has one folder whatever the cut (9.1), and its notes are timed on one copy, the reference. When a
film has cuts of different lengths (a theatrical cut and a director's cut), the reference **SHOULD** be the longest,
so that every scene can have notes, and `reference.edition` **SHOULD** name it. A Fitter moves the notes to any other
copy with that copy's dialogue (6), hiding notes whose scene it lacks. For apps without dialogue, `editions` lists
other cuts, each `{"edition", "runtime_ms", "map"}`:

```json
"editions": [{ "edition": "Theatrical Cut", "runtime_ms": 8675000,
               "map": [[0, 1812000, 0], [1890000, 6020000, -78000], [6400000, 11050000, -458000]] }]
```

`edition` is the cut's name (non-empty), `runtime_ms` the end of its last subtitle, measured as for the reference,
and `map` a non-empty list of ranges `[from_ms, to_ms, shift_ms]`, integers with `0 ≤ from_ms < to_ms` and
`from_ms + shift_ms ≥ 0`, sorted, each starting at or after the end of the one before. A reference time `t` with
`from_ms ≤ t < to_ms` is at `t + shift_ms` in that cut; a time in no range is a scene that cut doesn't have. A Writer
**SHOULD** make the map from both cuts' dialogue (`tools/cut_map.py` does), so that it agrees with fitting.

A note **MUST NOT** contain other members, have a translation in its own `lang`, or start after its title's
`reference.runtime_ms`. A note in a title's `official` master **MUST** be `reviewed` in a community
repository.

### 3.3 Categories

Every note is one kind of fact. Apps offer groups as a few switches, or every category:

| Group | Categories |
| --- | --- |
| `trivia` | `production` (behind the scenes), `cast`, `music`, `location`, `adaptation` (changes from the source work), `history` (the real events), `reception` (box office, awards, reviews) |
| `goofs` | `continuity`, `factual-error`, `crew-visible` (crew or equipment in shot), `anachronism`, `revealing-mistake` |
| `details` | `easter-egg` (hidden details), `reference` (homages and nods to other works), `quote` (about the line just spoken) |
| `other` | `other` |

Group and category names never collide. **Expanding** a list of names replaces each group by its categories, keeps
each category, removes duplicates and sorts the result. An unknown name in a request is an error. New categories are
added only in a new minor version (11.2), always into an existing group or a new one.

A goof needs proof like any other note: a source that describes the mistake.

### 3.4 Proof

| Member | Required | Type | Rule |
| --- | --- | --- | --- |
| `name` | yes | string | What the source is, e.g. `Wikipedia: The Shawshank Redemption` |
| `url` | yes | string | An `https` (or `http`) link to the exact version that was checked. For Wikipedia, a permanent `index.php?oldid=` link |
| `quote` | yes | string | At least 25 characters copied word for word from that version, enough on its own to support the note |
| `retrieved` | no | string | `YYYY-MM-DD` |

The note's `text` **MUST** be a rewrite, never a copy. To test: reduce both the text and the quote (Unicode NFKD;
remove combining marks; lowercase; turn every character that isn't a letter or number into a space; collapse
spaces). If the reduced text is at least 40 columns wide and its longest common substring with the reduced quote is
at least 60% of its length, it is a copy. A Writer **MUST NOT** set `reviewed` for a note whose proof it hasn't shown to a person.

**Which sources count.** A proof is a page anyone can open that states the fact itself: an encyclopedia (Wikipedia
first), an interview, a news story, a magazine or trade-press feature, a review, a book, or the studio's or a
filmmaker's own page. These don't count:

- **Trivia sites** (IMDb and the like, whose text can't be republished and whose trivia is often unchecked). A note
  whose only proof links to one is refused by the community's checks and can't be reviewed. A Writer **SHOULD** use
  them only to find a fact, then quote the source they cite.
- Wikipedia mirrors, social media posts, video sites, forum threads and reader comments, or anything else that only
  repeats a claim without standing behind it.

**AI writers and the web.** When a Writer's AI reads web pages beyond Wikipedia, the Writer **MUST** fetch each page
itself and keep a note only when its `quote` is found word for word in the text it fetched (after collapsing
whitespace), so the proof is always a page that was really read. The `url` is that page's address after redirects and
`retrieved` the day it was read. Where a page offers a permanent or archived link, a Writer **SHOULD** use it.

### 3.5 Bundle and Track

A **bundle** is a title (every title member, with `format: "factrack-bundle/0.2"`) plus `notes`: every note of the
title, without their `format` member.

A **track** is what a Player needs and nothing more:

| Member | Required | Rule |
| --- | --- | --- |
| `format` | yes | `factrack/0.2` |
| `title`, `ids`, `episode`, `reference`, `editions`, `license` | as in the title | Copied from the bundle when present |
| `language` | yes | The language every note's `text` is in |
| `selection` | yes | `{"set", "level"}`, plus `categories` when a category filter was used and `"spoilers": false` when spoilers were left out (4) |
| `notes` | yes | Notes sorted by `start_ms`, then `id`. Each has the note's members except `format`, `lang`, `translations` and `author`, plus `translated_from` (a language tag) when its text is a translation. A fitted track's notes also have `sync` (6.3) |

In a track, at most one note is on screen at any moment.

### 3.6 Index

`{"format": "factrack-index/0.2", "titles": [...]}`. Each entry has `path` (9.1), `title`, `ids`, `episode`,
`languages` (sorted), `notes` (how many in the bundle), `official` (how many in the master) and `counts` (how many
notes each ready-made track holds, keyed `{set}-{level}.{lang}`). An index **SHOULD** also have `repository`: `name`
(shown to viewers as where the notes come from), and optionally `contribute` (the GitHub `owner/name` that takes new
notes, Appendix A), `homepage`, `license` and `languages`. An entry **MAY** have `facts`: how many facts are waiting
for a time for that title (3.7), so a site or app can ask viewers to help place them. A repository that grades its
titles (3.8) gives each entry `quality`: language → tier (`bronze`, `silver`, `gold` or `platinum`), leaving out
languages with none. An entry **SHOULD** have `rev`: a short text that changes whenever the bundle does, in
anything but its `checks` (a corrected fact, a better time, votes that change the order). An app that keeps bundles
reads one again when its entry changes; without `rev`, most changes leave the entry as it was.

### 3.7 Fact

A **fact** is a note sent without a time: someone has a well-sourced fact about a title but doesn't know the moment,
or has no subtitles to copy the line from. It waits in the repository until someone **places** it, and only then
becomes a note.

```json
{
  "format": "factrack-fact/0.2",
  "id": "old-man-gibberish-cursing",
  "lang": "en",
  "text": "The Old Man's swearing is gibberish so the film could keep its family-friendly rating.",
  "category": "production",
  "sources": [{ "name": "…", "url": "…", "quote": "…" }],
  "origin": "human",
  "reviewed": false,
  "where": { "scene": "the Old Man fights the furnace", "line": "son of a bitch", "about_ms": 660000 }
}
```

A fact has every member a note has (3.2) except `start_ms`, `duration_ms` and `anchor`, and follows the same rules
for its text and proof (3.4). It **MAY** have `where`, hints for whoever places it, all optional: `scene` (the moment
in plain words, 1 to 200 characters, the same characters as `text`), `line` (a line spoken then, as the writer
remembers it) and `about_ms` (roughly when, in the writer's copy). `reviewed` means the proof was checked; it says
nothing about a time.

- A fact is **never shown**. Facts are not part of a bundle or a track, and a Reader that somehow meets one ignores
  it (it has no `start_ms`, so it isn't a usable note, 4).
- A fact's `id` **MUST NOT** be the id of a note of the same title, and a title's `official` master **MUST NOT** name
  a fact.
- **Placing** a fact turns it into a note with the same `id` and members, minus `format` and `where`, plus `format:
  "factrack-note/0.2"`, `start_ms`, `duration_ms` and `anchor` in the title's reference copy (3.1). When the time was
  found on another copy, it is converted the way 6 fits notes, using the title's notes already placed. If the title
  has no notes yet and no `reference.runtime_ms`, the copy used for placing becomes the reference. The fact itself
  is then removed: one id is either a fact or a note, never both.

### 3.8 Quality

A repository grades each title it publishes, in each language, as **Bronze**, **Silver**, **Gold** or **Platinum**,
so a viewer can tell at a glance how far people have checked and filled out its notes. A **Grader** works the tier
out from the title's bundle (including its `checks`) and its votes (Appendix C), with the rule below, and publishes it
(3.6, 9.2). The tier is never stored in a note or a title. Apps read it, and never grade a repository that publishes
its own tiers.

| Tier | Means |
| --- | --- |
| Bronze | Every note has proof, but people haven't checked enough of them yet |
| Silver | People have checked facts across the whole title |
| Gold | A ranked master of checked facts with strong proof, spread through the title |
| Platinum | Gold, plus every note checked, dense even with spoilers hidden, timing confirmed against real subtitles, a reviewer's sign-off, enough facts overall, and the people who rated it liked it |

**Inputs.** The title's **notes in language L** are its usable notes (4) that have text in L and at least one proof
with a `url` and a `quote`; if there are none, the title has no tier in L. A note is **checked in L** when its
`reviewed` is `true` and, if its text in L is a translation, that translation's `reviewed` is `true` too. The
**span** is `reference.runtime_ms` when it's a positive integer, else the latest end (`start_ms + duration_ms`) of
its notes in L. The **master** is the ids of `official` that name a usable note, first occurrence only, kept when
checked in L.

**Checks.** A title **MAY** have `checks`, the work a tier rests on:

- `timing`: a check of the notes' times against a real subtitle file of the reference copy. `checked` (date),
  `runtime_ms` (the end of the file's last subtitle, on the reference's clock), `notes` (note id → the `start_ms` it
  confirmed), `quiet` (stretches with no dialogue, `[from_ms, to_ms]`, integers ≥ 0 with `from_ms < to_ms`; any
  other entry is ignored), and optionally `subtitles` (which file:
  `source`, `file_id`, `release`). The timing check **holds** when every checked note in L has its own `start_ms`
  in `notes`. Only while it holds do its `quiet` stretches count, below.
- `signoff`: language → `{"by", "checked", "notes"}`, a reviewer who watched the title through with its master on
  and found every master note worth showing at its moment. `notes` is the **master fingerprint** at that moment: the
  first 16 hex digits of the SHA-256 of the compact JSON (no spaces, UTF-8) of `[[id, start_ms, duration_ms, text in
  L], ...]` for the master's notes sorted by `start_ms`, then `id`. Any change to a master note, or a note joining
  or leaving the master, gives another fingerprint and undoes the sign-off; notes moving up or down the master
  (as votes move them, 3.9) don't.

**Measures.** `round(x)` is `floor(x + 0.5)`: the nearest whole number, halves going up. Quiet stretches are first
cut to `[0, span]` and joined where they overlap or touch, so no moment counts as quiet twice. A **stretch** of `w`
is one of `n = max(1, round(span / w))` equal parts of `[0, span)`; a stretch at least half covered by quiet
stretches is left out. **Coverage** of a set of times is the share of the stretches left
that hold at least one of the times (1 when none are left). The **longest gap** of a set of times is the largest
distance between neighbours in `0`, the times within `[0, span]` in order, and `span`, less the quiet time inside
it. A note's proof is **strong** unless a source links a copy of another site (a host listed in
`factrack_client.WEAK_HOSTS`, or below one), a Wikipedia source isn't a permanent `oldid=` link, or the note states
a number that no quote contains (numbers as digits, with `,` removed and number words `two` to `twenty`, tens,
`hundred` and `thousand` counted; a number of 3 or more digits is contained when a quote's number starts with it).
Two notes **say the same fact** when, counting only words of 4 or more letters not in the library's common-word list
(a final `s` dropped from words of 5 or more), they share at least half the shorter note's words and it has at
least 4.

**Rule.** The tier is the highest whose conditions all hold:

| Tier | Conditions in language L |
| --- | --- |
| Bronze | The title has notes in L |
| Silver | Checked notes cover at least 80% of the stretches of 10 minutes |
| Gold | Silver; the span is a reference runtime; the master isn't empty, covers 80% of the stretches of 5 minutes and has no gap longer than 15 minutes; every master note has strong proof; no two master notes say the same fact |
| Platinum | Gold; every note in L is checked; the checked notes that aren't spoilers cover 80% of the stretches of 3 minutes, with no gap longer than 8 minutes; at least `max(5, round(talk / 150000))` checked notes, `talk` being the span less its quiet time (one per 2.5 minutes, and at least 5); the timing check holds and its `runtime_ms` is within 2% of the span; the sign-off for L matches the master fingerprint; no master note has at least 3 down votes and more down than up, counting the votes that rank the master (3.9: `counted` when the file has it, else `notes`); at least 10 people rated the title and at least 80% of them liked it (Appendix C) |

`factrack_client.quality(bundle, lang, ratings)` is the reference. Its result, `{"tier", "next"}`, also lists what
stands between the tier and the next, each as `{"need": code, ...}`, so apps can say what's missing: `notes`,
`coverage`, `runtime`, `master`, `master-coverage`, `gap`, `proof`, `repeats`, `check`, `facts`, `timing`,
`timing-runtime`, `signoff`, `voted-down`, `people`, `liked`. A Grader **MUST** reproduce `tests/vectors/quality.json`.

*(informative)* Why it is built this way: coverage instead of a count, so piling notes into one scene never helps;
only checked notes count, so adding notes never lowers a tier; spoilers count except for Platinum, because players
hide them by default; silent stretches excuse a gap only when real subtitles showed them; votes can only move a title
between Gold and Platinum, and count people rather than clicks. A note the votes took out of the master no longer holds a
title back, so nobody has to delete a fact by hand for a title to reach Platinum. The tests in `tests/test_quality.py` hold these
properties on random titles. What no rule can judge, whether a fact is worth showing, is the reviewer's sign-off.

**Showing it.** A Player **SHOULD** show a title's tier where a viewer browses or chooses notes, as a small mark with
the tier's name available to screen readers, and **SHOULD** let the viewer open what it means and what the title
still needs (`next`). A tier belongs to one repository's notes: a Player **MUST NOT** show it for notes from
anywhere else, such as a server's own notes or a merge of several sources, except beside that repository's name.

### 3.9 Ranking the master

A title can have any number of notes; its master decides which lead. A repository **MAY** rank its masters
itself, from proof and from what its viewers think, instead of publishing its maintainers' order as it is. It then
publishes the ranked master as the `official` of each title's bundle (9.2), and everything built from the bundle
(tracks, tiers) uses it. A Reader never ranks: it takes `official` as published. The community repository ranks.

**Inputs.** The title's notes and `official` (the maintainers' order), and its votes: from its `ratings.json`
(Appendix C), each note's `counted` `{"up", "down"}` if the file has `counted`, else its `notes` counts, and
`voters`, how many people's votes were counted (0 if absent). Malformed counts count as 0.

**Rule.**

1. **Contenders** are the usable notes (4) whose `reviewed` is `true` and that aren't **voted off**: at least
   `max(3, ceil(voters / 10))` down votes, and up votes under 35% of the note's votes.
2. They go in this order: strong proof first (3.8: no weak host, Wikipedia links permanent, every number in a
   quote); then **liked**, highest first, `(up + 2.8) / (up + down + 4) + 0.1 / sqrt(up + down + 1)`; then place
   in `official`, notes not in it last; then `start_ms`; then `id`.
3. Going down that order, a note that says the same fact (3.8) as one already kept is left out.
4. The master is the notes kept, in that order.

*(informative)* Why it is built this way. Only checked facts compete, and a fact needs proof before it can lead,
so no number of votes lifts a weakly sourced note over a well proven one. Votes are pulled toward 70% liked, as if
each note started with four votes, so one person's 👍 or 👎 nudges a note without throwing it to the top or the
bottom; the small extra for notes with few votes lets new facts get shown, and so get judged, without beating ones
people already love. Removing a fact for everyone takes several people (more on a busy title) and a clear
majority; a viewer who dislikes a note can hide it for themselves at once (5). With no votes the master is the
maintainers' order, minus unchecked notes and repeats, plus checked notes they hadn't placed yet. Maintainers keep
the last word by editing or deleting notes. `factrack_client.rank(bundle, ratings)` is the reference.

## 4. Picking notes

A Reader turns a bundle into a track for one **set**, one **level**, one **language** and, optionally, a list of
**categories** and a **no spoilers** choice.

**Usable notes.** A Reader uses only notes that are objects with a non-empty string `id`, integer `start_ms` ≥ 0,
integer `duration_ms` ≥ 1 and a non-empty string `text`; it ignores the rest (11.1). If several usable notes share an
id, the first is used. In `official`, ids that aren't strings, name no usable note, or repeat an earlier entry are
ignored. A non-object `translations`, or a non-string `lang`, `origin` or `category`, counts as absent.

**Notes in a language.** A note has text in language L if its `lang` is L (absent or empty `lang` counts as `en`),
using its own `text`, `origin` and `reviewed`; otherwise if `translations[L]` is an object with a non-empty `text`,
using that object's `text`, `origin` and `reviewed`, with `translated_from` set to the note's `lang`. `origin`
absent counts as `ai`. Only the JSON value `true` counts as reviewed. **Languages of a bundle** are every language
some note has text in, sorted.

**Candidates** for each set, in order:

| Set | Candidates |
| --- | --- |
| `official` | The notes named in `official`, in that order. If this leaves no notes, use the `all` set instead and record `all` in `selection.set` |
| `all` | The `official` candidates, then every other note sorted by: reviewed first, then `human` before `ai`, then `start_ms`, then `id` |

**Levels** are a volume setting: they decide how many notes show, never which kinds (that is categories, 3.3). A
level sets the least time between the starts of two picked notes:

| Level | Gap |
| --- | --- |
| `light` | 720,000 ms (12 minutes) |
| `medium` | 300,000 ms (5 minutes) |
| `heavy` | 20,000 ms |

**Steps.**

1. If categories were asked for, expand them (3.3). An empty list means no filter.
2. Go through the candidates in order. Skip a note that has no text in the language; with a filter, whose
   `category` (`other` when absent or empty) isn't in the expanded list; and with no spoilers, whose `spoiler` is
   `true`.
3. Pick the note unless, for some note C already picked, `|start − C.start| < gap`, or the two would be on screen
   together: `start < C.start + C.duration` and `C.start < start + duration`.
4. Each picked note becomes a track note (3.5) with the text, origin and reviewed of the chosen language.
5. Sort the picked notes by `start_ms`, then `id`. `selection` is `{"set", "level"}`, plus `"categories"`: the
   expanded list, when a non-empty filter was given, plus `"spoilers": false` when spoilers were left out.

*(informative)* Because the master is ranked, every level shows the best notes, and the result scales on its own: a
film with six notes looks much the same at every level, one with sixty shows a handful at Light and plenty at Heavy.

## 5. Showing notes

A Player:

- **MUST** show a note while `start_ms ≤ position < start_ms + duration_ms`, where position is the playback position
  in milliseconds, and show at most one note at a time.
- **MUST** show `text` as plain text. It **MUST NOT** interpret any part of it as markup, a link or a command.
- **MUST** mark every **unchecked AI note**, and only those: a note whose `origin` is `ai` (absent counts as `ai`) and
  whose `reviewed` isn't the JSON value `true` (for a translation, its own `origin` and `reviewed`). While the note is
  on screen, it shows the label `AI, not checked` with it, and wherever the note's proof or details are shown, the
  warning `Written by AI and not yet checked by a person, so it may not be accurate. Check its proof.` A Player
  **MAY** translate both into the viewer's language and style the label (a badge, an icon with this text for screen
  readers), but **MUST NOT** leave them out, and **MUST NOT** put them on a reviewed note or a note a person wrote.
- **SHOULD** make each note's proof reachable (for example a button, or a QR code on a TV) and **SHOULD** show the
  credit in 13.
- **SHOULD** let the viewer choose the level, leave out spoilers, and turn notes off.
- **SHOULD** let the viewer hide a note for themselves (for example when they vote it down) and then leave it out
  of what it shows them, picking the next note in its place (4, with the hidden notes taken out of the bundle first).
  Where a repository takes votes (Appendix C), a Player **SHOULD** let viewers rate any note of a title, including
  while browsing its notes, not only the ones they were shown: votes only on notes already shown would keep the
  master from ever finding the facts below it (3.9).
- Follows the playback position whatever the playback speed, and after a seek shows whichever note's window holds
  the new position. While paused, the note on screen stays.
- **SHOULD** expose the note's text to the platform's accessibility features (a screen reader announces it as it
  appears), and **SHOULD** let viewers pause on a note to finish reading it.
- **SHOULD NOT** cover burned-in text or the dialogue subtitles: if both are shown, notes go at the top.
- **MAY** fit the track to the copy being played first (6). Without fitting, it shows the times as written.

## 6. Fitting to a copy

Copies of a film differ: extra studio logos, an extended cut, PAL speed-up. A Fitter moves a track's notes onto
another copy using that copy's own dialogue subtitles, and hides any note it can't place with confidence. Showing a
note on the wrong scene is worse than not showing it.

### 6.1 Dialogue

The copy's dialogue is a list of **cues** `(start, end, text)` in file order, read from SubRip (`.srt`) or WebVTT
(`.vtt`) text the same way: remove a leading U+FEFF; the text is WebVTT if it then starts with `WEBVTT`. Split into
blocks at blank lines (a line break, optional whitespace, a line break), dropping empty lines. Files that leave out a
blank line are common: a **timing line** is a line containing `-->` with a time (below) on each side, and when a
block has a later timing line after its first, it is cut just before it, taking along the line just before that if
it is all digits (the next cue's number) and the block would keep a line. In each block find the first line containing
`-->` and read the first time on each side of it as `[H:]MM:SS,mmm` (hours of any length and optional; `.` also
accepted for `,`; 1 to 3 fraction digits, right-padded with zeros); skip a block without one (a WebVTT header,
`NOTE` or `STYLE` block). Anything after the end time (WebVTT cue settings) is ignored. Each later line has every
`<…>` tag and `{\…}` override removed; in WebVTT, the character references `&amp;` `&lt;` `&gt;` `&quot;` `&apos;`
`&nbsp;` `&lrm;` `&rlm;` and numeric `&#…;` / `&#x…;` are then decoded. Lines are trimmed; empty lines are dropped,
and a block with no lines left is skipped. The cue's text is its lines joined by one space.

**HLS segments.** A WebVTT segment of an HLS stream says where its times sit in the copy with a header line
`X-TIMESTAMP-MAP=LOCAL:{time},MPEGTS:{n}` (the two members in either order, each `name:value`, spaces around them
ignored). If the first block of WebVTT text has such a line, with `{time}` read as above and `{n}` a whole number,
every cue's start and end become `t − LOCAL + floor((MPEGTS − Z) ÷ 90)`, and any time below 0 becomes 0. `Z` is the
MPEG-TS time (90 kHz) at which the copy starts: **900000** unless the app knows otherwise, as in HLS streams from
Plex, whose segments say `LOCAL:00:00:00.000,MPEGTS:900000` and so keep their times. SubRip text, and WebVTT without
the line, are not shifted.

### 6.2 Matching lines

**Words of a line.** Lowercase it (Unicode default full case mapping, as JavaScript's `toLowerCase()`), then replace
each character of the first string below by the character at the same position in the second, then replace every
character that is not a Unicode letter or number (General Category L or N) by a space, put a space on both sides of
every wide character (so each counts as a word), and split on spaces into words, dropping empty ones.

```
ςàáâãäåçèéêëìíîïñòóôõöùúûüýÿāăąćĉċčďēĕėęěĝğġģĥĩīĭįĵķĺļľŀńņňŉōŏőŕŗřśŝşšţťũūŭůűųŵŷźżžſơưǎǐǒǔǖǘǚǜǟǡǧǩǫǭǰǵǹǻȁȃȅȇȉȋȍȏȑȓȕȗșțȟȧȩȫȭȯȱȳ
σaaaaaaceeeeiiiinooooouuuuyyaaaccccdeeeeegggghiiiijkllllnnnnooorrrssssttuuuuuuwyzzzsouaiouuuuuaagkoojgnaaaeeiioorruusthaeooooy
```

**Two lines say the same thing** when both have words and, with A the one with fewer words (the first on a tie) and
B the other: A's words equal B's; or A has at least 3 words and they appear consecutively in B; or A has at least 3
words and, with *shared* the size of the multiset intersection of their words, either A has at least 4 words and
`shared × 10 ≥ 9 × |A|`, or `shared × 20 ≥ 8 × (|A| + |B|)`.

**Finding a line.** To find a line expected at time T: look among the cues whose start is within 900,000 ms of T
(`|start − T| ≤ 900000`) for those that say the same thing. If that finds none, do the same among **joined pairs**:
each two consecutive cues where the second starts at most 1,500 ms after the first ends, with text `first + " " +
second` and the first's start. The result is **one** (the latest hit starts at most 1,500 ms after the earliest: the
earliest's start), **many** (hits further apart), or **none**. To find a line **anywhere**, do the same without the
time limit.

### 6.3 Steps

Constants: AGREE = 1,500, WRONG = 10,000, RATIO = 4, SPEEDS = (1, 24000/25025, 25025/24000), TOLERANCE = 150,
LEAD = 1,000, WIDE = 60,000, DENSE = 8, ENOUGH = 8, ODDS = 20, BESIDE = 5,000, START = 20,000, LONG = 1,200,000,
SLACK = 5,000.

**Cues a fit reads.** Only *playable* cues: the text is not blank (it has a character other than U+0009 to U+000D,
U+001C to U+0020, U+0085, U+00A0, U+1680, U+2000 to U+200A, U+2028, U+2029, U+202F, U+205F and U+3000), start and
end are integers from 0 to 2^53 − 1, and the end is after the start. They are put in order of start, keeping their
order where starts tie. A **line time** is likewise an integer from 0 to 2^53 − 1, so that it scales to the same
millisecond in every language.

1. **Match.** Sort the notes by `start_ms`, then `id`. For each note, try its lines in order: the anchor
   (`anchor.text` at `anchor.cue_start_ms`, or at `start_ms` if that is absent), then each `near` line that has both
   members and at least 2 words (6.2). Lines with empty text are skipped. Read tolerantly (11.1): a line counts only
   when its text is a string and its time a line time (an anchor with a string text and no such time is looked for at
   `start_ms`), and notes that aren't usable (4) are left out of the fit. The first line found **one** gives the note
   its match: the pair (that line's reference time, the copy time found). The match is **by a near line** when that
   line is not the anchor (or the anchor's text is empty). Each line is first looked for at its reference time. If
   every line of the note found **none**, try them all again at reference time + L, where L is the latest match so
   far's `copy − reference` (skip this pass while L is 0, including before any match), and then **anywhere**, where a
   line of fewer than 3 words counts as **none** without being looked for. Stop at the first pass in which a line was
   found **one** or **many**. A note that tried two or more lines and found **none** for every one in every pass is
   **absent**. (A cut that lost more than 15 minutes, like a theatrical cut of a long director's cut, is still found
   this way.) A match made by a line of fewer than 3 words is a **short** match. Two more rules apply while matching.
   *One note alone:* when the track has exactly one usable note, a line of 6 or more words that is found **one** at a
   start T, and that is not the anchor (or the anchor's text is empty), counts as **many** instead when the first cue
   starting at T says the same thing and has at most two thirds as many words (`3 × cue words ≤ 2 × line words`): a
   fragment of a nearby sentence proves nothing by itself. *Split candidates:* each time a line is found **many**
   while no note has matched yet, the line and its reference time are remembered for that note (step 5).

   *Strays.* Once every note has been tried, look at each match found by looking **anywhere**, unless it is the only
   match. It is a stray when neither of its neighbours bears it out: its neighbours are the nearest match before it
   and after it, in note order, that isn't the same pair, and one bears it out when at some speed in SPEEDS the two
   offsets (step 3) differ by at most WRONG. It is also a stray when, of the up to three matches before it and up to
   three after it that weren't found by looking anywhere, more than half are out of order with it: earlier than it in
   the reference and later in the copy, or the reverse, with copy times more than WRONG apart. Decide every one
   first, then drop the strays' matches; those notes are now unmatched (and not absent).
2. **Timing.** Subtitles in another language rarely share a line with the track, but often keep the cue times. Let
   *few* be true when at most 2 notes matched and `matched × 4 ≤ notes`, and let the *uncertain* notes be those with a
   short match plus the absent ones. If there are cues and either *few* is true or a note is uncertain, look for a
   **clock** (below), and when *few* is true and there is none, for one again with LEAD = WIDE. When there is a clock
   and some note matched, a match *conflicts* when `|copy − floor(ref × clock speed) − clock shift| > AGREE`; the
   clock is dropped if matches that are not short conflict and either *few* is false or `their number × ODDS > the
   clock's count`, or if *few* is false and either no note is absent and no match conflicts, or some uncertain note's
   `anchor.cue_start_ms` is not a line time the clock agreed. If a clock is left, every match is discarded and the fit
   goes by the clock. Otherwise, if every match is short and `absent × 2 ≥ notes`, every match is discarded unless
   there are at least 3 and, at some speed, their spread (step 3) is at most AGREE.

   *Too little to go by.* If any match is left and there is no clock, let the notes *reached* be those whose
   `start_ms` is at most the latest cue end. When at least ENOUGH notes are reached: if at most 2 notes are matched,
   `matched × 4 ≤ reached` and `reached and absent × 2 ≥ reached`, every match is discarded (another film's
   subtitles share a line or two by chance); then, if there are fewer cues than distinct times among the notes' lines
   (those step 1 tries) from the first cue's start to the latest cue end, the cues are only part of the dialogue
   (forced subtitles, say): no note is absent, and if at most 2 are matched, every match is discarded.
3. **Speed.** If any note is still matched, for each speed S compute each matched note's offset `copy − floor(ref ×
   S)`, in note order; count *jumps* (consecutive offsets differing by more than AGREE) and the *spread* (largest
   offset minus smallest). Use the speed with the fewest jumps, then the smallest spread, then the earliest in
   SPEEDS. If none is matched, the speed is the clock's, or 1 without a clock. The length of the copy never decides
   the speed: end credits and a missing last subtitle say nothing about it.
4. **Wrong lines.** With offsets computed at that speed, for every three consecutive matched notes P, M, Q (in note
   order): with `limit = max(WRONG, RATIO × |P − Q|)`, if M differs from both P and Q by more than `limit`, M's match
   is wrong. When there are at least three matched notes, the first matched note, if matched by a near line, is
   also checked as M with P and Q the second and third, and the last, if matched by a near line, as M with P and Q
   the third-last and second-last. Decide every check first, then remove all wrong matches; those notes are now
   unmatched (and not absent). The offsets of the notes still matched are then **settled** (below), and every later
   step uses the settled offsets.

   *A few by chance.* Not for live dialogue (6.5), and not with a clock. With *reached* as in step 2 and `lines` the
   number of different pairs among the matches still left, every match is discarded, and the speed is 1, when at most 6
   notes are matched, `matched × 4 ≤ reached`, and one of these holds: the largest and smallest settled offsets differ
   by more than WRONG; or at least ENOUGH notes are reached and `lines` is 1, or is 2 with a speed other than 1.
   (Another film's subtitles share a "Get out of here!" or three, and two lines agree at some speed too easily.) Step 5
   does not follow this, but 6.7 may.
5. **Split lines.** Only when no match is left after step 2 and there is no clock: for each note with split
   candidates, take each candidate's **split start** (below) that exists and lies within 900,000 ms of its reference
   time, as the shift `split start − reference time`. If the note has at least one such shift, the largest and
   smallest differ by at most AGREE, and `start_ms + the first shift ≥ 0`, the note's shift is the first one (method
   `anchor`, and it counts as matched in the report). It lends its shift to no other note: the rest are handled as if
   no note matched.
6. **Shift.** A matched note's shift is its offset. If no note was matched after step 4: with a clock, a note's shift
   is the offset the clock agreed for its `anchor.cue_start_ms` when that is an integer ≥ 0 it agreed, else the
   clock's shift (method `timing`); without one it is 0 (method `scaled`). Otherwise, an absent note is **hidden**,
   unless at least two matched notes come before it and two after it and the offsets of the nearest two on each side
   all lie within AGREE of each other (nothing was cut there: only the words are missing). For any other unmatched
   note take the nearest matched note before it and after it: if both exist and their offsets differ by at most AGREE,
   the shift is `floor((before + after) ÷ 2)`; if only one exists and all matched offsets lie within AGREE of each
   other (largest − smallest ≤ AGREE), the shift is that one's offset; otherwise the note is **hidden** (method
   `neighbour` when not hidden).
7. **Move.** Each note that isn't hidden gets `start_ms = max(0, floor(start_ms × speed) + shift)` and `sync:
   {"method": "anchor" | "neighbour" | "timing" | "scaled"}`, and `duration_ms = max(1, floor(duration_ms × speed))`
   (a copy played faster shows each note for less time). The fitted track keeps note order, leaves hidden notes out,
   and, if there were cues, sets `reference.runtime_ms` to the latest cue end and leaves out `editions` (their maps
   start from the reference's clock, which the times are no longer on).
8. **What can't be right.** Only when some note was matched after step 4. An incomplete subtitle file, or one of the
   film's second half only, piles notes up at 0 and pins others to a chance repeat of their line. For each note not
   hidden, in note order, let *ref* be `floor(start_ms × speed)` (its `start_ms` before step 7) and *at* `ref + shift`,
   before 0 is taken instead of less. These notes are **hidden** too:
   - *Before the start*: those with `at ≤ 0` and `ref − at ≥ START`. The rest of this step passes over them.
   - *The smaller part*: begin a new part at each note whose shift is more than LONG lower than that of the note before
     it. From the first part on, a part joins the one before it (as joined so far) when both have at least 3 notes with
     the method `anchor` and the middle *at*, in value, of the first 3 of them in the part is higher than that of the
     last 3 in the one before: a copy that really lacks a long stretch goes on after it. Keep the part with the most
     notes, the first on a tie, and hide the others.
   - *Out of order*: in the part kept, find the longest run of notes, in note order, in which *at* never goes down. A
     note's *length* is that of the longest such run that ends with it, and its *change* is the smallest difference
     between its shift and that of an earlier note, one shorter in length, whose *at* is not higher (0 when its length
     is 1). The run ends with the note of the greatest length that has the smallest change, and each note's earlier
     note is the one that gave its change; the first in note order on a tie. A note outside the run is hidden when its *at* is more than SLACK lower than that of the nearest run note
     before it, or more than SLACK higher than that of the nearest run note after it.

When there are cues but, after step 5, no note is matched and there is no clock, the dialogue says nothing about the
timing. If the app knows the copy's cut name or running time and 6.7 picks a cut other than the reference, the result is
6.7's instead.

**Clock.** The *references* are the distinct line times among every note's `anchor.cue_start_ms` and its `near` lines'
`cue_start_ms` (whatever their text); the *starts* are the distinct cue starts. With fewer than 8 of either there is
no clock. For each speed S, each reference R with `base = floor(R × S)` casts one *vote* `(start − base, R)` for every
start within LEAD of `base`, unless more than `DENSE × LEAD ÷ 1,000` starts are that close (then none). Sort the votes
by offset, then R, and **align** them:

- For each vote in order, its *window* is that vote and the ones before it whose offset is at most `2 × TOLERANCE`
  lower. The best window has the most distinct references, then the smallest difference between its highest and
  lowest offset, then comes first; `center = floor((lowest + highest) ÷ 2)`.
- The votes *near* a target are, for each reference, its vote closest to the target among those within TOLERANCE of
  it (the lower offset on a tie). The clock's **shift** is the median offset of the votes near `center`: the one at
  index `floor(n ÷ 2)` of the n offsets in ascending order.
- Each vote near the shift claims the cue time `floor(R × S) + offset`. When several claim the same cue time, it
  goes to the one closest to the shift, then with the lowest R. The votes left are the references the clock
  **agreed**, each with its offset.

A speed's *count* is the number of references agreed, and its *rival* is the number agreed when the votes more than
TOLERANCE from its shift are aligned by themselves (none when there are none). Take the speed with the highest count,
the earliest in SPEEDS on a tie. It gives a clock (its speed, shift, agreed references and count) only when all of
these hold; otherwise there is no clock:

- `count ≥ 8`, `count × 4 ≥ references × 3`, and `count ≥ 2 × max(its rival, the second-best speed's count)`;
- with *primary* the distinct line times among the notes' `anchor.cue_start_ms`, and *spread* those of them the
  clock agreed: at least 3 in spread, `spread × 4 ≥ primary × 3`, spread's latest is at least 120,000 after its
  earliest, and `(spread's span) × 5 ≥ (primary's span) × 4`;
- with `quarter = floor((primary + 3) ÷ 4)`, when that is at least 3: of the earliest `quarter` primary times, and
  of the latest `quarter`, at least half are agreed (`agreed × 2 ≥ quarter`).

**Settled offsets.** Two releases break the same speech into subtitles differently, so a line can turn up as the
second half of a cue, or behind another line in one: matched, but seconds from its words. Decide every matched note
first, from the offsets as they were before any was settled; O is the note's own.

- *The lines beside it.* Take the note's lines (those step 1 tries), only the first where several have the same
  reference time R. With `base = floor(R × S)`, look for the line among the cues whose start is within BESIDE of
  `base + O` and, if none says the same thing, among the joined pairs (6.2) that start there. When there are hits and
  the latest starts at most AGREE after the earliest, the line's offset is `earliest start − base`; otherwise it has
  none. If at least 2 of these offsets are within TOLERANCE of O, O stays. If not, and at least 2 of them differ from
  O by more than `2 × TOLERANCE`, and the lowest and highest of those differ by at most TOLERANCE, O becomes
  `floor((lowest + highest) ÷ 2)`.
- *The notes around it.* When the lines beside it decide neither, take up to 3 matched notes before it and up to 3
  after it, the nearest first, passing over one whose match is the same pair as the note's own or as one already
  taken on that side. If there are none, or the offset of any is within `2 × TOLERANCE` of O, O stays. Otherwise
  let *middle* be the one at index `floor(n ÷ 2)` of their n offsets in ascending order: when at least 3 of them are
  within TOLERANCE of middle, at least one of these on each side, O becomes middle.

**Split start.** A line of at least 6 words, 4 of them different, may have been split over consecutive cues that
each match it in part. Its *hits* are the starts of the single cues, anywhere in the copy, that say the same thing
(6.2). There is no split start with no hit, more than 3, or two at the same start. With one hit, the candidate
*runs* are the first cue starting at the hit with the cue before it, and that cue with the cue after it. With
several, the only run is as many cues as there are hits, beginning at the first cue that starts at the earliest
hit, and their starts must be exactly the hits. A run is *complete* when its last cue starts at most WRONG after
its first, each cue starts from 0 to 1,500 ms after the one before it ends, its cues don't all have the same
words, and their words in order are exactly the line's words. The split start is the first cue's start of the one
complete run; with none or two, there is none.

### 6.4 Report

Alongside the fitted track a Fitter reports `{"notes": shown, "anchored": matched after step 5, "hidden": [ids, in
note order], "speed": the speed rounded to 4 decimal places}`, with `"timing_matches"`: the clock's count, when the
fit ended with a clock (6.3 step 2). When 6.7 placed the notes instead, the report is 6.7's.

### 6.5 Live dialogue

A player often gets the copy's dialogue a piece at a time: a streaming server sends WebVTT segments a few minutes
ahead of playback. A Fitter that offers a **session** fits as the pieces arrive:

1. It starts from a track (3.5) and no cues. With no cues, what it shows is that track as it is, *not fitted*; or,
   when the app gave the copy's cut name or running time, the track moved to that cut (6.7).
2. Each piece is parsed (6.1, HLS segments included) and its playable cues (6.3) added to those so far, except a cue
   with the same start, end and text as one it already has (a cue spanning two segments is sent in both). The cues are
   kept sorted by start, then end, in arrival order where both tie.
3. After each piece it fits the whole track to all the cues so far (6.3, without "a few by chance" in step 4: the
   first line of a stream is all there is to go by) and reports as in 6.4. What it shows is the
   fitted track without the notes whose fitted `start_ms` is after the end of the latest-ending cue so far: their
   dialogue hasn't arrived yet, and they come back in a later fit.
4. Changing the set, level or language fetches that track and fits it to the cues so far.

The results after each piece are in the `session/` vectors.

*Feeding HLS subtitles (informative).* Measured on a Plex server: segments are about 1 s long and carry each cue
roughly 10 s before its time, occasionally much earlier. A segment the server hasn't produced yet comes back as an
empty WebVTT file (just the header), so an empty segment is not silence: ask for it again until playback has passed
it. Plex only includes an embedded subtitle in the stream when that subtitle is selected on the media part. Because
notes wait for their dialogue (step 3), read subtitles a little ahead of playback, and follow the playhead after a
seek.

### 6.6 Notes on behaviour *(informative)*

A repeated short line ("Zihuatanejo.") is never trusted, because it is found in several places. A one-word near line
("No!") is never tried: it is said all through a film, and finding it once nearby proves nothing. Releases drift by a
second or two between neighbouring lines, so neighbours don't have to agree exactly for step 3 to catch a wrong match:
a match minutes away from two neighbours a couple of seconds apart is still wrong. A note's own anchor line, found at
either end of the matches, is trusted, because a copy may add or cut a scene right after it. A note whose lines appear
nowhere in a copy that otherwise matches belongs to a scene that copy doesn't have, unless the copy runs on unchanged
from before it to after it: then the subtitles only left the lines out, as they do with a foreign language nobody
translates. A copy that lost a long stretch (a theatrical cut can be 40 minutes shorter than a director's cut) still
finds its later lines, first at the offset the copy has been running at and then anywhere in it; short lines aren't
looked for anywhere, because they recur. Files are never changed: only what is shown moves.

### 6.7 Other cuts without dialogue

An app that has no dialogue for the copy (no subtitles at all) **SHOULD** still pass what it knows about the copy: its
cut's name **E** (Plex, Jellyfin and Emby keep one, e.g. `Director's Cut`) and its running time **D** in milliseconds.
A Fitter then moves the track to that cut:

1. **Candidates.** The reference, named `reference.edition` (a string, else no name) with runtime
   `reference.runtime_ms` (an integer ≥ 1, else none), then each entry of `editions` that follows 3.1, in order. A
   Reader skips an entry that doesn't (11.1).
2. **By name.** The **key** of a name is its words (6.2), each word longer than 3 characters losing a final `s`,
   less the words `cut`, `edition`, `version`, `the` and `s`: `Director's Cut` and `Directors cut` are both
   `{director}`. If E's key isn't empty and exactly one candidate has a non-empty key that is a subset or a superset of
   it, that candidate is the cut.
3. **By running time.** Otherwise, if D is an integer ≥ 1 and exactly one candidate has a runtime R with
   `D − 900000 ≤ R ≤ D + 60000` (a copy runs on past its last line, for its end credits, by up to 15 minutes), that
   candidate is the cut.
4. **Move.** If no cut was found, or it is the reference, the track is returned as it is. Otherwise each usable note
   (4) whose `start_ms` is in a range of the cut's map is moved; the others are **hidden**. The note's *scene* ends at
   its range's `to_ms`, or, while the next range of the map starts there with the same `shift_ms` (the cut carries
   straight on), at that range's `to_ms`. With *room* = scene end − `start_ms`: if room is less than 2,000 ms (or the
   note's own `duration_ms`, if that is shorter) the note is hidden, as the scene changes before it could be read;
   otherwise it gets `start_ms + shift_ms`, `duration_ms` no longer than room, and `sync: {"method": "edition"}`. The
   result keeps every member except `editions`, which it leaves out; its `reference` is `{"runtime_ms": R, "edition":
   the cut's name}`; its notes are those kept, sorted by `start_ms`, then `id`.

It reports as 6.4, with `anchored` 0, `speed` 1 and `edition`: the cut's name, or null when no cut was found
(`notes` then counts the usable notes, and `hidden` is empty). With dialogue, a Fitter fits (6.3) and doesn't use
`editions`, because the copy's own lines are better evidence than its name or length, unless that dialogue says
nothing about the timing (the end of 6.3).

## 7. Merging sources

Notes can come from a viewer's own server and from one or more repositories. A Merger combines bundles so that
every app sees the same result.

**Merge two** (`own`, `other`, optional cues):

1. If either is missing, the result is a copy of the other (or nothing).
2. *Extra* notes are `other`'s usable notes (4) whose ids no usable note of `own` has, in `other`'s order, each id
   once.
3. If there are extra notes and the two bundles' `reference.runtime_ms` differ (a bundle with no `reference`, no
   `runtime_ms` or a null one has no runtime, and two with none don't differ): without cues, there are no extra
   notes; cues with none playable (6.3) count as no cues. With cues, fit `other` restricted to the extra notes (6.3),
   drop each fitted note's `sync`, and put its anchor and near lines on the same clock as the note: with `scale`
   the member of SPEEDS nearest the reported speed (the earliest on a tie) and `moved = fitted start_ms −
   floor(original start_ms × scale)`, each integer `cue_start_ms` v of at least −2^53 becomes `max(0, w + moved)`,
   where w is `floor(v × scale)` when scale isn't 1 and v is a line time, else v. Hidden notes are dropped.
4. The result is `own` with the extra notes appended. Its `official` is `own`'s official entries, then `other`'s,
   keeping only strings that name a usable note in the result, each once.

**Merge several** (bundles in the viewer's order, optional cues, of which only the playable ones count, 6.3).
Ignore missing bundles; with none, the result is nothing.

- If all have the same `reference.runtime_ms`, or there are no cues: start from a copy of the first and merge each
  next one into it, in order.
- Otherwise: start from an empty bundle with every member of the first except `notes`, `official`, `rejected` and
  `editions`,
  `notes` and `official` empty, and `reference.runtime_ms` set to the latest cue end; merge every bundle into it,
  in order. If the result has no notes, it is a copy of the first bundle.

The first bundle to have a note id wins, and each source's ranking follows the ones before it.

A **server** keeps its own layer apart from the repositories and never copies repository notes into it. The layer
holds notes written on the server and the server's edits of repository notes, saved under the repository note's id,
plus a list of repository note ids the server hides. To serve a title with `source` `both`, a server merges its
layer first (so its edits win), then each repository; removes hidden ids from `notes` and `official`; and then
SHOULD rank repository notes ahead of its own: `official` lists the ids that some repository has, in merged order,
then the rest. A server MAY also drop an own note (not an edit) that states the same fact as a repository note. With
`source` `server` it serves the layer alone, and with `community` the repositories alone.

## 8. Subtitles

### 8.1 Trivia track

A Renderer writes a track as SubRip text:

1. Sort notes by `start_ms`, then `id`.
2. Remove the control characters that aren't whitespace (U+0000–U+0008, U+000E–U+001F, U+007F–U+009F) from the
   note's `text` (a stray NUL can make a player read the whole file as another encoding), then collapse and trim it.
   Replace `<` by `‹` (U+2039), `>` by `›` (U+203A), `{` by `(` and `}` by `)`, so a note can never restyle or move
   the subtitles. If the prefix (default `ⓘ `, U+24D8 U+0020) isn't empty after
   trimming, the text is the prefix collapsed and trimmed, then a no-break space (U+00A0) if the prefix ended in
   whitespace and the text isn't empty, then the text. That no-break space keeps the prefix on its first word's line
   (step 3), so `ⓘ` never stands alone; it is written as a space (U+0020). For an unchecked AI note (5), append a space and
   the label in parentheses, `(AI, not checked)`, with the same removals and replacements and collapsed and trimmed (if
   anything is left), its spaces
   written as no-break spaces (U+00A0) so a line never breaks inside it; then trim again. A Renderer **MAY** use the
   label translated into the track's language, and **MUST NOT** leave it out.
3. **Wrap** greedily at 42 columns. Split the text at spaces into words. Within a word, a line may also break before
   or after a wide character, except before a character of the first set below or after one of the second (kinsoku
   shori), and never beside a no-break space. Add each piece to the current line (with its space, if it began a word) when the line's columns stay
   within the width; otherwise start a new line with it. A piece wider than the width gets a line of its own.

   ```
   no line starts with:  、。，．・：；？！ー）」』】〕〉》〙〗｝］〟’”ゝゞヽヾぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ
   no line ends with:    （「『【〔〈《〘〖｛［〝‘“
   ```
4. One line is one page. Otherwise the note needs P = ceil(lines ÷ 2) pages: re-wrap at each width from 42 down to 21
   and use the first that gives exactly 2 × P lines; if none does, use the narrowest of those widths that still gives
   as many lines as the 42-character wrap (its lines are the most even, so the last page is never a lone word). No
   narrower: one very long word (a URL, a German compound) would otherwise squeeze the rest of the note into a column. Pages are
   consecutive pairs of lines.
5. A note's duration is its `duration_ms`, but no longer than until the next note (in the order of step 1) starts: a
   fitted copy that lost a scene can bring two notes closer than they last, and subtitles never overlap. A note cut
   this way to less than 2,000 ms (or its own `duration_ms`, if that is shorter) is left out: it couldn't be read. With c<sub>k</sub> the number of characters on page k's lines (not counting line
   breaks) and C their total (1 if 0), page k starts at `start + floor(duration × (c₀ + … + c<sub>k−1</sub>) ÷ C)`
   and ends where the next page starts; the last page ends at `start + duration`. A page that ends where it starts
   (a note only a few milliseconds long) is left out.
6. Number cues from 1. A cue is its number, a line `HH:MM:SS,mmm --> HH:MM:SS,mmm` (hours at least two digits), its
   lines, each followed by `\n`. Cues are separated by one empty line. UTF-8, no byte-order mark.
7. Optionally, `{\an8}` at the start of each cue's text asks players to show it at the top of the screen.

### 8.2 Dialogue + trivia track

Most players show one subtitle track at a time, so a Renderer **MAY** also write one holding a copy's dialogue (6.1)
and the trivia together. Events are the trivia pages from 8.1 (with their lines) and every playable dialogue cue
(6.3), in the order given (with its lines). Cut the timeline at every event start and end. For each slice between consecutive
cut points, the active events are those that start at or before the slice's start and end at or after its end; skip
slices with none. The slice's text is every active dialogue line, then every active trivia line (each wrapped as
`<i>…</i>` unless italics are off), in event order. The trivia comes last so that, with subtitles shown from the bottom
of the screen up, it stays in one place while dialogue comes and goes above it. A Renderer **MAY** keep a dialogue
line's own `<i>…</i>` italics (the parsed cue's lines have none, 6.1). A slice whose text equals the previous slice's text and which starts
where that one ends extends it. Write the slices as cues as in 8.1 step 6.

### 8.3 WebVTT

A Renderer **MAY** write the same cues as WebVTT, for browsers, HLS and Apple players: the text `WEBVTT`, an empty
line, then the cues of 8.1 with times as `HH:MM:SS.mmm` and every `&` in their lines written `&amp;`. Instead of
`{\an8}`, ` line:0` after the end time asks for the top of the screen.

### 8.4 File names

A sidecar subtitle file is named `{video name}.{code}.srt` next to the video, with code `zxx` for trivia only and
`mis` for dialogue + trivia, so neither is mistaken for real subtitles. A Fitter **MUST NOT** read a file it or another
Factrack Renderer wrote (codes `zxx`, `mis`) as a copy's dialogue.

## 9. Repositories

### 9.1 Layout

A repository keeps one folder per movie or episode, whatever the release, cut or rip (cuts: 3.1):

```
tracks/movies/{key}/title.json                               key: the IMDb id, else tmdb-{id} (2)
tracks/movies/{key}/notes/{note id}.json
tracks/movies/{key}/facts/{fact id}.json                     facts waiting for a time (3.7), optional
tracks/tv/{show key}/s{season}e{episode}/title.json          season and episode: at least 2 digits, zero-padded
tracks/tv/{show key}/s{season}e{episode}/notes/{note id}.json
tracks/tv/{show key}/s{season}e{episode}/facts/{fact id}.json
```

The part after `tracks/` is the title's **path**. A note's or a fact's file name is its `id` plus `.json`.

### 9.2 Published files

A repository publishes, under one base URL, files built from its `tracks/` folder:

```
{base}/index.json                          the index
{base}/{path}/bundle.json                  each title's bundle
{base}/{path}/{set}-{level}.{lang}.json    a track for every set, level and language of each title
{base}/{path}/quality.json                 optional: language → {"tier", "next"} (3.8)
{base}/highlights.json                     optional: every title's kinds and top notes (9.4)
```

Facts (3.7) are never in a bundle or a track; the index only counts them. A title with no notes is left out of
the published files until it has one. Every published track **MUST** be exactly what 4 gives for its bundle. Publishers **SHOULD** serve them as
`application/json` with permissive CORS (`Access-Control-Allow-Origin: *`). The community repository's base is
`https://raw.githubusercontent.com/cmgfender/factrack/dist`; any other base is equally valid.

### 9.3 Sources an app reads *(informative)*

An app chooses a **source**: `community` (repositories only; nothing to set up), `server` (a viewer's own server, 10),
or `both` (the server, which merges in repositories itself; if the server can't be reached or has nothing for the
title, the repositories). Several repositories merge as in 7, in the order the viewer chose. The first is the
**default**: new notes are contributed there (Appendix A).

Either way, the app fits what it gets to the copy being played with that copy's own dialogue (6), on the device. So
an app works the same with or without a server: a server changes where notes come from, never how they're fitted.
An app that would rather not fit notes itself can send the dialogue to a server's fit endpoint (10) instead, and
gets the same result. The reference libraries do both in one call (fetch with the copy's cues), or as
a session fed while the copy plays (6.5).

### 9.4 Highlights *(optional)*

`highlights.json` lets an app help people find titles by their facts (a "behind the scenes" shelf, a featured fact)
without downloading every bundle. It is built from the published bundles, never edited by hand:

```json
{
  "format": "factrack-highlights/0.2",
  "titles": {
    "{path}": {
      "{lang}": {
        "kinds": { "{category}": 12, "other": 3 },
        "top": [{ "id": "…", "text": "…", "category": "…", "start_ms": 0, "source": "…" }]
      }
    }
  }
}
```

For each title and each language its master (3.9, in ranked order) has words in, a note's own or a translation. A title
whose master names no usable note uses all its usable notes instead, in the order the official set then shows them
(5), so every title an app can play facts for can be found by them:

- `kinds` counts the master's notes with words in that language by `category` (a missing category counts as `other`).
- `top` is the first notes of the master, in rank order, that aren't marked `spoiler`: at most 3. `text` is the note's
  words in that language, `source` the `name` of its first source (empty when it has none).

A title or language with no such notes is left out. Because `top` follows the ranked master, the best rated and best
sourced notes are the ones featured. Apps **MUST** still apply the viewer's choices (categories, spoilers, notes they
voted down) before showing a `top` note, and **SHOULD** treat a missing file as "no highlights", not an error. A
repository with very many titles **MAY** later split the file; apps should expect only the fields above.

## 10. Server API

A Server offers notes to apps on a local network or the internet, over HTTP. All responses are JSON
(`application/json`) unless stated; errors use a 4xx or 5xx status and `{"detail": "a sentence a person can read"}`.
GET endpoints **MUST** allow cross-origin requests from any origin. `{path}` is a title path (9.1); a Server **MAY**
also accept a bare IMDb id for a movie.

**Common query parameters** (all optional; when absent, the server's own settings apply):

| Parameter | Values |
| --- | --- |
| `source` | `server` (only notes saved on this server), `community`, `both` |
| `set` | `official`, `all` |
| `level` | `light`, `medium`, `heavy` |
| `lang` | A language tag |
| `categories` | Comma-separated categories and groups; empty means every category |
| `spoilers` | `false` leaves out notes marked `spoiler` |

An unknown value for any of these is a 400. A Server **SHOULD** also accept, on `GET /api/v1/tracks/{path}`, its
`/notes`, `.srt` and `.vtt`, the copy's cut name `edition` and running time `duration_ms` (an integer), from apps that
have no dialogue for it: the notes are then moved to that cut (6.7) before anything else is done with them.

| Endpoint | Returns |
| --- | --- |
| `GET /api/v1/tracks` | `{"tracks": [{"id", "title", "ids", "languages", "notes", "official", "quality"?}], "sets", "levels", "sources", "categories", "category_groups", "default": {"source", "set", "level", "lang", "categories"}}` |
| `GET /api/v1/tracks/{path}` | The track (3.5) picked per 4 |
| `GET /api/v1/tracks/{path}/bundle` | The bundle, merged per `source` (7) |
| `GET /api/v1/tracks/{path}/notes?from_ms=&to_ms=` | `{"notes": [...]}`: the track's notes on screen at any time from `from_ms` (default 0) to `to_ms` (default the end) |
| `GET /api/v1/tracks/{path}.srt?top=` | The track as SubRip (8.1), `text/plain; charset=utf-8`; `top=true` adds `{\an8}` |
| `GET /api/v1/tracks/{path}.vtt?top=` | The track as WebVTT (8.3), `text/vtt; charset=utf-8`; `top=true` adds `line:0` |
| `POST /api/v1/tracks/{path}/more` | Optional (**Find more**). For a title that already has notes: the Server's AI looks for facts that none of the title's notes covers (from any source it knows, community or its own), anywhere in the title, and adds them without moving, replacing or re-ranking any note. A new note **MUST** have its own proof per 3.4, **MUST NOT** repeat a fact a note already states, **SHOULD** start away from the moments existing notes are shown, and is never `reviewed`. Answers at once with `{"state", "message", "progress", "started", "reason"}`; `state` is one of `idle`, `queued`, `working`, `done`, `failed`, `unavailable` |
| `GET /api/v1/tracks/{path}/more` | How Find more for that title is going, in the same shape. Poll it every few seconds; new notes appear in the track as they're saved |
| `GET /api/v1/tracks/{path}/quality` | Optional. The title's quality tiers (3.8) from each repository the Server reads: `{"repositories": [{"name", "url", "quality": {lang: {"tier", "next"}}}]}`, the default first. A repository's published tiers are passed on as they are; for one that publishes none, the Server grades its bundle itself. The Server's own notes never have a tier |
| `GET /api/v1/highlights` | Optional. Highlights (9.4) for the Server's own notes, in the same shape as a repository's `highlights.json`: `{"format", "titles": {key: {lang: {"kinds", "top"}}}}`. Repositories' notes aren't repeated here: an app reads each repository's own file |
| `GET /api/v1/match?name=&hash=&size=` | Optional. For an app that has only a file: `name` is its path or file name, `hash` and `size` as in Appendix D (either or both of `name` and `hash`). `{"key", "title", "year", "kind", "by", "same_copy"}`: `key` is the title path or null, `by` is `tag`, `nfo`, `hash`, `name` or `viewer` (the server's owner picked it), and `same_copy` is true when the hash and size are those of the copy the server's notes were made on, so the notes need no fitting. Nothing found is a 404 |
| `POST /api/v1/tracks/{path}/fit?ts_zero=` | Send the caller's copy's dialogue (SubRip or WebVTT, `text/plain`, at most 5 MB): `{"track", "stats"}`, the track fitted to it (6.3, 6.4). For players that would rather not fit on the device; it gives exactly what fitting there gives |

A title with no notes from the chosen source is a 404.

**Media libraries.** A Server that reads a viewer's media (a Plex, Jellyfin or Emby server, or folders of files)
**SHOULD** also offer its notes by that library's own ids, already fitted to that file, so an app playing from the
library needs no fitting and no title path. These take the common query parameters:

| Endpoint | Returns |
| --- | --- |
| `GET /api/v1/media` | `{"libraries": [{"id", "kind", "name"}]}`: `kind` is `plex`, `jellyfin`, `emby` or `files` |
| `GET /api/v1/media/{library}/{item}/notes` | `{"key", "title", "notes", "selection"}`: `library` is a library's `id`, `item` that library's own id for a movie or episode (Plex's ratingKey, Jellyfin's and Emby's item id, or for files the id the Server gave the file). Each note carries `contribute_url` (Appendix A). An item the Server can't match to a title is a 404 that says why |
| `GET /api/v1/media/{library}/{item}/stream` | Optional, `files` only: the video itself, with HTTP range requests, so a player can play a file that lives only on the Server |
| `GET /api/v1/media/{library}/{item}/subtitles` | Optional, `files` only: `{"subtitles": [{"id", "language", "forced", "sdh", "format", "name", "url"}]}`, the subtitle files beside the video for a player to offer the viewer. `language` is as the file name gives it (nil when it gives none), `format` is `srt`, `ass`, `ssa` or `vtt`, and `url` serves the file unchanged. A Server leaves out the subtitle tracks it wrote itself (Section 8) |

**Discovery.** A Server **MUST** answer `GET /.well-known/factrack` with `{"factrack": "0.2", "name", "api":
"/api/v1", "classes", "sources", "formats", "repositories": [{"name", "url"}]}`, so an app given only an address can
tell it is a Factrack server and what it offers. A Server with media libraries adds `"libraries": [{"id", "kind",
"name"}]`, and one that offers `/match` adds `"match": true`. A Server that offers the highlights endpoint adds `"highlights": true`. A Server that offers the quality endpoint adds `"quality": true`, and then gives each entry of `/api/v1/tracks` the
default repository's tiers as `quality` (language → tier) when it has them. A Server that offers Find more adds `"more": true`; an app
**SHOULD** offer a Find more button only then, and only for a title that has notes. A Server that offers now playing
(10.1) adds `"now_playing": true`. A Server on a local network **MAY** also advertise itself with
DNS-SD as service type `_factrack._tcp`, with a TXT record `path=/.well-known/factrack`. Older factrack-server versions offered
`GET /api/v1/plex/{ratingKey}/notes`; it is the same as `/api/v1/media/{library}/{ratingKey}/notes` for the Plex
library and is kept for existing apps.

### 10.1 Now playing

A Server that reads a media library **MAY** also tell a viewer's other devices what is playing from it, so a phone,
tablet or web page can show the notes beside any player that streams from that library (a second screen). What
someone is watching is private, so unlike the rest of this section these endpoints are **never** open to anyone: each
needs a paired device's token, sent as `Authorization: Bearer {token}`, is a 401 without one, and **MUST NOT** allow
cross-origin requests. A Server offers them only for the one media library it reads, and gives a device only the
sessions of the media account it was paired for. Its owner **MAY** choose, per device, whose playback that is: their
own (the default), one person's (a household member's or a friend's profile on the same media server), or everyone's.

| Endpoint | Returns |
| --- | --- |
| `POST /api/v1/pair` | Start pairing. Body `{"name"}`, the device's name as its owner would recognise it. `{"request", "code", "expires_in"}`: `code` is 4 to 8 digits that the Server also shows its owner beside the name; the owner approves or refuses it there |
| `POST /api/v1/pair/invite` | Optional. Body `{"invite", "name"}`: pair with a one-time code the Server showed its owner (as a QR code of `factrack://pair?server={address}&invite={code}`, for a phone to scan), already approved by being shown. `{"state": "approved", "token"}`, or 404 when the code is wrong, used or older than 10 minutes. A code pairs one device, once |
| `GET /api/v1/pair/{request}` | `{"state"}`, one of `waiting`, `approved`, `refused`, `expired`; with `approved`, also `{"token"}`, given out once. Poll it every 2 seconds. A Server lets its owner see and remove paired devices, and a removed device's token is a 401 |
| `GET /api/v1/now-playing` | `{"sessions": [...]}`: what is playing now, newest first. Each session is `{"id", "mine", "player", "library", "item", "key", "title", "episode", "state", "position_ms", "age_ms", "rate", "fitted", "notes_url"}`, described below |
| `GET /api/v1/now-playing/events` | The same answer as Server-Sent Events (`text/event-stream`): one `data:` line of it whenever a session starts, stops, changes state or jumps, and at least every 10 seconds |
| `POST /api/v1/now-playing/hooks` | Body `{"url"}`, an `https` address. The Server **POSTs** to it what the event stream sends, plus the notes coming up (below), until the device deletes the hook or is removed. `{"id"}`. A Server **MAY** limit hooks to a few per device |
| `DELETE /api/v1/now-playing/hooks/{id}` | Stops that hook |

A session's members:

| Member | Meaning |
| --- | --- |
| `id` | The media server's own id for this playback |
| `mine` | `true` when it is the playback this device follows (above). A Server sends only those; the member is there for apps that read a media server directly and see everyone's |
| `player` | `{"id", "name", "product"}`: the playing device's stable id, its name ("Living Room"), and the app ("Infuse") |
| `library`, `item` | As in `/api/v1/media/{library}/{item}/notes` (10): the exact movie or episode being played |
| `key` | The title path (9.1), or null when the item isn't matched to a title |
| `title`, `episode` | The title's name; for an episode `{"show", "season", "number"}`, else null |
| `state` | `playing`, `paused` or `buffering` |
| `position_ms` | The position when the Server answered: the player's last report moved on by the time since, while playing |
| `age_ms` | How old the player's last report is. Players report every 1 to 10 seconds; more than 30 seconds while playing means the player has stopped reporting |
| `rate` | The playback speed, `1.0` when the media server doesn't say |
| `fitted` | `true` when `notes_url`'s notes are fitted to this copy's dialogue (6); `false` when the copy has none to fit to, so their times may be a few seconds off. An app **SHOULD** say so where it shows them. `null` while the Server is still finding out |
| `notes_url` | Where to fetch the notes for this copy, already fitted: `/api/v1/media/{library}/{item}/notes` |

A hook's body is `{"sessions": [...], "upcoming": {session id: [notes]}}`: for each session that is playing, the notes
from its position to 10 minutes on, in the shape `/notes` gives. The Server sends it at every change and at least
every 5 minutes while something plays, so a push service can show each note at its time without reading the library.

A Server learns what is playing from the media server's own session list, where every player that streams from it
reports its position (Plex `/status/sessions` and its notification socket, Jellyfin and Emby `/Sessions` and their
sockets). A player that plays a file without its media server knowing (a deep link that skips the server's session,
a file read straight from a share) can't be followed this way.

### 10.2 Following playback

An app that follows playback on another screen, from a Server's now-playing answers (10.1) or from a media server's
sessions read directly, keeps its own clock between reports, which come only every few seconds:

1. **Which session.** Only the viewer's own (`mine`) count. Follow the one on the player the viewer picked before;
   else the only one; else the only one playing. Otherwise ask the viewer which, by the players' names, and remember
   the player.
2. **Clock.** After a report the position is its `position_ms`, moved on at `rate` while playing, and held while
   paused or buffering. A report is applied at the app's own (monotonic) time it arrived.
3. **Jumps and easing.** A report more than 1.5 seconds from the clock is a seek: jump to it. A smaller difference
   is eased out over 2 seconds (longer if necessary to avoid reversing at slow playback rates), so the clock never jumps or runs backwards for a late report. A change between
   playing, paused and buffering takes the report's position at once.
4. **Lost.** Playing with no report for 30 seconds, the player is lost: stop the clock there, say so, and jump when
   reports come back.
5. **Notes.** Show the note whose window holds the clock (5). Notes passed while following are **seen**. Notes passed
   by a seek forward, or before the position when following started, are **skipped**, so an app can list them
   without popping each one up. After a seek back, notes after the new position are neither.
6. **Freshness.** Fetch the notes when a title starts and again when the source has newer ones (9.3); a slower source
   never holds back a faster one.

`tests/vectors/follow.json` gives reports and looks with what the clock and notes must be at each (`Follower` and
`pick_session` in the reference library); `ask` lists the sessions to offer when the choice is the viewer's.

## 11. Versions and compatibility

Every file names its kind and version in `format`: `factrack-{kind}/{major}.{minor}`, or `factrack/{major}.{minor}`
for a track.

### 11.1 Reading

So that a file written today can be read by an app written years from now, and the other way round, a Reader:

- **MUST** read any file whose `format` has a kind it knows and a major version it supports, whatever the minor
  version;
- **MUST** keep and otherwise ignore members it doesn't know, and keep an unknown category as it is (a category
  filter never matches it, so it is shown only when no filter is used);
- **MUST** skip a note or a translation it can't use (missing or mistyped required members) instead of refusing the
  whole title, as `compile/03-tolerant-reading` shows;
- **MUST** read a number written with a zero fraction (`1000.0`) as the whole number (`1000`): JSON has one kind of
  number, and a note timed `1000.0` must not be shown by some apps and skipped by others. A Writer **MUST NOT**
  write whole numbers that way;
- **MUST NOT** refuse a file because it fails a Writer-only rule (length limits, proof rules, the `reviewed`
  master rule).

### 11.2 Changing the format

- A **minor** version only adds: optional members, categories, levels. It never removes a member, changes what one
  means, or changes the expected output of an existing vector. Every file valid in `0.2` stays valid in `0.3`.
- Anything else is a **major** version, with new schema files beside the old ones and new vectors. Old schemas,
  vectors and published files stay where they are, so old apps keep working.
- Writers **SHOULD** write the oldest version that can hold their data.
- Changes follow [GOVERNANCE.md](GOVERNANCE.md).

Nothing in this standard depends on a service staying up: the notes are plain files in a git repository, published
files are static, and the reference libraries need only their language's standard library (the Dart one also uses
`package:http`).

## 12. Security and privacy

- **Untrusted text.** Notes come from anyone. Players show text as plain text (5); Renderers neutralise markup (8.1);
  apps **MUST NOT** pass note text to an HTML renderer, shell or query without escaping it.
- **Links.** Apps **SHOULD** open only `https` and `http` proof links, and **SHOULD** show the address before opening
  one on a device where that's unusual (a TV, a car).
- **Size.** Readers **SHOULD** refuse a file larger than 16 MB, or a bundle with more than 10,000 notes.
- **Privacy.** Fetching a title's files tells the host what someone is watching. Apps **SHOULD** fetch only what the
  viewer opens, send no identifiers beyond the request itself, and cache what they fetch. A Server **SHOULD NOT**
  log which titles were requested longer than it needs to. Proof links lead to third-party sites, which see the visit.
- **What is playing** (10.1) is private: a Server gives it only to devices its owner paired, never across origins,
  and keeps no history of it. A hook gets only what a second screen needs.
- **Servers** that write notes with an AI spend money: they **SHOULD** let their owner decide when that happens and
  set limits.

## 13. Licensing and credit

Notes in community repositories are licensed [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).
Anyone may use them, including in commercial apps, as long as they credit "Factrack contributors" and share changed
or added notes under the same license. That credit is a condition of the license, not a courtesy: it names "Factrack
contributors", links to the repository the notes came from and links to the license. An app that shows community
notes **SHOULD** give it where it lists its sources or settings. A repository **MAY** use another license for its own notes and **MUST** say which in each
title's `license`.

The license covers only what a repository's contributors wrote. A note's dialogue lines (`anchor.text` and each
`anchor.near[].text`) and its proof quotes (`sources[].quote`) are short quotations from other people's works: they
stay their owners' and are **not** licensed by the repository, whatever `license` says. Apps **SHOULD** use them only
to place notes (6) and to show proof, and **SHOULD NOT** collect or republish them on their own. A repository
**SHOULD** say this in its license file and give rights holders a way to ask for removal.

This document, the schemas, the vectors and the reference libraries are MIT licensed
([LICENSE-spec](LICENSE-spec)).

## 14. Out of scope *(informative)*

Things this version deliberately leaves to implementations, and may cover later:

- **Scripts that need a dictionary to break lines**, such as Thai, Lao, Khmer and Burmese. Their notes wrap only at
  spaces, so writers should keep them short.
- **Right-to-left text** (Arabic, Hebrew) needs nothing special in the files. Players lay it out with the platform's
  bidirectional algorithm; the prefix is a neutral symbol and takes the text's direction.
- **A file holding several episodes**, live TV and streams without a stable title: each episode is its own title,
  and switching titles mid-file is up to the player.
- **Notes about a show or a franchise as a whole**, rather than one moment of one title.
- **Images, audio, or links inside notes.** Notes are one line of plain text, on purpose.
- **Accounts, ratings and voting.** The official master is ranked by a repository's maintainers; how they decide is
  their own process. A repository may publish what its viewers think of each note alongside its files (Appendix C),
  but nothing in a note, bundle or track depends on it.

## Appendix A. Contribute links

*(informative)* A community repository on GitHub offers an "Add a trivia note" issue form
(`.github/ISSUE_TEMPLATE/note.yml`) that a workflow turns into a pull request. An app links to it, filled in, at
`https://github.com/{repo}/issues/new?` plus these query parameters, URL-encoded, in this order:

| Parameter | Value |
| --- | --- |
| `template` | `note.yml` |
| `labels` | `note` |
| `title` | `Note: ` + the first 60 characters of the text |
| `imdb`, `film` | The title's IMDb id and title |
| `episode` | `S01E02`, or empty for a movie |
| `time` | `start_ms` as `H:MM:SS` |
| `line` | `anchor.text` |
| `text`, `category`, `lang` | The note's (`other` and the track's language when absent) |
| `source`, `url`, `quote` | The first proof's |
| `origin` | `An AI, and I checked it against the proof` for `ai`, else `Me` |
| `spoiler` | `Yes, it gives away something later`, only when `spoiler` is `true` (otherwise left out) |

To share many notes at once, the repository also offers an "Add several notes" form
(`.github/ISSUE_TEMPLATE/notes.yml`, label `note`) with `imdb`, `film`, `episode`, `runtime` (`H:MM:SS[.mmm]`, the
running time of the copy the times come from), `release`, `lang` and a `notes` field
holding a JSON list. Each item has `time` (`H:MM:SS`), `line`, `text`, `category`, `spoiler`, `origin` (`ai` or
`human`), an optional `lang`, and `source` (`name`, `url`, `quote`). The workflow adds all of them or none, and skips
notes whose text the repository already has. A title's `reference.runtime_ms` and `reference.release` are taken
from the first submission that gives them and never changed by later ones.

`contribute.json` pins this for the reference libraries.

## Appendix B. Reference implementations

*(informative)* Python ([`sdk/python`](sdk/python), the reference), JavaScript ([`sdk/js`](sdk/js)) and Dart
([`sdk/dart`](sdk/dart)) implement every class except Server and Repository, and pass every vector on every change.
[factrack-server](https://github.com/cmgfender/factrack-server) implements Server. `tools/validate.py` checks Writer
and Repository rules; `tools/build.py` builds a repository's published files, and `tools/quality.py` grades them
(Grader: the Python library's `quality`; the JavaScript and Dart libraries read tiers with `fetchQuality`).

## Appendix C. Ratings

*(informative)* A repository may publish `{path}/ratings.json` next to a title's files:
`{"issue": url, "notes": {id: {"url": url, "up": n, "down": n}}}`. `url` is where a viewer rates that note, and an
app can show it as a "Rate this note" button or QR code beside the contribute link. The community repository keeps
one GitHub issue per title with a comment per note, and counts 👍 and 👎 reactions (`tools/ratings.py`). Votes are
what ranks the master (3.9). They never make a note true, and a Reader never needs the file:
`fetch_ratings` / `fetchRatings` give `{"notes": {}}` when it's missing.

For ranking (3.9) the file may also have `counted`, `{id: {"up": n, "down": n}}`, the votes on each note from
accounts at least 30 days old, leaving out anyone who voted down at least 4 of the title's notes and more than half
of them, and `voters`, how many people that counts.

For quality tiers (3.8) the file may also have `people`: `{"up": n, "down": n}`, how many people's votes on the
title's notes come out for it and against it. Each person counts once however many notes they vote on, a person
whose votes even out counts as neither, and only accounts at least 30 days old count, so a few new accounts can't
move a title. When a note is reworded its votes start again, so a 👎 for a mistake never sticks to the fixed note.
The community repository counts people only for titles where it can change the tier.

## Appendix D. Finding the title of a video file

Notes belong to a title (2), not to a file. Media servers such as Plex, Jellyfin and Emby already know each file's
title ids and pass them on. For a plain file, a Matcher finds the title this way, stopping at the first step that
gives an id:

1. **Tags in the name.** In the file name, then its folder (for an episode: its folder, then the folder above): the
   tags media servers and their tools already use, `{imdb-tt0111161}`, `[imdbid-tt0111161]`, `{tmdb-278}`,
   `[tmdbid-278]`, `{tvdb-81189}`, `[tvdbid-81189]` (either bracket, `-` or `=`, any letter case), or a bare IMDb id
   such as `tt0111161` with no letter or digit either side. For an episode, file-name tags are not read: they would
   name the episode, not the show.
2. **An `.nfo` file** beside the video (for an episode's show, `tvshow.nfo` in the show's folder), as Kodi, Jellyfin,
   Emby, Radarr and Sonarr write them: `<uniqueid type="imdb|tmdb|tvdb">`, `<imdbid>`, `<tmdbid>`, `<tvdbid>`, a
   bare IMDb id, or a `themoviedb.org/movie/{id}` or `/tv/{id}` link. An episode's own `.nfo`
   (`<episodedetails>`) gives `<season>` and `<episode>` when the name doesn't.
3. **The file's hash** looked up in a catalogue that keeps them, such as OpenSubtitles.
4. **The name**: a search by title and year in a catalogue of films and shows.
5. **The viewer** picks the title. A Server **MUST** let its owner correct any match, and keep the correction.

Steps 1 and 2 give the same answer everywhere and are tested by `identify.json`; steps 3 to 5 depend on a service or
a person and are not. An id is used only when it has the right shape (2): `tt` and 7 to 9 digits, or a positive TMDB
or TVDB number of at most 12 digits. Among several tags, the first of each kind counts.

**Episodes.** A file is an episode when its name holds `S01E02` (also `s1e2`, `S01.E02`, `S01 E02`, `S01_E02`, `S01-E02`)
or `1x02`, with no letter or digit just before, or its folder is a season folder (`Season 1`, `Series 1`, `Staffel 1`,
`Saison 1`, `Temporada 1`, `S1` or `Specials`), or its `.nfo` says so. A file holding several episodes
(`S04E01E02`) is matched to the first.

A file is also an episode, of a show that isn't numbered by season, when its name holds neither of those and holds:

- **a date**, `2024-03-05`: a year from 1880 to 2099, a month from 01 to 12 and a day from 01 to 31, with the same
  one of ` `, `.`, `_` or `-` between them, no letter or digit either side, and some text before it (in a season
  folder, none is needed). The first such date counts. Its season and episode are null;
- or **a number with no season**, `Show - 012`: the first place where ` - ` is followed by 2 to 4 digits and optionally `v` and a
  digit, and then the end of the name, a `(` or `[`, or another ` - `. The number isn't a year from 1880 to 2099, no
  year (as below) follows it, and there is text before it besides `[group]` tags at the start of the name. Because
  sequels are numbered the same way (`Star Wars - 04 - A New Hope`), one more sign of a show is needed: the number
  has 3 or more digits, the name starts with a `[group]` tag, the file is in a season folder, or the show's folder
  has a `tvshow.nfo`. Its episode is that number and its season is null, whatever a season folder says: the number
  may count from the show's first episode.

An episode with no season or no episode number has no key: an app says it couldn't tell which episode it is, as for
any title it can't match, and **MUST NOT** guess a season.

**Title and year for a search.** In a name with no spaces, `.` and `_` count as spaces; otherwise only `_` does. Tags
are removed first. The year is the last four-digit number from 1880 to 2099 that has no digit either side, isn't
followed by `x` and a digit, and has some text before it; the title is the text before it. With no year, the title is
the text before the first release word (`1080p`, `BluRay`, `WEBRip`, `x265`, `REMUX` and the others in
`identify.json`'s reference). Spaces are collapsed and spaces, brackets, `-`, `.` and `,` are trimmed from both ends,
first the end, then the start, except a bracket that pairs with one left in the title: `The Office (US)`,
`(500) Days of Summer` and `[REC]` keep theirs.
A movie whose file name gives no year or no title uses its folder's name instead. An episode uses the text before
`S01E02`, the date or the number (without `[group]` tags at its start, for a number), else the show's folder.

The result is `{"kind", "key", "ids", "title", "year", "season", "episode", "by"}`, with `by` the step that gave the
key: `tag`, `nfo`, or `name` when there is none yet.

**Hash.** The file's hash is the OpenSubtitles hash: its size in bytes plus every 8-byte little-endian word of its
first 64 KiB and of its last 64 KiB (the whole file, twice, when it is smaller; a short last word is padded with zero
bytes), modulo 2^64, written as 16 lowercase hexadecimal digits. Two files with the same hash and size are taken to
be the same copy, so a title's `reference.hash` lets an app playing that exact file skip fitting (6).

**Video files.** Apps and Servers that scan folders read files with these extensions, in any letter case: `3gp`, `avi`,
`divx`, `flv`, `iso`, `m2ts`, `m4v`, `mkv`, `mov`, `mp4`, `mpeg`, `mpg`, `mts`, `ogm`, `ogv`, `ts`, `vob`, `webm`,
`wmv`. Files and folders whose names start with `.`, and folders named `extras`, `featurettes`, `behind the scenes`,
`deleted scenes`, `interviews`, `scenes`, `shorts`, `clips`, `other`, `trailers`, `samples`, `sample`, `backdrops`,
`theme-music` or `plex versions` (Plex's own optimized copies), in any letter case, are not titles. Nor are the extras
kept beside a title, named as media servers name them: a file whose name without its extension ends in `trailer` or
`sample` after a space, `.`, `_` or `-` (or is just that word), or in `-behindthescenes`, `-deleted`, `-deletedscene`,
`-featurette`, `-interview`, `-scene`, `-short`, `-other`, `-clip` or `-extra`, in any letter case and optionally
followed by digits: `Heat (1995)-trailer.mkv`, `Heat (1995)-deleted2.mkv`, `trailer.mkv`. Nor are the files inside a DVD
or Blu-ray folder (`VIDEO_TS`, `BDMV`): they are pieces of one disc.
