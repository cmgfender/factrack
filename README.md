<picture>
  <source media="(prefers-color-scheme: dark)" srcset="brand/readme/header-dark.png">
  <img alt="Factrack: the story behind every scene" src="brand/readme/header-light.png">
</picture>

# Factrack

**An open standard for timed, sourced trivia** ([spec](SPEC.md) · [conformance tests](tests/vectors/README.md) · [governance](GOVERNANCE.md))

Open, community-made trivia for movies and TV: short, sourced notes that pop up at the right moment while you watch,
like a friend who knows the film leaning over at just the right moment. Every note carries its proof. Any app can show them, in as little or as much
detail as its viewers want.

To watch with notes today, the [Factrack app for Apple TV](https://charleschuckcharlie.com/factrack) shows them over your Plex library.

## Quick start: notes in your player in 5 minutes

Copy [`sdk/js/factrack.js`](sdk/js/factrack.js) into your project (one file, no dependencies), then:

```js
import * as factrack from "./factrack.js";

const track = await factrack.fetchTrack("tt0111161");          // the film's IMDb id
video.ontimeupdate = () => {
  const note = factrack.notesAt(track, video.currentTime * 1000)[0];
  popup.textContent = note ? note.text : "";                   // show it however you like
};
```

That's the whole integration. No server, no account, no key: notes come from the community repository.

**If your viewer runs [factrack-server](https://github.com/cmgfender/factrack-server)**, add its address and nothing
else changes. You get their own notes plus the community's, and if their server is down, the community's alone:

```js
const track = await factrack.fetchTrack("tt0111161", { source: "both", server: "http://nas:8642" });
```

Try both now:
- `node examples/quickstart.mjs` prints the notes for a few moments of a film.
- [`examples/web/index.html`](examples/web/index.html) is a complete player page (serve the repository folder,
  e.g. `python3 -m http.server`, and open `/examples/web/`). Pick a video, and notes pop up in the corner. It has a box
  for a factrack-server address and one for the video's subtitles, which lines notes up with that exact copy.

Python and Dart work the same way: `python examples/quickstart.py`, or `dart run example/quickstart.dart` in
`sdk/dart` ([more below](#2-a-library-let-viewers-choose-and-fit-notes-to-their-exact-copy)).
Everything else in this section is optional.

## Show Factrack in your app

Pick the depth that fits, from one URL to a full integration. Every way gives the same notes at the same moments,
and you can start small and go deeper later without changing anything you've built.

| Depth | What you write | What your viewers get |
| --- | --- | --- |
| **Nothing** | No code. factrack-server writes a subtitle track next to every video | Notes as a subtitle option in Plex, Infuse, Plezy and any player |
| **Bare minimum** | One GET of a ready-made file, show `text` between `start_ms` and its end ([1](#1-one-url-no-code-to-speak-of)) | The community's best notes at one level |
| **A library** | `fetchBundle`, `compileTrack`, `NoteTimeline` ([2](#2-a-library-let-viewers-choose-and-fit-notes-to-their-exact-copy)) | How many notes (Light, Medium or Heavy), a language and which kinds of notes, each its own setting |
| **Fitted** | Add `sync` with the copy's own subtitles | Notes that land on the right line in any cut, rip or PAL copy, or stay hidden |
| **Deep** | Everything below, as much as you want | Their own server's notes, several note repositories, a "Share this note" button or QR code, dialogue + trivia subtitles, your own UI |

**Every choice, and who makes it.** All of these can be set by you, or handed to your viewers as settings:

| Choice | Options | Option name |
| --- | --- | --- |
| Where notes come from | `community` (default), `server`, `both` | `source`, `server` |
| Which community | The main repository, a fork, a mirror, or your own | `base` (files URL), `repo` (for contribute links) |
| More repositories | Any number, read after the first, merged and fitted | `extra` (`"owner/name"` or a files URL), plus `cues` to fit them |
| Which notes | `official` (checked and ranked) or `all` | `set` |
| How many (volume) | `light`, `medium`, `heavy`: how many notes show, not which kinds | `level` |
| Language | `en` and any translation | `lang` |
| Kinds of notes | 16 categories in groups: trivia, goofs, details, other | `categories` |
| Spoilers | Shown, or left out for first-time viewers | `spoilers` |
| Fit to this copy | On with the copy's dialogue, or off | `cues` on `fetchTrack`, or `sync(track, cues)` |
| Another cut, no subtitles | Move notes to the copy's cut (theatrical, director's...) by its name or length | `edition`, `durationMs` on `fetchTrack` / `openSession`, or `toCut(track, ...)` |
| Fit while playing | Feed dialogue as it arrives, e.g. HLS WebVTT segments from Plex | `openSession`, then `addSubtitles` |
| How they look | Your own UI, or SubRip / WebVTT subtitles with a prefix, at the top or bottom, alone or with dialogue | `toSrt`, `toVtt`, `toCombinedSrt` |
| Dialogue to fit with | The copy's SubRip or WebVTT subtitles | `parseSrt` reads both |
| Sharing | A prefilled "Add a trivia note" link for any note, to any repository | `contributeUrl(note, title, { repo })` |
| Rating | A "Rate this note" link (👍 or 👎 on GitHub) and the counts so far | `fetchRatings(imdb)`, `rateUrl(id, ratings)` |

**Where the notes come from is one option, too.** Out of the box, apps read the community repository directly: no
server, no account, nothing to set up. Apps whose viewers run [factrack-server](https://github.com/cmgfender/factrack-server)
can read from it instead, or from both:

| `source` | Reads | Setup |
| --- | --- | --- |
| `community` (default) | The shared community repository | None |
| `server` | Only the viewer's own factrack-server (its AI-written and hand-edited notes) | The server's address |
| `both` | The viewer's server, plus every community note it doesn't have yet, fitted to that server's copy. If the server is unreachable, the community alone | The server's address |

```js
await factrack.fetchTrack("tt0111161");                                                   // community
await factrack.fetchTrack("tt0111161", { source: "server", server: "http://nas:8642" }); // server only
await factrack.fetchTrack("tt0111161", { source: "both",   server: "http://nas:8642" }); // both
```

Python (`source=`, `server=`) and Dart (`source:`, `server:`) take the same options.

**With or without a server, the same code.** The source only changes where notes come from. Fitting them to the
copy being played happens in your app, with that copy's own subtitles, the same way in every mode (no subtitles
leave the device):

```js
// Whole subtitle file at hand: one call returns notes already lined up with this copy.
const track = await factrack.fetchTrack("tt0111161", { cues: factrack.parseSrt(dialogueSrt) });

// Subtitles arrive while playing (HLS WebVTT segments, as Plex sends them): a session re-fits on each piece.
const session = await factrack.openSession("tt0111161", { source: "both", server: "http://nas:8642" });
hls.on("subtitle segment", vtt => session.addSubtitles(vtt));   // X-TIMESTAMP-MAP is applied for you
video.ontimeupdate = () => show(factrack.notesAt(session.track, video.currentTime * 1000));
await session.change({ level: "heavy" });                        // fetched again, fitted on what's arrived
```

Python (`open_session`, `add_subtitles`) and Dart (`openSession`, `addSubtitles`) work the same. SPEC 6.5 defines
it for any other language.

**A different community.** The main repository is only the default. A fork, or a group running its own, is one
option away: pass `base: "https://raw.githubusercontent.com/{owner}/{repo}/dist"` to the fetch functions and
`repo: "{owner}/{repo}"` to `contributeUrl`. factrack-server has the same choice under Settings › Advanced settings › Community notes.

**Several repositories, no server needed.** Pass `extra` to read more after the first. Each adds the notes the ones
before it don't have, and with `cues` (the copy's dialogue) notes timed on another copy are fitted and added too:

```js
const bundle = await factrack.fetchBundle("tt0111161", {
  extra: ["a-friend/factrack-notes", "https://notes.example.org"],  // "owner/name" on GitHub, or any files URL
  cues: factrack.parseSrt(dialogueSrt),                            // optional: fit notes from other copies
});
```

`mergeAll(bundles, cues)` / `merge_all` does the same for bundles you fetched yourself.

### 1. One URL, no code to speak of

Prebuilt, ready-to-play files for every title, at every level, in every language:

```
https://raw.githubusercontent.com/cmgfender/factrack/dist/movies/tt0111161/official-light.en.json
                                                         movies/{imdb}/{set}-{level}.{lang}.json
                                                         tv/{show imdb}/s01e02/{set}-{level}.{lang}.json
```

| | |
| --- | --- |
| `set` | `official` (the community's checked, ranked master) or `all` (adds every note not yet in the master) |
| `level` | `light` (a few of the best, 12+ minutes apart), `medium` (about one every 5 minutes), `heavy` (everything that fits) |
| `lang` | `en`, and any language the notes have been translated into |

Every note has a category: trivia (behind the scenes, cast, music, locations, adaptation, history, reception), goofs
(continuity, factual errors, crew in shot, anachronisms, revealing mistakes) or details (easter eggs, references,
quotes). The libraries and factrack-server can pick only some, e.g. goofs only; see [SPEC.md](SPEC.md#33-categories).

Each file is a list of notes with `start_ms`, `duration_ms` and `text`. Show `text` while
`start_ms <= position < start_ms + duration_ms`. That's it. [`dist/index.json`](https://raw.githubusercontent.com/cmgfender/factrack/dist/index.json)
lists every title, its languages and how many notes each level has.

### 2. A library: let viewers choose, and fit notes to their exact copy

Copies of a film differ (an extra logo, a different cut, PAL speed-up). The libraries pick notes for any level and
line them up with the viewer's own subtitles, hiding a note rather than showing it on the wrong scene.

**JavaScript / TypeScript** (browsers, Node, React Native): [`sdk/js`](sdk/js)
```js
import * as factrack from "factrack";
const bundle = await factrack.fetchBundle("tt0111161");                  // every note + the official master
let track = factrack.compileTrack(bundle, { level: "light", lang: "en" }); // or "medium", "heavy"
// Only some kinds of fact? { categories: ["goofs"] }, or ["trivia", "details"], or single ones like "continuity"
track = factrack.sync(track, factrack.parseSrt(dialogueSrt)).track;       // optional: fit to this copy
const timeline = new factrack.NoteTimeline(track, note => showPopup(note)); // note is null when none
video.ontimeupdate = () => timeline.update(video.currentTime * 1000);
```

**Dart / Flutter** (Plezy and friends): [`sdk/dart`](sdk/dart)
```dart
final bundle = await factrack.fetchBundle('tt0111161');
var track = factrack.compileTrack(bundle!, level: 'light');
track = factrack.sync(track, factrack.parseSrt(dialogueSrt)).track;
final timeline = factrack.NoteTimeline(track, (note) => setState(() => current = note));
player.positionStream.listen((p) => timeline.update(p.inMilliseconds));
```

**Python**: [`sdk/python`](sdk/python)
```python
import factrack_client as fk
track = fk.compile_track(fk.fetch_bundle("tt0111161"), level="light")
fk.notes_at(track, position_ms)
```

The packages aren't on npm, PyPI or pub.dev yet (coming as `factrack`, `factrack-client` and `factrack`; see
[releasing](docs/RELEASING.md)). Until then, copy the single file from `sdk/` into your project. All three are dependency-free (Dart uses `package:http`), single
files you can also copy straight into a project, and
they're tested against the same [vectors](tests/vectors/) on every change, so they never disagree.

### 3. No app changes at all: subtitles

Players that only show subtitles (Plex, Infuse, Plezy today) can show Factrack as a subtitle track.
[factrack-server](https://github.com/cmgfender/factrack-server) writes a fitted `.srt` next to every video in a Plex
library, and the libraries above have `toSrt()` / `to_srt()` for anything else. Its API also serves notes already
fitted to a Plex item: `GET /api/v1/plex/{ratingKey}/notes?level=light`.

## Add notes

One note is one small file, so adding one never conflicts with anyone else's.

- **No git:** [Add a trivia note](../../issues/new?template=note.yml). Fill in the form; a bot checks it and opens the pull request for you.
- **From factrack-server:** every note on a title's page has a **Share** button that opens that form already filled in, and **Share my notes** sends all of yours at once through the [Add several notes](../../issues/new?template=notes.yml) form.
- **With git:** `python tools/new_note.py tt0111161 --at 25:40 --line "..." --text "..." --source "..." --url "..." --quote "..."`, then open a pull request.
- **Don't know when it happens?** Send it anyway: leave the time and line empty and say where it happens. It waits
  as a *fact* until someone places it ([Give a fact its time](../../issues/new?template=place.yml), or
  `python tools/place.py tracks/movies/tt0111161 --subs your-copy.srt`). No app shows it until then.

Every note needs proof: a link to the exact page version and the sentence that supports it, copied word for word.
Maintainers check the proof (`python tools/review.py tracks/movies/tt0111161` walks through it). Checked notes
compete for the title's official master: strong proof first, then viewers' 👍/👎, then the maintainers' order
(SPEC 3.9), so a title can hold any number of facts and the best still lead. Every title earns a quality tier, Bronze to Platinum (SPEC 3.8), and
`python tools/quality.py --report` says what its next one needs. More in [CONTRIBUTING.md](CONTRIBUTING.md).

## What's here

| | |
| --- | --- |
| [SPEC.md](SPEC.md) | The standard: files, and the exact rules for picking, fitting, merging, rendering and serving notes, with conformance classes |
| [`tests/vectors/`](tests/vectors/) | The conformance tests: any implementation in any language must reproduce them exactly ([how](tests/vectors/README.md)) |
| [`schema/`](schema/) | JSON Schemas for a note, a title, a bundle, a ready-to-play track, an index and a fact waiting for a time |
| [GOVERNANCE.md](GOVERNANCE.md) | How the format changes without breaking existing apps |
| [`tracks/`](tracks/) | The community's notes: `tracks/movies/{imdb}/title.json`, `notes/*.json`, and `facts/*.json` waiting for a time |
| [`sdk/`](sdk/) | JavaScript, Dart and Python libraries |
| [`tools/`](tools/) | `validate.py`, `new_note.py`, `place.py`, `review.py`, `build.py`, `quality.py`, `signoff.py`, `check_timing.py`, `to_srt.py` |

## Licenses

Notes are [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/): anyone can use them, including in apps,
as long as they credit Factrack and share changes alike ([`tracks/LICENSE.md`](tracks/LICENSE.md)). The license
covers what contributors wrote. It doesn't cover the short dialogue lines that place each note, or the quotes that
prove it: those belong to their owners and aren't Factrack's to license. The spec, schemas, libraries and tools are
MIT. Rights holders, see [`COPYRIGHT.md`](COPYRIGHT.md).

Factrack is an independent project. It isn't affiliated with or endorsed by Plex, Jellyfin, Emby, IMDb, Apple or any
studio or TV channel; their names are used only to say what Factrack works with.

Factrack is meant to outlive its developers: see [If development stops](docs/IF-DEVELOPMENT-STOPS.md).

## Logo and brand

Logos, app icons (Apple TV, iPhone, web), colours for light and dark mode, and type are in [`brand/`](brand/README.md).
