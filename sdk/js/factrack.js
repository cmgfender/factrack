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
  if (track !== null && cues && cues.length) return sync(track, cues, { edition, durationMs }).track;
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
export function similar(a, b) { return similarWords(normalize(a), normalize(b)); }

function similarWords(wa, wb) {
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
const BESIDE_MS = 5000;    // how far from where its note was matched a line beside it is looked for
const NEAR_MIN_WORDS = 2;  // a one-word near line ("No!") is said all through a film: never tried
const ENOUGH_NOTES = 8;    // with this many notes to go by, one or two matches among many absences are chance
const BEFORE_START_MS = 20000;  // a note moved back past a copy's start by this much isn't in it (a trimmed logo is shorter)
const LONG_CUT_MS = 20 * 60000;  // few copies lack this much in one go; an incomplete subtitle file does
const ORDER_SLACK_MS = 5000;     // notes pinned to neighbouring lines may trade places by this much
const LONG_ODDS = 20;      // a clock with this many times more subtitles behind it outweighs a line that disagrees
export const SPEEDS = [1.0, 24000 / 25025, 25025 / 24000];

// The copy's lines as [start, words], indexed by word: every line is read once, and a line is compared only with
// those that could say the same thing (two lines of 3 words or more need at least 3 in common, shorter ones have to
// be the same). Comparing every line with every cue took seconds on a film in another language.
class Lines {
  constructor(lines) { this.source = lines; this.index = null; }

  // Every [start, words] that says the same thing as `words`, in no set order.
  *saying(words) {
    if (!words.length) return;
    if (!this.index) {
      this.lines = this.source().map(([start, text]) => [start, normalize(text)]);
      this.index = new Map();  // word -> line numbers, once per time it's said; a whole short line -> line numbers
      const add = (key, i) => { const at = this.index.get(key); if (at) at.push(i); else this.index.set(key, [i]); };
      this.lines.forEach(([, line], i) => {
        if (line.length < 3) add(" " + line.join(" "), i);
        else for (const w of line) add(w, i);
      });
    }
    if (words.length < 3) {
      for (const i of this.index.get(" " + words.join(" ")) || []) yield this.lines[i];
      return;
    }
    const counts = new Map();
    for (const w of new Set(words)) {
      for (const i of this.index.get(w) || []) {
        const n = (counts.get(i) || 0) + 1;
        counts.set(i, n);
        if (n === 3 && similarWords(words, this.lines[i][1])) yield this.lines[i];
      }
    }
  }
}

function candidates(cues) {
  return [new Lines(() => cues.map(c => [c.start_ms, c.text])), new Lines(() => {
    const pairs = [];
    for (let i = 0; i + 1 < cues.length; i++) {
      if (cues[i + 1].start_ms - cues[i].end_ms <= JOIN_GAP_MS) pairs.push([cues[i].start_ms, cues[i].text + " " + cues[i + 1].text]);
    }
    return pairs;
  })];
}

// Where this copy says `text` within 15 minutes of `expected` (anywhere when null): [start] for exactly one place,
// null for several (a repeated line like "Zihuatanejo." can't pin a moment), [] for none. Single cues first, then
// joined pairs. Cues that all start within AGREE_MS are one place, the first of them: a line split over two cues, or
// a file that has every cue twice.
function match(text, expected, groups) {
  const words = normalize(text);
  for (const group of groups) {
    let first = null, last = null;
    for (const [start] of group.saying(words)) {
      if (expected !== null && Math.abs(start - expected) > WINDOW_MS) continue;
      first = first === null ? start : Math.min(first, start);
      last = last === null ? start : Math.max(last, start);
      if (last - first > AGREE_MS) return null;  // found in several places: ambiguous
    }
    if (first !== null) return [first];          // found in one place: a match
  }
  return [];                                     // not found at all
}

// A time a cue or an anchor line can carry: a whole number from 0 up, small enough to scale exactly in every client.
const cueTime = v => isInt(v, 0) && v <= Number.MAX_SAFE_INTEGER;

function anchors(note) {
  // Read tolerantly (SPEC 11.1): an anchor that isn't an object, a line whose text isn't a string or whose time
  // isn't a whole number from 0 up, is simply not a line to look for.
  const a = obj(note.anchor);
  const out = [[typeof a.text === "string" ? a.text : "", cueTime(a.cue_start_ms) ? a.cue_start_ms : note.start_ms]];
  for (const x of Array.isArray(a.near) ? a.near : []) {
    if (x && typeof x === "object" && !Array.isArray(x) && typeof x.text === "string" && cueTime(x.cue_start_ms)
      && normalize(x.text).length >= NEAR_MIN_WORDS) out.push([x.text, x.cue_start_ms]);
  }
  return out.filter(([t]) => t);
}

// The first cue that starts at `ms` or later (the cues are in time order).
function firstFrom(cues, ms) {
  let lo = 0, hi = cues.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (cues[mid].start_ms < ms) lo = mid + 1; else hi = mid; }
  return lo;
}

// Resolve competing fragments only if they form one complete, consecutive line in the whole film.
function oneSplitLine(text, cues, singles) {
  const words = normalize(text);
  if (words.length < 6 || new Set(words).size < 4) return null;
  const hits = [];
  for (const [start] of singles.saying(words)) { hits.push(start); if (hits.length > 3) return null; }
  if (!hits.length || new Set(hits).size !== hits.length) return null;
  hits.sort((x, y) => x - y);
  const i = firstFrom(cues, hits[0]);
  let runs;
  if (hits.length === 1) runs = [cues.slice(Math.max(0, i - 1), i + 1), cues.slice(i, i + 2)];  // a one- or two-word fragment is no match by itself
  else {
    const run = cues.slice(i, i + hits.length);
    if (run.length !== hits.length || run.some((c, k) => c.start_ms !== hits[k])) return null;
    runs = [run];
  }
  const complete = [];
  for (const run of runs) {
    if (!run.length || run[run.length - 1].start_ms - run[0].start_ms > WRONG_LINE_MS) continue;
    let joined = true;
    for (let k = 0; k + 1 < run.length; k++) {
      const gap = run[k + 1].start_ms - run[k].end_ms;
      if (!(gap >= 0 && gap <= JOIN_GAP_MS)) joined = false;
    }
    if (!joined) continue;
    const fragments = run.map(c => normalize(c.text));
    if (new Set(fragments.map(f => f.join(" "))).size > 1 && fragments.flat().join(" ") === words.join(" ")) complete.push(run[0].start_ms);
  }
  return complete.length === 1 ? complete[0] : null;
}

// What Python's str.strip() calls blank, so every client drops the same cues.
const BLANK = /^[\t-\r\x1c-\x1f \x85\xa0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]*$/;
const cueOk = c => !!c && typeof c === "object" && !Array.isArray(c) && typeof c.text === "string" && !BLANK.test(c.text)
  && cueTime(c.start_ms) && cueTime(c.end_ms) && c.end_ms > c.start_ms;

/** The cues a fit reads: playable dialogue only, in stable time order. Parser output stays in file order. */
export function fittingCues(cues) {
  return (Array.isArray(cues) ? cues : []).filter(cueOk).map((c, i) => [c, i])
    .sort((x, y) => x[0].start_ms - y[0].start_ms || x[1] - y[1]).map(([c]) => c);
}

const CUE_TOLERANCE_MS = 150, MAX_LEAD_MS = 1000, MAX_STARTS_PER_REF = 8;
const WIDE_LEAD_MS = 60000;  // a release may open with other logos: look this far when the words say next to nothing

// The first of the sorted votes whose offset is `delta` or more.
function firstVote(votes, delta) {
  let lo = 0, hi = votes.length;
  while (lo < hi) { const mid = (lo + hi) >> 1; if (votes[mid][0] < delta) lo = mid + 1; else hi = mid; }
  return lo;
}

// From sorted [offset, reference time] votes, the subtitle lead-in most references share: [shift, Map ref -> offset].
function clockAlignment(speed, votes) {
  if (!votes.length) return [0, new Map()];
  // Slide a 300 ms window over the offsets, counting each reference once. Prefer the tighter group on a tie.
  const counts = new Map();
  let left = 0, best = [0, 0], center = 0;
  for (const [delta, ref] of votes) {
    counts.set(ref, (counts.get(ref) || 0) + 1);
    while (delta - votes[left][0] > 2 * CUE_TOLERANCE_MS) {
      const old = votes[left][1];
      if (counts.get(old) === 1) counts.delete(old); else counts.set(old, counts.get(old) - 1);
      left++;
    }
    const low = votes[left][0];
    const rank = [counts.size, -(delta - low)];
    if (rank[0] > best[0] || (rank[0] === best[0] && rank[1] > best[1])) { best = rank; center = Math.floor((low + delta) / 2); }
  }
  const nearest = target => {
    const hits = new Map();
    const end = firstVote(votes, target + CUE_TOLERANCE_MS + 1);
    for (let k = firstVote(votes, target - CUE_TOLERANCE_MS); k < end; k++) {
      const [delta, ref] = votes[k];
      const d = Math.abs(delta - target), h = hits.get(ref);
      if (!h || d < h[0] || (d === h[0] && delta < h[1])) hits.set(ref, [d, delta]);
    }
    return hits;
  };
  // Match again around the median so closely spaced lines keep their own cues. If two references claim one cue,
  // give it to the closest one.
  const rough = [...nearest(center).values()].map(h => h[1]).sort((x, y) => x - y);
  const shift = rough[rough.length >> 1];
  const aligned = new Map();
  for (const [ref, [distance, delta]] of nearest(shift)) {
    const at = Math.trunc(ref * speed) + delta, h = aligned.get(at);
    if (!h || distance < h[0] || (distance === h[0] && (ref < h[1] || (ref === h[1] && delta < h[2])))) aligned.set(at, [distance, ref, delta]);
  }
  return [shift, new Map([...aligned.values()].map(([, ref, delta]) => [ref, delta]))];
}

// Translated dialogue can keep the same cue boundaries. Require a clear, widely supported clock before changing
// speed or applying a small offset. Never infer speed from end credits. Null, or [speed, shift, agreed, count].
function timingFit(notes, cues, maxLead = MAX_LEAD_MS) {
  const as = notes.map(n => obj(n.anchor));
  const refs = new Set();
  for (const a of as) for (const line of [a, ...(Array.isArray(a.near) ? a.near : [])]) {
    if (line && typeof line === "object" && !Array.isArray(line) && cueTime(line.cue_start_ms)) refs.add(line.cue_start_ms);
  }
  const starts = [...new Set(cues.map(c => c.start_ms))].sort((x, y) => x - y);
  if (refs.size < 8 || starts.length < 8) return null;
  const lower = v => { let lo = 0, hi = starts.length; while (lo < hi) { const m = (lo + hi) >> 1; if (starts[m] < v) lo = m + 1; else hi = m; } return lo; };
  const upper = v => { let lo = 0, hi = starts.length; while (lo < hi) { const m = (lo + hi) >> 1; if (starts[m] <= v) lo = m + 1; else hi = m; } return lo; };
  const score = speed => {
    // The nearest cue before correcting the lead-in may belong to a different line. Consider all plausible
    // starts, but bound the work for unusually dense feeds.
    const votes = [];
    for (const ref of refs) {
      const base = Math.trunc(ref * speed);
      const lo = lower(base - maxLead), hi = upper(base + maxLead);
      if (hi - lo <= MAX_STARTS_PER_REF * (maxLead / MAX_LEAD_MS)) for (let k = lo; k < hi; k++) votes.push([starts[k] - base, ref]);
    }
    votes.sort((x, y) => x[0] - y[0] || x[1] - y[1]);
    const [shift, agreed] = clockAlignment(speed, votes);
    const [, rival] = clockAlignment(speed, votes.filter(([d]) => Math.abs(d - shift) > CUE_TOLERANCE_MS));
    return [agreed.size, speed, shift, agreed, rival.size];
  };
  const rows = SPEEDS.map(score).map((r, k) => [r, k]).sort((x, y) => y[0][0] - x[0][0] || x[1] - y[1]).map(([r]) => r);
  const [count, speed, shift, agreed, rival] = rows[0];
  if (count < 8 || count * 4 < refs.size * 3 || count < 2 * Math.max(rival, rows[1][0])) return null;
  const primary = [...new Set(as.map(a => a.cue_start_ms).filter(cueTime))].sort((x, y) => x - y);
  const spread = primary.filter(ref => agreed.has(ref));
  if (spread.length < 3 || spread.length * 4 < primary.length * 3) return null;
  const span = spread[spread.length - 1] - spread[0];
  if (span < 120000) return null;
  if (span * 5 < (primary[primary.length - 1] - primary[0]) * 4) return null;  // a partial feed or a changed cut cannot establish the missing end
  // One chance match at the far end of an edit can pass the span test. Check at least half the primary lines in
  // each outer quarter when there are enough to tell a changed scene from one missing line.
  const quarter = Math.floor((primary.length + 3) / 4);
  if (quarter >= 3) {
    for (const edge of [primary.slice(0, quarter), primary.slice(-quarter)]) {
      if (edge.filter(ref => agreed.has(ref)).length * 2 < quarter) return null;
    }
  }
  return [speed, shift, agreed, count];
}

// Do the two matches before note i and the two after it share one shift? Then no time was lost between them: the
// scene is there and only its words are missing (a foreign language the subtitles leave untranslated).
function nothingCut(i, matched, offsets) {
  const k = matched.filter(j => j < i).length;
  if (k < 2 || k > matched.length - 2) return false;
  const near = matched.slice(k - 2, k + 2).map(j => offsets.get(j));
  return Math.max(...near) - Math.min(...near) <= AGREE_MS;
}

// Matches found only by looking through the whole copy that the matches around them don't bear out: a line said
// again elsewhere, or (while a stream arrives) an early copy of a line whose own scene is still to come.
function strays(found, anywhere) {
  const order = [...found.keys()].sort((a, b) => a - b);
  const usual = order.filter(i => !anywhere.has(i));
  const out = new Set();
  if (order.length < 2) return out;
  order.forEach((i, k) => {
    if (!anywhere.has(i)) return;
    const [ref, at] = found.get(i);
    // The next match on either side that isn't this same line has to run at about the same offset
    const other = j => { const [r, a] = found.get(j); return r !== ref || a !== at; };
    const sides = [order.slice(0, k).reverse().find(other), order.slice(k + 1).find(other)].filter(j => j !== undefined);
    if (!sides.some(j => SPEEDS.some(sp => {
      const [r, a] = found.get(j);
      return Math.abs((at - Math.trunc(ref * sp)) - (a - Math.trunc(r * sp))) <= WRONG_LINE_MS;
    }))) { out.add(i); return; }
    // and most of the three ordinary matches on each side have to come in the same order in both
    const p = usual.filter(j => j < i).length;
    const near = usual.slice(Math.max(0, p - 3), p + 3).map(j => found.get(j));
    const crossed = near.filter(([r, a]) => Math.abs(a - at) > WRONG_LINE_MS && Math.sign(r - ref) * Math.sign(a - at) < 0);
    if (2 * crossed.length > near.length) out.add(i);
  });
  return out;
}

// Two releases break the same speech into subtitles differently, so a note's line can turn up as the second half of a
// cue, or behind another line in one: matched, but seconds from its words. A match on its own like that, while the
// lines beside it or the notes around it agree on another offset, takes theirs.
function settled(notes, offsets, found, groups, speed) {
  const order = [...offsets.keys()].sort((a, b) => a - b);
  const out = new Map(offsets);
  const beside = i => {
    const seen = new Set(), at = [];
    for (const [text, ref] of anchors(notes[i])) {
      if (seen.has(ref)) continue;
      seen.add(ref);
      const base = Math.trunc(ref * speed), words = normalize(text);
      for (const group of groups) {
        let first = null, last = null;
        for (const [start] of group.saying(words)) {
          if (Math.abs(start - base - offsets.get(i)) > BESIDE_MS) continue;
          first = first === null ? start : Math.min(first, start);
          last = last === null ? start : Math.max(last, start);
        }
        if (first === null) continue;
        if (last - first <= AGREE_MS) at.push(first - base);
        break;
      }
    }
    return at;
  };
  const around = (i, side) => {
    const near = [], seen = new Set([found.get(i).join()]);
    for (const j of side) {  // two notes on one line are one piece of evidence
      const pair = found.get(j).join();
      if (seen.has(pair)) continue;
      seen.add(pair);
      near.push(offsets.get(j));
      if (near.length === 3) break;
    }
    return near;
  };
  order.forEach((i, k) => {
    const own = offsets.get(i), lines = beside(i);
    if (lines.filter(o => Math.abs(o - own) <= CUE_TOLERANCE_MS).length >= 2) return;  // a line beside it says the same
    const others = lines.filter(o => Math.abs(o - own) > 2 * CUE_TOLERANCE_MS);
    if (others.length >= 2 && Math.max(...others) - Math.min(...others) <= CUE_TOLERANCE_MS) {
      out.set(i, Math.floor((Math.min(...others) + Math.max(...others)) / 2));
      return;
    }
    const before = around(i, order.slice(0, k).reverse()), after = around(i, order.slice(k + 1));
    const near = [...before, ...after].sort((x, y) => x - y);
    if (!near.length || near.some(o => Math.abs(o - own) <= 2 * CUE_TOLERANCE_MS)) return;
    const middle = near[near.length >> 1];
    const [a, b] = [before, after].map(side => side.filter(o => Math.abs(o - middle) <= CUE_TOLERANCE_MS).length);
    if (a >= 1 && b >= 1 && a + b >= 3) out.set(i, middle);
  });
  return out;
}

/**
 * Which of the placed notes can't be where the fit put them (SPEC 6.3 step 8). Each is [its time in the reference at
 * this copy's speed, its time in this copy, placed by a line of its own], in note order.
 * An incomplete subtitle file, or one of the film's second half only, misleads the fit in two ways: notes from before
 * the copy's start pile up at 0, and a line said twice stands in for one the file no longer has.
 */
function misplaced(placed) {
  const out = new Set();
  placed.forEach(([ref, at], k) => { if (at <= 0 && ref - at >= BEFORE_START_MS) out.add(k); });
  // On either side of a leap back that no ordinary cut makes, the larger part is the copy; but a copy that really lacks
  // a long stretch goes on after it, in order and with several notes at lines of their own.
  const parts = [];
  let before = 0;
  placed.forEach(([ref, at], k) => {
    if (out.has(k)) return;
    if (parts.length && at - ref - before >= -LONG_CUT_MS) parts[parts.length - 1].push(k);
    else parts.push([k]);
    before = at - ref;
  });
  const joined = [];
  const middle = times => times.sort((a, b) => a - b)[1];
  for (const part of parts) {
    const own = p => p.filter(k => placed[k][2]).map(k => placed[k][1]);
    const ends = joined.length ? own(joined[joined.length - 1]).slice(-3) : [], starts = own(part).slice(0, 3);
    if (ends.length === 3 && starts.length === 3 && middle(starts) > middle(ends)) joined[joined.length - 1].push(...part);
    else joined.push([...part]);
  }
  const main = joined.reduce((best, p) => p.length > best.length ? p : best, []);
  for (const part of joined) if (part !== main) part.forEach(k => out.add(k));
  // What remains keeps the film's order: the longest run that does stays, and a note clearly on the wrong side of the
  // ones around it goes. Of runs of one length, the one whose shift changes least from note to note.
  const endsAt = [], byLength = [], length = new Map();  // the lowest time a run of each length can end at, and the notes that end one
  for (const k of main) {
    let lo = 0, hi = endsAt.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (endsAt[mid] <= placed[k][1]) lo = mid + 1; else hi = mid; }
    length.set(k, lo);
    endsAt[lo] = placed[k][1];
    (byLength[lo] ||= []).push(k);
  }
  // How much the shift changes to this note from the one before it in its run, and that one
  const beforeIt = k => {
    let best = [0, null];
    for (const j of byLength[length.get(k) - 1] || []) {
      if (j > k || placed[j][1] > placed[k][1]) continue;
      const change = Math.abs(placed[k][1] - placed[k][0] - placed[j][1] + placed[j][0]);
      if (best[1] === null || change < best[0]) best = [change, j];
    }
    return best;
  };
  const run = new Set();
  let link = null, least = Infinity;
  for (const k of byLength[byLength.length - 1] || []) {
    const [change] = beforeIt(k);
    if (change < least) { least = change; link = k; }
  }
  for (; link !== null; link = beforeIt(link)[1]) run.add(link);
  let latest = null, waiting = [];
  for (const k of main) {
    const at = placed[k][1];
    if (run.has(k)) {
      latest = at;
      for (const j of waiting) if (placed[j][1] > at + ORDER_SLACK_MS) out.add(j);
      waiting = [];
    } else if (latest !== null && at < latest - ORDER_SLACK_MS) out.add(k);
    else waiting.push(k);
  }
  return out;
}

/**
 * Fit a compiled track to this copy using its own dialogue subtitles (from parseSrt).
 * Returns { track, stats }. Notes whose scene may be missing from this copy are hidden, never shown on the
 * wrong scene. When the dialogue says nothing (another language, say), a cut named by `edition` or picked out by
 * `durationMs` still moves the notes, as toCut does. `live` says the cues are only those that have arrived so far, as in
 * a Session. The input is not modified.
 */
export function sync(track, cues, { edition = null, durationMs = null, live = false } = {}) {
  const out = clone(track);
  const notes = (Array.isArray(out.notes) ? out.notes : []).filter(usable).sort((a, b) => a.start_ms - b.start_ms || cmpStr(a.id, b.id));
  cues = fittingCues(cues);  // null, or cues that aren't cues, fit nothing
  const groups = candidates(cues);
  const found = new Map();
  const absent = new Set();  // notes with near lines, none of which this copy has: their scene was cut
  const byNear = new Set();  // notes matched by one of their near lines rather than their anchor
  const shortHits = new Set();  // notes matched only by a line of one or two words
  const anywhere = new Set();   // notes matched only by looking through the whole copy
  const ambiguous = new Map();  // note index -> its lines this copy says in several places, before any match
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
        const words = normalize(text).length;
        if (shift === null && words < ANYWHERE_MIN_WORDS) { none++; continue; }
        let at = match(text, shift === null ? null : refMs + shift, groups);
        // With just one fact, a small fragment of a nearby sentence has no independent evidence. Require most of
        // that line or an exact split.
        if (at && at.length && notes.length === 1 && (j > 0 || !hasAnchor) && words >= 6) {
          const line = cues[firstFrom(cues, at[0])].text;
          if (similar(text, line) && 3 * normalize(line).length <= 2 * words) at = null;
        }
        if (at === null && !found.size) { if (!ambiguous.has(i)) ambiguous.set(i, []); ambiguous.get(i).push([text, refMs]); }
        if (at && at.length) {
          found.set(i, [refMs, at[0]]);
          if (shift === null) anywhere.add(i);
          if (words < ANYWHERE_MIN_WORDS) shortHits.add(i);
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
  // Speed: the candidate under which neighbouring matched lines jump least often (a jump is an added or cut
  // scene), then with the smallest overall spread. Without text matches, use only corroborated cue timings.
  const fit = k => {
    const offs = [...found.keys()].sort((a, b) => a - b).map(i => found.get(i)[1] - Math.trunc(found.get(i)[0] * SPEEDS[k]));
    let jumps = 0;
    for (let j = 0; j + 1 < offs.length; j++) if (Math.abs(offs[j] - offs[j + 1]) > AGREE_MS) jumps++;
    return [jumps, Math.max(...offs) - Math.min(...offs), k];
  };
  for (const i of strays(found, anywhere)) { found.delete(i); shortHits.delete(i); }
  // A translation may preserve a name or number but none of the surrounding dialogue. A couple of isolated hits
  // cannot prove that nearly every other scene was cut.
  const few = found.size <= 2 && found.size * 4 <= notes.length;
  // A third isolated name is no stronger than the first two. When only short phrases survived translation, check
  // the subtitle clock before guessing a cut.
  const onlyShort = found.size > 0 && shortHits.size === found.size;
  const uncertain = new Set([...shortHits, ...absent]);
  let timing = cues.length && (few || uncertain.size) ? timingFit(notes, cues) : null;
  if (cues.length && few && !timing) timing = timingFit(notes, cues, WIDE_LEAD_MS);
  if (found.size && timing) {
    // Mixed-language copies can retain entire lines as well as names. Require every long line to agree,
    // unless there are only one or two and the clock has LONG_ODDS times as many subtitles behind it. With substantial text evidence, also require a distinct aligned subtitle for each uncertain scene.
    const [scale, lead, aligned] = timing;
    const conflicts = [...found].filter(([, [ref, at]]) => Math.abs(at - Math.trunc(ref * scale) - lead) > AGREE_MS).map(([i]) => i);
    const verified = [...uncertain].every(i => { const ref = obj(notes[i].anchor).cue_start_ms; return cueTime(ref) && aligned.has(ref); });
    const against = conflicts.filter(i => !shortHits.has(i)).length;
    if ((against && (!few || against * LONG_ODDS > timing[3])) || (!few && (!(absent.size || conflicts.length) || !verified))) timing = null;
  }
  if (found.size && timing) found.clear();
  else if (onlyShort && absent.size * 2 >= notes.length) {
    // Preserve a consistent group of short lines on a real alternate cut. Otherwise unrelated names can hide the
    // rest of a partial translation.
    if (found.size < 3 || Math.min(...SPEEDS.map((_, k) => fit(k)[1])) > AGREE_MS) found.clear();
  }
  if (found.size && !timing) {
    // Only the notes these cues reach say anything: a stream has the rest still to come.
    const end = cues.reduce((m, c) => Math.max(m, c.end_ms), 0);
    const reached = notes.filter(n => n.start_ms <= end).length;  // the notes are in time order
    if (reached >= ENOUGH_NOTES) {
      // Another film's subtitles, or a translation, share a line or two by chance.
      const missing = [...absent].filter(i => i < reached).length;
      if (found.size <= 2 && found.size * 4 <= reached && missing * 2 >= reached) found.clear();
      // Fewer cues than the track has lines there: forced subtitles, or signs. A line they lack says nothing about
      // the scene, and one or two they have are too few to go by.
      const refs = new Set(notes.flatMap(anchors).map(([, ms]) => ms).filter(ms => ms >= cues[0].start_ms && ms <= end));
      if (cues.length < refs.size) { absent.clear(); if (found.size <= 2) found.clear(); }
    }
  }
  let speed = 1.0;
  if (found.size) {
    let bestKey = null;
    SPEEDS.forEach((sp, k) => {
      const key = fit(k);
      if (!bestKey || key[0] < bestKey[0] || (key[0] === bestKey[0] && key[1] < bestKey[1])) { bestKey = key; speed = sp; }
    });
  } else if (timing) speed = timing[0];
  const idx = [...found.keys()].sort((a, b) => a - b);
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
  const offsets = settled(notes, new Map([...all].filter(([i]) => !wrong.has(i))), found, groups, speed);
  if (offsets.size && !timing && !live) {
    // Another film's subtitles share a "Get out of here!" or three. A few matches out of many notes say nothing about
    // the timing when they are all over the place, are one line, or are two that need another speed to agree.
    const end = cues.reduce((m, c) => Math.max(m, c.end_ms), 0);
    const reached = notes.filter(n => n.start_ms <= end).length;
    const lines = new Set([...offsets.keys()].map(i => found.get(i).join())).size;
    const apart = Math.max(...offsets.values()) - Math.min(...offsets.values()) > WRONG_LINE_MS;
    const chance = reached >= ENOUGH_NOTES && (lines === 1 || (lines === 2 && speed !== 1));
    if (offsets.size <= 6 && offsets.size * 4 <= reached && (apart || chance)) { offsets.clear(); speed = 1.0; }
  }
  const matched = [...offsets.keys()];  // in note order
  const vals = [...offsets.values()];
  const uniform = vals.length > 0 && Math.max(...vals) - Math.min(...vals) <= AGREE_MS;
  // Last resort for an otherwise unverified clock. Never override a good match, infer a speed or lend this shift
  // to an unrelated scene.
  if (!found.size && !timing) {
    for (const [i, lines] of ambiguous) {
      const shifts = [];
      for (const [text, ref] of lines) {
        const at = oneSplitLine(text, cues, groups[0]);
        if (at !== null && Math.abs(at - ref) <= WINDOW_MS) shifts.push(at - ref);
      }
      if (shifts.length && Math.max(...shifts) - Math.min(...shifts) <= AGREE_MS && notes[i].start_ms + shifts[0] >= 0) offsets.set(i, shifts[0]);
    }
  }
  if (cues.length && !offsets.size && !timing) {
    const cut = pickCut(track, { edition, durationMs });
    if (cut && cut.map) return toCut(track, { edition, durationMs });
  }
  let kept = [], hidden = [];
  const placed = [];
  notes.forEach((n, i) => {
    let shift, method;
    if (offsets.has(i)) { shift = offsets.get(i); method = "anchor"; }
    else if (matched.length && absent.has(i) && !nothingCut(i, matched, offsets)) { hidden.push(n.id); return; }  // the scenes around it, not a word of it
    else if (matched.length) {
      const before = matched.filter(j => j < i).pop();
      const after = matched.find(j => j > i);
      const sides = [before, after].filter(j => j !== undefined).map(j => offsets.get(j));
      if (sides.length === 2 && Math.abs(sides[0] - sides[1]) <= AGREE_MS) shift = Math.floor((sides[0] + sides[1]) / 2);
      else if (sides.length === 1 && uniform) shift = sides[0];
      else { hidden.push(n.id); return; }  // the shift changes around this note: a scene was added or cut here
      method = "neighbour";
    } else if (timing) {
      const ref = obj(n.anchor).cue_start_ms;
      shift = isInt(ref, 0) && timing[2].has(ref) ? timing[2].get(ref) : timing[1];
      method = "timing";
    } else { shift = 0; method = "scaled"; }
    const ref = Math.trunc(n.start_ms * speed);
    n.start_ms = Math.max(0, ref + shift);
    n.duration_ms = Math.max(1, Math.trunc(n.duration_ms * speed));
    n.sync = { method };
    kept.push(n);
    placed.push([ref, ref + shift, method === "anchor"]);
  });
  const gone = new Set(matched.length ? [...misplaced(placed)].map(k => kept[k].id) : []);
  if (gone.size) {
    kept = kept.filter(n => !gone.has(n.id));
    hidden.forEach(id => gone.add(id));
    hidden = notes.filter(n => gone.has(n.id)).map(n => n.id);
  }
  out.notes = kept;
  if (cues.length) {
    out.reference = Object.assign({}, obj(out.reference), { runtime_ms: cues.reduce((m, c) => Math.max(m, c.end_ms), 0) });
    delete out.editions;  // its maps start from the reference's clock, which these times no longer are on
  }
  const stats = { notes: kept.length, anchored: offsets.size, hidden, speed: Math.round(speed * 10000) / 10000 };
  if (timing) stats.timing_matches = timing[3];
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
    let k = cut.map.findIndex(([a, b]) => a <= n.start_ms && n.start_ms < b);
    if (k < 0) { hidden.push(n.id); continue; }
    // The note's scene ends where its range does, unless the next range carries straight on (same shift)
    let [, end, shift] = cut.map[k];
    while (k + 1 < cut.map.length && cut.map[k + 1][0] === end && cut.map[k + 1][2] === shift) end = cut.map[++k][1];
    const room = end - n.start_ms;
    if (room < Math.min(n.duration_ms, CUT_SHORT_MS)) { hidden.push(n.id); continue; } // the scene changes first
    n.start_ms += shift;
    n.duration_ms = Math.min(n.duration_ms, room);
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

const TIME = /(?:(\d{1,7}):)?(\d{2}):(\d{2})[,.](\d{1,3})/;  // WebVTT may leave out the hours
const ENTITY = /&(amp|lt|gt|quot|apos|nbsp|lrm|rlm);|&#([0-9]+);|&#[xX]([0-9a-fA-F]+);/g;
const NAMED = { amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0", lrm: "\u200e", rlm: "\u200f" };
const entity = (m, name, dec, hex) => {
  if (name) return NAMED[name];
  const cp = dec ? parseInt(dec, 10) : parseInt(hex, 16);
  return cp > 0 && cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF) ? String.fromCodePoint(cp) : m;
};
// A tag that is never closed is read to the end of its line once, not again from every "<" after it: a long line of
// them took the square of its length.
const TAGS = /<[^>]+(>|$)|\{\\[^}]*(\}|$)/g, ANGLE = /<[^>]+(>|$)/g, CURLY = /\{\\[^}]*(\}|$)/g;
const untag = line => line.replace(TAGS, (m, angle, curly) => angle || curly ? "" :
  // nothing after it closes this kind, but the other kind may close
  m.replace(m[0] === "<" ? CURLY : ANGLE, (k, closed) => closed ? "" : k));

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
    if (!Array.isArray(cues) || !cues.some(cueOk)) extra = [];
    else {
      const before = new Map(extra.map(n => [n.id, n.start_ms]));
      const { track: fitted, stats } = sync({ ...community, notes: extra }, cues);
      // Another fit reads these anchors. Move every line onto the same clock as the note, including when matching
      // words (rather than timestamps) identified the speed.
      const scale = SPEEDS.reduce((best, sp) => (Math.abs(sp - stats.speed) < Math.abs(best - stats.speed) ? sp : best));
      extra = fitted.notes.map(n => {
        delete n.sync;
        const moved = n.start_ms - Math.trunc(before.get(n.id) * scale);
        const a = n.anchor && typeof n.anchor === "object" && !Array.isArray(n.anchor) ? n.anchor : {};
        for (const line of [a, ...(Array.isArray(a.near) ? a.near : [])]) {
          if (line && typeof line === "object" && !Array.isArray(line) && isInt(line.cue_start_ms, -(2 ** 53))) {
            const at = line.cue_start_ms;
            line.cue_start_ms = Math.max(0, (scale !== 1 && cueTime(at) ? Math.trunc(at * scale) : at) + moved);
          }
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
  cues = fittingCues(cues);
  if (bundles.every(b => runtimeOf(b) === runtimeOf(bundles[0])) || !cues.length) {
    let merged = clone(bundles[0]);
    for (const b of bundles.slice(1)) merged = mergeBundles(merged, b, cues);
    return merged;
  }
  let merged = {};
  for (const [k, v] of Object.entries(bundles[0])) if (!["notes", "official", "rejected", "editions"].includes(k)) merged[k] = clone(v);
  Object.assign(merged, { notes: [], official: [], reference: { ...obj(bundles[0].reference), runtime_ms: cues.reduce((m, c) => Math.max(m, c.end_ms), 0) } });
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
      else if (k === "MPEGTS" && /^\d{1,18}$/.test(v)) mpegts = Number(v);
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
    if (times.some(m => (m[1] || "").length > 6)) continue;  // an hours figure no video has: skipped, as in every SDK
    const [start, end] = times.map(m => ((+(m[1] || 0) * 60 + +m[2]) * 60 + +m[3]) * 1000 + +m[4].padEnd(3, "0"));
    const body = lines.slice(t + 1).map(l => { l = untag(l); return (vtt ? l.replace(ENTITY, entity) : l).trim(); }).filter(Boolean);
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
const MIN_WIDTH = 21; // the narrowest width a note is re-wrapped at to fill its pages evenly (SPEC 8.1 step 4)
const NBSP = "\u00a0";
const CUT_SHORT_MS = 2000; // a note the next one cuts shorter than this is left out of subtitles (SPEC 8.1 step 5)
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
// Control characters that aren't whitespace: a stray NUL can make a player read the whole file as another encoding
const noControls = t => t.replace(/[\u0000-\u0008\u000e-\u001f\u007f-\u009f]/g, "");

// A line may not start with closing punctuation, or end with opening punctuation (kinsoku shori).
const NO_START = new Set(Array.from("、。，．・：；？！ー）」』】〕〉》〙〗｝］〟’”ゝゞヽヾぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ"));
const NO_END = new Set(Array.from("（「『【〔〈《〘〖｛［〝‘“"));

// Also two columns on screen, but written with spaces between words, so lines break only at spaces: Hangul, and
// emoji (SPEC 2, double-width characters).
const DOUBLE = [[0x1100, 0x115F], [0xA960, 0xA97F], [0xAC00, 0xD7A3], [0x1F300, 0x1F64F], [0x1F680, 0x1F6FF],
  [0x1F900, 0x1F9FF], [0x1FA70, 0x1FAFF]];
export function isDouble(ch) {
  const o = ch.codePointAt(0);
  return o >= 0x1100 && (isWide(ch) || DOUBLE.some(([a, b]) => a <= o && o <= b));
}

/** How wide a line is: double-width characters (Chinese, Japanese, Korean, emoji) count two, others one. */
export function columns(text) {
  let n = 0;
  for (const c of text) n += isDouble(c) ? 2 : 1;
  return n;
}

function units(text) {
  const out = [];
  for (const word of text.split(" ")) {
    let piece = "", sep = " ", prev = "";
    for (const ch of word) {
      if (piece && (isWide(ch) || isWide(prev)) && !NO_START.has(ch) && !NO_END.has(prev)
          && ch !== NBSP && prev !== NBSP) { // never beside a no-break space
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
  for (let w = LINE_WIDTH; w >= MIN_WIDTH; w--) { // never narrower: one very long word can't squeeze the rest
    const cand = wrap(text, w);
    if (cand.length === target) { best = cand; break; }
    if (cand.length > target) break;
    best = cand; // no even wrap yet: the narrowest with as many lines balances them, so no lone last word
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
  notes.forEach((note, k) => {
    // A note ends where the next one starts (a copy that cut a scene can bring two notes closer than they last).
    const duration = k + 1 === notes.length ? note.duration_ms : Math.min(note.duration_ms, notes[k + 1].start_ms - note.start_ms);
    if (duration < Math.min(note.duration_ms, CUT_SHORT_MS)) return; // cut too short to read: the next note takes over
    const body = plain(clean(noControls(note.text)));
    const lead = prefix.trim() ? clean(prefix) : "";
    // A prefix ending in a space stays with the first word (a no-break space, written as a space)
    const join = lead && body && /\s$/.test(prefix) ? NBSP : "";
    let text = lead + join + body;
    // SPEC 8.1 step 2: say it's unchecked AI, with no-break spaces so the label is never split across two lines
    const kept = plain(clean(noControls(label)));
    if (unchecked(note) && kept) text = (text + " (" + kept.replaceAll(" ", "\u00a0") + ")").trim();
    const pl = pages(text);
    if (join) pl[0][0] = pl[0][0].replace(NBSP, " ");
    splitDuration(note.start_ms, duration, pl).forEach(([s, e], i) => { if (e > s) out.push([s, e, pl[i]]); });
  });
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
  for (const c of Array.isArray(dialogue) ? dialogue : []) if (cueOk(c)) events.push([c.start_ms, c.end_ms, "d", c.lines && c.lines.length ? c.lines : [c.text]]);
  const cuts = [...new Set(events.flatMap(([s, e]) => [s, e]))].sort((a, b) => a - b);
  const slices = [];
  for (let k = 0; k + 1 < cuts.length; k++) {
    const a = cuts[k], b = cuts[k + 1];
    const active = events.filter(ev => ev[0] <= a && ev[1] >= b);
    if (!active.length) continue;
    let t = active.filter(ev => ev[2] === "t").flatMap(ev => ev[3]);
    const d = active.filter(ev => ev[2] === "d").flatMap(ev => ev[3]);
    if (italic) t = t.map(l => `<i>${l}</i>`);
    const body = d.concat(t).join("\n"); // the trivia last, at the bottom: it stays put while dialogue comes and goes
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
    this.edition = edition; this.durationMs = durationMs;  // the copy's cut, used until its dialogue says more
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
      if (!cueOk(c)) continue;  // pre-roll can be wholly clipped to zero by a timestamp map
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
    const { track, stats } = sync(this.unfitted, this.cues, { edition: this.edition, durationMs: this.durationMs, live: true });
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
const DATED = /(?<![a-z0-9])(?:18[89][0-9]|19[0-9][0-9]|20[0-9][0-9])([ ._-])(?:0[1-9]|1[0-2])\1(?:0[1-9]|[12][0-9]|3[01])(?![a-z0-9])/gi;
const NUMBERED = /[ ]-[ ]([0-9]{2,4})(?:v[0-9])?(?=$| *[\[(]| +- )/i;
const YEAR_ONLY = /^(?:18[89][0-9]|19[0-9][0-9]|20[0-9][0-9])$/;
const GROUP = /^(?:\s*\[[^\]]*\])+/;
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
// Spaces, dashes, dots, commas and brackets trimmed from both ends, except a bracket that is part of the name:
// "The Office (US)" and "(500) Days of Summer" keep theirs (SPEC Appendix D).
const PAIRS = { "(": ")", "[": "]", "{": "}" };
const JUNK = " \t\n\r\f\v-[](){}.,";
const count = (s, c) => s.split(c).length - 1;
function tidy(s) {
  s = s.replace(/[ \t]+/g, " ").trim();
  while (s && JUNK.includes(s[s.length - 1])) {
    const c = s[s.length - 1], opener = Object.keys(PAIRS).find(o => PAIRS[o] === c);
    if (opener && count(s, opener) >= count(s, c)) break;
    s = s.slice(0, -1);
  }
  while (s && JUNK.includes(s[0])) {
    if (PAIRS[s[0]] && count(s, PAIRS[s[0]]) >= count(s, s[0])) break;
    s = s.slice(1);
  }
  return s;
}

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
  let m = SXXEXX.exec(stem) || NXNN.exec(stem);
  let season = null, episode = null, numbered = false;
  const epNfo = !!nfo && EPISODE_NFO.test(nfo);
  if (m) { season = Number(m[1]); episode = Number(m[2]); }
  else if (epNfo) {
    const s = NFO_NUM.season.exec(nfo), e = NFO_NUM.episode.exec(nfo);
    season = s ? Number(s[1]) : null; episode = e ? Number(e[1]) : null;
  }
  const inSeason = folders.length > 0 && SEASON_DIR.test(tidy(folders[0]));
  if (!m) { // a show named by date, or by a number with no season: an episode, though which one isn't known
    for (const d of stem.matchAll(DATED)) {
      if (inSeason || tidy(cleanName(stem.slice(0, d.index)))) { m = d; break; }
    }
    if (!m) {
      const n = NUMBERED.exec(stem);
      if (n && !YEAR_ONLY.test(n[1]) && ![...stem.slice(n.index + n[0].length).matchAll(YEAR)].length
          && tidy(cleanName(stem.slice(0, n.index).replace(GROUP, "")))
          && (n[1].length > 2 || inSeason || showNfo || GROUP.test(stem))) {
        m = n; numbered = true;
        if (season === null && episode === null) episode = Number(n[1]);
      }
    }
  }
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
    const before = m ? tidy(cleanName(numbered ? stem.slice(0, m.index).replace(GROUP, "") : stem.slice(0, m.index))) : "";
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
    const ease = dt >= 0 ? this._err * Math.max(0, 1 - dt / Math.max(EASE_MS, this.rate > 0 ? -this._err / this.rate : 0)) : this._err;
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
