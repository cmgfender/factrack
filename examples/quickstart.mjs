// The whole integration, no server and no account: node examples/quickstart.mjs
import * as factrack from "../sdk/js/factrack.js";   // or: import * as factrack from "factrack";

// 1. Get the notes for a film by its IMDb id (here The Shawshank Redemption).
const track = await factrack.fetchTrack("tt0111161", { level: "medium" });
if (!track) throw new Error("Nobody has written notes for this title yet");

// 2. Whenever your player's position changes, ask which note to show. In a browser:
//    video.ontimeupdate = () => show(factrack.notesAt(track, video.currentTime * 1000)[0]);
const show = note => console.log(note ? note.text : "(nothing on screen)");
for (const minutes of [2.2, 10, 40]) {
  process.stdout.write(`At ${minutes} min: `);
  show(factrack.notesAt(track, minutes * 60000)[0]);
}
