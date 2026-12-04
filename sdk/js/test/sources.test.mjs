import test from "node:test";
import assert from "node:assert/strict";
import { fetchTrack, fetchBundle } from "../factrack.js";

function fakeFetch(routes, seen) {
  return async (url) => {
    seen.push(url);
    const hit = Object.entries(routes).find(([k]) => url.startsWith(k));
    if (!hit) return { status: 404, ok: false, json: async () => null };
    if (hit[1] === "down") throw new TypeError("fetch failed");
    return { status: 200, ok: true, json: async () => hit[1] };
  };
}
const DIST = "https://raw.githubusercontent.com/cmgfender/factrack/dist";

test("community is the default and needs no server", async () => {
  const seen = [];
  const t = await fetchTrack("tt1", { level: "light", fetch: fakeFetch({ [DIST]: { from: "community" } }, seen) });
  assert.equal(t.from, "community");
  assert.deepEqual(seen, [`${DIST}/movies/tt1/official-light.en.json`]);
});

test("server only asks the server", async () => {
  const seen = [];
  const f = fakeFetch({ "http://srv/": { from: "server" } }, seen);
  assert.equal((await fetchTrack("tt1", { source: "server", server: "http://srv/", fetch: f })).from, "server");
  assert.deepEqual(seen, ["http://srv/api/v1/tracks/movies/tt1?set=official&level=medium&lang=en&source=server"]);
  await assert.rejects(fetchTrack("tt1", { source: "server" }), /needs server/);
  await assert.rejects(fetchTrack("tt1", { source: "x", server: "http://srv" }), /source must be/);
});

test("both asks the server, and falls back to the community when the server is down or has nothing", async () => {
  let seen = [];
  let b = await fetchBundle("tt1", { source: "both", server: "http://srv", fetch: fakeFetch({ "http://srv": { from: "server" } }, seen) });
  assert.equal(b.from, "server");
  assert.deepEqual(seen, ["http://srv/api/v1/tracks/movies/tt1/bundle?source=both"]);
  seen = [];
  b = await fetchBundle("tt1", { source: "both", server: "http://srv", fetch: fakeFetch({ "http://srv": "down", [DIST]: { from: "community" } }, seen) });
  assert.equal(b.from, "community");
  b = await fetchBundle("tt1", { source: "both", server: "http://srv", fetch: fakeFetch({ [DIST]: { from: "community" } }, []) });
  assert.equal(b.from, "community");
  await assert.rejects(fetchBundle("tt1", { source: "server", server: "http://srv", fetch: fakeFetch({ "http://srv": "down" }, []) }));
});

test("extra repositories are merged without a server", async () => {
  const { readFileSync } = await import("node:fs");
  const { compileTrack } = await import("../factrack.js");
  const v = JSON.parse(readFileSync(new URL("../../../tests/vectors/merge.json", import.meta.url), "utf-8"));
  const c = v.merge_all[0], seen = [];
  const f = fakeFetch({ [DIST]: c.bundles[0], "https://raw.githubusercontent.com/friend/notes/dist": c.bundles[1], "https://down.example": "down" }, seen);
  assert.deepEqual(await fetchBundle("tt1", { extra: ["friend/notes", "https://down.example/"], fetch: f }), c.expected);
  assert.equal(seen.length, 3);
  assert.deepEqual(await fetchTrack("tt1", { level: "heavy", extra: ["friend/notes"], fetch: f }), compileTrack(c.expected, { level: "heavy" }));
});

test("fetchTrack with cues comes back fitted, and a session fits as dialogue arrives", async () => {
  const { readFileSync } = await import("node:fs");
  const { parseSrt, openSession } = await import("../factrack.js");
  const v = JSON.parse(readFileSync(new URL("../../../tests/vectors/sync/01-logo-shift-split-and-reworded.json", import.meta.url), "utf-8"));
  const f = fakeFetch({ [DIST]: v.track }, []);
  const cues = parseSrt(v.dialogue_srt);
  assert.deepEqual(await fetchTrack("tt1", { cues, fetch: f }), v.expected.track);
  assert.deepEqual(await fetchTrack("tt1", { fetch: f }), v.track);
  const seen = [];
  const s = await openSession("tt1", { level: "light", fetch: fakeFetch({ [DIST]: v.track }, seen) });
  assert.equal(s.fitted, false);
  assert.deepEqual(s.track, v.track);
  s.addCues(cues);
  assert.equal(s.fitted, true);
  assert.deepEqual(s.stats, v.expected.stats);
  assert.equal((await s.change({ level: "heavy" })).fitted, true);
  assert.deepEqual(seen, [`${DIST}/movies/tt1/official-light.en.json`, `${DIST}/movies/tt1/official-heavy.en.json`]);
});

test("ratings: a rate link per note, and nothing breaks without them", async () => {
  const { fetchRatings, rateUrl } = await import("../factrack.js");
  const url = "https://github.com/cmgfender/factrack/issues/9#issuecomment-1";
  const seen = [];
  const r = await fetchRatings("tt1", { fetch: fakeFetch({ [DIST]: { issue: "x", notes: { a: { url, up: 3, down: 1 } } } }, seen) });
  assert.deepEqual(seen, [`${DIST}/movies/tt1/ratings.json`]);
  assert.equal(rateUrl("a", r), url);
  assert.equal(rateUrl("b", r), null);
  assert.equal(rateUrl("a", { notes: { a: { url: "javascript:alert(1)" } } }), null);
  assert.deepEqual(await fetchRatings("tt1", { fetch: fakeFetch({}, []) }), { notes: {} });
  assert.deepEqual(await fetchRatings("tt1", { fetch: fakeFetch({ [DIST]: "down" }, []) }), { notes: {} });
  assert.equal(rateUrl("a", null), null);
});

test("quality: the repository's tiers, and {} without them (SPEC 3.8)", async () => {
  const { fetchQuality, TIERS, TIER_NAMES } = await import("../factrack.js");
  const seen = [];
  const q = { en: { tier: "silver", next: [{ need: "master" }] } };
  assert.deepEqual(await fetchQuality("tt1", { season: 1, episode: 2, fetch: fakeFetch({ [DIST]: q }, seen) }), q);
  assert.deepEqual(seen, [`${DIST}/tv/tt1/s01e02/quality.json`]);
  assert.deepEqual(await fetchQuality("tt1", { fetch: fakeFetch({}, []) }), {});
  assert.deepEqual(await fetchQuality("tt1", { fetch: fakeFetch({ [DIST]: "down" }, []) }), {});
  assert.deepEqual(TIERS, ["bronze", "silver", "gold", "platinum"]);
  assert.equal(TIER_NAMES.platinum, "Platinum");
});

test("files too big to be real are refused, read no further than 16 MB (SPEC 12)", async () => {
  const { MAX_FILE_BYTES, MAX_NOTES } = await import("../factrack.js");
  let pulled = 0;
  const endless = () => new Response(new ReadableStream({
    pull(c) { pulled += 1 << 20; c.enqueue(new Uint8Array(1 << 20)); },
  }));
  await assert.rejects(fetchBundle("tt1", { fetch: async () => endless() }), /16 MB/);
  assert.ok(pulled <= MAX_FILE_BYTES + (2 << 20), `read ${pulled} bytes`);
  const many = JSON.stringify({ notes: Array(MAX_NOTES + 1).fill({}) });
  await assert.rejects(fetchBundle("tt1", { fetch: async () => new Response(many) }), /10000 notes/);
  const said = new Response("{}", { headers: { "content-length": String(MAX_FILE_BYTES + 1) } });
  await assert.rejects(fetchBundle("tt1", { fetch: async () => said }), /16 MB/);
  assert.deepEqual(await fetchBundle("tt1", { fetch: async () => new Response('{"notes":[]}') }), { notes: [] });
});

test("categories and spoilers work from any source, as the types promise", async () => {
  const { openSession, expandCategories } = await import("../factrack.js");
  const note = (id, start, category, extra = {}) => ({ id, start_ms: start, duration_ms: 5000, text: `Note ${id}.`,
    anchor: { text: id, cue_start_ms: start }, lang: "en", origin: "human", reviewed: true, category, ...extra });
  const bundle = { format: "factrack-bundle/0.2", title: "T", ids: { imdb: "tt1" }, license: "CC-BY-SA-4.0",
    official: ["a", "b", "c"], notes: [note("a", 0, "continuity"), note("b", 400000, "cast", { spoiler: true }), note("c", 800000, "music")] };
  let seen = [];
  const community = fakeFetch({ [`${DIST}/movies/tt1/bundle.json`]: bundle, [DIST]: { notes: [] } }, seen);
  let t = await fetchTrack("tt1", { categories: ["goofs"], fetch: community });
  assert.deepEqual(t.notes.map(n => n.id), ["a"]);
  assert.deepEqual(t.selection.categories, expandCategories(["goofs"]));
  assert.deepEqual(seen, [`${DIST}/movies/tt1/bundle.json`]);  // the ready-made files hold every kind: pick here
  t = await fetchTrack("tt1", { spoilers: false, fetch: community });
  assert.deepEqual(t.notes.map(n => n.id), ["a", "c"]);
  await assert.rejects(fetchTrack("tt1", { categories: ["nope"], fetch: community }));
  const srv = [];
  await fetchTrack("tt1", { source: "both", server: "http://srv", categories: ["goofs", "music"], spoilers: false,
    fetch: fakeFetch({ "http://srv": { from: "server" } }, srv) });
  assert.deepEqual(srv, ["http://srv/api/v1/tracks/movies/tt1?set=official&level=medium&lang=en&categories=goofs,music&spoilers=false&source=both"]);
  seen.length = 0;
  const s = await openSession("tt1", { spoilers: false, fetch: community });
  assert.deepEqual(s.track.notes.map(n => n.id), ["a", "c"]);
  assert.deepEqual((await s.change({ level: "heavy" })).track.notes.map(n => n.id), ["a", "c"]);
  assert.deepEqual((await s.change({ categories: ["trivia"] })).track.notes.map(n => n.id), ["c"]);  // b is a spoiler
  await s.change({ categories: [], spoilers: true });  // every kind again: back to the ready-made file
  assert.equal(seen.at(-1), `${DIST}/movies/tt1/official-heavy.en.json`);
});
