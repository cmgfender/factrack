// Every vector in tests/vectors must come out exactly as the Python reference says. Run: node --test
import { test } from "node:test";
import assert from "node:assert/strict";
import { readdirSync, readFileSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { fittingCues, compileTrack, parseSrt, sync, toCut, Session, toSrt, contributeParams, contributeUrl, mergeAll, mergeBundles, toCombinedSrt, toVtt, identify, hashParts, HASH_CHUNK } from "../factrack.js";

const VEC = join(dirname(fileURLToPath(import.meta.url)), "..", "..", "..", "tests", "vectors");
const files = (sub, ext) => readdirSync(join(VEC, sub)).filter(f => f.endsWith(ext)).sort().map(f => join(VEC, sub, f));
const json = p => JSON.parse(readFileSync(p, "utf8"));

for (const f of files("render", ".json")) {
  test(`render ${f.split("/").pop()}`, () => {
    assert.equal(toSrt(json(f)), readFileSync(f.replace(/\.json$/, ".srt"), "utf8"));
    assert.equal(toVtt(json(f)), readFileSync(f.replace(/\.json$/, ".vtt"), "utf8"));
  });
}
for (const f of files("compile", ".json")) {
  test(`compile ${f.split("/").pop()}`, () => {
    const { bundle, expected } = json(f);
    for (const [key, want] of Object.entries(expected)) {
      const [setLevel, lang] = key.split(".");
      const [set, level] = setLevel.split("-");
      assert.deepEqual(compileTrack(bundle, { set, level, lang }), want, key);
    }
  });
}
for (const f of files("sync", ".json")) {
  test(`sync ${f.split("/").pop()}`, () => {
    const { track, dialogue_srt, expected } = json(f);
    const got = sync(track, parseSrt(dialogue_srt));
    assert.deepEqual(got.track, expected.track);
    assert.deepEqual(got.stats, expected.stats);
  });
}

for (const f of files("session", ".json")) {
  test(`session ${f.split("/").pop()}`, () => {
    const { track, ts_zero, feeds, expected, edition, duration_ms } = json(f);
    const s = new Session(track, { tsZero: ts_zero, edition: edition ?? null, durationMs: duration_ms ?? null });
    const states = [{ track: s.track, fitted: s.fitted, stats: s.stats }];
    for (const feed of feeds) { s.addSubtitles(feed); states.push({ track: s.track, fitted: s.fitted, stats: s.stats }); }
    assert.deepEqual(states, expected);
  });
}

test("X-TIMESTAMP-MAP in HLS WebVTT segments", () => {
  for (const c of json(join(VEC, "parse-timestamp-map.json"))) assert.deepEqual(parseSrt(c.text, { tsZero: c.ts_zero }), c.expected);
});

test("contribute links fill the community form exactly like the reference", () => {
  const cases = json(join(VEC, "contribute.json"));
  for (const c of cases) {
    assert.deepEqual(contributeParams(c.note, c.title), c.params);
    const url = new URL(contributeUrl(c.note, c.title));
    assert.equal(url.origin + url.pathname, "https://github.com/cmgfender/factrack/issues/new");
    assert.deepEqual([...url.searchParams], c.params);
  }
});

test("category filters pick exactly like the reference", () => {
  for (const c of json(join(VEC, "compile-options.json"))) {
    const { set, level, lang, categories, spoilers } = c.args;
    assert.deepEqual(compileTrack(c.bundle, { set, level, lang, categories, spoilers }), c.expected);
  }
  assert.throws(() => compileTrack({ notes: [] }, { categories: ["bloopers"] }), /unknown category/);
});

test("several repositories merge exactly like the reference", () => {
  const v = json(join(VEC, "merge.json"));
  for (const c of v.merge_all) assert.deepEqual(mergeAll(c.bundles, c.srt ? parseSrt(c.srt) : null), c.expected, c.name);
  for (const c of v.merge_bundles) assert.deepEqual(mergeBundles(c.own, c.community, parseSrt(c.srt)), c.expected, c.name);
});

for (const f of files("render-combined", ".json")) {
  test(`combined ${f.split("/").pop()}`, () => {
    const v = json(f), cues = parseSrt(v.dialogue_srt);
    assert.equal(toCombinedSrt(v.track, cues), v.expected_srt);
    assert.equal(toCombinedSrt(v.track, cues, { italic: false }), v.expected_srt_no_italic);
  });
}

test("identify finds a title from a file path exactly like the reference", () => {
  for (const c of json(join(VEC, "identify.json")))
    assert.deepEqual(identify(c.path, { nfo: c.nfo ?? null, showNfo: c.show_nfo ?? null }), c.expected, c.path);
});
test("the OpenSubtitles hash matches the reference", () => {
  for (const c of json(join(VEC, "hash.json"))) {
    const data = Uint8Array.from({ length: c.size }, (_, i) => (i * 31 + 7) & 255);
    const n = Math.min(HASH_CHUNK, c.size);
    assert.equal(hashParts(c.size, data.subarray(0, n), data.subarray(c.size - n)), c.expected, String(c.size));
  }
});

test("moving to another cut without dialogue (SPEC 6.7)", () => {
  for (const c of json(join(VEC, "cut.json"))) {
    assert.deepEqual(toCut(c.track, { edition: c.edition, durationMs: c.duration_ms }), c.expected, c.name);
  }
});

test("Follower and pickSession follow playback exactly like the reference", async () => {
  const { Follower, pickSession } = await import("../factrack.js");
  const v = json(join(VEC, "follow.json"));
  for (const c of v.follow) {
    const f = new Follower(c.notes);
    for (const st of c.steps) {
      if (st.report) {
        const r = st.report;
        assert.equal(f.report(st.at, r.item ?? null, r.state, r.position_ms, r.rate ?? 1), st.did, `${c.name} @${st.at}`);
      } else assert.deepEqual(f.at(st.at), st.expected, `${c.name} @${st.at}`);
    }
  }
  for (const c of v.pick) assert.deepEqual(pickSession(c.sessions, c.player), c.expected);
});

// tests/vectors/fit.json gives the dialogue as cues, so that cues no parser writes are covered too.
const fit = json(join(VEC, "fit.json"));
for (const c of fit.sync) {
  test(`fit sync ${c.name}`, () => {
    const got = sync(c.track, c.cues, { edition: c.edition, durationMs: c.duration_ms });
    assert.deepEqual(got.stats, c.expected.stats);
    assert.deepEqual(got.track, c.expected.track);
  });
}
for (const c of fit.merge_bundles) {
  test(`fit mergeBundles ${c.name}`, () => assert.deepEqual(mergeBundles(c.own, c.community, c.cues), c.expected));
}
for (const c of fit.merge_all) {
  test(`fit mergeAll ${c.name}`, () => assert.deepEqual(mergeAll(c.bundles, c.cues), c.expected));
}
test("fit: fittingCues keeps playable dialogue in time order", () => {
  for (const c of fit.fitting_cues) assert.deepEqual(fittingCues(c.cues), c.expected, c.name);
});
test("fit: dialogue + trivia skips cues that can't be shown", () => {
  for (const c of fit.combined) assert.equal(toCombinedSrt(c.track, c.cues), c.expected_srt, c.name);
});
test("fit: a session keeps only playable cues", () => {
  for (const c of fit.session) {
    const s = new Session(c.track);
    const states = [{ track: s.track, fitted: s.fitted, stats: s.stats }];
    for (const feed of c.feeds) { s.addCues(feed); states.push({ track: structuredClone(s.track), fitted: s.fitted, stats: s.stats }); }
    assert.deepEqual(states, c.expected, c.name);
  }
});
