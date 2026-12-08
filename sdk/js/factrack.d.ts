export type Level = "light" | "medium" | "heavy";
export type NoteSet = "official" | "all";
export interface Pick { set?: NoteSet; level?: Level; lang?: string; categories?: string[];
  /** false leaves out notes that give away something that happens later in the film. */
  spoilers?: boolean }
/** One piece of proof for a note. */
export interface NoteSource { name: string; url: string; quote: string; retrieved?: string }
export interface Anchor { text: string; cue_start_ms?: number; near?: { text: string; cue_start_ms: number }[] }
export interface Note {
  id: string; start_ms: number; duration_ms: number; anchor: Anchor; text: string; category?: string;
  sources: NoteSource[]; origin: "ai" | "human"; reviewed: boolean; translated_from?: string; sync?: { method: string };
}
export interface BundleNote extends Note {
  lang: string; author?: string;
  translations?: Record<string, { text: string; origin: "ai" | "human"; reviewed: boolean; author?: string }>;
}
export interface Title {
  title: string; ids: { imdb?: string; tmdb?: number; tvdb?: number };
  episode?: { season: number; episode: number } | null;
  reference?: { runtime_ms?: number; edition?: string | null; release?: string; hash?: string; size?: number };
  /** Other cuts the notes can be moved to without dialogue (SPEC 3.1, 6.7). */
  editions?: Edition[]; license?: string;
}
/** Another cut: reference times from <= t < to are at t + shift in it; times in no range aren't in it. */
export interface Edition { edition: string; runtime_ms: number; map: [number, number, number][] }
export interface Bundle extends Title { format: "factrack-bundle/0.2"; official: string[]; notes: BundleNote[] }
export interface Track extends Title { format: "factrack/0.2"; language: string; selection: { set: NoteSet; level: Level }; notes: Note[] }
export interface Cue { start_ms: number; end_ms: number; text: string; lines: string[] }
export type Source = "community" | "server" | "both";
export const SOURCES: Source[];
/** source: community (default), server (your factrack-server only) or both (server, then community). */
export interface FetchOptions { season?: number; episode?: number; base?: string; source?: Source; server?: string;
  /** More note repositories ("owner/name" or a files URL), read after `base` and merged with it. */
  extra?: string[];
  /** This copy's dialogue (parseSrt), so notes from repositories timed on another copy can be fitted and added. */
  cues?: Cue[];
  /** Without cues: the copy's cut name (e.g. "Theatrical Cut") and running time, to move notes to that cut (SPEC 6.7). */
  edition?: string | null; durationMs?: number | null;
  fetch?: typeof globalThis.fetch }

export const DIST: string;
export const LEVELS: Record<Level, number>;
export const SETS: NoteSet[];
export const SPEEDS: number[];
export const DEFAULT_PREFIX: string;
/** SPEC 5: the label an AI-written note no person has checked carries wherever it's shown. */
export const UNCHECKED_LABEL: string;
/** SPEC 5: the warning shown near such a note's proof. */
export const UNCHECKED_WARNING: string;
/** SPEC 5: written by AI (origin "ai", or absent) and not reviewed. */
export function unchecked(note: Partial<Note>): boolean;
/** movies/{id} or tv/{show}/s01e02. Throws for an id that isn't tt…, tmdb-… (or tvdb-… for a show). */
export function titlePath(imdb: string, opts?: { season?: number; episode?: number }): string;
export function fetchIndex(opts?: { base?: string; fetch?: typeof globalThis.fetch }): Promise<{ titles: any[] }>;
export function fetchBundle(imdb: string, opts?: FetchOptions): Promise<Bundle | null>;
export function fetchTrack(imdb: string, opts?: FetchOptions & Pick): Promise<Track | null>;
export function compileTrack(bundle: Bundle, pick?: Pick): Track;
export function languages(bundle: Bundle): string[];
export function noteText(note: BundleNote, lang: string): { text: string; origin: string; reviewed: boolean; translated_from?: string } | null;
export function ranked(bundle: Bundle, set: NoteSet): BundleNote[];
/** The notes showing at `ms`. A missing track (no notes for this title) gives an empty list. */
export function notesAt(track: Track | null | undefined, ms: number): Note[];
export function normalize(text: string): string[];
export function similar(a: string, b: string): boolean;
export function sync(track: Track, cues: Cue[]): { track: Track; stats: { notes: number; anchored: number; hidden: string[]; speed: number } };
export const CUT_SLACK_BEFORE_MS: number;
export const CUT_SLACK_AFTER_MS: number;
/** The words that name a cut: "Director's Cut" and "Directors cut" both give {"director"}. */
export function cutKey(name: string | null | undefined): Set<string>;
/** The reference (map null), then each well-formed entry of `editions`. */
export function cuts(track: Track | Bundle): { edition: string | null; runtime_ms: number | null; map: [number, number, number][] | null }[];
/** Which cut a copy is, from its name or else its running time (SPEC 6.7); null when neither tells. */
export function pickCut(track: Track | Bundle, opts?: { edition?: string | null; durationMs?: number | null }): { edition: string | null; runtime_ms: number | null; map: [number, number, number][] | null } | null;
/** Move a track to the copy's cut when there's no dialogue to fit with (SPEC 6.7). */
export function toCut(track: Track, opts?: { edition?: string | null; durationMs?: number | null }): { track: Track; stats: { notes: number; anchored: number; hidden: string[]; speed: number; edition: string | null } };
/** SubRip or WebVTT text (an HLS segment's X-TIMESTAMP-MAP is applied, against `tsZero`). Anything else gives []. */
export function parseSrt(text: string, opts?: { tsZero?: number }): Cue[];
export function fmt(ms: number): string;
export function wrap(text: string, width?: number): string[];
export function pages(text: string): string[][];
export function toSrt(track: Track, opts?: { prefix?: string; top?: boolean; uncheckedLabel?: string }): string;
export function toCombinedSrt(track: Track, dialogue: Cue[], opts?: { prefix?: string; italic?: boolean; uncheckedLabel?: string }): string;
export class NoteTimeline {
  constructor(track: Track, onChange: (note: Note | null) => void);
  current: Note | null;
  update(ms: number): Note | null;
}

export const COMMUNITY_REPO: string;
/** The community's "Add a trivia note" form fields for a note, in order. */
export function contributeParams(note: any, title: any): [string, string][];
/** A link to the community's note form, already filled in with this note. Show as a button or a QR code. */
export function contributeUrl(note: any, title: any, opts?: { repo?: string }): string;
export interface Ratings { issue?: string; notes: Record<string, { url: string; up: number; down: number }>; }
export function fetchRatings(imdb: string, opts?: { season?: number; episode?: number; base?: string; fetch?: typeof globalThis.fetch }): Promise<Ratings>;
export type Tier = "bronze" | "silver" | "gold" | "platinum";
export const TIERS: Tier[];
export const TIER_NAMES: Record<Tier, string>;
/** What the next tier needs (SPEC 3.8): `need` is a code such as "coverage", "gap", "master", "proof", "timing". */
export interface QualityNeed { need: string; [detail: string]: unknown }
export interface Quality { tier: Tier | null; next: QualityNeed[] }
export function fetchQuality(imdb: string, opts?: { season?: number; episode?: number; base?: string; fetch?: typeof globalThis.fetch }): Promise<Record<string, Quality>>;
export function rateUrl(noteId: string, ratings: Ratings | null | undefined): string | null;

export const CATEGORY_GROUPS: Record<"trivia" | "goofs" | "details" | "other", string[]>;
/** Every category and the name to show people. */
export const CATEGORIES: Record<string, string>;
/** Categories and group names (e.g. ["goofs", "music"]) to the sorted list of categories they cover. */
export function expandCategories(names: string[]): string[];
export function repoBase(repo: string): string;
export function mergeBundles(own: Bundle | null, community: Bundle | null, cues?: Cue[]): Bundle | null;
export function mergeAll(bundles: (Bundle | null)[], cues?: Cue[]): Bundle | null;
/** The track as WebVTT, for browsers, HLS and Apple players. */
export function toVtt(track: Track, opts?: { prefix?: string; top?: boolean; uncheckedLabel?: string }): string;
/** parseSrt reads WebVTT too; this is the same function. */
export function parseVtt(text: string, opts?: { tsZero?: number }): Cue[];
export function columns(text: string): number;
export function isWide(ch: string): boolean;
export function usable(note: unknown): boolean;

/** The MPEG-TS time an HLS stream starts at (SPEC 6.1), used for X-TIMESTAMP-MAP. */
export const TS_ZERO: number;
/** A track fitted to this copy as its dialogue arrives (SPEC 6.5). */
export class Session {
  constructor(track: Track | null, opts?: { tsZero?: number; refetch?: ((pick: Pick) => Promise<Track | null>) | null;
    /** The copy's cut, to show notes moved to it until dialogue arrives (SPEC 6.7). */
    edition?: string | null; durationMs?: number | null });
  /** What to show now: fitted notes up to the end of the dialogue so far, or the track as fetched before any. */
  track: Track | null;
  /** false until some dialogue has arrived. */
  fitted: boolean;
  stats: { notes: number; anchored: number; hidden: string[]; speed: number } | null;
  cues: Cue[];
  /** SubRip or WebVTT text: a whole file, or one HLS segment. */
  addSubtitles(text: string): this;
  addCues(cues: Cue[]): this;
  /** Another set, level or language: fetched again, then fitted on the dialogue so far. */
  change(pick?: Pick): Promise<this>;
}
/** Fetch the track for what's playing (options as for fetchTrack) and return a Session to feed its dialogue to. */
export function openSession(imdb: string, opts?: FetchOptions & Pick & { tsZero?: number }): Promise<Session>;

/** What identify() found (SPEC Appendix D). key is null when only a search by title and year, or the viewer, can tell. */
export interface Identified {
  kind: "movie" | "episode";
  key: string | null;
  ids: { imdb?: string; tmdb?: number; tvdb?: number };
  title: string;
  year: number | null;
  season: number | null;
  episode: number | null;
  by: "tag" | "nfo" | "name";
}
export const VIDEO_EXTENSIONS: string[];
/** What a video file is, from its path; nfo is the .nfo beside it, showNfo the show folder's tvshow.nfo. */
export function identify(path: string, opts?: { nfo?: string | null; showNfo?: string | null }): Identified;
export const HASH_CHUNK: number;
/** The OpenSubtitles hash: the file's size and its first and last 64 KiB. */
export function hashParts(size: number, head: Uint8Array, tail: Uint8Array): string;

/** Following playback on another screen (SPEC 10.2). */
export type PlaybackState = "playing" | "paused" | "buffering" | "stopped";
export const PLAYBACK_STATES: PlaybackState[];
export const JUMP_MS: number;
export const EASE_MS: number;
export const STALE_MS: number;
export interface FollowView {
  item: string | null;
  state: PlaybackState | "lost";
  position_ms: number;
  current: string | null;
  seen: string[];
  skipped: string[];
}
export class Follower {
  constructor(notes?: Note[] | null);
  item: string | null;
  state: PlaybackState;
  setNotes(notes: Note[] | null): this;
  report(at: number, item: string | null, state: PlaybackState, positionMs: number, rate?: number):
    "start" | "stop" | "jump" | "state" | "ease" | "same";
  at(at: number): FollowView;
}
export interface NowPlayingSession {
  id: string;
  mine: boolean;
  state: PlaybackState;
  player?: { id: string; name?: string; product?: string };
  [key: string]: unknown;
}
export function pickSession<S extends NowPlayingSession>(sessions: S[] | null, player?: string | null):
  { session: S | null; ask: S[] };

/** SPEC 6.8: codes a phone listens for. Never the words. */
export interface ListenFile {
  format: "factrack-listen/0.1";
  lang: string;
  lines: { t: number; c: [number, number][] }[];
}
export const LISTEN_BITS: number;
export const LISTEN_RUN: number;
export const LISTEN_MIN_WORDS: number;
export const LISTEN_SPACING_MS: number;
export const LISTEN_ELSEWHERE_MS: number;
export const LISTEN_CONFIRM_MS: number;
export const LISTEN_PACE_MS: number;
export function listenCode(path: string, words: string[]): number;
export function makeListen(path: string, cues: Cue[], lang?: string): ListenFile;
export function fetchListen(imdb: string, opts?: { season?: number; episode?: number; lang?: string; base?: string; fetch?: typeof fetch }): Promise<ListenFile | null>;
export type ListenDid = "none" | "sync" | "same" | "sure" | "doubt" | "move";
export class Listener {
  constructor(listen: ListenFile | null, path: string);
  state: "listening" | "synced" | "sure";
  speed: number;
  heard(words: [number, string][]): ListenDid;
  at(atMs: number): { state: "listening" | "synced" | "sure"; position_ms: number | null; speed: number };
}
