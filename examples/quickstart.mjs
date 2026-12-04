// The whole integration, no server and no account: node examples/quickstart.mjs
import * as factrack from "../sdk/js/factrack.js";   // or: import * as factrack from "factrack";

// 1. Get the notes for a film by its IMDb id (here The Shawshank Redemption).
const track = await factrack.fetchTrack("tt0111161", { level: "medium" });
if (!track) throw new Error("Nobody has written notes for this title yet");

// 2. Whenever your player's position changes, ask which note to show. In a browser:
//    video.ontimeupdate = () => show(factrack.notesAt(track, video.currentTime * 1000)[0]);
//    Here: two seconds into each of the first three notes, and a minute after the first, between notes.
const show = note => console.log(note ? note.text : "(nothing on screen)");
const clock = ms => `${Math.floor(ms / 60000)}:${String(Math.floor(ms / 1000) % 60).padStart(2, "0")}`;
const moments = track.notes.slice(0, 3).map(n => n.start_ms + 2000);
for (const ms of [...moments, moments[0] + 60000].sort((a, b) => a - b)) {
  process.stdout.write(`At ${clock(ms)}: `);
  show(factrack.notesAt(track, ms)[0]);
}
