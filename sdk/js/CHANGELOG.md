# Changelog

## Unreleased

- Listening (SPEC 6.8): `listenCode`, `makeListen` and `Listener` let a phone find where a title is from what it
  hears, with codes of three-word runs of dialogue (never the words); `fetchListen` gets a title's
  `listen.{lang}.json`. Checked against the new `listen.json` vectors.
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
