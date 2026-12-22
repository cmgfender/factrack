// Odd inputs a player meets in the wild must not crash the library. Run: npm test
import test from "node:test";
import assert from "node:assert/strict";
import { notesAt, NoteTimeline, toSrt, titlePath, parseSrt, sync } from "../factrack.js";

const NOTE = { id: "a", start_ms: 1000, duration_ms: 5000, text: "Hello" };

test("a title without notes shows nothing instead of crashing", () => {
  for (const t of [null, undefined, {}, { notes: null }, { notes: [null, 3, { id: "x" }] }]) {
    assert.deepEqual(notesAt(t, 2000), []);
    assert.equal(toSrt(t), "");
    new NoteTimeline(t, () => assert.fail("nothing to show")).update(2000);
  }
});

test("a position that isn't a number shows nothing", () => {
  for (const ms of [undefined, null, "2000", NaN]) assert.deepEqual(notesAt({ notes: [NOTE] }, ms), []);
  assert.deepEqual([999, 1000, 5999, 6000].map(ms => notesAt({ notes: [NOTE] }, ms).length), [0, 1, 1, 0]);
});

test("title paths only accept real ids", () => {
  for (const [id, o] of [["../etc/passwd"], ["tt1/../x"], [""], [null], ["tt1", { season: 1 }], ["tt1", { episode: 2 }],
    ["tt1", { season: -1, episode: 2 }], ["tt1", { season: "1", episode: 2 }]]) assert.throws(() => titlePath(id, o));
  assert.equal(titlePath("tmdb-42"), "movies/tmdb-42");
  assert.equal(titlePath("tt0903747", { season: 1, episode: 2 }), "tv/tt0903747/s01e02");
  assert.equal(titlePath("tvdb-81189", { season: 0, episode: 1 }), "tv/tvdb-81189/s00e01");
  assert.equal(titlePath("tt0903747", { season: 1, episode: 100 }), "tv/tt0903747/s01e100");
  assert.throws(() => titlePath("tvdb-81189"));
});

test("odd subtitle input parses to cues or nothing", () => {
  for (const t of [null, undefined, "", "WEBVTT\n", "\0 -->"]) assert.ok(Array.isArray(parseSrt(t)));
});

test("fitting ignores missing or broken dialogue", () => {
  const t = { notes: [{ ...NOTE, anchor: { text: "Hello", cue_start_ms: 1000 } }] };
  for (const cues of [null, [], [null, {}, { start_ms: "x", text: "Hello" }]]) {
    const { track, stats } = sync(t, cues);
    assert.equal(stats.anchored, 0);
    assert.equal(track.notes[0].start_ms, 1000);
  }
});

test("a timestamp with an absurd hours figure is skipped, as in every SDK", () => {
  const bad = "1\n" + "9".repeat(5000) + ":00:01,000 --> 00:00:02,000\nnever\n\n2\n00:00:03,000 --> 00:00:04,000\nkept\n";
  assert.deepEqual(parseSrt(bad).map(c => c.text), ["kept"]);
});
