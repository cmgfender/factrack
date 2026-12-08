// Factrack for JavaScript apps: fetch, pick (Light / Medium / Heavy), fit to your copy, render as subtitles.
// No dependencies. Works in browsers, Node 18+, Deno, Bun and React Native.
// Must give identical results to the Python reference on tests/vectors (CI checks it).
//
//   import * as factrack from "factrack";
//   const track = await factrack.fetchTrack("tt0111161", { level: "light" });  // one GET, ready to play
//   factrack.notesAt(track, video.currentTime * 1000);                          // what to show right now
//
// More control:
//   const bundle = await factrack.fetchBundle("tt0111161");          // every note + the official master
//   let t = factrack.compileTrack(bundle, { set: "all", level: "heavy", lang: "en" });
//   t = factrack.sync(t, factrack.parseSrt(dialogueSrtText)).track;   // fit to the user's exact copy

export const COMMUNITY_REPO = "cmgfender/factrack";
export const DIST = `https://raw.githubusercontent.com/${COMMUNITY_REPO}/dist`;
export const LEVELS = { light: 12 * 60000, medium: 5 * 60000, heavy: 20000 };
// What kind of fact a note is, in groups an app can offer as switches. A note without one counts as "other".
export const CATEGORY_GROUPS = {
  trivia: ["production", "cast", "music", "location", "adaptation", "history", "reception"],
  goofs: ["continuity", "factual-error", "crew-visible", "anachronism", "revealing-mistake"],
  details: ["easter-egg", "reference", "quote"],
  other: ["other"],
};
export const CATEGORIES = {  // names to show people
  production: "Behind the scenes", cast: "Cast and casting", music: "Music and sound",
  location: "Filming locations", adaptation: "Changes from the source material", history: "The real history",
  reception: "Box office and awards", continuity: "Continuity errors", "factual-error": "Factual errors",
  "crew-visible": "Crew or equipment in shot", anachronism: "Anachronisms",
  "revealing-mistake": "Revealing mistakes", "easter-egg": "Easter eggs and hidden details",
  reference: "References and homages", quote: "About this line", other: "Other",
};

/** Categories and group names (e.g. ["goofs", "music"]) to the sorted list of categories they cover. */
export function expandCategories(names) {
  const out = new Set();
  for (const name of names) {
    if (Object.hasOwn(CATEGORY_GROUPS, name)) CATEGORY_GROUPS[name].forEach(c => out.add(c));
    else if (Object.hasOwn(CATEGORIES, name)) out.add(name);
    else throw new Error(`unknown category ${JSON.stringify(name)}`);
  }
  return [...out].sort();
}
export const SETS = ["official", "all"];
// Where notes come from. community: the shared repository. server: your own factrack-server only.
// both: your server, which adds the community notes fitted to its copy; the community if the server has none.
export const SOURCES = ["community", "server", "both"];
const TITLE_FIELDS = ["title", "ids", "episode", "reference", "editions", "license"];
// Strings compare by Unicode code point (SPEC 2), which isn't what < does for characters beyond U+FFFF.
function cmpStr(a, b) {
  if (a === b) return 0;
  const x = Array.from(a), y = Array.from(b);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i].codePointAt(0) - y[i].codePointAt(0);
    if (d) return d < 0 ? -1 : 1;
  }
  return x.length < y.length ? -1 : x.length > y.length ? 1 : 0;
}
const isInt = (v, least) => Number.isInteger(v) && v >= least;
/** Can a reader use this note at all? Anything else is skipped, never an error (SPEC 11.1). */
export const usable = n => !!n && typeof n === "object" && !Array.isArray(n) && typeof n.id === "string" && n.id !== ""
  && isInt(n.start_ms, 0) && isInt(n.duration_ms, 1) && typeof n.text === "string" && n.text !== "";
const translationsOf = n => (n.translations && typeof n.translations === "object" && !Array.isArray(n.translations)) ? n.translations : {};
const str = (v, d) => (typeof v === "string" && v ? v : d);
const clone = o => JSON.parse(JSON.stringify(o));
/** An object as it is; anything else (a string, a list, null) reads as empty, never an error (SPEC 11.1). */
const obj = v => (v && typeof v === "object" && !Array.isArray(v) ? v : {});

// ------------------------------------------------------------ where things live

const KEY = /^(tt\d{1,12}|tmdb-\d{1,12})$/;
const SHOW_KEY = /^(tt\d{1,12}|tmdb-\d{1,12}|tvdb-\d{1,12})$/;  // SPEC 2: a show may also go by its TVDB id
const wholeNumber = v => Number.isInteger(v) && v >= 0;

/** movies/tt0111161, or tv/tt0903747/s01e02. Throws for an id that isn't an IMDb id (tt…) or tmdb-{id}, or a
 *  season without an episode (or the other way round). */
export function titlePath(imdb, { season, episode } = {}) {
  if (typeof imdb !== "string" || !(season != null || episode != null ? SHOW_KEY : KEY).test(imdb)) {
    throw new Error(`not a title id: ${JSON.stringify(imdb)} (expected an IMDb id like tt0111161, or tmdb-123)`);
  }
  if ((season == null) !== (episode == null)) throw new Error("give both season and episode for an episode, or neither for a movie");
  if (season != null) {
    if (!wholeNumber(season) || !wholeNumber(episode)) throw new Error("season and episode must be whole numbers, 0 or more");
    return `tv/${imdb}/s${String(season).padStart(2, "0")}e${String(episode).padStart(2, "0")}`;
  }
  return `movies/${imdb}`;
}

/** SPEC 12: files over 16 MB, and bundles of more than 10,000 notes, are refused. */
export const MAX_FILE_BYTES = 16 * 1024 * 1024, MAX_NOTES = 10000;

async function getJson(url, fetchImpl = globalThis.fetch) {
  let r;
  try {  // a server that never answers mustn't hang the player: give up after 20 s
    const signal = typeof AbortSignal !== "undefined" && AbortSignal.timeout ? AbortSignal.timeout(20000) : undefined;
    r = await fetchImpl(url, signal ? { signal } : undefined);
  } catch (e) {
    throw new Error(`Factrack: couldn't reach ${url} (${(e && e.message) || e})`);
  }
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`Factrack: ${url} answered ${r.status}`);
  const tooBig = () => new Error(`Factrack: ${url} is larger than 16 MB, so it was refused`);
  if (Number(r.headers?.get?.("content-length")) > MAX_FILE_BYTES) throw tooBig();
  let text;
  if (r.body && typeof r.body.getReader === "function") {  // read at most 16 MB: a hostile repository can't fill the memory
    const reader = r.body.getReader(), parts = [];
    let size = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_FILE_BYTES) { reader.cancel().catch(() => {}); throw tooBig(); }
      parts.push(value);
    }
    const all = new Uint8Array(size);
    let at = 0;
    for (const p of parts) { all.set(p, at); at += p.byteLength; }
    text = new TextDecoder().decode(all);
  } else if (typeof r.text === "function") {
    text = await r.text();
    if (text.length > MAX_FILE_BYTES) throw tooBig();
  }
  let data;
  try {
    data = text === undefined ? await r.json() : JSON.parse(text);  // a fetch stand-in may offer only json()
  } catch {
    throw new Error(`Factrack: ${url} didn't send Factrack data (is the address right?)`);
  }
  if (data && Array.isArray(data.notes) && data.notes.length > MAX_NOTES)
    throw new Error(`Factrack: ${url} has more than ${MAX_NOTES} notes, so it was refused`);
  return data;
}

/** Every title with notes, its languages and how many notes each level shows. */
export async function fetchIndex({ base = DIST, fetch } = {}) {
  return (await getJson(`${base}/index.json`, fetch)) || { titles: [] };
}

/** The community's 👍/👎 for a title's notes: { issue, notes: { id: { url, up, down } } }. Not part of the format,
 *  only a hint: { notes: {} } when a repository has none, and never an error for a missing file. */
export async function fetchRatings(imdb, { season, episode, base = DIST, fetch } = {}) {
  let got = null;
  try { got = await getJson(`${base}/${titlePath(imdb, { season, episode })}/ratings.json`, fetch); } catch { got = null; }
  return got && typeof got === "object" && got.notes && typeof got.notes === "object" ? got : { notes: {} };
}

/** Quality tiers (SPEC 3.8), best last. Repositories grade titles; apps only read the result. */
export const TIERS = ["bronze", "silver", "gold", "platinum"];
export const TIER_NAMES = { bronze: "Bronze", silver: "Silver", gold: "Gold", platinum: "Platinum" };

/** A title's {path}/quality.json: { [lang]: { tier, next } }, where `next` lists what the next tier needs.
 *  {} when the repository doesn't grade titles. The tier alone is also in the index entry's `quality`. */
export async function fetchQuality(imdb, { season, episode, base = DIST, fetch } = {}) {
  let got = null;
  try { got = await getJson(`${base}/${titlePath(imdb, { season, episode })}/quality.json`, fetch); } catch { got = null; }
  return got && typeof got === "object" && !Array.isArray(got) ? got : {};
}

/** Where a viewer rates this note (👍 or 👎 on GitHub): a "Rate this note" button or QR code next to the
 *  contribute link. null when the note can't be rated yet. */
export function rateUrl(noteId, ratings) {
  const v = ((ratings || {}).notes || {})[noteId];
  return v && typeof v.url === "string" && v.url.startsWith("https://github.com/") ? v.url : null;
}

/** Where a note repository's files are read from: "owner/name" (on GitHub) or a files URL as is. */
export function repoBase(repo) {
  return /^[A-Za-z0-9_.-]+\/[A-Za-z0-9_.-]+$/.test(repo) ? `https://raw.githubusercontent.com/${repo}/dist` : repo.replace(/\/+$/, "");
}

async function community(path, file, base, extra, cues, pick, fetchImpl) {
  if ((!extra || !extra.length) && !(pick && narrows(pick))) return getJson(`${base}/${path}/${file}`, fetchImpl);
  const bundles = [];
  for (const b of [base, ...(extra || [])]) {
    try { bundles.push(await getJson(`${repoBase(b)}/${path}/bundle.json`, fetchImpl)); }
    catch (e) { if (b === base) throw e; }  // an extra repository that's down is skipped
  }
  const merged = mergeAll(bundles, cues);
  return merged === null || !pick ? merged : compileTrack(merged, pick);
}

/** Does a pick ask for only some categories, or no spoilers? The ready-made files have every kind of note. */
const narrows = pick => (Array.isArray(pick.categories) && pick.categories.length > 0) || pick.spoilers === false;

/** The server's ?categories= and ?spoilers= (SPEC 10), left out when they don't narrow anything. */
const pickQuery = (categories, spoilers) =>
  (categories.length ? `&categories=${categories.join(",")}` : "") + (spoilers ? "" : "&spoilers=false");

async function fromSource(source, server, serverPath, communityFn, fetchImpl) {
  if (!SOURCES.includes(source)) throw new Error(`source must be one of ${SOURCES}`);
  if (source === "community") return communityFn();
  if (!server) throw new Error(`source "${source}" needs server, the address of your factrack-server`);
  const sep = serverPath.includes("?") ? "&" : "?";
  let found = null;
  try {
    found = await getJson(`${server.replace(/\/+$/, "")}/api/v1/tracks/${serverPath}${sep}source=${source}`, fetchImpl);
  } catch (e) {
    if (source === "server") throw e;  // with both, a server that's down falls back to the community
  }
  if (found !== null || source === "server") return found;
  return communityFn();
}

const AI_ORIGIN_ANSWER = "An AI, and I checked it against the proof";
const SPOILER_ANSWER = "Yes, it gives away something later";
const pad2 = n => String(n).padStart(2, "0");

/** The fields of the community's "Add a trivia note" form, filled in from a note (see contributeUrl). */
/** SPEC 2: the IMDb id, else tmdb-{id}, else (a show) tvdb-{id}; the form's ID field takes any of them. */
function titleKey(title) {
  const ids = (title && typeof title.ids === "object" && title.ids) || {};
  if (ids.imdb) return String(ids.imdb);
  if (ids.tmdb) return `tmdb-${ids.tmdb}`;
  return ids.tvdb && title.episode ? `tvdb-${ids.tvdb}` : "";
}

export function contributeParams(note, title) {
  const ms = note.start_ms, src = obj((Array.isArray(note.sources) ? note.sources : [])[0]);
  const whole = v => Number.isInteger(v) && v >= 0;
  const ep = whole(obj(title.episode).season) && whole(obj(title.episode).episode) ? title.episode : null; // a damaged title: no episode
  return [
    ["template", "note.yml"], ["labels", "note"], ["title", "Note: " + Array.from(note.text).slice(0, 60).join("")],
    ["imdb", titleKey(title)], ["film", str(title.title, "")],
    ["episode", ep ? `S${pad2(ep.season)}E${pad2(ep.episode)}` : ""],
    ["time", `${Math.floor(ms / 3600000)}:${pad2(Math.floor(ms / 60000) % 60)}:${pad2(Math.floor(ms / 1000) % 60)}`],
    ["line", obj(note.anchor).text || ""], ["text", note.text],
    ["source", src.name || ""], ["url", src.url || ""], ["quote", src.quote || ""],
    ["category", str(note.category, "other")], ["lang", str(note.lang, "") || str(title.language, "en")],
    ["origin", note.origin === "ai" ? AI_ORIGIN_ANSWER : "Me"],
    ...(note.spoiler === true ? [["spoiler", SPOILER_ANSWER]] : []),
  ];
}

/** A link that opens the community's "Add a trivia note" form already filled in with this note, its moment and
 *  its proof. Submitting it makes the pull request; nobody needs git. Show it as a button, or a QR code on a TV. */
export function contributeUrl(note, title, { repo = COMMUNITY_REPO } = {}) {
  return `https://github.com/${repo}/issues/new?${new URLSearchParams(contributeParams(note, title))}`;
}

/** The title, its official master and every note; null if nobody has written notes for it yet.
 *  `extra`: more note repositories ("owner/name" or a files URL), read after `base` and merged with it. Pass `cues`
 *  (this copy's dialogue, from parseSrt) so notes timed on a different copy can be fitted and added. */
export async function fetchBundle(imdb, { season, episode, base = DIST, source = "community", server, extra, cues, fetch } = {}) {
  const path = titlePath(imdb, { season, episode });
  return fromSource(source, server, `${path}/bundle`, () => community(path, "bundle.json", base, extra, cues, null, fetch), fetch);
}

/** A ready-to-play track: one GET, nothing to compute (with `extra` repositories, built here from them all).
 *  `categories` (e.g. ["goofs"]) and `spoilers: false` pick as compileTrack does; from the community that reads the
 *  title's bundle and picks here, because the ready-made files hold every kind of note.
 *  Pass `cues` (this copy's dialogue, from parseSrt) to get it already fitted to this copy, from any source: the
 *  same as calling sync on the result. Call sync yourself instead when you want its stats. */
export async function fetchTrack(imdb, { season, episode, set = "official", level = "medium", lang = "en", categories = [], spoilers = true, base = DIST, source = "community", server, extra, cues, edition, durationMs, fetch } = {}) {
  const path = titlePath(imdb, { season, episode });
  categories = [...(categories || [])];
  expandCategories(categories);  // an unknown name is an error here, whatever the source (SPEC 3.3)
  const pick = { set, level, lang };
  if (categories.length || spoilers === false) Object.assign(pick, { categories, spoilers: spoilers !== false });
  const track = await fromSource(source, server, `${path}?set=${set}&level=${level}&lang=${lang}${pickQuery(categories, spoilers !== false)}`,
    () => community(path, `${set}-${level}.${lang}.json`, base, extra, cues, pick, fetch), fetch);
  if (track !== null && cues && cues.length) return sync(track, cues).track;
  if (track !== null && (edition || durationMs)) return toCut(track, { edition, durationMs }).track;
  return track;
}

// ------------------------------------------------------------ picking notes

export function noteText(note, lang) {
  const own = str(note.lang, "en");
  if (own === lang) return { text: note.text, origin: str(note.origin, "ai"), reviewed: note.reviewed === true };
  const tr = Object.hasOwn(translationsOf(note), lang) ? translationsOf(note)[lang] : undefined;
  if (tr && typeof tr === "object" && !Array.isArray(tr) && typeof tr.text === "string" && tr.text) {
    return { text: tr.text, origin: str(tr.origin, "ai"), reviewed: tr.reviewed === true, translated_from: own };
  }
  return null;
}

export function ranked(bundle, set) {
  const byId = new Map();
  for (const n of Array.isArray(bundle.notes) ? bundle.notes : []) if (usable(n) && !byId.has(n.id)) byId.set(n.id, n);
  const official = [], listed = new Set();
  for (const id of Array.isArray(bundle.official) ? bundle.official : []) {
    if (typeof id === "string" && byId.has(id) && !listed.has(id)) { official.push(byId.get(id)); listed.add(id); }
  }
  if (set === "official") return official;
  const seen = new Set(official.map(n => n.id));
  const key = n => [n.reviewed === true ? 0 : 1, n.origin === "human" ? 0 : 1, n.start_ms];
  const rest = [...byId.values()].filter(n => !seen.has(n.id)).sort((a, b) => {
    const ka = key(a), kb = key(b);
    for (let i = 0; i < ka.length; i++) if (ka[i] !== kb[i]) return ka[i] - kb[i];
    return cmpStr(a.id, b.id);
  });
  return official.concat(rest);
}

/** Pick the notes for one set, level and language, optionally only some categories or groups (e.g. ["goofs"]).
 *  Returns a ready-to-play track (factrack/0.2). */
export function compileTrack(bundle, { set = "official", level = "medium", lang = "en", categories, spoilers = true } = {}) {
  if (!SETS.includes(set)) throw new Error(`set must be one of ${SETS}`);
  if (!Object.hasOwn(LEVELS, level)) throw new Error(`level must be one of ${Object.keys(LEVELS)}`);
  const wanted = categories && categories.length ? expandCategories(categories) : null;
  // Nobody has checked and ranked this title's notes yet: show them all rather than none.
  if (set === "official" && !ranked(bundle, "official").length) set = "all";
  const gap = LEVELS[level];
  const chosen = [];
  for (const note of ranked(bundle, set)) {
    if (wanted && !wanted.includes(str(note.category, "other"))) continue;
    if (!spoilers && note.spoiler === true) continue;  // it gives away something that happens later
    const words = noteText(note, lang);
    if (!words) continue;
    const s = note.start_ms, e = s + note.duration_ms;
    if (chosen.some(c => Math.abs(s - c.start_ms) < gap || (s < c.start_ms + c.duration_ms && c.start_ms < e))) continue;
    const out = {};
    for (const [k, v] of Object.entries(note)) if (!["lang", "translations", "author", "format"].includes(k)) out[k] = v;
    chosen.push(Object.assign(out, words));
  }
  chosen.sort((a, b) => a.start_ms - b.start_ms || cmpStr(a.id, b.id));
  const track = { format: "factrack/0.2" };
  for (const k of TITLE_FIELDS) if (k in bundle) track[k] = bundle[k];
  const selection = { set, level };
  if (wanted) selection.categories = wanted;
  if (!spoilers) selection.spoilers = false;
  return Object.assign(track, { language: lang, selection, notes: chosen });
}

export function languages(bundle) {
  const langs = new Set();
  for (const n of Array.isArray(bundle.notes) ? bundle.notes : []) {
    if (!usable(n)) continue;
    langs.add(str(n.lang, "en"));
    for (const [k, v] of Object.entries(translationsOf(n))) {
      if (v && typeof v === "object" && !Array.isArray(v) && typeof v.text === "string" && v.text) langs.add(k);
    }
  }
  return [...langs].sort(cmpStr);
}

/** Notes on screen at `ms` (zero or one in a compiled track). A title nobody has written notes for (null) has
 *  none, so a player can call this on every tick without checking first. */
export function notesAt(track, ms) {
  if (!track || !Array.isArray(track.notes) || typeof ms !== "number" || Number.isNaN(ms)) return [];
  return track.notes.filter(n => usable(n) && n.start_ms <= ms && ms < n.start_ms + n.duration_ms);
}

// ------------------------------------------------------------ matching dialogue lines

const FOLD_FROM = "ςàáâãäåçèéêëìíîïñòóôõöùúûüýÿāăąćĉċčďēĕėęěĝğġģĥĩīĭįĵķĺļľŀńņňŉōŏőŕŗřśŝşšţťũūŭůűųŵŷźżžſơưǎǐǒǔǖǘǚǜǟǡǧǩǫǭǰǵǹǻȁȃȅȇȉȋȍȏȑȓȕȗșțȟȧȩȫȭȯȱȳ";
const FOLD_TO = "σaaaaaaceeeeiiiinooooouuuuyyaaaccccdeeeeegggghiiiijkllllnnnnooorrrssssttuuuuuuwyzzzsouaiouuuuuaagkoojgnaaaeeiioorruusthaeooooy";
const FOLD = new Map([...FOLD_FROM].map((c, i) => [c, FOLD_TO[i]]));
const ALNUM = /[\p{L}\p{N}]/u;

/** Words of a line for matching: lowercase, accents folded, anything but letters and digits is a space. */
// Chinese and Japanese write without spaces, so each of their characters counts as a word when matching lines, may
// start a new subtitle line, and takes two columns of width (SPEC 2, "Wide scripts").
const WIDE = [[0x2E80, 0x2FFF], [0x3001, 0x303F], [0x3040, 0x31FF], [0x3400, 0x4DBF], [0x4E00, 0x9FFF],
  [0xF900, 0xFAFF], [0xFE30, 0xFE4F], [0xFF00, 0xFFEF], [0x20000, 0x3FFFF]];
export function isWide(ch) {
  const o = ch.codePointAt(0);
  return WIDE.some(([a, b]) => a <= o && o <= b);
}

export function normalize(text) {
  let s = "";
  for (const ch of text.toLowerCase()) {
    const c = FOLD.get(ch) || ch;
    s += ALNUM.test(c) ? (isWide(c) ? ` ${c} ` : c) : " ";
  }
  return s.split(/\s+/).filter(Boolean);
}

/** Do two subtitle lines say the same thing? Tolerates splits, small rewordings and punctuation. */
export function similar(a, b) {
  const wa = normalize(a), wb = normalize(b);
  if (!wa.length || !wb.length) return false;
  if (wa.join(" ") === wb.join(" ")) return true;
  const [short, long] = wa.length <= wb.length ? [wa, wb] : [wb, wa];
  if (short.length < 3) return false;
  if ((" " + long.join(" ") + " ").includes(" " + short.join(" ") + " ")) return true;
  const pool = new Map();
  for (const w of long) pool.set(w, (pool.get(w) || 0) + 1);
  let common = 0;
  for (const w of short) if (pool.get(w)) { pool.set(w, pool.get(w) - 1); common++; }
  if (short.length >= 4 && common * 10 >= 9 * short.length) return true;
  return common * 2 * 10 >= 8 * (short.length + long.length);
}

// ------------------------------------------------------------ fitting to a copy

const ANYWHERE_MIN_WORDS = 3;  // a line looked for in the whole copy needs this many words
const AGREE_MS = 1500, WINDOW_MS = 15 * 60000, JOIN_GAP_MS = 1500, WRONG_LINE_MS = 10000;
const WRONG_RATIO = 4;     // a match this many times further from both neighbours than they are from each other is wrong
const NEAR_MIN_WORDS = 2;  // a one-word near line ("No!") is said all through a film: never tried
export const SPEEDS = [1.0, 24000 / 25025, 25025 / 24000];

function candidates(cues) {
  const singles = cues.map(c => [c.start_ms, c.text]);
  const pairs = [];
  for (let i = 0; i + 1 < cues.length; i++) {
    if (cues[i + 1].start_ms - cues[i].end_ms <= JOIN_GAP_MS) pairs.push([cues[i].start_ms, cues[i].text + " " + cues[i + 1].text]);
  }
  return [singles, pairs];
}

// Where this copy says `text` within 15 minutes of `expected` (anywhere when null): [start] for exactly one place,
// null for several (a repeated line like "Zihuatanejo." can't pin a moment), [] for none. Single cues first, then
// joined pairs.
function match(text, expected, groups) {
  for (const group of groups) {
    const hits = new Set();
    for (const [start, line] of group) {
      if ((expected === null || Math.abs(start - expected) <= WINDOW_MS) && similar(text, line)) hits.add(start);
    }
    if (hits.size === 1) return [...hits];  // found once: a match
    if (hits.size) return null;             // found several times: ambiguous
  }
  return [];                                // not found at all
}

function anchors(note) {
  // Read tolerantly (SPEC 11.1): an anchor that isn't an object, a line whose text isn't a string or whose time
  // isn't a whole number from 0 up, is simply not a line to look for.
  const a = obj(note.anchor);
  const out = [[typeof a.text === "string" ? a.text : "", isInt(a.cue_start_ms, 0) ? a.cue_start_ms : note.start_ms]];
  for (const x of Array.isArray(a.near) ? a.near : []) {
    if (x && typeof x === "object" && typeof x.text === "string" && isInt(x.cue_start_ms, 0)
      && normalize(x.text).length >= NEAR_MIN_WORDS) out.push([x.text, x.cue_start_ms]);
  }
  return out.filter(([t]) => t);
}

/**
 * Fit a compiled track to this copy using its own dialogue subtitles (from parseSrt).
 * Returns { track, stats }. Notes whose scene may be missing from this copy are hidden, never shown on the
 * wrong scene. The input is not modified.
 */
const cueOk = c => !!c && typeof c === "object" && typeof c.text === "string" && isInt(c.start_ms, 0) && isInt(c.end_ms, 0);

export function sync(track, cues) {
  const out = clone(track);
  const notes = (Array.isArray(out.notes) ? out.notes : []).filter(usable).sort((a, b) => a.start_ms - b.start_ms || cmpStr(a.id, b.id));
  cues = (Array.isArray(cues) ? cues : []).filter(cueOk);  // null, or cues that aren't cues, fit nothing
  const groups = candidates(cues);
  const found = new Map();
  const absent = new Set();  // notes with near lines, none of which this copy has: their scene was cut
  const byNear = new Set();  // notes matched by one of their near lines rather than their anchor
  let last = 0;  // the latest match's offset (copy time minus reference time), in note order
  notes.forEach((n, i) => {
    const lines = anchors(n);  // the anchor line, then the lines around it
    const hasAnchor = typeof obj(n.anchor).text === "string" && obj(n.anchor).text !== "";
    // Look where the reference has each line; if none is there, where the copy has been running so far; then
    // anywhere in the copy, for lines of 3 words or more. A copy that has lost more than the search window (a
    // theatrical cut of a long director's cut) still finds its lines.
    let none = 0;
    for (const shift of last ? [0, last, null] : [0, null]) {
      none = 0;
      for (let j = 0; j < lines.length; j++) {
        const [text, refMs] = lines[j];
        if (shift === null && normalize(text).length < ANYWHERE_MIN_WORDS) { none++; continue; }
        const at = match(text, shift === null ? null : refMs + shift, groups);
        if (at && at.length) {
          found.set(i, [refMs, at[0]]);
          last = at[0] - refMs;
          if (j > 0 || !hasAnchor) byNear.add(i);
          break;
        }
        if (at) none++;
      }
      if (found.has(i) || none !== lines.length) break;
    }
    if (lines.length > 1 && !found.has(i) && none === lines.length) absent.add(i);
  });
  const idx = [...found.keys()].sort((a, b) => a - b);
  let speed = 1.0;
  if (idx.length) {
    let bestKey = null;
    SPEEDS.forEach((sp, k) => {
      const offs = idx.map(i => found.get(i)[1] - Math.trunc(found.get(i)[0] * sp));
      let jumps = 0;
      for (let j = 0; j + 1 < offs.length; j++) if (Math.abs(offs[j] - offs[j + 1]) > AGREE_MS) jumps++;
      const key = [jumps, Math.max(...offs) - Math.min(...offs), k];
      if (!bestKey || key[0] < bestKey[0] || (key[0] === bestKey[0] && (key[1] < bestKey[1] || (key[1] === bestKey[1] && key[2] < bestKey[2])))) {
        bestKey = key; speed = sp;
      }
    });
  } else {
    let ref = obj(track.reference).runtime_ms || track.reference_runtime_ms;
    if (typeof ref !== "number") ref = null;  // a runtime that isn't a number says nothing about the speed
    const ratio = ref && cues.length ? cues[cues.length - 1].end_ms / ref : 1.0;
    speed = SPEEDS.find(sp => Math.abs(ratio - sp) <= 0.01) ?? 1.0;
  }
  const all = new Map(idx.map(i => [i, found.get(i)[1] - Math.trunc(found.get(i)[0] * speed)]));
  // A match far from both neighbours, while they (nearly) agree with each other, found the wrong copy of a line:
  // drop it, and the note borrows its neighbours' shift instead. Releases drift, so the neighbours may be a couple
  // of seconds apart: the match is wrong when it is further from both than WRONG_LINE_MS and than WRONG_RATIO
  // times their gap. The first and last matches are checked against the two next to them when a near line found
  // them; an anchor found there is kept (the copy may add or cut a scene right after it).
  const triples = [];
  for (let k = 1; k + 1 < idx.length; k++) triples.push([idx[k - 1], idx[k], idx[k + 1]]);
  if (idx.length >= 3) {
    const n = idx.length;
    if (byNear.has(idx[0])) triples.push([idx[1], idx[0], idx[2]]);
    if (byNear.has(idx[n - 1])) triples.push([idx[n - 3], idx[n - 1], idx[n - 2]]);
  }
  const wrong = new Set();
  for (const [pi, oi, qi] of triples) {
    const p = all.get(pi), o = all.get(oi), q = all.get(qi);
    const gap = Math.max(WRONG_LINE_MS, WRONG_RATIO * Math.abs(p - q));
    if (Math.abs(o - p) > gap && Math.abs(o - q) > gap) wrong.add(oi);
  }
  const offsets = new Map([...all].filter(([i]) => !wrong.has(i)));
  const vals = [...offsets.values()];
  const uniform = vals.length > 0 && Math.max(...vals) - Math.min(...vals) <= AGREE_MS;
  const kept = [], hidden = [];
  notes.forEach((n, i) => {
    let shift, method;
    if (offsets.has(i)) { shift = offsets.get(i); method = "anchor"; }
    else if (offsets.size && absent.has(i)) { hidden.push(n.id); return; }  // the scenes around it, not a word of it
    else if (offsets.size) {
      const keys = [...offsets.keys()];
      const before = keys.filter(j => j < i).pop();
      const after = keys.find(j => j > i);
      const sides = [before, after].filter(j => j !== undefined).map(j => offsets.get(j));
      if (sides.length === 2 && Math.abs(sides[0] - sides[1]) <= AGREE_MS) shift = Math.floor((sides[0] + sides[1]) / 2);
      else if (sides.length === 1 && uniform) shift = sides[0];
      else { hidden.push(n.id); return; }
      method = "neighbour";
    } else { shift = 0; method = "scaled"; }
    n.start_ms = Math.max(0, Math.trunc(n.start_ms * speed) + shift);
    n.sync = { method };
    kept.push(n);
  });
  out.notes = kept;
  if (cues.length) {
    out.reference = Object.assign({}, obj(out.reference), { runtime_ms: cues[cues.length - 1].end_ms });
    delete out.editions;  // its maps start from the reference's clock, which these times no longer are on
  }
  const stats = { notes: kept.length, anchored: offsets.size, hidden, speed: Math.round(speed * 10000) / 10000 };
  return { track: out, stats };
}

// ------------------------------------------------------------ other cuts, without dialogue (SPEC 6.7)

export const CUT_SLACK_BEFORE_MS = 900000;  // a copy runs up to 15 minutes past its last line (end credits)
export const CUT_SLACK_AFTER_MS = 60000;    // and never ends much before it
const CUT_FILLER = new Set(["cut", "edition", "version", "the", "s"]);

/** The words that name a cut: "Director's Cut", "Directors cut" and "director" all give {"director"}. */
export function cutKey(name) {
  const out = new Set();
  if (typeof name !== "string") return out;
  for (let w of normalize(name)) {
    if ([...w].length > 3 && w.endsWith("s")) w = w.slice(0, -1);
    if (!CUT_FILLER.has(w)) out.add(w);
  }
  return out;
}

const subset = (a, b) => [...a].every(x => b.has(x));

function cutMapOk(m) {
  if (!Array.isArray(m) || !m.length) return false;
  let end = 0;
  for (const r of m) {
    if (!Array.isArray(r) || r.length !== 3 || !isInt(r[0], 0) || !isInt(r[1], 0) || !isInt(r[2], -(2 ** 53))) return false;
    const [a, b, s] = r;
    if (a < end || b <= a || a + s < 0) return false;
    end = b;
  }
  return true;
}

/** The cuts a track's notes can be moved to without dialogue: the reference first (map null), then each
 *  well-formed entry of `editions` (SPEC 3.1), as {edition, runtime_ms, map}. */
export function cuts(track) {
  const ref = obj(obj(track).reference);
  const out = [{ edition: typeof ref.edition === "string" ? ref.edition : null,
    runtime_ms: isInt(ref.runtime_ms, 1) ? ref.runtime_ms : null, map: null }];
  for (const e of Array.isArray(obj(track).editions) ? track.editions : []) {
    if (e && typeof e === "object" && !Array.isArray(e) && typeof e.edition === "string" && e.edition !== ""
      && isInt(e.runtime_ms, 1) && cutMapOk(e.map)) out.push({ edition: e.edition, runtime_ms: e.runtime_ms, map: e.map });
  }
  return out;
}

/** Which cut a copy is (SPEC 6.7), from its edition name (e.g. Plex's "Director's Cut") or else its running time,
 *  or null when neither tells it apart. */
export function pickCut(track, { edition, durationMs } = {}) {
  const found = cuts(track);
  const key = cutKey(edition);
  if (key.size) {
    const hits = found.filter(c => { const k = cutKey(c.edition); return k.size && (subset(k, key) || subset(key, k)); });
    if (hits.length === 1) return hits[0];
  }
  if (isInt(durationMs, 1)) {
    const hits = found.filter(c => c.runtime_ms !== null && durationMs - CUT_SLACK_BEFORE_MS <= c.runtime_ms
      && c.runtime_ms <= durationMs + CUT_SLACK_AFTER_MS);
    if (hits.length === 1) return hits[0];
  }
  return null;
}

/** Move a track to the cut being played when there's no dialogue to fit with (SPEC 6.7). Returns { track, stats }:
 *  stats is SPEC 6.4's report plus `edition`, the cut's name (null when no other cut was chosen, and the track is
 *  returned as it is). Notes in scenes that cut doesn't have are hidden. */
export function toCut(track, { edition, durationMs } = {}) {
  const out = clone(track);
  const cut = pickCut(track, { edition, durationMs });
  if (!cut || !cut.map) {
    const n = (Array.isArray(out.notes) ? out.notes : []).filter(usable).length;
    return { track: out, stats: { notes: n, anchored: 0, hidden: [], speed: 1, edition: cut ? cut.edition : null } };
  }
  const notes = (Array.isArray(out.notes) ? out.notes : []).filter(usable).sort((a, b) => a.start_ms - b.start_ms || cmpStr(a.id, b.id));
  const kept = [], hidden = [];
  for (const n of notes) {
    const r = cut.map.find(([a, b]) => a <= n.start_ms && n.start_ms < b);
    if (!r) { hidden.push(n.id); continue; }
    n.start_ms += r[2];
    n.sync = { method: "edition" };
    kept.push(n);
  }
  kept.sort((a, b) => a.start_ms - b.start_ms || cmpStr(a.id, b.id));
  out.notes = kept;
  out.reference = { runtime_ms: cut.runtime_ms, edition: cut.edition };
  delete out.editions;
  return { track: out, stats: { notes: kept.length, anchored: 0, hidden, speed: 1, edition: cut.edition } };
}

// ------------------------------------------------------------ subtitles in and out

const TIME = /(?:(\d+):)?(\d{2}):(\d{2})[,.](\d{1,3})/;  // WebVTT may leave out the hours
const ENTITY = /&(amp|lt|gt|quot|apos|nbsp|lrm|rlm);|&#([0-9]+);|&#[xX]([0-9a-fA-F]+);/g;
const NAMED = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0", lrm: "\u200e", rlm: "\u200f" };
const entity = (m, name, dec, hex) => {
  if (name) return NAMED[name];
  const cp = dec ? parseInt(dec, 10) : parseInt(hex, 16);
  return cp > 0 && cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF) ? String.fromCodePoint(cp) : m;
};
const TAGS = /<[^>]+>|\{\\[^}]*\}/g;

const runtimeOf = b => obj(obj(b).reference).runtime_ms ?? null;  // absent and null are the same: no runtime

/** Source "both": your own bundle (a factrack-server's) plus the community notes it doesn't have. Your notes and
 *  ranking win. Community notes timed on a different copy are fitted to yours with your copy's dialogue (`cues`);
 *  without `cues` none of those are added, because their times would be wrong. */
export function mergeBundles(own, community, cues) {
  if (own == null || community == null) return own != null ? clone(own) : community != null ? clone(community) : null;
  const out = clone(own);
  const have = new Set((Array.isArray(out.notes) ? out.notes : []).filter(usable).map(n => n.id));
  let extra = [];
  for (const n of Array.isArray(community.notes) ? community.notes : []) {
    if (usable(n) && !have.has(n.id) && !extra.some(e => e.id === n.id)) extra.push(clone(n));
  }
  if (extra.length && runtimeOf(own) !== runtimeOf(community)) {
    if (!cues || !cues.length) extra = [];
    else {
      const before = Object.fromEntries(extra.map(n => [n.id, n.start_ms]));
      const fitted = sync({ ...community, notes: extra }, cues).track;
      extra = fitted.notes.map(n => {
        delete n.sync;
        const moved = n.start_ms - before[n.id];
        const a = n.anchor && typeof n.anchor === "object" && !Array.isArray(n.anchor) ? n.anchor : {};
        for (const line of [a, ...(Array.isArray(a.near) ? a.near : [])]) {
          if (line && typeof line === "object" && Number.isInteger(line.cue_start_ms)) line.cue_start_ms = Math.max(0, line.cue_start_ms + moved);
        }
        return n;
      });
    }
  }
  out.notes = (Array.isArray(out.notes) ? out.notes : []).concat(extra);
  const ids = new Set(out.notes.filter(usable).map(n => n.id));
  const official = [];
  for (const list of [out.official, community.official]) {
    for (const i of Array.isArray(list) ? list : []) if (typeof i === "string" && ids.has(i) && !official.includes(i)) official.push(i);
  }
  out.official = official;
  return out;
}

/** Several note repositories' bundles for one title, in the viewer's order, merged into one (see SPEC.md). */
export function mergeAll(bundles, cues) {
  bundles = bundles.filter(b => b);
  if (!bundles.length) return null;
  cues = (Array.isArray(cues) ? cues : []).filter(cueOk);
  if (bundles.every(b => runtimeOf(b) === runtimeOf(bundles[0])) || !cues.length) {
    let merged = clone(bundles[0]);
    for (const b of bundles.slice(1)) merged = mergeBundles(merged, b, cues);
    return merged;
  }
  let merged = {};
  for (const [k, v] of Object.entries(bundles[0])) if (!["notes", "official", "rejected", "editions"].includes(k)) merged[k] = clone(v);
  Object.assign(merged, { notes: [], official: [], reference: { ...obj(bundles[0].reference), runtime_ms: cues[cues.length - 1].end_ms } });
  for (const b of bundles) merged = mergeBundles(merged, b, cues);
  return merged.notes.length ? merged : clone(bundles[0]);
}

/** The MPEG-TS time (90 kHz) of the copy's start in HLS streams, Plex's included. */
export const TS_ZERO = 900000;

/** SPEC 6.1: the shift an HLS WebVTT segment's X-TIMESTAMP-MAP header gives its cue times. */
function tsShift(header, tsZero) {
  for (const ln of header.split(/\r?\n/)) {
    const m = ln.trim().match(/^X-TIMESTAMP-MAP=(.*)$/);
    if (!m) continue;
    let local = null, mpegts = null;
    for (const part of m[1].split(",")) {
      const c = part.indexOf(":");
      const k = (c < 0 ? part : part.slice(0, c)).trim(), v = c < 0 ? "" : part.slice(c + 1).trim();
      const t = k === "LOCAL" ? v.match(new RegExp(`^${TIME.source}$`)) : null;
      if (t) local = ((+(t[1] || 0) * 60 + +t[2]) * 60 + +t[3]) * 1000 + +t[4].padEnd(3, "0");
      else if (k === "MPEGTS" && /^\d+$/.test(v)) mpegts = Number(v);
    }
    if (local !== null && mpegts !== null) return Math.floor((mpegts - tsZero) / 90) - local;
  }
  return 0;
}

/** A copy's dialogue subtitles, SubRip or WebVTT, as [{start_ms, end_ms, text, lines}], tags removed.
 *  An HLS WebVTT segment's X-TIMESTAMP-MAP header is applied, taking `tsZero` as the MPEG-TS time of the copy's
 *  start (SPEC 6.1). */
const isTiming = l => {
  const i = l.indexOf("-->");
  return i >= 0 && TIME.test(l.slice(0, i)) && TIME.test(l.slice(i + 3));
};

/** Each block's non-empty lines; a block holding a second timing line (a file missing the blank line between two
 *  cues) is cut there, and a cue number on the line before it goes with the new cue (SPEC 6.1). */
function pieces(blocks) {
  const out = [];
  for (const block of blocks) {
    let cur = [], seen = false;
    for (const l of block.split(/\r?\n/)) {
      if (!l.trim()) continue;
      if (seen && isTiming(l)) {
        const next = cur.length > 1 && /^\d+$/.test(cur[cur.length - 1].trim()) ? [cur.pop()] : [];
        out.push(cur);
        cur = next;
      }
      seen = seen || isTiming(l);
      cur.push(l);
    }
    out.push(cur);
  }
  return out;
}

export function parseSrt(text, { tsZero = TS_ZERO } = {}) {
  const cues = [];
  if (typeof text !== "string") return cues;
  text = text.replace(/^﻿/, "");
  const vtt = text.startsWith("WEBVTT");
  const blocks = text.trim().split(/\r?\n\s*\r?\n/);
  const shift = vtt ? tsShift(blocks[0], tsZero) : 0;
  for (const lines of pieces(blocks)) {
    const t = lines.findIndex(l => l.includes("-->"));
    if (t < 0) continue;
    const i = lines[t].indexOf("-->");
    const times = [lines[t].slice(0, i), lines[t].slice(i + 3)].map(x => x.match(TIME));
    if (!times[0] || !times[1]) continue;
    const [start, end] = times.map(m => ((+(m[1] || 0) * 60 + +m[2]) * 60 + +m[3]) * 1000 + +m[4].padEnd(3, "0"));
    const body = lines.slice(t + 1).map(l => { l = l.replace(TAGS, ""); return (vtt ? l.replace(ENTITY, entity) : l).trim(); }).filter(Boolean);
    if (body.length) cues.push({ start_ms: Math.max(0, start + shift), end_ms: Math.max(0, end + shift), text: body.join(" "), lines: body });
  }
  return cues;
}

export const DEFAULT_PREFIX = "ⓘ ";
// SPEC 5: an AI-written note no person has checked carries this label wherever it's shown, and the warning near its
// proof. Apps may translate both for the viewer's language. Reviewed notes and notes people wrote never carry them.
export const UNCHECKED_LABEL = "AI, not checked";
export const UNCHECKED_WARNING = "Written by AI and not yet checked by a person, so it may not be accurate. Check its proof.";

/** SPEC 5: written by AI (origin "ai", or absent) and not reviewed (anything but the JSON value true). */
export function unchecked(note) {
  const origin = note && typeof note.origin === "string" ? note.origin : "ai";
  return origin !== "human" && !(note && note.reviewed === true);
}
const LINE_WIDTH = 42, LINES_PER_PAGE = 2;
const cps = s => [...s].length; // count code points, like Python

export function fmt(ms) {
  ms = Math.max(0, Math.trunc(ms));
  const p = (n, w) => String(n).padStart(w, "0");
  return `${p(Math.floor(ms / 3600000), 2)}:${p(Math.floor(ms / 60000) % 60, 2)}:${p(Math.floor(ms / 1000) % 60, 2)},${p(ms % 1000, 3)}`;
}

const clean = t => t.replace(/\s+/g, " ").trim();
// Characters subtitle players read as markup are shown as lookalikes, so a note can never restyle the subtitles.
const PLAIN = { "<": "\u2039", ">": "\u203a", "{": "(", "}": ")" };
const plain = t => t.replace(/[<>{}]/g, c => PLAIN[c]);

// A line may not start with closing punctuation, or end with opening punctuation (kinsoku shori).
const NO_START = new Set(Array.from("、。，．・：；？！ー）」』】〕〉》〙〗｝］〟’”ゝゞヽヾぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ"));
const NO_END = new Set(Array.from("（「『【〔〈《〘〖｛［〝‘“"));

/** How wide a line is: wide (Chinese and Japanese) characters count two, everything else one. */
export function columns(text) {
  let n = 0;
  for (const c of text) n += isWide(c) ? 2 : 1;
  return n;
}

function units(text) {
  const out = [];
  for (const word of text.split(" ")) {
    let piece = "", sep = " ", prev = "";
    for (const ch of word) {
      if (piece && (isWide(ch) || isWide(prev)) && !NO_START.has(ch) && !NO_END.has(prev)) {
        out.push([sep, piece]); piece = ""; sep = "";
      }
      piece += ch; prev = ch;
    }
    out.push([sep, piece]);
  }
  return out;
}

export function wrap(text, width = LINE_WIDTH) {
  const lines = [];
  let line = "";
  for (const [sep, piece] of units(text)) {
    if (!line) line = piece;
    else if (columns(line) + columns(sep) + columns(piece) <= width) line += sep + piece;
    else { lines.push(line); line = piece; }
  }
  if (line) lines.push(line);
  return lines;
}

export function pages(text) {
  const lines = wrap(text);
  if (lines.length <= 1) return [lines.length ? lines : [""]];
  const target = 2 * Math.ceil(lines.length / LINES_PER_PAGE);
  let best = lines;
  for (let w = LINE_WIDTH; w > 0; w--) {
    const cand = wrap(text, w);
    if (cand.length === target) { best = cand; break; }
    if (cand.length > target) break;
  }
  const out = [];
  for (let i = 0; i < best.length; i += LINES_PER_PAGE) out.push(best.slice(i, i + LINES_PER_PAGE));
  return out;
}

function splitDuration(start, duration, pageList) {
  const sizes = pageList.map(p => p.reduce((n, l) => n + cps(l), 0));
  const total = sizes.reduce((a, b) => a + b, 0) || 1;
  const spans = [];
  let acc = 0;
  sizes.forEach((size, i) => {
    const s = start + Math.floor((duration * acc) / total);
    acc += size;
    const e = i === sizes.length - 1 ? start + duration : start + Math.floor((duration * acc) / total);
    spans.push([s, e]);
  });
  return spans;
}

function notePages(track, prefix, label = UNCHECKED_LABEL) {
  const out = [];
  const notes = ((track && Array.isArray(track.notes) && track.notes) || []).filter(usable).sort((a, b) => a.start_ms - b.start_ms || cmpStr(a.id, b.id));
  for (const note of notes) {
    const body = plain(clean(note.text));
    let text = prefix.trim() ? clean(prefix + body) : body;
    if (unchecked(note) && label.trim()) text = clean(text + " (" + plain(clean(label)) + ")"); // SPEC 8.1 step 2
    const pl = pages(text);
    splitDuration(note.start_ms, note.duration_ms, pl).forEach(([s, e], i) => out.push([s, e, pl[i]]));
  }
  return out;
}

/** The track as an .srt file, exactly per the spec. */
export function toSrt(track, { prefix = DEFAULT_PREFIX, top = false, uncheckedLabel = UNCHECKED_LABEL } = {}) {
  return notePages(track, prefix, uncheckedLabel)
    .map(([s, e, page], i) => `${i + 1}\n${fmt(s)} --> ${fmt(e)}\n${top ? "{\\an8}" : ""}${page.join("\n")}\n`)
    .join("\n");
}

export const parseVtt = parseSrt;
const fmtVtt = ms => fmt(ms).replace(",", ".");

/** The track as a WebVTT file (SPEC 8.4): the same cues as toSrt. */
export function toVtt(track, { prefix = DEFAULT_PREFIX, top = false, uncheckedLabel = UNCHECKED_LABEL } = {}) {
  return ["WEBVTT\n"].concat(notePages(track, prefix, uncheckedLabel)
    .map(([s, e, page], i) => `${i + 1}\n${fmtVtt(s)} --> ${fmtVtt(e)}${top ? " line:0" : ""}\n${page.map(l => l.replace(/&/g, "&amp;")).join("\n")}\n`))
    .join("\n");
}

/** One track with the copy's dialogue (from parseSrt) and the trivia together, never overlapping. */
export function toCombinedSrt(track, dialogue, { prefix = DEFAULT_PREFIX, italic = true, uncheckedLabel = UNCHECKED_LABEL } = {}) {
  const events = notePages(track, prefix, uncheckedLabel).map(([s, e, lines]) => [s, e, "t", lines]);
  for (const c of dialogue) if (c.end_ms > c.start_ms) events.push([c.start_ms, c.end_ms, "d", c.lines && c.lines.length ? c.lines : [c.text]]);
  const cuts = [...new Set(events.flatMap(([s, e]) => [s, e]))].sort((a, b) => a - b);
  const slices = [];
  for (let k = 0; k + 1 < cuts.length; k++) {
    const a = cuts[k], b = cuts[k + 1];
    const active = events.filter(ev => ev[0] <= a && ev[1] >= b);
    if (!active.length) continue;
    let t = active.filter(ev => ev[2] === "t").flatMap(ev => ev[3]);
    const d = active.filter(ev => ev[2] === "d").flatMap(ev => ev[3]);
    if (italic) t = t.map(l => `<i>${l}</i>`);
    const body = t.concat(d).join("\n");
    const last = slices[slices.length - 1];
    if (last && last[1] === a && last[2] === body) last[1] = b;
    else slices.push([a, b, body]);
  }
  return slices.map(([a, b, body], i) => `${i + 1}\n${fmt(a)} --> ${fmt(b)}\n${body}\n`).join("\n");
}

// ------------------------------------------------------------ playback helper

/**
 * Feed it the playback position; it tells you when the note on screen changes.
 *   const timeline = new NoteTimeline(track, note => show(note));   // note is null when nothing is on screen
 *   video.ontimeupdate = () => timeline.update(video.currentTime * 1000);
 */
export class NoteTimeline {
  constructor(track, onChange) { this.track = track; this.onChange = onChange; this.current = null; }
  update(ms) {
    const now = notesAt(this.track, ms)[0] || null;
    if ((now && now.id) !== (this.current && this.current.id)) { this.current = now; this.onChange(now); }
    return now;
  }
}

/** A track fitted to this copy as its dialogue arrives (SPEC 6.5). openSession fetches one for what's playing.
 *  Feed the copy's dialogue whenever you have it, a whole file or one HLS WebVTT segment at a time, with
 *  addSubtitles or addCues; each call fits again on all the dialogue so far. `track` is the track to show now: the
 *  fitted notes up to the end of the dialogue received (later ones wait for theirs), or with no dialogue yet the
 *  track as fetched (`fitted` is false). `stats` is the last fit's report (SPEC 6.4). */
export class Session {
  constructor(track, { tsZero = TS_ZERO, refetch = null, edition = null, durationMs = null } = {}) {
    this.unfitted = track;
    this.edition = edition; this.durationMs = durationMs;  // the copy's cut, used until dialogue arrives
    this.tsZero = tsZero;
    this._refetch = refetch;
    this.cues = [];
    this._seen = new Set();
    this._fit();
  }

  /** SubRip or WebVTT text: a whole file, or one HLS segment (its X-TIMESTAMP-MAP is applied). */
  addSubtitles(text) { return this.addCues(parseSrt(text, { tsZero: this.tsZero })); }

  addCues(cues) {
    for (const c of cues) {  // HLS repeats a cue in every segment it spans
      const k = JSON.stringify([c.start_ms, c.end_ms, c.text]);
      if (!this._seen.has(k)) { this._seen.add(k); this.cues.push(c); }
    }
    this.cues.sort((a, b) => a.start_ms - b.start_ms || a.end_ms - b.end_ms);
    this._fit();
    return this;
  }

  /** Another set, level, language, categories ([] for every kind) or spoilers choice: fetched again, then fitted
   *  on the dialogue so far. Anything left out stays as it was. */
  async change({ set, level, lang, categories, spoilers } = {}) {
    if (!this._refetch) throw new Error("this session wasn't opened with openSession, so it can't fetch another track");
    const pick = {};
    if (set) pick.set = set;
    if (level) pick.level = level;
    if (lang) pick.lang = lang;
    if (categories != null) pick.categories = categories;
    if (spoilers != null) pick.spoilers = spoilers;
    this.unfitted = await this._refetch(pick);
    this._fit();
    return this;
  }

  _fit() {
    if (this.unfitted === null || this.unfitted === undefined || !this.cues.length) {
      let shown = this.unfitted == null ? null : this.unfitted;
      if (shown !== null && (this.edition || this.durationMs)) shown = toCut(shown, { edition: this.edition, durationMs: this.durationMs }).track;
      this.track = shown === null ? null : structuredClone(shown);
      this.fitted = false;
      this.stats = null;
      return;
    }
    const { track, stats } = sync(this.unfitted, this.cues);
    const end = Math.max(...this.cues.map(c => c.end_ms));
    track.notes = track.notes.filter(n => n.start_ms <= end);
    this.track = track; this.fitted = true; this.stats = stats;
  }
}

/** Fetch the track for what's playing (options as for fetchTrack: source, server, set, level, lang, categories,
 *  spoilers, base, extra, fetch, and the copy's edition or durationMs) and return a Session to feed this copy's
 *  dialogue to. */
export async function openSession(imdb, { tsZero = TS_ZERO, edition = null, durationMs = null, ...options } = {}) {
  delete options.cues;
  const refetch = async change => { Object.assign(options, change); return fetchTrack(imdb, options); };
  return new Session(await refetch({}), { tsZero, refetch, edition, durationMs });
}

// ---------- Identifying a video file (SPEC Appendix D) ----------

export const VIDEO_EXTENSIONS = ["3gp", "avi", "divx", "flv", "iso", "m2ts", "m4v", "mkv", "mov", "mp4", "mpeg", "mpg", "mts",
  "ogm", "ogv", "ts", "vob", "webm", "wmv"];
const TAG = /[\[{](imdb|tmdb|tvdb)(?:id)?[-=](tt\d{7,9}|\d{1,12})[\]}]/gi;
const BARE_IMDB = /(?<![a-z0-9])(tt\d{7,9})(?![a-z0-9])/i;
const SXXEXX = /(?<![a-z0-9])s(\d{1,3})[ ._-]?e(\d{1,4})/i;
const NXNN = /(?<![a-z0-9])(\d{1,2})x(\d{2,3})(?![a-z0-9])/i;
const SEASON_DIR = /^(?:(?:season|series|staffel|saison|temporada)[ ._-]*\d{1,4}|specials|s\d{1,3})$/i;
const YEAR = /(?<![0-9])(18[89][0-9]|19[0-9][0-9]|20[0-9][0-9])(?![0-9]|x[0-9])/gi;
const RELEASE = /(?<![a-z0-9])(2160p|1080p|1080i|720p|576p|480p|4k|uhd|bluray|blu-ray|bdrip|brrip|bdremux|web-dl|webdl|webrip|hdtv|dvdrip|dvd|remux|x264|x265|h264|h265|h\.264|h\.265|hevc|avc|hdr|hdr10|dv|proper|repack|extended|unrated|imax)(?![a-z0-9])/i;
const EXT = /\.[a-z0-9]{2,5}$/i;
const NFO_UNIQUE = /<uniqueid\b[^>]*\btype\s*=\s*["'](imdb|tmdb|tvdb)["'][^>]*>\s*([^<\s]+)\s*<\/uniqueid>/gi;
const NFO_ID = /<(imdb|tmdb|tvdb)id>\s*([^<\s]+)\s*</gi;
const NFO_TMDB_URL = /themoviedb\.org\/(?:movie|tv)\/(\d{1,12})/i;
const NFO_NUM = { season: /<season>\s*(\d{1,4})\s*<\/season>/i, episode: /<episode>\s*(\d{1,4})\s*<\/episode>/i };
const EPISODE_NFO = /<episodedetails\b/i;
const ID_OK = { imdb: /^tt\d{7,9}$/, tmdb: /^[1-9]\d{0,11}$/, tvdb: /^[1-9]\d{0,11}$/ };

function addId(ids, kind, value) {
  kind = kind.toLowerCase(); value = value.trim();
  if (kind === "imdb") value = value.toLowerCase();
  if (!(kind in ids) && ID_OK[kind].test(value)) ids[kind] = kind === "imdb" ? value : Number(value);
}

function tagIds(text) {
  const ids = {};
  for (const m of text.matchAll(TAG)) addId(ids, m[1], m[2]);
  if (!("imdb" in ids)) { const m = BARE_IMDB.exec(text); if (m) addId(ids, "imdb", m[1]); }
  return ids;
}

function nfoIds(nfo) {
  const ids = {};
  if (!nfo) return ids;
  for (const m of nfo.matchAll(NFO_UNIQUE)) addId(ids, m[1], m[2]);
  for (const m of nfo.matchAll(NFO_ID)) addId(ids, m[1], m[2]);
  if (!("imdb" in ids)) { const m = BARE_IMDB.exec(nfo); if (m) addId(ids, "imdb", m[1]); }
  if (!("tmdb" in ids)) { const m = NFO_TMDB_URL.exec(nfo); if (m) addId(ids, "tmdb", m[1]); }
  return ids;
}

const cleanName = s => { s = s.replace(TAG, " "); return s.includes(" ") ? s.replaceAll("_", " ") : s.replace(/[._]/g, " "); };
const tidy = s => s.replace(/[ \t]+/g, " ").trim().replace(/^[\s\-\[\](){}.,]+/, "").replace(/[\s\-\[\](){}.,]+$/, "");

function titleYear(name) {
  const s = cleanName(name);
  const years = [...s.matchAll(YEAR)].filter(m => tidy(s.slice(0, m.index)));
  if (years.length) { const m = years[years.length - 1]; return [tidy(s.slice(0, m.index)), Number(m[1])]; }
  const r = RELEASE.exec(s);
  return [tidy(r ? s.slice(0, r.index) : s), null];
}

const hasKeys = o => Object.keys(o).length > 0;

/** What a video file is, from its path (SPEC Appendix D): {kind, key, ids, title, year, season, episode, by}.
 *  nfo: the .nfo beside the video; showNfo: tvshow.nfo in the show's folder. key is null when only a search
 *  by title and year (or the viewer) can tell. */
export function identify(path, { nfo = null, showNfo = null } = {}) {
  const parts = (path || "").split(/[\\/]/).filter(Boolean);
  const stem = (parts.length ? parts[parts.length - 1] : "").replace(EXT, "");
  const folders = parts.slice(0, -1).reverse();
  const m = SXXEXX.exec(stem) || NXNN.exec(stem);
  let season = null, episode = null;
  const epNfo = !!nfo && EPISODE_NFO.test(nfo);
  if (m) { season = Number(m[1]); episode = Number(m[2]); }
  else if (epNfo) {
    const s = NFO_NUM.season.exec(nfo), e = NFO_NUM.episode.exec(nfo);
    season = s ? Number(s[1]) : null; episode = e ? Number(e[1]) : null;
  }
  const inSeason = folders.length > 0 && SEASON_DIR.test(tidy(folders[0]));
  const kind = m || inSeason || epNfo ? "episode" : "movie";
  let ids = {}, by = "name", title, year, key;
  if (kind === "movie") {
    for (const text of [stem, ...folders.slice(0, 1)]) { ids = tagIds(text); if (hasKeys(ids)) break; }
    if (hasKeys(ids)) by = "tag"; else { ids = nfoIds(nfo); by = hasKeys(ids) ? "nfo" : "name"; }
    [title, year] = titleYear(stem);
    if ((year === null || !title) && folders.length) {
      const [ft, fy] = titleYear(folders[0]);
      if (ft && (fy !== null || !title)) { title = ft; year = fy; }
    }
    key = ids.imdb ? `movies/${ids.imdb}` : ids.tmdb ? `movies/tmdb-${ids.tmdb}` : null;
  } else {
    const showDir = inSeason && folders.length > 1 ? folders[1] : folders.length && !inSeason ? folders[0] : "";
    for (const text of folders.slice(0, 2)) { ids = tagIds(text); if (hasKeys(ids)) break; }
    if (hasKeys(ids)) by = "tag"; else { ids = nfoIds(showNfo); by = hasKeys(ids) ? "nfo" : "name"; }
    const before = m ? tidy(cleanName(stem.slice(0, m.index))) : "";
    [title, year] = before ? titleYear(before) : ["", null];
    if (!title && showDir) [title, year] = titleYear(showDir);
    const show = ids.imdb || (ids.tmdb ? `tmdb-${ids.tmdb}` : null) || (ids.tvdb ? `tvdb-${ids.tvdb}` : null);
    key = show && season !== null && episode !== null
      ? `tv/${show}/s${String(season).padStart(2, "0")}e${String(episode).padStart(2, "0")}` : null;
    if (key === null && by !== "name" && !show) by = "name";
  }
  return { kind, key, ids, title, year, season, episode, by };
}

export const HASH_CHUNK = 65536;

/** The OpenSubtitles hash (SPEC Appendix D) from the file's size and its first and last 64 KiB (Uint8Arrays). */
export function hashParts(size, head, tail) {
  let lo = size >>> 0, hi = Math.floor(size / 0x100000000) >>> 0;
  for (const chunk of [head, tail]) {
    for (let i = 0; i < chunk.length; i += 8) {
      let wlo = 0, whi = 0;
      for (let b = 0; b < 4; b++) wlo += (chunk[i + b] ?? 0) * 2 ** (8 * b);
      for (let b = 0; b < 4; b++) whi += (chunk[i + 4 + b] ?? 0) * 2 ** (8 * b);
      const sum = lo + wlo;
      lo = sum >>> 0;
      hi = (hi + whi + (sum > 0xffffffff ? 1 : 0)) >>> 0;
    }
  }
  return hi.toString(16).padStart(8, "0") + lo.toString(16).padStart(8, "0");
}

// ------------------------------------------------------------ following playback (SPEC 10.2)

export const PLAYBACK_STATES = ["playing", "paused", "buffering", "stopped"];
export const JUMP_MS = 1500;   // a report further than this from the clock is a seek: jump to it
export const EASE_MS = 2000;   // a smaller difference is eased out over this long, so the clock never jumps or runs back
export const STALE_MS = 30000; // playing with no report for this long: the screen is lost, and the clock stops

const halfUp = x => (x >= 0 ? Math.floor(x + 0.5) : -Math.floor(-x + 0.5));
const byStart = (a, b) => a.start_ms - b.start_ms || (String(a.id) < String(b.id) ? -1 : String(a.id) > String(b.id) ? 1 : 0);

/** Follows playback on another screen from its reports (SPEC 10.2), for a second screen such as a phone.
 * report() each now-playing answer at your own monotonic clock's time in ms; at() as often as you draw. */
export class Follower {
  constructor(notes = null) {
    this.notes = (Array.isArray(notes) ? notes : []).filter(n => usable(n)).sort(byStart);
    this.item = null;
    this.state = "stopped";
    this.rate = 1;
    this._pos = 0; this._at = 0; this._err = 0; this._last = null;
    this.seen = []; this.skipped = [];
  }

  setNotes(notes) {
    const last = this._last;
    this.notes = new Follower(notes).notes;
    this.seen = []; this.skipped = [];
    if (last !== null) this._startFeed(last);
    return this;
  }

  _clock(at) {
    if (this.state !== "playing") return this._pos;
    let dt = at - this._at;
    if (dt > STALE_MS) dt = STALE_MS;
    const ease = dt >= 0 ? this._err * Math.max(0, 1 - dt / EASE_MS) : this._err;
    return Math.max(0, halfUp(this._pos + dt * this.rate - ease));
  }

  _status(at) {
    if (this.item === null) return "stopped";
    if (this.state === "playing" && at - this._at > STALE_MS) return "lost";
    return this.state;
  }

  _startFeed(pos) {
    for (const n of this.notes) {
      if (n.start_ms > pos) break;
      (pos < n.start_ms + n.duration_ms ? this.seen : this.skipped).push(n.id);
    }
    this._last = pos;
  }

  _note(id) { return this.notes.find(n => n.id === id); }

  _move(to, jumped) {
    const from = this._last;
    if (from === null) { this._startFeed(to); return; }
    if (to < from) {
      const keep = id => (this._note(id)?.start_ms ?? 0) <= to;
      this.seen = this.seen.filter(keep);
      this.skipped = this.skipped.filter(keep);
    } else {
      const done = new Set([...this.seen, ...this.skipped]);
      for (const n of this.notes)
        if (from < n.start_ms && n.start_ms <= to && !done.has(n.id))
          (!jumped || to < n.start_ms + n.duration_ms ? this.seen : this.skipped).push(n.id);
    }
    const order = (a, b) => byStart(this._note(a) ?? { start_ms: 0, id: "" }, this._note(b) ?? { start_ms: 0, id: "" });
    this.seen.sort(order);
    this.skipped.sort(order);
    this._last = to;
  }

  /** Returns what the clock did: start, stop, jump, state, ease or same. */
  report(at, item, state, positionMs, rate = 1) {
    if (!PLAYBACK_STATES.includes(state)) throw new Error(`state must be one of ${PLAYBACK_STATES.join(", ")}`);
    const pos = Math.max(0, Math.trunc(positionMs));
    if (item === null || item === undefined || state === "stopped") {
      const was = this.item;
      this.item = null; this.state = "stopped"; this._pos = pos; this._at = at; this._err = 0;
      this._last = null; this.seen = []; this.skipped = [];
      return was !== null ? "stop" : "same";
    }
    if (item !== this.item) {
      this.item = item; this.state = state; this.rate = rate;
      this._pos = pos; this._at = at; this._err = 0;
      this._last = null; this.seen = []; this.skipped = [];
      this._startFeed(pos);
      return "start";
    }
    const lost = this._status(at) === "lost";
    const before = this._clock(at);
    this._move(before, false);
    const diff = pos - before;
    const changed = state !== this.state;
    this.state = state; this.rate = rate; this._pos = pos; this._at = at;
    if (lost || Math.abs(diff) > JUMP_MS) { this._err = 0; this._move(pos, true); return "jump"; }
    if (changed || state !== "playing") {
      this._err = 0;
      this._move(pos, false);
      return changed ? "state" : diff === 0 ? "same" : "ease";
    }
    this._err = diff;
    return diff ? "ease" : "same";
  }

  /** {item, state, position_ms, current, seen, skipped} at `at`; state is also "lost". */
  at(at) {
    const status = this._status(at);
    const pos = this._clock(at);
    if (this.item !== null) this._move(pos, false);
    const on = this.item !== null ? this.notes.filter(n => n.start_ms <= pos && pos < n.start_ms + n.duration_ms) : [];
    return { item: this.item, state: status, position_ms: this.item !== null ? pos : 0,
             current: on.length ? on[on.length - 1].id : null, seen: [...this.seen], skipped: [...this.skipped] };
  }
}

/** Which now-playing session a second screen follows (SPEC 10.2): {session, ask}. */
export function pickSession(sessions, player = null) {
  const mine = (Array.isArray(sessions) ? sessions : []).filter(s => s && typeof s === "object" && s.mine === true);
  if (player !== null && player !== undefined)
    for (const s of mine) if (s.player && typeof s.player === "object" && s.player.id === player) return { session: s, ask: [] };
  if (mine.length === 1) return { session: mine[0], ask: [] };
  const playing = mine.filter(s => s.state === "playing");
  if (playing.length === 1) return { session: playing[0], ask: [] };
  return { session: null, ask: playing.length ? playing : mine };
}

// ---------------------------------------------------------------- listening (SPEC 6.8)

export const LISTEN_BITS = 20, LISTEN_RUN = 3, LISTEN_MIN_WORDS = 5, LISTEN_SPACING_MS = 5000,
  LISTEN_ELSEWHERE_MS = 10000, LISTEN_CONFIRM_MS = 20000, LISTEN_PACE_MS = 300;
const utf8 = new TextEncoder();

/** SPEC 6.8: the code of a run of words in the title at `path` (e.g. "movies/tt0085334"). */
export function listenCode(path, words) {
  let h = 0x811c9dc5;
  for (const b of utf8.encode(path + "|" + words.join(" "))) h = Math.imul(h ^ b, 0x01000193) >>> 0;
  return h >>> (32 - LISTEN_BITS);
}

const runs = (path, w) => {
  const out = [];
  for (let j = 0; j + LISTEN_RUN <= w.length; j++) out.push([j, listenCode(path, w.slice(j, j + LISTEN_RUN))]);
  return out;
};

/** SPEC 6.8: a listen file from the reference copy's dialogue (cues from parseSrt, on the reference's clock). */
export function makeListen(path, cues, lang = "en") {
  const sorted = (Array.isArray(cues) ? cues : []).filter(cueOk)
    .map((c, i) => [c, i]).sort((a, b) => a[0].start_ms - b[0].start_ms || a[0].end_ms - b[0].end_ms || a[1] - b[1]).map(x => x[0]);
  const lines = sorted.map(c => {
    const w = normalize(c.text), r = runs(path, w);
    return [c.start_ms, w.length >= LISTEN_MIN_WORDS ? r : [], new Set(r.map(x => x[1]))];
  });
  const where = new Map();
  for (const [t, , every] of lines) for (const code of every) {
    if (!where.has(code)) where.set(code, []);
    where.get(code).push(t);
  }
  const out = [];
  let last = null;
  for (const [t, r] of lines) {
    if (last !== null && t - last < LISTEN_SPACING_MS) continue;
    const kept = r.filter(([, code]) => where.get(code).every(o => Math.abs(o - t) <= LISTEN_ELSEWHERE_MS)).map(([j, c]) => [j, c]);
    if (kept.length >= 2) { out.push({ t, c: kept }); last = t; }
  }
  return { format: "factrack-listen/0.1", lang, lines: out };
}

/** The title's listen file (SPEC 6.8, 9.2), or null when the repository has none. */
export async function fetchListen(imdb, { season, episode, lang = "en", base = DIST, fetch } = {}) {
  try {
    const got = await getJson(`${base}/${titlePath(imdb, { season, episode })}/listen.${lang}.json`, fetch);
    return got && typeof got === "object" && !Array.isArray(got) ? got : null;
  } catch { return null; }
}

/** Finds where a title is from what the phone hears (SPEC 6.8). heard() the recogniser's words as [[atMs, text]],
 * on your own monotonic clock; at() gives the position on the reference's clock (for Follower.report). */
export class Listener {
  constructor(listen, path) {
    this.path = path;
    const ls = listen && typeof listen === "object" && Array.isArray(listen.lines) ? listen.lines : [];
    this.lines = [];
    for (const ln of ls) {
      if (!ln || typeof ln !== "object" || Array.isArray(ln)) continue;
      const codes = (Array.isArray(ln.c) ? ln.c : [])
        .filter(c => Array.isArray(c) && c.length === 2 && isInt(c[0], 0) && isInt(c[1], 0)).map(c => [c[0], c[1]]);
      if (isInt(ln.t, 0) && codes.length >= 2) this.lines.push([ln.t, codes]);
    }
    this.lines = this.lines.map((x, i) => [x, i]).sort((a, b) => a[0][0] - b[0][0] || a[1] - b[1]).map(x => x[0]);
    this.byCode = new Map();
    this.lines.forEach(([, codes], i) => {
      for (const [, code] of codes) {
        if (!this.byCode.has(code)) this.byCode.set(code, []);
        this.byCode.get(code).push(i);
      }
    });
    this.state = "listening";
    this.speed = 1;
    this._at = 0; this._t = 0;
    this._pending = null;
  }

  _find(words) {
    const w = words.map(x => x[1]), hits = new Map();
    for (let k = 0; k + LISTEN_RUN <= w.length; k++) {
      const code = listenCode(this.path, w.slice(k, k + LISTEN_RUN));
      for (const i of this.byCode.get(code) || []) {
        if (!hits.has(i)) hits.set(i, []);
        for (const [j, c] of this.lines[i][1]) if (c === code) hits.get(i).push([k, j]);
      }
    }
    const times = words.map(x => x[0]);
    const gaps = [];
    for (let i = 0; i + 1 < times.length; i++) if (times[i + 1] > times[i]) gaps.push(times[i + 1] - times[i]);
    gaps.sort((a, b) => a - b);
    const pace = gaps.length ? Math.min(600, Math.max(150, gaps[Math.floor(gaps.length / 2)])) : LISTEN_PACE_MS;
    let best = null;
    for (const i of [...hits.keys()].sort((a, b) => a - b)) {
      const hs = hits.get(i).sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      const total = this.lines[i][1].length;
      for (const [k0, j0] of hs) {
        const group = hs.filter(([k, j]) => Math.abs((k - j) - (k0 - j0)) <= 2);
        const n = new Set(group.map(x => x[1])).size;
        if (n >= 2 && n * 5 >= total * 2) {
          const t = this.lines[i][0];
          const start = times[group[0][0]] - group[0][1] * pace;
          const near = this.state !== "listening" ? -Math.abs(t - (this._t + (start - this._at) / this.speed)) : -t;
          const key = [n, n / total, near];
          if (best === null || key[0] > best.key[0] || (key[0] === best.key[0] && (key[1] > best.key[1]
              || (key[1] === best.key[1] && key[2] > best.key[2])))) best = { key, t, start };
        }
      }
    }
    return best === null ? null : [best.t, best.start];
  }

  _fits(at, t, at0, t0) {
    let best = null;
    for (const s of SPEEDS) {
      const d = Math.abs(t - (t0 + (at - at0) / s));
      if (d <= AGREE_MS && (best === null || d < best[0])) best = [d, s];
    }
    return best === null ? null : best[1];
  }

  /** Words just recognised, in order: [[atMs, text], ...]. Returns "none", "sync", "same", "sure", "doubt" or "move". */
  heard(words) {
    const flat = [];
    for (const [a, text] of Array.isArray(words) ? words : []) for (const x of normalize(String(text))) flat.push([Math.trunc(a), x]);
    const found = flat.length ? this._find(flat) : null;
    if (found === null) return "none";
    const [t, at] = found;
    if (this.state === "listening") {
      this.state = "synced"; this._at = at; this._t = t; this.speed = 1; this._pending = null;
      return "sync";
    }
    const s = this.state === "synced" ? this._fits(at, t, this._at, this._t)
      : Math.abs(t - (this._t + (at - this._at) / this.speed)) <= AGREE_MS ? this.speed : null;
    if (s !== null) {
      this._pending = null;
      if (this.state === "synced" && at - this._at >= LISTEN_CONFIRM_MS) {
        this.state = "sure"; this.speed = s; this._at = at; this._t = t;
        return "sure";
      }
      if (this.state === "sure") { this._at = at; this._t = t; }
      return "same";
    }
    const p = this._pending;
    if (p !== null && at !== p[0]) {
      const s2 = this._fits(at, t, p[0], p[1]);
      if (s2 !== null) {
        const sure = at - p[0] >= LISTEN_CONFIRM_MS;
        this.state = sure ? "sure" : "synced"; this.speed = sure ? s2 : 1;
        this._at = at; this._t = t; this._pending = null;
        return "move";
      }
    }
    this._pending = [at, t];
    return "doubt";
  }

  /** {state: "listening" | "synced" | "sure", position_ms (null while listening), speed}. */
  at(atMs) {
    if (this.state === "listening") return { state: "listening", position_ms: null, speed: 1.0 };
    return { state: this.state, position_ms: Math.max(0, halfUp(this._t + (atMs - this._at) / this.speed)),
      speed: Math.round(this.speed * 10000) / 10000 };
  }
}
