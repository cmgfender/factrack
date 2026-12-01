# factrack (JavaScript)

Timed movie trivia for any player. No dependencies; browsers, Node 18+, Deno, Bun, React Native. Types included.

```sh
npm install factrack
```

```js
import * as factrack from "factrack";   // or copy factrack.js into your project

// Simplest: one GET of a prebuilt track.
const track = await factrack.fetchTrack("tt0111161", { level: "light" });   // light | medium | heavy

// Or offer choices and fit notes to the viewer's exact copy.
const bundle = await factrack.fetchBundle("tt0111161");
let t = factrack.compileTrack(bundle, { set: "official", level: "medium", lang: "en" });
t = factrack.sync(t, factrack.parseSrt(dialogueSrtText)).track;   // hides notes whose scene isn't in this copy

// Show it.
const timeline = new factrack.NoteTimeline(t, note => popup(note ? note.text : null));
video.addEventListener("timeupdate", () => timeline.update(video.currentTime * 1000));

// Or as a subtitle file.
const srt = factrack.toSrt(t);
```

`npm test` checks it against the shared vectors in `../../tests/vectors`.
