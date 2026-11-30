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
