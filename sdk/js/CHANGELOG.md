# Changelog

## Unreleased

- Fitting (SPEC 6.3, "Settled offsets"): when a copy's subtitles break a line up another way, its note was matched but
  placed up to a few seconds early or late. Such a note now takes the time the lines beside it, or the notes around
  it, agree on. Tried on every community title with a fifth of its lines split and a fifth joined: notes more than a
  second off went from 2,012 to 196 of 24,511. No existing case changes; 2 new ones in `fit.json`.
- Fitting (SPEC 6.3 steps 4 and 8): a broken subtitle file no longer puts notes on the wrong scene. With a file of the
  film's second half only, the notes from the first half piled up at 0:00; with one that stops early, a line said twice
  pulled late notes to the start; and another film's subtitles could move every note by one shared line. Those notes are
  now hidden, or the shared lines ignored. On copies of 220 films' dialogue broken in those ways, notes at the wrong
  moment went from about 4,000 to 9, with no more right ones lost. `sync` takes an optional `live`, for dialogue that
  is still arriving, which a session sets itself. 8 new cases in `fit.json`, and one session.
- Reading subtitles (SPEC 6.1): a junk line (a long run of `<`, `{\`, spaces or digits) took the square of its length,
  so a damaged file could keep an app busy for minutes. It is read once now. The cues are the same: 4 new cases in
  `parse-timestamp-map.json`, 1 in `render`.

## 0.2.2

- Finding the title (SPEC Appendix D): a file named by date (`The Daily Show - 2024-03-05.mkv`) or by a number with
  no season (`[Group] One Piece - 1071.mkv`) is now an episode of its show, with no key, where it was a film to search
  for by the show's name. A bare number needs one more sign of a show (3 digits, a `[group]` tag, a season folder or
  a `tvshow.nfo`), so numbered sequels stay films. 19 new cases in `identify.json`; one old case changes its title.
- Fitting (SPEC 6.3, 6.4, 7): the fitter is now the one factrack-server has shipped since 0.4.13, so an app and a
  server place every note on the same millisecond. Subtitles in another language that keep the original cue times
  are fitted by those times (method `timing`, with `timing_matches` in the report); a line split over two or three
  cues can still place a note when nothing else matched; a couple of matched names no longer hide the rest of a
  translated copy; the speed is never guessed from how long the copy runs; a single note isn't placed by a fragment
  of a nearby sentence; and only playable cues are read (text, whole times from 0 to 2^53 − 1, end after start), in
  time order. Merging moves a fitted note's anchor lines onto the copy's clock at the fitted speed. New: `fittingCues()`.
  New vector file `fit.json` (249 cases, dialogue given as cues).
- Fitting (SPEC 6.2, 6.3, 6.7), found by timing every community title against 25 kinds of altered copy: a file with
  every cue twice, or a line split over two cues, no longer leaves its notes at the reference's times; subtitles in
  another language are fitted when the copy starts up to a minute earlier or later, not just a second; one or two lines
  shared by chance (another film's subtitles) or a forced subtitle file no longer hide nearly every note; a scene whose
  foreign lines the subtitles leave untranslated keeps its notes; while dialogue streams in, a late note is no longer
  shown early because its line also turns up near the start; and when the dialogue says nothing about the timing, the
  copy's cut name or running time is used. `sync` takes an optional `{ edition, durationMs }`. Fitting is also
  much faster: a film in another language took seconds, and now takes well under one.
- Parsing: a subtitle time with an absurd hours figure (thousands of digits) is skipped instead of reading as Infinity.
- Subtitles (SPEC 8.1 step 2, 3.4): control characters other than whitespace (NUL, escape codes, DEL, C1) are removed
  from a note's text and the AI label before it is written, as a stray NUL can make a player read the whole file as
  another encoding; the schemas now refuse them in note text. New vector `render/13-untrusted-control-characters`.
- Subtitles (SPEC 2, 8.1, 6.7): Korean and emoji count as two columns, so a Korean note is wrapped to fit the screen;
  one very long word no longer squeezes the rest of a note into a narrow column (notes are re-wrapped no narrower
  than 21 columns); the "ⓘ" prefix is joined to the first word, so it never stands alone at the end of a line; and on
  a copy of another cut without subtitles, a note ends where its scene does (a note with under 2 seconds left before
  the cut is hidden) instead of running on into the next scene. New vectors `render/12-long-words-korean-emoji` and
  `cut` case `13-scene-ends-at-the-cut`; `cut` and `session/04` updated.
- Subtitles (SPEC 8.1 step 2): the "(AI, not checked)" label on an unchecked AI note is written with no-break spaces,
  so it is never split across two lines ("(AI, not" / "checked)" happened on more than half of real AI notes). New
  vector `render/11-unchecked-label-kept-whole`; `render/08` and `render-combined/02` updated.
- Subtitles (SPEC 8.1, 8.2, 6.3): a note's subtitle ends where the next note starts, so a fitted copy that lost a
  scene never shows two notes on top of each other (a note cut to under 2 seconds is left out, and a page with no
  time on screen is never written); a note that can't be paged evenly is wrapped as evenly as it can
  be, so its last page is never a lone word shown for under a second; in the dialogue + trivia track the trivia now
  comes after the dialogue, so it stays in one place at the bottom instead of jumping up and down as lines come and
  go; and fitting to a faster or slower copy (PAL speed) now scales each note's length too. Checked against the new
  `render/09-lone-words-and-overlaps` and `render/10-untrusted-millisecond-note` vectors and the updated `render-combined` and `sync/03-pal-speedup` vectors.
- Finding a title from a file (`identify`, SPEC Appendix D): a bracket that is part of the name stays, so
  `The Office (US)`, `(500) Days of Summer` and `[REC]` are searched for by their real names.
- Second screens (SPEC 10.1, 10.2): `Follower` follows playback on another device from now-playing reports, with a
  smooth clock and the notes seen and skipped; `pickSession` picks the viewer's own session or says to ask. Checked
  against the new `follow.json` vectors.
- Fitting (`sync`) finds a copy's lines even when it lost more than 15 minutes before them, as a theatrical cut of a
  long director's cut does (SPEC 6.3 step 1): a note whose lines aren't near their reference times is looked for at
  the offset the copy has been running at, then anywhere in the copy (lines of 3 words or more). Before, every note
  after a long cut was hidden. Checked against the new `sync/15-long-cut` vector.
- Films with more than one cut (SPEC 3.1, 6.7): a title may list other cuts in `editions`, each with a map from the
  reference's times. Without the copy's dialogue, `toCut(track, { edition, durationMs })`, `pickCut`, `cuts` and `cutKey`; `fetchTrack`, `openSession` and `Session` take `edition` and `durationMs`: the copy's cut name (as Plex, Jellyfin and Emby keep it) or
  running time picks the cut, and notes move to it, hiding those in scenes it doesn't have. With dialogue, fitting
  works as before and leaves `editions` out of the fitted track. Checked against `cut.json` and the new `sync`,
  `session` and `compile` vectors.
- `fetchQuality(imdb)` reads a title's quality tiers (SPEC 3.8) from `{path}/quality.json`, `{}` when there are none.
  `TIERS` and `TIER_NAMES`. Repositories grade titles; apps only read the result.
- `identify(path, { nfo, showNfo })` finds the title a plain video file is from its name, its folders and any
  `.nfo` files (SPEC Appendix D). `hashParts` gives the OpenSubtitles hash. Checked against `identify.json` and
  `hash.json`.
- `fetchTrack`, `openSession` and `Session.change` take `categories` and `spoilers`, as `compileTrack` and the Swift
  library do. From the community they read the title's bundle and pick on the device (the ready-made files hold
  every kind of note); from a server they pass `?categories=` and `?spoilers=false`.
- Fitting (`sync`) no longer shows a note on the wrong scene when its own line is worded differently in a copy and
  a nearby line found it somewhere else (SPEC 6.3). One-word near lines ("No!") are never tried; a match far from two
  neighbours is wrong even when they drift a couple of seconds apart (the limit is the larger of 10 s and 4 times
  their gap); and the first and last notes found by a near line are checked against the two matches next to them.
  Found on The Office, "Christmas Party", where a note jumped 210 s early.
- AI-written notes no person has checked are marked (SPEC 5): `unchecked`, `UNCHECKED_LABEL` and `UNCHECKED_WARNING` for apps, and SubRip/WebVTT output adds
  `(AI, not checked)` to those notes only. Pass your own label to translate it.
- `fetchRatings` and `rateUrl`: the community's 👍/👎 for a title's notes and a "Rate this note" link for each
  (SPEC Appendix C). A missing ratings file gives no ratings, never an error.
- Files over 16 MB, and bundles of more than 10,000 notes, are refused (SPEC 12), and nothing past 16 MB is
  read, so a broken or hostile repository can't fill a player's memory.

## 0.2.1

- A title with no notes no longer crashes a player: showing notes, the timeline and SubRip/WebVTT output treat a
  missing track (or broken notes in one) as nothing to show.
- Subtitle files missing the blank line between cues are read as separate cues (SPEC 6.1), and odd input (empty,
  binary, a non-string) gives no cues instead of an error.
- Fitting ignores missing or broken dialogue cues.
- Title paths reject ids that aren't an IMDb id or tmdb-{id}, and a season without an episode.
- Shows known only by a TVDB id work (tvdb-{id}, SPEC 2).
- "Add a trivia note" links carry tmdb-{id} or tvdb-{id} for titles with no IMDb page, so they can be shared too.
- Network trouble says what happened and where ("couldn't reach http://nas:8642/...", "didn't send Factrack data"),
  and gives up after 20 seconds instead of waiting forever.
- TypeScript: factrack.d.ts compiles under `strict` again (a duplicate `Source` type broke it; the proof type is
  now `NoteSource`), and declares `openSession`, `Session` and `TS_ZERO`. `notesAt` accepts a missing track.

## 0.2.0

First published release. Implements Factrack format 0.2 (see SPEC.md in the repository): reading notes, picking
Light/Medium/Heavy from the official master or all notes, categories and spoilers, languages, fitting to a copy's
SubRip or WebVTT dialogue (HLS segments included, in one call with the fetch, or as a session fed while the copy plays), merging several sources, and writing SubRip and WebVTT. Passes every shared test vector.
