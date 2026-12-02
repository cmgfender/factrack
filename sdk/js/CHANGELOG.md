# Changelog

## Unreleased

- A title with no notes no longer crashes a player: showing notes, the timeline and SubRip/WebVTT output treat a
  missing track (or broken notes in one) as nothing to show.
- Subtitle files missing the blank line between cues are read as separate cues (SPEC 6.1), and odd input (empty,
  binary, a non-string) gives no cues instead of an error.
- Fitting ignores missing or broken dialogue cues.
- Title paths reject ids that aren't an IMDb id or tmdb-{id}, and a season without an episode.

## 0.2.0

First published release. Implements Factrack format 0.2 (see SPEC.md in the repository): reading notes, picking
Light/Medium/Heavy from the official master or all notes, categories and spoilers, languages, fitting to a copy's
SubRip or WebVTT dialogue (HLS segments included, in one call with the fetch, or as a session fed while the copy plays), merging several sources, and writing SubRip and WebVTT. Passes every shared test vector.
