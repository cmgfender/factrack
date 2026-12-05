// Type-checked, never run: the README's calls must compile under `strict` against factrack.d.ts.
// CI: npx -p typescript@5.6.3 tsc -p test/tsconfig.json
import * as factrack from "../factrack.js";
declare const dialogueSrt: string, segmentVtt: string;
declare const video: { currentTime: number; ontimeupdate: null | (() => void) };
declare const popup: { textContent: string };

export async function readme() {
  const track = await factrack.fetchTrack("tt0111161");
  video.ontimeupdate = () => { const note = factrack.notesAt(track, video.currentTime * 1000)[0]; popup.textContent = note ? note.text : ""; };
  await factrack.fetchTrack("tt0111161", { source: "both", server: "http://nas:8642" });
  await factrack.fetchTrack("tt0111161", { level: "light", cues: factrack.parseSrt(dialogueSrt) });
  await factrack.fetchTrack("tt0320661", { edition: "Theatrical Cut", durationMs: 8_700_000 });
  const session = await factrack.openSession("tt0111161", { source: "both", server: "http://nas:8642" });
  session.addSubtitles(segmentVtt);
  factrack.notesAt(session.track, 0);
  await session.change({ level: "heavy" });
  const bundle = await factrack.fetchBundle("tt0111161", { extra: ["a-friend/factrack-notes"], cues: factrack.parseSrt(dialogueSrt) });
  if (!bundle) return;
  let t = factrack.compileTrack(bundle, { set: "official", level: "medium", lang: "en", categories: ["goofs"], spoilers: false });
  t = factrack.sync(t, factrack.parseSrt(dialogueSrt)).track;
  const timeline = new factrack.NoteTimeline(t, note => { popup.textContent = note ? note.text : ""; });
  timeline.update(0);
  const proof: factrack.NoteSource = t.notes[0].sources[0];
  return [factrack.toSrt(t), factrack.toVtt(t, { top: true }), factrack.toCombinedSrt(t, factrack.parseSrt(dialogueSrt)),
          factrack.contributeUrl(t.notes[0], bundle, { repo: "me/notes" }), factrack.titlePath("tt0903747", { season: 1, episode: 2 }),
          factrack.mergeAll([bundle, null]), proof.url, factrack.TS_ZERO];
}
