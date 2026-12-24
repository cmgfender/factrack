/// Factrack for Dart and Flutter apps (Plezy and friends): fetch, pick Light / Medium / Heavy, fit to the
/// user's copy, render as subtitles. Must give identical results to the Python reference on tests/vectors.
///
/// ```dart
/// import 'package:factrack/factrack.dart' as factrack;
///
/// final track = await factrack.fetchTrack('tt0111161', level: 'light');   // one GET, ready to play
/// final now = factrack.notesAt(track!, position.inMilliseconds);          // what to show right now
///
/// // More control: every note, then pick and fit to this exact file's dialogue.
/// final bundle = await factrack.fetchBundle('tt0111161');
/// var t = factrack.compileTrack(bundle!, set: 'all', level: 'heavy', lang: 'en');
/// t = factrack.sync(t, factrack.parseSrt(dialogueSrt)).track;
/// ```
library factrack;

import 'dart:async' show TimeoutException;
import 'dart:convert';
import 'dart:math' show max, min;
import 'dart:typed_data' show BytesBuilder;

import 'package:http/http.dart' as http;

const communityRepo = 'cmgfender/factrack';
const dist = 'https://raw.githubusercontent.com/$communityRepo/dist';
const levels = {'light': 12 * 60000, 'medium': 5 * 60000, 'heavy': 20000};
const sets = ['official', 'all'];

/// What kind of fact a note is, in groups an app can offer as switches. A note without one counts as "other".
const categoryGroups = {
  'trivia': ['production', 'cast', 'music', 'location', 'adaptation', 'history', 'reception'],
  'goofs': ['continuity', 'factual-error', 'crew-visible', 'anachronism', 'revealing-mistake'],
  'details': ['easter-egg', 'reference', 'quote'],
  'other': ['other'],
};

/// Every category and the name to show people.
const categories = {
  'production': 'Behind the scenes', 'cast': 'Cast and casting', 'music': 'Music and sound',
  'location': 'Filming locations', 'adaptation': 'Changes from the source material', 'history': 'The real history',
  'reception': 'Box office and awards', 'continuity': 'Continuity errors', 'factual-error': 'Factual errors',
  'crew-visible': 'Crew or equipment in shot', 'anachronism': 'Anachronisms',
  'revealing-mistake': 'Revealing mistakes', 'easter-egg': 'Easter eggs and hidden details',
  'reference': 'References and homages', 'quote': 'About this line', 'other': 'Other',
};

/// Categories and group names (e.g. ['goofs', 'music']) to the sorted list of categories they cover.
List<String> expandCategories(Iterable<String> names) {
  final out = <String>{};
  for (final name in names) {
    if (categoryGroups.containsKey(name)) {
      out.addAll(categoryGroups[name]!);
    } else if (categories.containsKey(name)) {
      out.add(name);
    } else {
      throw ArgumentError('unknown category "$name"');
    }
  }
  return out.toList()..sort();
}
const _titleFields = ['title', 'ids', 'episode', 'reference', 'editions', 'license'];

typedef Json = Map<String, dynamic>;

Json _clone(Json o) => jsonDecode(jsonEncode(o)) as Json;

// ------------------------------------------------------------ where things live

final _key = RegExp(r'^(tt\d{1,12}|tmdb-\d{1,12})$');
final _showKey = RegExp(r'^(tt\d{1,12}|tmdb-\d{1,12}|tvdb-\d{1,12})$'); // SPEC 2: a show may also go by its TVDB id

/// movies/tt0111161, or tv/tt0903747/s01e02. Throws [ArgumentError] for an id that isn't an IMDb id (tt…) or
/// tmdb-{id}, or a season without an episode (or the other way round).
String titlePath(String imdb, {int? season, int? episode}) {
  if (!(season != null || episode != null ? _showKey : _key).hasMatch(imdb)) {
    throw ArgumentError('not a title id: "$imdb" (expected an IMDb id like tt0111161, or tmdb-123)');
  }
  if ((season == null) != (episode == null)) {
    throw ArgumentError('give both season and episode for an episode, or neither for a movie');
  }
  if (season != null && episode != null) {
    if (season < 0 || episode < 0) throw ArgumentError('season and episode must be 0 or more');
    return 'tv/$imdb/s${season.toString().padLeft(2, '0')}e${episode.toString().padLeft(2, '0')}';
  }
  return 'movies/$imdb';
}

/// SPEC 12: files over 16 MB, and bundles of more than 10,000 notes, are refused.
const maxFileBytes = 16 * 1024 * 1024, maxNotes = 10000;

Future<dynamic> _getJson(String url, http.Client? client) async {
  final c = client ?? http.Client();
  try {
    final http.StreamedResponse r;
    try {  // a server that never answers mustn't hang the player
      r = await c.send(http.Request('GET', Uri.parse(url))).timeout(const Duration(seconds: 20));
    } catch (e) {
      throw Exception("Factrack: couldn't reach $url ($e)");
    }
    if (r.statusCode == 404) {
      r.stream.listen(null).cancel();
      return null;
    }
    if (r.statusCode != 200) {
      r.stream.listen(null).cancel();
      throw Exception('Factrack: $url answered ${r.statusCode}');
    }
    final tooBig = Exception('Factrack: $url is larger than 16 MB, so it was refused');
    if ((r.contentLength ?? 0) > maxFileBytes) {
      r.stream.listen(null).cancel();
      throw tooBig;
    }
    final bytes = BytesBuilder(copy: false);
    try {  // read at most 16 MB: a hostile repository can't fill the memory
      await for (final chunk in r.stream.timeout(const Duration(seconds: 20))) {
        bytes.add(chunk);
        if (bytes.length > maxFileBytes) throw tooBig;
      }
    } on TimeoutException catch (e) {
      throw Exception("Factrack: couldn't reach $url ($e)");
    }
    final Object? data;
    try {
      // SPEC 11.1: 1000.0 in a file is the whole number 1000, as it is to a JavaScript or Swift reader.
      data = jsonDecode(utf8.decode(bytes.takeBytes()),
          reviver: (_, v) => v is double && v.isFinite && v == v.truncateToDouble() && v.abs() < 9007199254740992 ? v.toInt() : v);
    } on FormatException {
      throw Exception("Factrack: $url didn't send Factrack data (is the address right?)");
    }
    if (data is Map && data['notes'] is List && (data['notes'] as List).length > maxNotes) {
      throw Exception('Factrack: $url has more than $maxNotes notes, so it was refused');
    }
    return data;
  } finally {
    if (client == null) c.close();
  }
}

/// Every title with notes, its languages and how many notes each level shows.
Future<Json> fetchIndex({String base = dist, http.Client? client}) async =>
    (await _getJson('$base/index.json', client) as Json?) ?? {'titles': []};

/// The community's 👍/👎 for a title's notes: {"issue": url, "notes": {id: {"url", "up", "down"}}}. Not part of
/// the format, only a hint: {"notes": {}} when a repository has none, and never an error for a missing file.
Future<Json> fetchRatings(String imdb,
    {int? season, int? episode, String base = dist, http.Client? client}) async {
  final path = titlePath(imdb, season: season, episode: episode);
  try {
    final got = await _getJson('$base/$path/ratings.json', client);
    if (got is Map && got['notes'] is Map) return Map<String, dynamic>.from(got);
  } catch (_) {}
  return {'notes': <String, dynamic>{}};
}

/// Quality tiers (SPEC 3.8), best last. Repositories grade titles; apps only read the result.
const tiers = ['bronze', 'silver', 'gold', 'platinum'];
const tierNames = {'bronze': 'Bronze', 'silver': 'Silver', 'gold': 'Gold', 'platinum': 'Platinum'};

/// A title's {path}/quality.json: {lang: {tier, next}}, where `next` lists what the next tier needs. {} when the
/// repository doesn't grade titles. The tier alone is also in the index entry's `quality`.
Future<Json> fetchQuality(String imdb,
    {int? season, int? episode, String base = dist, http.Client? client}) async {
  final path = titlePath(imdb, season: season, episode: episode);
  try {
    final got = await _getJson('$base/$path/quality.json', client);
    if (got is Map) return Map<String, dynamic>.from(got);
  } catch (_) {}
  return <String, dynamic>{};
}

/// Where a viewer rates this note (👍 or 👎 on GitHub): a "Rate this note" button or QR code next to the
/// contribute link. null when the note can't be rated yet.
String? rateUrl(String noteId, Json? ratings) {
  final notes = ratings?['notes'];
  final v = notes is Map ? notes[noteId] : null;
  final url = v is Map ? v['url'] : null;
  return url is String && url.startsWith('https://github.com/') ? url : null;
}

const _aiOriginAnswer = 'An AI, and I checked it against the proof';
const _spoilerAnswer = 'Yes, it gives away something later';
String _pad2(int n) => n.toString().padLeft(2, '0');

/// SPEC 2: the IMDb id, else tmdb-{id}, else (a show) tvdb-{id}; the form's ID field takes any of them.
String _titleKey(Json title) {
  final ids = title['ids'] is Map ? title['ids'] as Map : const {};
  if (ids['imdb'] != null && '${ids['imdb']}'.isNotEmpty) return '${ids['imdb']}';
  if (ids['tmdb'] != null) return 'tmdb-${ids['tmdb']}';
  return ids['tvdb'] != null && title['episode'] != null ? 'tvdb-${ids['tvdb']}' : '';
}

/// The fields of the community's "Add a trivia note" form, filled in from a note (see [contributeUrl]).
List<MapEntry<String, String>> contributeParams(Json note, Json title) {
  final ms = note['start_ms'] as int;
  final sources = note['sources'] is List ? note['sources'] as List : const [];
  final src = sources.isEmpty ? const {} : _obj(sources.first);
  final e = _obj(title['episode']);
  bool whole(Object? v) => v is int && v >= 0;
  final ep = whole(e['season']) && whole(e['episode']) ? e : null; // a damaged title: no episode
  final text = note['text'] as String;
  return [
    const MapEntry('template', 'note.yml'),
    const MapEntry('labels', 'note'),
    MapEntry('title', 'Note: ${String.fromCharCodes(text.runes.take(60))}'),
    MapEntry('imdb', _titleKey(title)),
    MapEntry('film', _strOr(title['title'], '')),
    MapEntry('episode', ep == null ? '' : 'S${_pad2(ep['season'] as int)}E${_pad2(ep['episode'] as int)}'),
    MapEntry('time', '${ms ~/ 3600000}:${_pad2(ms ~/ 60000 % 60)}:${_pad2(ms ~/ 1000 % 60)}'),
    MapEntry('line', _strOr(_obj(note['anchor'])['text'], '')),
    MapEntry('text', text),
    MapEntry('source', _strOr(src['name'], '')),
    MapEntry('url', _strOr(src['url'], '')),
    MapEntry('quote', _strOr(src['quote'], '')),
    MapEntry('category', _strOr(note['category'], 'other')),
    MapEntry('lang', _strOr(note['lang'], _strOr(title['language'], 'en'))),
    MapEntry('origin', note['origin'] == 'ai' ? _aiOriginAnswer : 'Me'),
    if (note['spoiler'] == true) const MapEntry('spoiler', _spoilerAnswer),
  ];
}

/// A link that opens the community's "Add a trivia note" form already filled in with this note, its moment and
/// its proof. Submitting it makes the pull request; nobody needs git. Show it as a button, or a QR code on a TV.
String contributeUrl(Json note, Json title, {String repo = communityRepo}) {
  final q = contributeParams(note, title)
      .map((e) => '${Uri.encodeQueryComponent(e.key)}=${Uri.encodeQueryComponent(e.value)}')
      .join('&');
  return 'https://github.com/$repo/issues/new?$q';
}

/// Where notes come from. community: the shared repository. server: your own factrack-server only.
/// both: your server, which adds the community notes fitted to its copy; the community if the server has none.
const sources = ['community', 'server', 'both'];

/// Where a note repository's files are read from: "owner/name" (on GitHub) or a files URL as is.
String repoBase(String repo) => RegExp(r'^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$').hasMatch(repo)
    ? 'https://raw.githubusercontent.com/$repo/dist'
    : repo.replaceAll(RegExp(r'/+$'), '');

Future<Json?> _community(String path, String file, String base, List<String> extra, List<Cue>? cues,
    Map<String, String>? pick, http.Client? client) async {
  if (extra.isEmpty && !(pick != null && _narrows(pick))) return await _getJson('$base/$path/$file', client) as Json?;
  final bundles = <Json?>[];
  for (final b in [base, ...extra]) {
    try {
      bundles.add(await _getJson('${repoBase(b)}/$path/bundle.json', client) as Json?);
    } catch (e) {
      if (b == base) rethrow; // an extra repository that's down is skipped
    }
  }
  final merged = mergeAll(bundles, cues);
  if (merged == null || pick == null) return merged;
  return compileTrack(merged,
      set: pick['set']!,
      level: pick['level']!,
      lang: pick['lang']!,
      categories: _pickCategories(pick),
      spoilers: pick['spoilers'] != 'false');
}

// A pick travels as strings: categories comma-separated ('' for every kind), spoilers 'true' or 'false'.
List<String> _pickCategories(Map<String, String> pick) =>
    (pick['categories'] ?? '').split(',').where((c) => c.isNotEmpty).toList();

/// Does a pick ask for only some categories, or no spoilers? The ready-made files have every kind of note.
bool _narrows(Map<String, String> pick) => _pickCategories(pick).isNotEmpty || pick['spoilers'] == 'false';

/// The server's ?categories= and ?spoilers= (SPEC 10), left out when they don't narrow anything.
String _pickQuery(Map<String, String> pick) =>
    (_pickCategories(pick).isEmpty ? '' : '&categories=${_pickCategories(pick).join(',')}') +
    (pick['spoilers'] == 'false' ? '&spoilers=false' : '');

Future<Json?> _fromSource(
    String source, String? server, String serverPath, Future<Json?> Function() community, http.Client? client) async {
  if (!sources.contains(source)) throw ArgumentError('source must be one of ${sources.join(', ')}');
  if (source == 'community') return await community();
  if (server == null || server.isEmpty) {
    throw ArgumentError('source "$source" needs server, the address of your factrack-server');
  }
  final sep = serverPath.contains('?') ? '&' : '?';
  final root = server.replaceAll(RegExp(r'/+$'), '');
  Json? found;
  try {
    found = await _getJson('$root/api/v1/tracks/$serverPath${sep}source=$source', client) as Json?;
  } catch (e) {
    if (source == 'server') rethrow; // with both, a server that's down falls back to the community
  }
  if (found != null || source == 'server') return found;
  return await community();
}

/// The title, its official master and every note; null if nobody has written notes for it yet.
/// [extra]: more note repositories ("owner/name" or a files URL), read after [base] and merged with it. Pass
/// [cues] (this copy's dialogue, from [parseSrt]) so notes timed on a different copy can be fitted and added.
Future<Json?> fetchBundle(String imdb,
    {int? season,
    int? episode,
    String base = dist,
    String source = 'community',
    String? server,
    List<String> extra = const [],
    List<Cue>? cues,
    http.Client? client}) {
  final path = titlePath(imdb, season: season, episode: episode);
  return _fromSource(source, server, '$path/bundle',
      () => _community(path, 'bundle.json', base, extra, cues, null, client), client);
}

/// A ready-to-play track: one GET, nothing to compute (with [extra] repositories, built here from them all).
/// [categories] (e.g. ['goofs']) and `spoilers: false` pick as [compileTrack] does; from the community that reads
/// the title's bundle and picks here, because the ready-made files hold every kind of note.
/// Pass [cues] (this copy's dialogue, from [parseSrt]) to get it already fitted to this copy, from any source: the
/// same as calling [sync] on the result. Call [sync] yourself instead when you want its stats.
/// Without [cues], pass what you know of the copy, its [edition] name (e.g. "Theatrical Cut") or its running time
/// [durationMs], and a title timed on another cut is moved to this one ([toCut], SPEC 6.7).
Future<Json?> fetchTrack(String imdb,
    {int? season,
    int? episode,
    String set = 'official',
    String level = 'medium',
    String lang = 'en',
    List<String>? categories,
    bool spoilers = true,
    String base = dist,
    String source = 'community',
    String? server,
    List<String> extra = const [],
    List<Cue>? cues,
    String? edition,
    int? durationMs,
    http.Client? client}) async {
  final path = titlePath(imdb, season: season, episode: episode);
  expandCategories(categories ?? const []); // an unknown name is an error here, whatever the source (SPEC 3.3)
  final pick = {
    'set': set,
    'level': level,
    'lang': lang,
    'categories': (categories ?? const []).join(','),
    'spoilers': '$spoilers'
  };
  final track = await _fromSource(source, server, '$path?set=$set&level=$level&lang=$lang${_pickQuery(pick)}',
      () => _community(path, '$set-$level.$lang.json', base, extra, cues, pick, client), client);
  if (track != null && cues != null && cues.isNotEmpty) return sync(track, cues, edition: edition, durationMs: durationMs).track;
  if (track != null && ((edition ?? '').isNotEmpty || (durationMs ?? 0) != 0)) {
    return toCut(track, edition: edition, durationMs: durationMs).track;
  }
  return track;
}

// ------------------------------------------------------------ picking notes

/// Strings compare by Unicode code point (SPEC 2), which isn't what [String.compareTo] does beyond U+FFFF.
int _cmpStr(String a, String b) {
  final x = a.runes.toList(), y = b.runes.toList();
  for (var i = 0; i < x.length && i < y.length; i++) {
    if (x[i] != y[i]) return x[i] < y[i] ? -1 : 1;
  }
  return x.length.compareTo(y.length);
}

String _str(dynamic v, String d) => (v is String && v.isNotEmpty) ? v : d;

/// Can a reader use this note at all? Anything else is skipped, never an error (SPEC 11.1).
bool usable(dynamic n) =>
    n is Map &&
    n['id'] is String &&
    (n['id'] as String).isNotEmpty &&
    n['start_ms'] is int &&
    (n['start_ms'] as int) >= 0 &&
    n['duration_ms'] is int &&
    (n['duration_ms'] as int) >= 1 &&
    n['text'] is String &&
    (n['text'] as String).isNotEmpty;

Map _translationsOf(Map n) => n['translations'] is Map ? n['translations'] as Map : const {};

Json? noteText(Json note, String lang) {
  final own = _str(note['lang'], 'en');
  if (own == lang) {
    return {'text': note['text'], 'origin': _str(note['origin'], 'ai'), 'reviewed': note['reviewed'] == true};
  }
  final tr = _translationsOf(note)[lang];
  if (tr is Map && tr['text'] is String && (tr['text'] as String).isNotEmpty) {
    return {
      'text': tr['text'],
      'origin': _str(tr['origin'], 'ai'),
      'reviewed': tr['reviewed'] == true,
      'translated_from': own,
    };
  }
  return null;
}

List<Json> ranked(Json bundle, String set) {
  final byId = <String, Json>{};
  final notes = bundle['notes'];
  for (final n in notes is List ? notes : const []) {
    if (usable(n) && !byId.containsKey(n['id'])) byId[n['id'] as String] = (n as Map).cast<String, dynamic>();
  }
  final official = <Json>[];
  final listed = <String>{};
  final off = bundle['official'];
  for (final id in off is List ? off : const []) {
    if (id is String && byId.containsKey(id) && listed.add(id)) official.add(byId[id]!);
  }
  if (set == 'official') return official;
  final rest = byId.values.where((n) => !listed.contains(n['id'])).toList()
    ..sort((a, b) {
      final ka = [a['reviewed'] == true ? 0 : 1, a['origin'] == 'human' ? 0 : 1, a['start_ms'] as int];
      final kb = [b['reviewed'] == true ? 0 : 1, b['origin'] == 'human' ? 0 : 1, b['start_ms'] as int];
      for (var i = 0; i < ka.length; i++) {
        if (ka[i] != kb[i]) return ka[i] - kb[i];
      }
      return _cmpStr(a['id'] as String, b['id'] as String);
    });
  return [...official, ...rest];
}

/// Pick the notes for one set, level and language, optionally only some [categories] or groups (e.g. ['goofs']).
/// Returns a ready-to-play track (factrack/0.2).
Json compileTrack(Json bundle,
    {String set = 'official',
    String level = 'medium',
    String lang = 'en',
    List<String>? categories,
    bool spoilers = true}) {
  if (!sets.contains(set)) throw ArgumentError('set must be one of $sets');
  final wanted = categories != null && categories.isNotEmpty ? expandCategories(categories) : null;
  // Nobody has checked and ranked this title's notes yet: show them all rather than none.
  if (set == 'official' && ranked(bundle, 'official').isEmpty) set = 'all';
  final gap = levels[level];
  if (gap == null) throw ArgumentError('level must be one of ${levels.keys}');
  final chosen = <Json>[];
  for (final note in ranked(bundle, set)) {
    final cat = note['category'];
    if (wanted != null && !wanted.contains(cat is String && cat.isNotEmpty ? cat : 'other')) continue;
    if (!spoilers && note['spoiler'] == true) continue; // it gives away something that happens later
    final words = noteText(note, lang);
    if (words == null) continue;
    final s = note['start_ms'] as int, e = s + (note['duration_ms'] as int);
    final clash = chosen.any((c) {
      final cs = c['start_ms'] as int, ce = cs + (c['duration_ms'] as int);
      return (s - cs).abs() < gap || (s < ce && cs < e);
    });
    if (clash) continue;
    final out = <String, dynamic>{};
    note.forEach((k, v) {
      if (!const ['lang', 'translations', 'author', 'format'].contains(k)) out[k] = v;
    });
    out.addAll(words);
    chosen.add(out);
  }
  chosen.sort((a, b) {
    final d = (a['start_ms'] as int) - (b['start_ms'] as int);
    return d != 0 ? d : _cmpStr(a['id'] as String, b['id'] as String);
  });
  final track = <String, dynamic>{'format': 'factrack/0.2'};
  for (final k in _titleFields) {
    if (bundle.containsKey(k)) track[k] = bundle[k];
  }
  track['language'] = lang;
  track['selection'] = <String, dynamic>{
    'set': set,
    'level': level,
    if (wanted != null) 'categories': wanted,
    if (!spoilers) 'spoilers': false,
  };
  track['notes'] = chosen;
  return track;
}

List<String> languages(Json bundle) {
  final langs = <String>{};
  final notes = bundle['notes'];
  for (final n in notes is List ? notes : const []) {
    if (!usable(n)) continue;
    langs.add(_str(n['lang'], 'en'));
    _translationsOf(n as Map).forEach((k, v) {
      if (k is String && v is Map && v['text'] is String && (v['text'] as String).isNotEmpty) langs.add(k);
    });
  }
  return langs.toList()..sort(_cmpStr);
}

/// Notes on screen at [ms] (zero or one in a compiled track). A title nobody has written notes for (null) has
/// none, so a player can call this on every tick without checking first.
List<Json> notesAt(Json? track, int ms) {
  final notes = track?['notes'];
  if (notes is! List) return [];
  return [
    for (final n in notes)
      if (usable(n) && (n['start_ms'] as int) <= ms && ms < (n['start_ms'] as int) + (n['duration_ms'] as int))
        (n as Map).cast<String, dynamic>()
  ];
}

// ------------------------------------------------------------ matching dialogue lines

const _foldFrom =
    'ςàáâãäåçèéêëìíîïñòóôõöùúûüýÿāăąćĉċčďēĕėęěĝğġģĥĩīĭįĵķĺļľŀńņňŉōŏőŕŗřśŝşšţťũūŭůűųŵŷźżžſơưǎǐǒǔǖǘǚǜǟǡǧǩǫǭǰǵǹǻȁȃȅȇȉȋȍȏȑȓȕȗșțȟȧȩȫȭȯȱȳ';
const _foldTo =
    'σaaaaaaceeeeiiiinooooouuuuyyaaaccccdeeeeegggghiiiijkllllnnnnooorrrssssttuuuuuuwyzzzsouaiouuuuuaagkoojgnaaaeeiioorruusthaeooooy';
final Map<int, int> _fold = () {
  final from = _foldFrom.runes.toList(), to = _foldTo.runes.toList();
  return {for (var i = 0; i < from.length; i++) from[i]: to[i]};
}();
final _alnum = RegExp(r'[\p{L}\p{N}]', unicode: true);

/// Words of a line for matching: lowercase, accents folded, anything but letters and digits is a space.
// Chinese and Japanese write without spaces, so each of their characters counts as a word when matching lines, may
// start a new subtitle line, and takes two columns of width (SPEC 2, "Wide scripts").
const _wide = [
  [0x2E80, 0x2FFF], [0x3001, 0x303F], [0x3040, 0x31FF], [0x3400, 0x4DBF], [0x4E00, 0x9FFF], //
  [0xF900, 0xFAFF], [0xFE30, 0xFE4F], [0xFF00, 0xFFEF], [0x20000, 0x3FFFF],
];
bool _isWideRune(int o) => _wide.any((r) => r[0] <= o && o <= r[1]);
bool isWide(String ch) => _isWideRune(ch.runes.first);

List<String> normalize(String text) {
  final sb = StringBuffer();
  // Dart lowercases İ (U+0130) to a plain i; the full mapping every other library uses is i + U+0307 (SPEC 6.2).
  for (final r in text.replaceAll('\u0130', 'i\u0307').toLowerCase().runes) {
    final f = _fold[r] ?? r;
    final c = String.fromCharCode(f);
    sb.write(_alnum.hasMatch(c) ? (_isWideRune(f) ? ' $c ' : c) : ' ');
  }
  return sb.toString().split(RegExp(r'\s+')).where((w) => w.isNotEmpty).toList();
}

/// Do two subtitle lines say the same thing? Tolerates splits, small rewordings and punctuation.
bool similar(String a, String b) => _similarWords(normalize(a), normalize(b));

bool _similarWords(List<String> wa, List<String> wb) {
  if (wa.isEmpty || wb.isEmpty) return false;
  if (wa.join(' ') == wb.join(' ')) return true;
  final short = wa.length <= wb.length ? wa : wb, long = wa.length <= wb.length ? wb : wa;
  if (short.length < 3) return false;
  if (' ${long.join(' ')} '.contains(' ${short.join(' ')} ')) return true;
  final pool = <String, int>{};
  for (final w in long) {
    pool[w] = (pool[w] ?? 0) + 1;
  }
  var common = 0;
  for (final w in short) {
    if ((pool[w] ?? 0) > 0) {
      pool[w] = pool[w]! - 1;
      common++;
    }
  }
  if (short.length >= 4 && common * 10 >= 9 * short.length) return true;
  return common * 2 * 10 >= 8 * (short.length + long.length);
}

// ------------------------------------------------------------ fitting to a copy

const _agreeMs = 1500, _windowMs = 15 * 60000, _joinGapMs = 1500, _wrongLineMs = 10000;
const _wrongRatio = 4; // a match this many times further from both neighbours than they are from each other is wrong
const _besideMs = 5000; // how far from where its note was matched a line beside it is looked for
const _anywhereMinWords = 3; // a line looked for in the whole copy needs this many words
const _nearMinWords = 2; // a one-word near line ("No!") is said all through a film: never tried
const _enoughNotes = 8; // with this many notes to go by, one or two matches among many absences are chance
const _beforeStartMs = 20000; // a note moved back past a copy's start by this much isn't in it (a trimmed logo is shorter)
const _longCutMs = 20 * 60000; // few copies lack this much in one go; an incomplete subtitle file does
const _orderSlackMs = 5000; // notes pinned to neighbouring lines may trade places by this much
const _longOdds = 20; // a clock with this many times more subtitles behind it outweighs a line that disagrees
const speeds = [1.0, 24000 / 25025, 25025 / 24000];

/// The copy's lines, indexed by word: every line is read once, and a line is compared only with those that could say
/// the same thing (two lines of 3 words or more need at least 3 in common, shorter ones have to be the same).
/// Comparing every line with every cue took seconds on a film in another language.
class _Lines {
  final Iterable<MapEntry<int, String>> Function() _source;
  late final List<MapEntry<int, List<String>>> _lines = [
    for (final l in _source()) MapEntry(l.key, normalize(l.value))
  ];

  /// word -> line numbers, once per time it's said; a whole short line -> line numbers
  late final Map<String, List<int>> _index = () {
    final out = <String, List<int>>{};
    for (var i = 0; i < _lines.length; i++) {
      final line = _lines[i].value;
      for (final key in line.length < 3 ? [' ${line.join(' ')}'] : line) {
        (out[key] ??= []).add(i);
      }
    }
    return out;
  }();

  _Lines(this._source);

  /// The start of every line that says the same thing as [words], in no set order.
  Iterable<int> saying(List<String> words) sync* {
    if (words.isEmpty) return;
    if (words.length < 3) {
      for (final i in _index[' ${words.join(' ')}'] ?? const <int>[]) {
        yield _lines[i].key;
      }
      return;
    }
    final counts = <int, int>{};
    for (final w in words.toSet()) {
      for (final i in _index[w] ?? const <int>[]) {
        final n = counts[i] = (counts[i] ?? 0) + 1;
        if (n == 3 && _similarWords(words, _lines[i].value)) yield _lines[i].key;
      }
    }
  }
}

class Cue {
  final int startMs, endMs;
  final String text;
  final List<String> lines;
  const Cue(this.startMs, this.endMs, this.text, this.lines);
}

class SyncResult {
  final Json track;
  final Json stats;
  const SyncResult(this.track, this.stats);
}

/// Where this copy says [text] within 15 minutes of [expected]: the start for exactly one place, null for none
/// or several (a repeated line like "Zihuatanejo." can't pin a moment). Single cues first, then joined pairs.
const _ambiguous = -1; // the line was found several times

/// The one start time where the copy says [text], [_ambiguous], or null when it isn't there at all.
/// A null [expected] looks anywhere in the copy. Cues that all start within [_agreeMs] are one place, the first of
/// them: a line split over two cues, or a file that has every cue twice.
int? _match(String text, int? expected, List<_Lines> groups) {
  final words = normalize(text);
  for (final group in groups) {
    int? first, last;
    for (final start in group.saying(words)) {
      if (expected != null && (start - expected).abs() > _windowMs) continue;
      first = first == null ? start : min(first, start);
      last = last == null ? start : max(last, start);
      if (last - first > _agreeMs) return _ambiguous;
    }
    if (first != null) return first;
  }
  return null;
}

/// A time a cue or an anchor line can carry: a whole number from 0 up, small enough to scale exactly in every client.
bool _cueTime(dynamic v) => v is int && v >= 0 && v <= 9007199254740991;

List<MapEntry<String, int>> _anchors(Json note) {
  // Read tolerantly (SPEC 11.1): an anchor that isn't an object, a line whose text isn't a string or whose time
  // isn't a whole number from 0 up, is simply not a line to look for.
  final a = _obj(note['anchor']);
  final out = [
    MapEntry(a['text'] is String ? a['text'] as String : '',
        _cueTime(a['cue_start_ms']) ? a['cue_start_ms'] as int : note['start_ms'] as int)
  ];
  for (final x in a['near'] is List ? a['near'] as List : const []) {
    if (x is Map && x['text'] is String && _cueTime(x['cue_start_ms']) &&
        normalize(x['text'] as String).length >= _nearMinWords) {
      out.add(MapEntry(x['text'] as String, x['cue_start_ms'] as int));
    }
  }
  return out.where((e) => e.key.isNotEmpty).toList();
}

/// The first cue that starts at [ms] or later (the cues are in time order).
int _firstFrom(List<Cue> cues, int ms) {
  var lo = 0, hi = cues.length;
  while (lo < hi) {
    final mid = (lo + hi) >> 1;
    if (cues[mid].startMs < ms) {
      lo = mid + 1;
    } else {
      hi = mid;
    }
  }
  return lo;
}

/// Resolve competing fragments only if they form one complete, consecutive line in the whole film.
int? _oneSplitLine(String text, List<Cue> cues, _Lines singles) {
  final words = normalize(text);
  if (words.length < 6 || words.toSet().length < 4) return null;
  final hits = <int>[];
  for (final start in singles.saying(words)) {
    hits.add(start);
    if (hits.length > 3) return null;
  }
  if (hits.isEmpty || hits.toSet().length != hits.length) return null;
  hits.sort();
  final i = _firstFrom(cues, hits[0]);
  List<List<Cue>> runs;
  if (hits.length == 1) {
    // A one- or two-word fragment does not count as a match by itself.
    runs = [cues.sublist(max(0, i - 1), min(cues.length, i + 1)), cues.sublist(i, min(cues.length, i + 2))];
  } else {
    final run = cues.sublist(i, min(cues.length, i + hits.length));
    if (run.length != hits.length) return null;
    for (var k = 0; k < run.length; k++) {
      if (run[k].startMs != hits[k]) return null;
    }
    runs = [run];
  }
  final complete = <int>[];
  for (final run in runs) {
    if (run.isEmpty || run.last.startMs - run.first.startMs > _wrongLineMs) continue;
    var joined = true;
    for (var k = 0; k + 1 < run.length; k++) {
      final gap = run[k + 1].startMs - run[k].endMs;
      if (gap < 0 || gap > _joinGapMs) joined = false;
    }
    if (!joined) continue;
    final fragments = [for (final c in run) normalize(c.text)];
    if ({for (final f in fragments) f.join(' ')}.length > 1 &&
        [for (final f in fragments) ...f].join(' ') == words.join(' ')) {
      complete.add(run.first.startMs);
    }
  }
  return complete.length == 1 ? complete[0] : null;
}

// What Python's str.strip() calls blank, so every client drops the same cues.
final _blank = RegExp('^[\\t-\\r\\x1c-\\x1f \\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]*\$');
bool _cueOk(Cue c) => !_blank.hasMatch(c.text) && _cueTime(c.startMs) && _cueTime(c.endMs) && c.endMs > c.startMs;

/// The cues a fit reads: playable dialogue only, in stable time order. Parser output stays in file order.
List<Cue> fittingCues(List<Cue>? cues) {
  final ok = [for (final c in cues ?? const <Cue>[]) if (_cueOk(c)) c];
  final order = List.generate(ok.length, (i) => i)
    ..sort((a, b) => ok[a].startMs != ok[b].startMs ? ok[a].startMs.compareTo(ok[b].startMs) : a - b);
  return [for (final i in order) ok[i]];
}

const _cueToleranceMs = 150, _maxLeadMs = 1000, _maxStartsPerRef = 8;
const _wideLeadMs = 60000; // a release may open with other logos: look this far when the words say next to nothing

class _Clock {
  final int shift;
  final Map<int, int> agreed; // reference time -> offset
  const _Clock(this.shift, this.agreed);
}

class _Timing {
  final double speed;
  final int shift, count;
  final Map<int, int> agreed;
  const _Timing(this.speed, this.shift, this.agreed, this.count);
}

/// The first of the sorted votes whose offset is [delta] or more.
int _firstVote(List<List<int>> votes, int delta) {
  var lo = 0, hi = votes.length;
  while (lo < hi) {
    final mid = (lo + hi) >> 1;
    if (votes[mid][0] < delta) {
      lo = mid + 1;
    } else {
      hi = mid;
    }
  }
  return lo;
}

/// From sorted (offset, reference time) votes, the subtitle lead-in most references share.
_Clock _clockAlignment(double speed, List<List<int>> votes) {
  if (votes.isEmpty) return const _Clock(0, {});
  // Slide a 300 ms window over the offsets, counting each reference once. Prefer the tighter group on a tie.
  final counts = <int, int>{};
  var left = 0, bestCount = 0, bestWidth = 0, center = 0;
  for (final v in votes) {
    final delta = v[0], ref = v[1];
    counts[ref] = (counts[ref] ?? 0) + 1;
    while (delta - votes[left][0] > 2 * _cueToleranceMs) {
      final old = votes[left][1];
      if (counts[old] == 1) {
        counts.remove(old);
      } else {
        counts[old] = counts[old]! - 1;
      }
      left++;
    }
    final low = votes[left][0];
    final width = -(delta - low);
    if (counts.length > bestCount || (counts.length == bestCount && width > bestWidth)) {
      bestCount = counts.length;
      bestWidth = width;
      center = ((low + delta) / 2).floor();
    }
  }
  Map<int, List<int>> nearest(int target) {
    final hits = <int, List<int>>{};
    final end = _firstVote(votes, target + _cueToleranceMs + 1);
    for (var k = _firstVote(votes, target - _cueToleranceMs); k < end; k++) {
      final v = votes[k];
      final d = (v[0] - target).abs(), h = hits[v[1]];
      if (h == null || d < h[0] || (d == h[0] && v[0] < h[1])) hits[v[1]] = [d, v[0]];
    }
    return hits;
  }

  // Match again around the median so closely spaced lines keep their own cues. If two references claim one cue,
  // give it to the closest one.
  final rough = [for (final h in nearest(center).values) h[1]]..sort();
  final shift = rough[rough.length >> 1];
  final aligned = <int, List<int>>{};
  nearest(shift).forEach((ref, hit) {
    final distance = hit[0], delta = hit[1];
    final at = (ref * speed).truncate() + delta, h = aligned[at];
    if (h == null || distance < h[0] || (distance == h[0] && (ref < h[1] || (ref == h[1] && delta < h[2])))) {
      aligned[at] = [distance, ref, delta];
    }
  });
  return _Clock(shift, {for (final h in aligned.values) h[1]: h[2]});
}

/// Translated dialogue can keep the same cue boundaries. Require a clear, widely supported clock before changing
/// speed or applying a small offset. Never infer speed from end credits.
_Timing? _timingFit(List<Json> notes, List<Cue> cues, [int maxLead = _maxLeadMs]) {
  final anchors = [for (final n in notes) _obj(n['anchor'])];
  final refs = <int>{};
  for (final a in anchors) {
    for (final line in [a, ...(a['near'] is List ? a['near'] as List : const [])]) {
      if (line is Map && _cueTime(line['cue_start_ms'])) refs.add(line['cue_start_ms'] as int);
    }
  }
  final starts = {for (final c in cues) c.startMs}.toList()..sort();
  if (refs.length < 8 || starts.length < 8) return null;
  int bound(int v, bool after) {
    var lo = 0, hi = starts.length;
    while (lo < hi) {
      final m = (lo + hi) >> 1;
      if (after ? starts[m] <= v : starts[m] < v) {
        lo = m + 1;
      } else {
        hi = m;
      }
    }
    return lo;
  }

  final rows = <List<dynamic>>[];
  for (var k = 0; k < speeds.length; k++) {
    final speed = speeds[k];
    // The nearest cue before correcting the lead-in may belong to a different line. Consider all plausible
    // starts, but bound the work for unusually dense feeds.
    final votes = <List<int>>[];
    for (final ref in refs) {
      final base = (ref * speed).truncate();
      final lo = bound(base - maxLead, false), hi = bound(base + maxLead, true);
      if (hi - lo <= _maxStartsPerRef * (maxLead ~/ _maxLeadMs)) {
        for (var j = lo; j < hi; j++) {
          votes.add([starts[j] - base, ref]);
        }
      }
    }
    votes.sort((x, y) => x[0] != y[0] ? x[0].compareTo(y[0]) : x[1].compareTo(y[1]));
    final clock = _clockAlignment(speed, votes);
    final rival =
        _clockAlignment(speed, [for (final v in votes) if ((v[0] - clock.shift).abs() > _cueToleranceMs) v]);
    rows.add([clock.agreed.length, k, clock, rival.agreed.length]);
  }
  rows.sort((x, y) => x[0] != y[0] ? (y[0] as int) - (x[0] as int) : (x[1] as int) - (y[1] as int));
  final count = rows[0][0] as int, clock = rows[0][2] as _Clock, rival = rows[0][3] as int;
  final agreed = clock.agreed;
  if (count < 8 || count * 4 < refs.length * 3 || count < 2 * max(rival, rows[1][0] as int)) return null;
  final primary = {
    for (final a in anchors)
      if (_cueTime(a['cue_start_ms'])) a['cue_start_ms'] as int
  }.toList()
    ..sort();
  final spread = [for (final ref in primary) if (agreed.containsKey(ref)) ref];
  if (spread.length < 3 || spread.length * 4 < primary.length * 3) return null;
  final span = spread.last - spread.first;
  if (span < 120000) return null;
  if (span * 5 < (primary.last - primary.first) * 4) return null; // a partial feed or a changed cut cannot establish the missing end
  // One chance match at the far end of an edit can pass the span test. Check at least half the primary lines in
  // each outer quarter when there are enough to tell a changed scene from one missing line.
  final quarter = (primary.length + 3) ~/ 4;
  if (quarter >= 3) {
    for (final edge in [primary.sublist(0, quarter), primary.sublist(primary.length - quarter)]) {
      if (edge.where(agreed.containsKey).length * 2 < quarter) return null;
    }
  }
  return _Timing(speeds[rows[0][1] as int], clock.shift, agreed, count);
}

/// Do the two matches before note [i] and the two after it share one shift? Then no time was lost between them: the
/// scene is there and only its words are missing (a foreign language the subtitles leave untranslated).
bool _nothingCut(int i, List<int> matched, Map<int, int> offsets) {
  final k = matched.where((j) => j < i).length;
  if (k < 2 || k > matched.length - 2) return false;
  final near = [for (final j in matched.sublist(k - 2, k + 2)) offsets[j]!];
  return near.reduce(max) - near.reduce(min) <= _agreeMs;
}

/// Two releases break the same speech into subtitles differently, so a note's line can turn up as the second half of
/// a cue, or behind another line in one: matched, but seconds from its words. A match on its own like that, while the
/// lines beside it or the notes around it agree on another offset, takes theirs.
Map<int, int> _settled(
    List<Json> notes, Map<int, int> offsets, Map<int, List<int>> found, List<_Lines> groups, double speed) {
  final order = offsets.keys.toList()..sort();
  final out = Map.of(offsets);

  List<int> beside(int i) {
    final seen = <int>{}, at = <int>[];
    for (final line in _anchors(notes[i])) {
      if (!seen.add(line.value)) continue;
      final base = (line.value * speed).truncate(), words = normalize(line.key);
      for (final group in groups) {
        int? first, last;
        for (final start in group.saying(words)) {
          if ((start - base - offsets[i]!).abs() > _besideMs) continue;
          first = first == null ? start : min(first, start);
          last = last == null ? start : max(last, start);
        }
        if (first == null) continue;
        if (last! - first <= _agreeMs) at.add(first - base);
        break;
      }
    }
    return at;
  }

  List<int> around(int i, Iterable<int> side) {
    final near = <int>[], seen = {found[i]!.join(',')};
    for (final j in side) {
      if (!seen.add(found[j]!.join(','))) continue; // two notes on one line are one piece of evidence
      near.add(offsets[j]!);
      if (near.length == 3) break;
    }
    return near;
  }

  for (var k = 0; k < order.length; k++) {
    final i = order[k], own = offsets[i]!, lines = beside(i);
    if (lines.where((o) => (o - own).abs() <= _cueToleranceMs).length >= 2) continue; // a line beside it says the same
    final others = [for (final o in lines) if ((o - own).abs() > 2 * _cueToleranceMs) o];
    if (others.length >= 2 && others.reduce(max) - others.reduce(min) <= _cueToleranceMs) {
      out[i] = ((others.reduce(min) + others.reduce(max)) / 2).floor();
      continue;
    }
    final before = around(i, order.sublist(0, k).reversed), after = around(i, order.sublist(k + 1));
    final near = [...before, ...after]..sort();
    if (near.isEmpty || near.any((o) => (o - own).abs() <= 2 * _cueToleranceMs)) continue;
    final middle = near[near.length >> 1];
    int agree(List<int> side) => side.where((o) => (o - middle).abs() <= _cueToleranceMs).length;
    if (agree(before) >= 1 && agree(after) >= 1 && agree(before) + agree(after) >= 3) out[i] = middle;
  }
  return out;
}

/// Matches found only by looking through the whole copy that the matches around them don't bear out: a line said
/// again elsewhere, or (while a stream arrives) an early copy of a line whose own scene is still to come.
Set<int> _strays(Map<int, List<int>> found, Set<int> anywhere) {
  final order = found.keys.toList()..sort();
  final usual = [for (final i in order) if (!anywhere.contains(i)) i];
  final out = <int>{};
  if (order.length < 2) return out;
  for (var k = 0; k < order.length; k++) {
    final i = order[k];
    if (!anywhere.contains(i)) continue;
    final ref = found[i]![0], at = found[i]![1];
    // The next match on either side that isn't this same line has to run at about the same offset
    bool other(int j) => found[j]![0] != ref || found[j]![1] != at;
    final sides = [...order.sublist(0, k).reversed.where(other).take(1), ...order.sublist(k + 1).where(other).take(1)];
    if (!sides.any((j) => speeds.any((sp) =>
        ((at - (ref * sp).truncate()) - (found[j]![1] - (found[j]![0] * sp).truncate())).abs() <= _wrongLineMs))) {
      out.add(i);
      continue;
    }
    // and most of the three ordinary matches on each side have to come in the same order in both
    final p = usual.where((j) => j < i).length;
    final near = usual.sublist(max(0, p - 3), min(usual.length, p + 3));
    final crossed = near.where((j) =>
        (found[j]![1] - at).abs() > _wrongLineMs && (found[j]![0] - ref).sign * (found[j]![1] - at).sign < 0);
    if (2 * crossed.length > near.length) out.add(i);
  }
  return out;
}

/// Which of the placed notes can't be where the fit put them (SPEC 6.3 step 8): `ref` is a note's time in the reference
/// at this copy's speed, `at` its time in this copy, `own` whether a line of its own placed it; in note order.
/// An incomplete subtitle file, or one of the film's second half only, misleads the fit in two ways: notes from before
/// the copy's start pile up at 0, and a line said twice stands in for one the file no longer has.
Set<int> _misplaced(List<({int ref, int at, bool own})> placed) {
  final out = {
    for (var k = 0; k < placed.length; k++)
      if (placed[k].at <= 0 && placed[k].ref - placed[k].at >= _beforeStartMs) k
  };
  // On either side of a leap back that no ordinary cut makes, the larger part is the copy; but a copy that really lacks
  // a long stretch goes on after it, in order and with several notes at lines of their own.
  final parts = <List<int>>[];
  var before = 0;
  for (var k = 0; k < placed.length; k++) {
    if (out.contains(k)) continue;
    final shift = placed[k].at - placed[k].ref;
    if (parts.isNotEmpty && shift - before >= -_longCutMs) {
      parts.last.add(k);
    } else {
      parts.add([k]);
    }
    before = shift;
  }
  int middle(List<int> times) => (times..sort())[1];
  final joined = <List<int>>[];
  for (final part in parts) {
    final ends = joined.isEmpty
        ? <int>[]
        : [for (final k in joined.last.reversed.where((k) => placed[k].own).take(3)) placed[k].at];
    final starts = [for (final k in part.where((k) => placed[k].own).take(3)) placed[k].at];
    if (ends.length == 3 && starts.length == 3 && middle(starts) > middle(ends)) {
      joined.last.addAll(part);
    } else {
      joined.add(part);
    }
  }
  var main = <int>[];
  for (final part in joined) {
    if (part.length > main.length) main = part;
  }
  for (final part in joined) {
    if (!identical(part, main)) out.addAll(part);
  }
  // What remains keeps the film's order: the longest run that does stays, and a note clearly on the wrong side of the
  // ones around it goes. Of runs of one length, the one whose shift changes least from note to note.
  final endsAt = <int>[]; // the lowest time a run of each length can end at
  final byLength = <List<int>>[]; // the notes that end one, in note order
  final length = <int, int>{};
  for (final k in main) {
    var lo = 0, hi = endsAt.length;
    while (lo < hi) {
      final mid = (lo + hi) >> 1;
      if (endsAt[mid] <= placed[k].at) {
        lo = mid + 1;
      } else {
        hi = mid;
      }
    }
    length[k] = lo;
    if (lo == endsAt.length) {
      endsAt.add(placed[k].at);
      byLength.add([k]);
    } else {
      endsAt[lo] = placed[k].at;
      byLength[lo].add(k);
    }
  }
  // How much the shift changes to this note from the one before it in its run, and that one
  (int, int?) beforeIt(int k) {
    var best = (0, null as int?);
    if (length[k] == 0) return best;
    for (final j in byLength[length[k]! - 1]) {
      if (j > k || placed[j].at > placed[k].at) continue;
      final change = (placed[k].at - placed[k].ref - placed[j].at + placed[j].ref).abs();
      if (best.$2 == null || change < best.$1) best = (change, j);
    }
    return best;
  }

  final run = <int>{};
  int? link;
  var least = 0;
  for (final k in byLength.isEmpty ? const <int>[] : byLength.last) {
    final change = beforeIt(k).$1;
    if (link == null || change < least) {
      link = k;
      least = change;
    }
  }
  for (; link != null; link = beforeIt(link).$2) {
    run.add(link);
  }
  int? latest;
  var waiting = <int>[];
  for (final k in main) {
    final at = placed[k].at;
    if (run.contains(k)) {
      latest = at;
      out.addAll(waiting.where((j) => placed[j].at > at + _orderSlackMs));
      waiting = [];
    } else if (latest != null && at < latest - _orderSlackMs) {
      out.add(k);
    } else {
      waiting.add(k);
    }
  }
  return out;
}

/// Fit a compiled track to this copy using its own dialogue subtitles (from [parseSrt]).
/// Notes whose scene may be missing from this copy are hidden, never shown on the wrong scene. When the dialogue says
/// nothing (another language, say), a cut named by [edition] or picked out by [durationMs] still moves the notes, as
/// [toCut] does. [live] says the cues are only those that have arrived so far, as in a [Session].
SyncResult sync(Json track, List<Cue>? dialogue, {String? edition, int? durationMs, bool live = false}) {
  final out = _clone(track);
  final notes = [
    for (final n in out['notes'] is List ? out['notes'] as List : const [])
      if (usable(n)) (n as Map).cast<String, dynamic>()
  ]..sort((a, b) {
      final d = (a['start_ms'] as int).compareTo(b['start_ms'] as int);
      return d != 0 ? d : _cmpStr(a['id'] as String, b['id'] as String);
    });
  final cues = fittingCues(dialogue);
  final singles = _Lines(() => [for (final c in cues) MapEntry(c.startMs, c.text)]);
  final pairs = _Lines(() => [
        for (var i = 0; i + 1 < cues.length; i++)
          if (cues[i + 1].startMs - cues[i].endMs <= _joinGapMs)
            MapEntry(cues[i].startMs, '${cues[i].text} ${cues[i + 1].text}')
      ]);
  final groups = [singles, pairs];
  final found = <int, List<int>>{};
  final absent = <int>{}; // notes with near lines, none of which this copy has: their scene was cut
  final byNear = <int>{}; // notes matched by one of their near lines rather than their anchor
  final shortHits = <int>{}; // notes matched only by a line of one or two words
  final anywhere = <int>{}; // notes matched only by looking through the whole copy
  final ambiguous = <int, List<MapEntry<String, int>>>{}; // a note's lines this copy says in several places
  var last = 0; // the latest match's offset (copy time minus reference time), in note order
  for (var i = 0; i < notes.length; i++) {
    final lines = _anchors(notes[i]);
    final anchorText = _obj(notes[i]['anchor'])['text'];
    final hasAnchor = anchorText is String && anchorText.isNotEmpty;
    // Look where the reference has each line; if none is there, where the copy has been running so far; then
    // anywhere in the copy, for lines of 3 words or more. A copy that has lost more than the search window (a
    // theatrical cut of a long director's cut) still finds its lines.
    var none = 0;
    for (final shift in last != 0 ? <int?>[0, last, null] : <int?>[0, null]) {
      none = 0;
      for (var j = 0; j < lines.length; j++) {
        final a = lines[j];
        final words = normalize(a.key).length;
        if (shift == null && words < _anywhereMinWords) {
          none++;
          continue;
        }
        var at = _match(a.key, shift == null ? null : a.value + shift, groups);
        // With just one fact, a small fragment of a nearby sentence has no independent evidence. Require most of
        // that line or an exact split.
        if (at != null && at != _ambiguous && notes.length == 1 && (j > 0 || !hasAnchor) && words >= 6) {
          final line = cues[_firstFrom(cues, at)].text;
          if (similar(a.key, line) && 3 * normalize(line).length <= 2 * words) at = _ambiguous;
        }
        if (at == _ambiguous && found.isEmpty) (ambiguous[i] ??= []).add(a);
        if (at != null && at != _ambiguous) {
          found[i] = [a.value, at];
          if (shift == null) anywhere.add(i);
          if (words < _anywhereMinWords) shortHits.add(i);
          last = at - a.value;
          if (j > 0 || !hasAnchor) byNear.add(i);
          break;
        }
        if (at == null) none++;
      }
      if (found.containsKey(i) || none != lines.length) break;
    }
    if (lines.length > 1 && !found.containsKey(i) && none == lines.length) absent.add(i);
  }
  // Speed: the candidate under which neighbouring matched lines jump least often (a jump is an added or cut
  // scene), then with the smallest overall spread. Without text matches, use only corroborated cue timings.
  List<int> fit(int k) {
    final order = found.keys.toList()..sort();
    final offs = [for (final i in order) found[i]![1] - (found[i]![0] * speeds[k]).truncate()];
    var jumps = 0;
    for (var j = 0; j + 1 < offs.length; j++) {
      if ((offs[j] - offs[j + 1]).abs() > _agreeMs) jumps++;
    }
    return [jumps, offs.reduce(max) - offs.reduce(min), k];
  }

  for (final i in _strays(found, anywhere)) {
    found.remove(i);
    shortHits.remove(i);
  }
  // A translation may preserve a name or number but none of the surrounding dialogue. A couple of isolated hits
  // cannot prove that nearly every other scene was cut.
  final few = found.length <= 2 && found.length * 4 <= notes.length;
  // A third isolated name is no stronger than the first two. When only short phrases survived translation, check
  // the subtitle clock before guessing a cut.
  final onlyShort = found.isNotEmpty && shortHits.length == found.length;
  final uncertain = {...shortHits, ...absent};
  var timing = cues.isNotEmpty && (few || uncertain.isNotEmpty) ? _timingFit(notes, cues) : null;
  if (cues.isNotEmpty && few && timing == null) timing = _timingFit(notes, cues, _wideLeadMs);
  if (found.isNotEmpty && timing != null) {
    // Mixed-language copies can retain entire lines as well as names. Require every long line to agree,
    // unless there are only one or two and the clock has _longOdds times as many subtitles behind it. With substantial text evidence, also require a distinct aligned subtitle for each uncertain scene.
    final t = timing;
    final conflicts = {
      for (final e in found.entries)
        if ((e.value[1] - (e.value[0] * t.speed).truncate() - t.shift).abs() > _agreeMs) e.key
    };
    final verified = uncertain.every((i) {
      final ref = _obj(notes[i]['anchor'])['cue_start_ms'];
      return _cueTime(ref) && t.agreed.containsKey(ref);
    });
    final against = conflicts.where((i) => !shortHits.contains(i)).length;
    if ((against > 0 && (!few || against * _longOdds > t.count)) ||
        (!few && (!(absent.isNotEmpty || conflicts.isNotEmpty) || !verified))) {
      timing = null;
    }
  }
  if (found.isNotEmpty && timing != null) {
    found.clear();
  } else if (onlyShort && absent.length * 2 >= notes.length) {
    // Preserve a consistent group of short lines on a real alternate cut. Otherwise unrelated names can hide the
    // rest of a partial translation.
    if (found.length < 3 || [for (var k = 0; k < speeds.length; k++) fit(k)[1]].reduce(min) > _agreeMs) found.clear();
  }
  if (found.isNotEmpty && timing == null) {
    // Only the notes these cues reach say anything: a stream has the rest still to come.
    final end = cues.map((c) => c.endMs).reduce(max);
    final reached = notes.where((n) => (n['start_ms'] as int) <= end).length; // the notes are in time order
    if (reached >= _enoughNotes) {
      // Another film's subtitles, or a translation, share a line or two by chance.
      final missing = absent.where((i) => i < reached).length;
      if (found.length <= 2 && found.length * 4 <= reached && missing * 2 >= reached) found.clear();
      // Fewer cues than the track has lines there: forced subtitles, or signs. A line they lack says nothing about
      // the scene, and one or two they have are too few to go by.
      final refs = {
        for (final n in notes)
          for (final a in _anchors(n))
            if (a.value >= cues.first.startMs && a.value <= end) a.value
      };
      if (cues.length < refs.length) {
        absent.clear();
        if (found.length <= 2) found.clear();
      }
    }
  }
  final idx = found.keys.toList()..sort();
  var speed = 1.0;
  if (idx.isNotEmpty) {
    List<int>? bestKey;
    for (var k = 0; k < speeds.length; k++) {
      final key = fit(k);
      if (bestKey == null || key[0] < bestKey[0] || (key[0] == bestKey[0] && key[1] < bestKey[1])) {
        bestKey = key;
        speed = speeds[k];
      }
    }
  } else if (timing != null) {
    speed = timing.speed;
  }
  final all = {for (final i in idx) i: found[i]![1] - (found[i]![0] * speed).truncate()};
  // A match far from both neighbours, while they (nearly) agree with each other, found the wrong copy of a line:
  // drop it, and the note borrows its neighbours' shift instead. Releases drift, so the neighbours may be a couple
  // of seconds apart: the match is wrong when it is further from both than _wrongLineMs and than _wrongRatio
  // times their gap. The first and last matches are checked against the two next to them when a near line found
  // them; an anchor found there is kept (the copy may add or cut a scene right after it).
  final triples = [
    for (var k = 1; k + 1 < idx.length; k++) [idx[k - 1], idx[k], idx[k + 1]],
    if (idx.length >= 3 && byNear.contains(idx.first)) [idx[1], idx[0], idx[2]],
    if (idx.length >= 3 && byNear.contains(idx.last)) [idx[idx.length - 3], idx.last, idx[idx.length - 2]],
  ];
  final wrong = <int>{};
  for (final t in triples) {
    final p = all[t[0]]!, o = all[t[1]]!, q = all[t[2]]!;
    final gap = max(_wrongLineMs, _wrongRatio * (p - q).abs());
    if ((o - p).abs() > gap && (o - q).abs() > gap) wrong.add(t[1]);
  }
  final offsets = _settled(notes, {for (final i in idx) if (!wrong.contains(i)) i: all[i]!}, found, groups, speed);
  if (offsets.isNotEmpty && timing == null && !live) {
    // Another film's subtitles share a "Get out of here!" or three. A few matches out of many notes say nothing about
    // the timing when they are all over the place, are one line, or are two that need another speed to agree.
    final end = cues.map((c) => c.endMs).reduce(max);
    final reached = notes.where((n) => (n['start_ms'] as int) <= end).length;
    final lines = {for (final i in offsets.keys) (found[i]![0], found[i]![1])}.length;
    final apart = offsets.values.reduce(max) - offsets.values.reduce(min) > _wrongLineMs;
    final chance = reached >= _enoughNotes && (lines == 1 || (lines == 2 && speed != 1));
    if (offsets.length <= 6 && offsets.length * 4 <= reached && (apart || chance)) {
      offsets.clear();
      speed = 1.0;
    }
  }
  final kept0 = offsets.keys.toList();
  final vals = offsets.values.toList();
  final uniform = vals.isNotEmpty && vals.reduce(max) - vals.reduce(min) <= _agreeMs;
  // Last resort for an otherwise unverified clock. Never override a good match, infer a speed or lend this shift
  // to an unrelated scene.
  if (found.isEmpty && timing == null) {
    ambiguous.forEach((i, lines) {
      final shifts = <int>[];
      for (final line in lines) {
        final at = _oneSplitLine(line.key, cues, singles);
        if (at != null && (at - line.value).abs() <= _windowMs) shifts.add(at - line.value);
      }
      if (shifts.isNotEmpty &&
          shifts.reduce(max) - shifts.reduce(min) <= _agreeMs &&
          (notes[i]['start_ms'] as int) + shifts[0] >= 0) {
        offsets[i] = shifts[0];
      }
    });
  }
  if (cues.isNotEmpty && offsets.isEmpty && timing == null) {
    if (pickCut(track, edition: edition, durationMs: durationMs)?.map != null) {
      return toCut(track, edition: edition, durationMs: durationMs);
    }
  }
  var kept = <Json>[], hidden = <String>[];
  final placed = <({int ref, int at, bool own})>[];
  for (var i = 0; i < notes.length; i++) {
    final n = notes[i];
    int shift;
    String method;
    if (offsets.containsKey(i)) {
      shift = offsets[i]!;
      method = 'anchor';
    } else if (kept0.isNotEmpty && absent.contains(i) && !_nothingCut(i, kept0, offsets)) {
      hidden.add(n['id'] as String); // the scenes around it, but not a word of this one
      continue;
    } else if (kept0.isNotEmpty) {
      final before = kept0.where((j) => j < i).toList();
      final after = kept0.where((j) => j > i).toList();
      final sides = [
        if (before.isNotEmpty) offsets[before.last]!,
        if (after.isNotEmpty) offsets[after.first]!,
      ];
      if (sides.length == 2 && (sides[0] - sides[1]).abs() <= _agreeMs) {
        shift = ((sides[0] + sides[1]) / 2).floor();
      } else if (sides.length == 1 && uniform) {
        shift = sides[0];
      } else {
        hidden.add(n['id'] as String); // the shift changes around this note: a scene was added or cut here
        continue;
      }
      method = 'neighbour';
    } else if (timing != null) {
      final ref = _obj(n['anchor'])['cue_start_ms'];
      shift = ref is int && ref >= 0 ? (timing.agreed[ref] ?? timing.shift) : timing.shift;
      method = 'timing';
    } else {
      shift = 0;
      method = 'scaled';
    }
    final ref = ((n['start_ms'] as int) * speed).truncate(), start = ref + shift;
    n['start_ms'] = start < 0 ? 0 : start;
    final length = ((n['duration_ms'] as int) * speed).truncate();
    n['duration_ms'] = length < 1 ? 1 : length;
    n['sync'] = {'method': method};
    kept.add(n);
    placed.add((ref: ref, at: start, own: method == 'anchor'));
  }
  final gone = {if (kept0.isNotEmpty) for (final k in _misplaced(placed)) kept[k]['id'] as String};
  if (gone.isNotEmpty) {
    kept = kept.where((n) => !gone.contains(n['id'])).toList();
    gone.addAll(hidden);
    hidden = [for (final n in notes) if (gone.contains(n['id'])) n['id'] as String];
  }
  out['notes'] = kept;
  if (cues.isNotEmpty) {
    out['reference'] = {..._obj(out['reference']), 'runtime_ms': cues.map((c) => c.endMs).reduce(max)};
    out.remove('editions'); // its maps start from the reference's clock, which these times no longer are on
  }
  return SyncResult(out, {
    'notes': kept.length,
    'anchored': offsets.length,
    'hidden': hidden,
    'speed': (speed * 10000).round() / 10000,
    if (timing != null) 'timing_matches': timing.count,
  });
}

// ------------------------------------------------------------ other cuts, without dialogue (SPEC 6.7)

/// A copy runs up to 15 minutes past its last line (end credits), and never ends much before it.
const cutSlackBeforeMs = 900000, cutSlackAfterMs = 60000;
const _cutFiller = {'cut', 'edition', 'version', 'the', 's'};

/// The words that name a cut: "Director's Cut", "Directors cut" and "director" all give {"director"}.
Set<String> cutKey(Object? name) {
  final out = <String>{};
  if (name is! String) return out;
  for (var w in normalize(name)) {
    if (w.runes.length > 3 && w.endsWith('s')) w = w.substring(0, w.length - 1);
    if (!_cutFiller.contains(w)) out.add(w);
  }
  return out;
}

bool _cutMapOk(Object? m) {
  if (m is! List || m.isEmpty) return false;
  var end = 0;
  for (final r in m) {
    if (r is! List || r.length != 3 || r[0] is! int || r[1] is! int || r[2] is! int) return false;
    final a = r[0] as int, b = r[1] as int, s = r[2] as int;
    if (a < 0 || a < end || b <= a || a + s < 0) return false;
    end = b;
  }
  return true;
}

/// A cut a track's notes can be moved to: [map] is null for the reference.
class Cut {
  final String? edition;
  final int? runtimeMs;
  final List<List<int>>? map;
  const Cut(this.edition, this.runtimeMs, this.map);
}

/// The reference first, then each well-formed entry of `editions` (SPEC 3.1).
List<Cut> cuts(Json track) {
  final ref = _obj(track['reference']);
  final rt = ref['runtime_ms'];
  final out = [Cut(ref['edition'] is String ? ref['edition'] as String : null, rt is int && rt >= 1 ? rt : null, null)];
  for (final e in track['editions'] is List ? track['editions'] as List : const []) {
    if (e is Map && e['edition'] is String && (e['edition'] as String).isNotEmpty && e['runtime_ms'] is int &&
        (e['runtime_ms'] as int) >= 1 && _cutMapOk(e['map'])) {
      out.add(Cut(e['edition'] as String, e['runtime_ms'] as int,
          [for (final r in e['map'] as List) [for (final x in r as List) x as int]]));
    }
  }
  return out;
}

/// Which cut a copy is (SPEC 6.7), from its [edition] name (e.g. Plex's "Director's Cut") or else its running time
/// [durationMs], or null when neither tells it apart.
Cut? pickCut(Json track, {String? edition, int? durationMs}) {
  final found = cuts(track);
  final key = cutKey(edition);
  if (key.isNotEmpty) {
    final hits = found.where((c) {
      final k = cutKey(c.edition);
      return k.isNotEmpty && (key.containsAll(k) || k.containsAll(key));
    }).toList();
    if (hits.length == 1) return hits.first;
  }
  if (durationMs != null && durationMs >= 1) {
    final hits = found
        .where((c) =>
            c.runtimeMs != null &&
            durationMs - cutSlackBeforeMs <= c.runtimeMs! &&
            c.runtimeMs! <= durationMs + cutSlackAfterMs)
        .toList();
    if (hits.length == 1) return hits.first;
  }
  return null;
}

/// Move a track to the cut being played when there's no dialogue to fit with (SPEC 6.7). The stats are SPEC 6.4's
/// report plus `edition`, the cut's name (null when no other cut was chosen, and the track is returned as it is).
/// Notes in scenes that cut doesn't have are hidden.
SyncResult toCut(Json track, {String? edition, int? durationMs}) {
  final out = _clone(track);
  final cut = pickCut(track, edition: edition, durationMs: durationMs);
  final all = [
    for (final n in out['notes'] is List ? out['notes'] as List : const [])
      if (usable(n)) (n as Map).cast<String, dynamic>()
  ];
  if (cut == null || cut.map == null) {
    return SyncResult(out, {'notes': all.length, 'anchored': 0, 'hidden': <String>[], 'speed': 1.0, 'edition': cut?.edition});
  }
  int order(Json a, Json b) {
    final d = (a['start_ms'] as int) - (b['start_ms'] as int);
    return d != 0 ? d : _cmpStr(a['id'] as String, b['id'] as String);
  }
  all.sort(order);
  final kept = <Json>[], hidden = <String>[];
  final map = cut.map!;
  for (final n in all) {
    final s = n['start_ms'] as int;
    var k = map.indexWhere((r) => r[0] <= s && s < r[1]);
    if (k < 0) {
      hidden.add(n['id'] as String);
      continue;
    }
    // The note's scene ends where its range does, unless the next range carries straight on (same shift)
    var end = map[k][1];
    final shift = map[k][2];
    while (k + 1 < map.length && map[k + 1][0] == end && map[k + 1][2] == shift) {
      end = map[++k][1];
    }
    final room = end - s, full = n['duration_ms'] as int;
    if (room < (full < _cutShortMs ? full : _cutShortMs)) {
      hidden.add(n['id'] as String); // the scene changes before it could be read
      continue;
    }
    n['start_ms'] = s + shift;
    n['duration_ms'] = full < room ? full : room;
    n['sync'] = {'method': 'edition'};
    kept.add(n);
  }
  kept.sort(order);
  out['notes'] = kept;
  out['reference'] = {'runtime_ms': cut.runtimeMs, 'edition': cut.edition};
  out.remove('editions');
  return SyncResult(out, {'notes': kept.length, 'anchored': 0, 'hidden': hidden, 'speed': 1.0, 'edition': cut.edition});
}

// ------------------------------------------------------------ several sources

/// An object as it is; anything else (a string, a list, null) reads as empty, never an error (SPEC 11.1).
Map _obj(dynamic v) => v is Map ? v : const {};
String _strOr(dynamic v, String d) => v is String && v.isNotEmpty ? v : d;

dynamic _runtimeOf(Json b) => _obj(b['reference'])['runtime_ms']; // absent and null are the same: no runtime

/// Source "both": your own bundle (a factrack-server's) plus the community notes it doesn't have. Your notes and
/// ranking win. Community notes timed on a different copy are fitted to yours with your copy's dialogue ([cues]);
/// without [cues] none of those are added, because their times would be wrong.
Json? mergeBundles(Json? own, Json? community, [List<Cue>? cues]) {
  if (own == null || community == null) {
    final one = own ?? community;
    return one == null ? null : _clone(one);
  }
  final out = _clone(own);
  final notes = out['notes'] is List ? (out['notes'] as List).toList() : <dynamic>[];
  final have = {for (final n in notes) if (usable(n)) n['id']};
  var extra = <Json>[];
  final seen = <dynamic>{};
  for (final n in community['notes'] is List ? community['notes'] as List : const []) {
    if (usable(n) && !have.contains(n['id']) && seen.add(n['id'])) extra.add(_clone((n as Map).cast<String, dynamic>()));
  }
  if (extra.isNotEmpty && _runtimeOf(own) != _runtimeOf(community)) {
    if (cues == null || !cues.any(_cueOk)) {
      extra = [];
    } else {
      final before = {for (final n in extra) n['id']: n['start_ms'] as int};
      final fit = sync({...community, 'notes': extra}, cues);
      // Another fit reads these anchors. Move every line onto the same clock as the note, including when matching
      // words (rather than timestamps) identified the speed.
      final found = (fit.stats['speed'] as num).toDouble();
      final scale = speeds.reduce((best, sp) => (sp - found).abs() < (best - found).abs() ? sp : best);
      extra = [];
      for (final n in (fit.track['notes'] as List).cast<Json>()) {
        n.remove('sync');
        final moved = (n['start_ms'] as int) - (before[n['id']]! * scale).truncate();
        final anchor = n['anchor'] is Map ? n['anchor'] as Map : <String, dynamic>{};
        final near = anchor['near'] is List ? anchor['near'] as List : const [];
        for (final line in [anchor, ...near]) {
          if (line is Map && line['cue_start_ms'] is int && (line['cue_start_ms'] as int) >= -9007199254740992) {
            final at = line['cue_start_ms'] as int;
            final v = (scale != 1 && _cueTime(at) ? (at * scale).truncate() : at) + moved;
            line['cue_start_ms'] = v < 0 ? 0 : v;
          }
        }
        extra.add(n);
      }
    }
  }
  final all = [...notes, ...extra];
  out['notes'] = all;
  final ids = {for (final n in all) if (usable(n)) n['id']};
  final official = <String>[];
  for (final list in [out['official'], community['official']]) {
    for (final i in list is List ? list : const []) {
      if (i is String && ids.contains(i) && !official.contains(i)) official.add(i);
    }
  }
  out['official'] = official;
  return out;
}

/// Several note repositories' bundles for one title, in the viewer's order, merged into one (see SPEC.md).
Json? mergeAll(List<Json?> bundles, [List<Cue>? dialogue]) {
  final list = bundles.whereType<Json>().toList();
  if (list.isEmpty) return null;
  final cues = fittingCues(dialogue);
  if (list.every((b) => _runtimeOf(b) == _runtimeOf(list[0])) || cues.isEmpty) {
    var merged = _clone(list[0]);
    for (final b in list.skip(1)) {
      merged = mergeBundles(merged, b, cues)!;
    }
    return merged;
  }
  var merged = <String, dynamic>{
    for (final e in list[0].entries)
      if (!const ['notes', 'official', 'rejected', 'editions'].contains(e.key)) e.key: jsonDecode(jsonEncode(e.value))
  };
  merged['notes'] = <Json>[];
  merged['official'] = <dynamic>[];
  merged['reference'] = {..._obj(list[0]['reference']), 'runtime_ms': cues.map((c) => c.endMs).reduce(max)};
  for (final b in list) {
    merged = mergeBundles(merged, b, cues)!;
  }
  return (merged['notes'] as List).isNotEmpty ? merged : _clone(list[0]);
}

// ------------------------------------------------------------ subtitles in and out

// Whitespace exactly as JavaScript's \s. (Dart's String.trim also strips U+0085, which the spec doesn't.)
final _space = RegExp(r'\s');

String _trim(String s) {
  var a = 0, b = s.length;
  while (a < b && _space.hasMatch(s[a])) {
    a++;
  }
  while (b > a && _space.hasMatch(s[b - 1])) {
    b--;
  }
  return s.substring(a, b);
}

final _time = RegExp(r'(?:(\d{1,7}):)?(\d{2}):(\d{2})[,.](\d{1,3})'); // WebVTT may leave out the hours
final _entity = RegExp(r'&(amp|lt|gt|quot|apos|nbsp|lrm|rlm);|&#([0-9]+);|&#[xX]([0-9a-fA-F]+);');
const _named = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'", 'nbsp': '\u00a0', 'lrm': '\u200e', 'rlm': '\u200f'};
String _decode(String s) => s.replaceAllMapped(_entity, (m) {
      if (m[1] != null) return _named[m[1]]!;
      final cp = (m[2] != null ? int.tryParse(m[2]!) : int.tryParse(m[3]!, radix: 16)) ?? 0; // null: too long for an int
      return cp > 0 && cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF) ? String.fromCharCode(cp) : m[0]!;
    });
// A tag that is never closed is read to the end of its line once, not again from every "<" after it: a long line of
// them took the square of its length.
final _tags = RegExp(r'<[^>]+(>|$)|\{\\[^}]*(\}|$)');
final _angle = RegExp(r'<[^>]+(>|$)'), _curly = RegExp(r'\{\\[^}]*(\}|$)');
String _untag(String line) => line.replaceAllMapped(_tags, (m) {
      if ((m[1] ?? '') != '' || (m[2] ?? '') != '') return '';
      // nothing after it closes this kind, but the other kind may close
      return m[0]!.replaceAllMapped(m[0]![0] == '<' ? _curly : _angle, (k) => k[1] != '' ? '' : k[0]!);
    });

/// A copy's dialogue subtitles, tags removed.
/// The MPEG-TS time (90 kHz) of the copy's start in HLS streams, Plex's included.
const defaultTsZero = 900000;

int _toMs(RegExpMatch m) =>
    ((int.parse(m[1] ?? '0') * 60 + int.parse(m[2]!)) * 60 + int.parse(m[3]!)) * 1000 + int.parse(m[4]!.padRight(3, '0'));

/// SPEC 6.1: the shift an HLS WebVTT segment's X-TIMESTAMP-MAP header gives its cue times.
int _tsShift(String header, int zero) {
  for (final ln in header.split(RegExp(r'\r?\n'))) {
    final m = RegExp(r'^X-TIMESTAMP-MAP=(.*)$').firstMatch(_trim(ln));
    if (m == null) continue;
    int? local, mpegts;
    for (final part in m[1]!.split(',')) {
      final c = part.indexOf(':');
      final k = _trim(c < 0 ? part : part.substring(0, c)), v = c < 0 ? '' : _trim(part.substring(c + 1));
      final t = k == 'LOCAL' ? RegExp('^${_time.pattern}\$').firstMatch(v) : null;
      if (t != null) {
        local = _toMs(t);
      } else if (k == 'MPEGTS' && RegExp(r'^\d{1,18}$').hasMatch(v)) {
        mpegts = int.parse(v);
      }
    }
    if (local != null && mpegts != null) return ((mpegts - zero) / 90).floor() - local;
  }
  return 0;
}

bool _isTiming(String l) {
  final i = l.indexOf('-->');
  return i >= 0 && _time.hasMatch(l.substring(0, i)) && _time.hasMatch(l.substring(i + 3));
}

/// Each block's non-empty lines; a block holding a second timing line (a file missing the blank line between two
/// cues) is cut there, and a cue number on the line before it goes with the new cue (SPEC 6.1).
List<List<String>> _pieces(List<String> blocks) {
  final out = <List<String>>[];
  final number = RegExp(r'^\d+$');
  for (final block in blocks) {
    var cur = <String>[];
    var seen = false;
    for (final l in block.split(RegExp(r'\r?\n'))) {
      if (_trim(l).isEmpty) continue;
      if (seen && _isTiming(l)) {
        final next = cur.length > 1 && number.hasMatch(_trim(cur.last)) ? [cur.removeLast()] : <String>[];
        out.add(cur);
        cur = next;
      }
      seen = seen || _isTiming(l);
      cur.add(l);
    }
    out.add(cur);
  }
  return out;
}

/// A copy's dialogue subtitles, SubRip or WebVTT, tags removed. An HLS WebVTT segment's X-TIMESTAMP-MAP header
/// is applied, taking [tsZero] as the MPEG-TS time of the copy's start (SPEC 6.1).
List<Cue> parseSrt(String text, {int tsZero = defaultTsZero}) {
  final cues = <Cue>[];
  var t0 = text.startsWith('﻿') ? text.substring(1) : text;
  final vtt = t0.startsWith('WEBVTT');
  final blocks = _trim(t0).split(RegExp(r'\r?\n\s*\r?\n'));
  final shift = vtt ? _tsShift(blocks[0], tsZero) : 0;
  for (final lines in _pieces(blocks)) {
    final t = lines.indexWhere((l) => l.contains('-->'));
    if (t < 0) continue;
    final i = lines[t].indexOf('-->');
    final ms = [lines[t].substring(0, i), lines[t].substring(i + 3)].map((x) => _time.firstMatch(x)).toList();
    if (ms[0] == null || ms[1] == null) continue;
    // An hours figure no video has: longer than an int can hold, it would throw instead of being skipped.
    if (ms.any((m) => (m![1] ?? '').length > 6)) continue;
    final body = lines.sublist(t + 1).map((l) {
      final x = _untag(l);
      return _trim(vtt ? _decode(x) : x);
    }).where((l) => l.isNotEmpty).toList();
    if (body.isNotEmpty) {
      cues.add(Cue(max(0, _toMs(ms[0]!) + shift), max(0, _toMs(ms[1]!) + shift), body.join(' '), body));
    }
  }
  return cues;
}

const defaultPrefix = 'ⓘ ';

/// SPEC 5: an AI-written note no person has checked carries this label wherever it's shown, and the warning near
/// its proof. Apps may translate both for the viewer's language. Reviewed notes and notes people wrote never do.
const uncheckedLabel = 'AI, not checked';
const uncheckedWarning = 'Written by AI and not yet checked by a person, so it may not be accurate. Check its proof.';

/// SPEC 5: written by AI (origin "ai", or absent) and not reviewed (anything but the JSON value true).
bool unchecked(Map note) {
  final origin = note['origin'] is String ? note['origin'] as String : 'ai';
  return origin != 'human' && note['reviewed'] != true;
}
const _lineWidth = 42, _linesPerPage = 2;
const _minWidth = 21; // the narrowest width a note is re-wrapped at to fill its pages evenly (SPEC 8.1 step 4)
const _nbsp = 0xA0;
const _cutShortMs = 2000; // a note the next one cuts shorter than this is left out of subtitles (SPEC 8.1 step 5)
int _cps(String s) => s.runes.length;

String fmt(int ms) {
  if (ms < 0) ms = 0;
  String p(int n, int w) => n.toString().padLeft(w, '0');
  return '${p(ms ~/ 3600000, 2)}:${p(ms ~/ 60000 % 60, 2)}:${p(ms ~/ 1000 % 60, 2)},${p(ms % 1000, 3)}';
}

String _clean(String t) => _trim(t.replaceAll(RegExp(r'\s+'), ' '));

// Characters subtitle players read as markup are shown as lookalikes, so a note can never restyle the subtitles.
const _plainMap = {'<': '\u2039', '>': '\u203a', '{': '(', '}': ')'};
String _plain(String t) => t.replaceAllMapped(RegExp(r'[<>{}]'), (m) => _plainMap[m[0]]!);

/// Control characters that aren't whitespace: a stray NUL can make a player read the whole file as another encoding.
final _controls = RegExp('[\u0000-\u0008\u000e-\u001f\u007f-\u009f]');
String _noControls(String t) => t.replaceAll(_controls, '');

// A line may not start with closing punctuation, or end with opening punctuation (kinsoku shori).
final _noStart = '、。，．・：；？！ー）」』】〕〉》〙〗｝］〟’”ゝゞヽヾぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ'.runes.toSet();
final _noEnd = '（「『【〔〈《〘〖｛［〝‘“'.runes.toSet();

// Also two columns on screen, but written with spaces between words, so lines break only at spaces: Hangul, and
// emoji (SPEC 2, double-width characters).
const _double = [
  [0x1100, 0x115F], [0xA960, 0xA97F], [0xAC00, 0xD7A3], [0x1F300, 0x1F64F], [0x1F680, 0x1F6FF], //
  [0x1F900, 0x1F9FF], [0x1FA70, 0x1FAFF],
];
bool _isDoubleRune(int o) => o >= 0x1100 && (_isWideRune(o) || _double.any((r) => r[0] <= o && o <= r[1]));

/// Takes two columns on screen: a wide character, Hangul or an emoji (SPEC 2).
bool isDouble(String ch) => _isDoubleRune(ch.runes.first);

/// How wide a line is: double-width characters (Chinese, Japanese, Korean, emoji) count two, others one.
int columns(String text) => text.runes.fold(0, (n, r) => n + (_isDoubleRune(r) ? 2 : 1));

List<List<String>> _units(String text) {
  final out = <List<String>>[];
  for (final word in text.split(' ')) {
    var piece = '', sep = ' ';
    int? prev;
    for (final r in word.runes) {
      if (piece.isNotEmpty && (_isWideRune(r) || _isWideRune(prev!)) && !_noStart.contains(r) && !_noEnd.contains(prev) &&
          r != _nbsp && prev != _nbsp) { // never beside a no-break space
        out.add([sep, piece]);
        piece = '';
        sep = '';
      }
      piece += String.fromCharCode(r);
      prev = r;
    }
    out.add([sep, piece]);
  }
  return out;
}

List<String> wrap(String text, [int width = _lineWidth]) {
  final lines = <String>[];
  var line = '';
  for (final u in _units(text)) {
    final sep = u[0], piece = u[1];
    if (line.isEmpty) {
      line = piece;
    } else if (columns(line) + columns(sep) + columns(piece) <= width) {
      line += sep + piece;
    } else {
      lines.add(line);
      line = piece;
    }
  }
  if (line.isNotEmpty) lines.add(line);
  return lines;
}

List<List<String>> pages(String text) {
  final lines = wrap(text);
  if (lines.length <= 1) return [lines.isNotEmpty ? lines : ['']];
  final target = 2 * ((lines.length + _linesPerPage - 1) ~/ _linesPerPage);
  var best = lines;
  for (var w = _lineWidth; w >= _minWidth; w--) { // never narrower: one very long word can't squeeze the rest
    final cand = wrap(text, w);
    if (cand.length == target) {
      best = cand;
      break;
    }
    if (cand.length > target) break;
    best = cand; // no even wrap yet: the narrowest with as many lines balances them, so no lone last word
  }
  return [for (var i = 0; i < best.length; i += _linesPerPage) best.sublist(i, (i + _linesPerPage).clamp(0, best.length))];
}

List<List<dynamic>> _notePages(Json track, String prefix, [String label = uncheckedLabel]) {
  final raw = track['notes'];
  final notes = [for (final n in raw is List ? raw : const []) if (usable(n)) (n as Map).cast<String, dynamic>()]
    ..sort((a, b) {
      final d = (a['start_ms'] as int) - (b['start_ms'] as int);
      return d != 0 ? d : _cmpStr(a['id'] as String, b['id'] as String);
    });
  final out = <List<dynamic>>[];
  for (var k = 0; k < notes.length; k++) {
    final note = notes[k];
    // A note ends where the next one starts (a copy that cut a scene can bring two notes closer than they last).
    final start = note['start_ms'] as int;
    var duration = note['duration_ms'] as int;
    if (k + 1 < notes.length && (notes[k + 1]['start_ms'] as int) - start < duration) {
      duration = (notes[k + 1]['start_ms'] as int) - start;
    }
    final full = note['duration_ms'] as int;
    if (duration < (full < _cutShortMs ? full : _cutShortMs)) continue; // cut too short to read: the next note takes over
    final body = _plain(_clean(_noControls(note['text'] as String)));
    final lead = _trim(prefix).isNotEmpty ? _clean(prefix) : '';
    // A prefix ending in a space stays with the first word (a no-break space, written as a space)
    final join = lead.isNotEmpty && body.isNotEmpty && RegExp(r'\s$').hasMatch(prefix) ? '\u00a0' : '';
    var text = '$lead$join$body';
    // SPEC 8.1 step 2: say it's unchecked AI, with no-break spaces so the label is never split across two lines
    final kept = _plain(_clean(_noControls(label)));
    if (unchecked(note) && kept.isNotEmpty) text = _trim('$text (${kept.replaceAll(' ', '\u00a0')})');
    final pl = pages(text);
    if (join.isNotEmpty) pl[0][0] = pl[0][0].replaceFirst('\u00a0', ' ');
    final sizes = [for (final p in pl) p.fold<int>(0, (n, l) => n + _cps(l))];
    final total = sizes.fold<int>(0, (a, b) => a + b) == 0 ? 1 : sizes.fold<int>(0, (a, b) => a + b);
    var acc = 0;
    for (var i = 0; i < pl.length; i++) {
      final s = start + (duration * acc) ~/ total;
      acc += sizes[i];
      final e = i == pl.length - 1 ? start + duration : start + (duration * acc) ~/ total;
      if (e > s) out.add([s, e, pl[i]]); // a page with no time on screen is left out
    }
  }
  return out;
}

/// The track as an .srt file, exactly per the spec.
String toSrt(Json track, {String prefix = defaultPrefix, bool top = false, String label = uncheckedLabel}) {
  final p = _notePages(track, prefix, label);
  return [
    for (var i = 0; i < p.length; i++)
      '${i + 1}\n${fmt(p[i][0] as int)} --> ${fmt(p[i][1] as int)}\n${top ? r'{\an8}' : ''}${(p[i][2] as List<String>).join('\n')}\n'
  ].join('\n');
}

/// parseSrt reads WebVTT too; this is the same function.
List<Cue> parseVtt(String text, {int tsZero = defaultTsZero}) => parseSrt(text, tsZero: tsZero);

String _fmtVtt(int ms) => fmt(ms).replaceFirst(',', '.');

/// The track as WebVTT (SPEC 8.4), for browsers, HLS and Apple players: the same cues as [toSrt].
String toVtt(Json track, {String prefix = defaultPrefix, bool top = false, String label = uncheckedLabel}) {
  final p = _notePages(track, prefix, label);
  return [
    'WEBVTT\n',
    for (var i = 0; i < p.length; i++)
      '${i + 1}\n${_fmtVtt(p[i][0] as int)} --> ${_fmtVtt(p[i][1] as int)}${top ? ' line:0' : ''}\n'
          '${(p[i][2] as List<String>).map((l) => l.replaceAll('&', '&amp;')).join('\n')}\n'
  ].join('\n');
}

/// One track with the copy's dialogue and the trivia together, never overlapping.
String toCombinedSrt(Json track, List<Cue> dialogue, {String prefix = defaultPrefix, bool italic = true, String label = uncheckedLabel}) {
  final events = [
    for (final p in _notePages(track, prefix, label)) [p[0] as int, p[1] as int, 't', p[2] as List<String>],
    for (final c in dialogue)
      if (_cueOk(c)) [c.startMs, c.endMs, 'd', c.lines.isNotEmpty ? c.lines : [c.text]],
  ];
  final cuts = {for (final ev in events) ...[ev[0] as int, ev[1] as int]}.toList()..sort();
  final slices = <List<dynamic>>[];
  for (var k = 0; k + 1 < cuts.length; k++) {
    final a = cuts[k], b = cuts[k + 1];
    final active = events.where((ev) => (ev[0] as int) <= a && (ev[1] as int) >= b).toList();
    if (active.isEmpty) continue;
    var t = [for (final ev in active) if (ev[2] == 't') ...(ev[3] as List<String>)];
    final d = [for (final ev in active) if (ev[2] == 'd') ...(ev[3] as List<String>)];
    if (italic) t = [for (final l in t) '<i>$l</i>'];
    final body = [...d, ...t].join('\n'); // the trivia last, at the bottom: it stays put while dialogue comes and goes
    if (slices.isNotEmpty && slices.last[1] == a && slices.last[2] == body) {
      slices.last[1] = b;
    } else {
      slices.add([a, b, body]);
    }
  }
  return [
    for (var i = 0; i < slices.length; i++)
      '${i + 1}\n${fmt(slices[i][0] as int)} --> ${fmt(slices[i][1] as int)}\n${slices[i][2]}\n'
  ].join('\n');
}

// ------------------------------------------------------------ playback helper

/// Feed it the playback position; it calls [onChange] when the note on screen changes (null = none).
class NoteTimeline {
  final Json? track;
  final void Function(Json? note) onChange;
  Json? current;
  NoteTimeline(this.track, this.onChange);

  Json? update(int ms) {
    final hits = notesAt(track, ms);
    final now = hits.isEmpty ? null : hits.first;
    if (now?['id'] != current?['id']) {
      current = now;
      onChange(now);
    }
    return now;
  }
}

/// A track fitted to this copy as its dialogue arrives (SPEC 6.5). [openSession] fetches one for what's playing.
///
/// Feed the copy's dialogue whenever you have it, a whole file or one HLS WebVTT segment at a time, with
/// [addSubtitles] or [addCues]; each call fits again on all the dialogue so far. [track] is the track to show now:
/// the fitted notes up to the end of the dialogue received (later ones wait for theirs), or with no dialogue yet the
/// track as fetched ([fitted] is false). [stats] is the last fit's report (SPEC 6.4).
class Session {
  Json? unfitted;
  final int tsZero;
  final Future<Json?> Function(Map<String, String>)? _refetch;
  final List<Cue> cues = [];
  final Set<String> _seen = {};
  Json? track;
  bool fitted = false;
  Json? stats;

  /// The copy's cut, used until its dialogue says more (SPEC 6.7).
  final String? edition;
  final int? durationMs;

  Session(this.unfitted,
      {this.tsZero = defaultTsZero,
      Future<Json?> Function(Map<String, String>)? refetch,
      this.edition,
      this.durationMs})
      : _refetch = refetch {
    _fit();
  }

  /// SubRip or WebVTT text: a whole file, or one HLS segment (its X-TIMESTAMP-MAP is applied).
  Session addSubtitles(String text) => addCues(parseSrt(text, tsZero: tsZero));

  Session addCues(List<Cue> more) {
    for (final c in more) {
      // HLS repeats a cue in every segment it spans; pre-roll can be wholly clipped to zero by a timestamp map
      if (_cueOk(c) && _seen.add(jsonEncode([c.startMs, c.endMs, c.text]))) cues.add(c);
    }
    _sortStable(cues);
    _fit();
    return this;
  }

  /// Another set, level, language, categories (`[]` for every kind) or spoilers choice: fetched again, then fitted
  /// on the dialogue so far. Anything left out stays as it was.
  Future<Session> change({String? set, String? level, String? lang, List<String>? categories, bool? spoilers}) async {
    final refetch = _refetch;
    if (refetch == null) throw StateError("this session wasn't opened with openSession, so it can't fetch another track");
    unfitted = await refetch({
      if (set != null) 'set': set,
      if (level != null) 'level': level,
      if (lang != null) 'lang': lang,
      if (categories != null) 'categories': categories.join(','),
      if (spoilers != null) 'spoilers': '$spoilers'
    });
    _fit();
    return this;
  }

  void _fit() {
    final u = unfitted;
    if (u == null || cues.isEmpty) {
      var shown = u;
      if (shown != null && ((edition ?? '').isNotEmpty || (durationMs ?? 0) != 0)) {
        shown = toCut(shown, edition: edition, durationMs: durationMs).track;
      }
      track = shown == null ? null : _clone(shown);
      fitted = false;
      stats = null;
      return;
    }
    final r = sync(u, cues, edition: edition, durationMs: durationMs, live: true);
    final end = cues.map((c) => c.endMs).reduce(max);
    final out = r.track;
    out['notes'] = (out['notes'] as List).where((n) => (n as Map)['start_ms'] as int <= end).toList();
    track = out;
    fitted = true;
    stats = r.stats;
  }
}

/// Sorts by start, then end, keeping the order of cues that tie (List.sort isn't stable).
void _sortStable(List<Cue> cues) {
  final order = {for (var i = 0; i < cues.length; i++) cues[i]: i};
  cues.sort((a, b) {
    final d = a.startMs != b.startMs ? a.startMs - b.startMs : a.endMs - b.endMs;
    return d != 0 ? d : order[a]! - order[b]!;
  });
}

/// Fetch the track for what's playing (options as for [fetchTrack]) and return a [Session] to feed this copy's
/// dialogue to.
Future<Session> openSession(String imdb,
    {int? season,
    int? episode,
    String set = 'official',
    String level = 'medium',
    String lang = 'en',
    List<String>? categories,
    bool spoilers = true,
    String base = dist,
    String source = 'community',
    String? server,
    List<String> extra = const [],
    int tsZero = defaultTsZero,
    String? edition,
    int? durationMs,
    http.Client? client}) async {
  final pick = {
    'set': set,
    'level': level,
    'lang': lang,
    'categories': (categories ?? const []).join(','),
    'spoilers': '$spoilers'
  };
  Future<Json?> refetch(Map<String, String> change) {
    pick.addAll(change);
    return fetchTrack(imdb,
        season: season,
        episode: episode,
        set: pick['set']!,
        level: pick['level']!,
        lang: pick['lang']!,
        categories: _pickCategories(pick),
        spoilers: pick['spoilers'] != 'false',
        base: base,
        source: source,
        server: server,
        extra: extra,
        client: client);
  }

  return Session(await refetch({}), tsZero: tsZero, refetch: refetch, edition: edition, durationMs: durationMs);
}

// ---------- Identifying a video file (SPEC Appendix D) ----------

const videoExtensions = ['3gp', 'avi', 'divx', 'flv', 'iso', 'm2ts', 'm4v', 'mkv', 'mov', 'mp4', 'mpeg', 'mpg', 'mts',
  'ogm', 'ogv', 'ts', 'vob', 'webm', 'wmv'];
final _tag = RegExp(r'[\[{](imdb|tmdb|tvdb)(?:id)?[-=](tt\d{7,9}|\d{1,12})[\]}]', caseSensitive: false);
final _bareImdb = RegExp(r'(?<![a-z0-9])(tt\d{7,9})(?![a-z0-9])', caseSensitive: false);
final _sxxexx = RegExp(r'(?<![a-z0-9])s(\d{1,3})[ ._-]?e(\d{1,4})', caseSensitive: false);
final _nxnn = RegExp(r'(?<![a-z0-9])(\d{1,2})x(\d{2,3})(?![a-z0-9])', caseSensitive: false);
final _dated = RegExp(
    r'(?<![a-z0-9])(?:18[89][0-9]|19[0-9][0-9]|20[0-9][0-9])([ ._-])(?:0[1-9]|1[0-2])\1(?:0[1-9]|[12][0-9]|3[01])(?![a-z0-9])',
    caseSensitive: false);
final _numbered = RegExp(r' - ([0-9]{2,4})(?:v[0-9])?(?=$| *[\[(]| +- )', caseSensitive: false);
final _yearOnly = RegExp(r'^(?:18[89][0-9]|19[0-9][0-9]|20[0-9][0-9])$');
final _group = RegExp(r'^(?:\s*\[[^\]]*\])+');
final _seasonDir =
    RegExp(r'^(?:(?:season|series|staffel|saison|temporada)[ ._-]*\d{1,4}|specials|s\d{1,3})$', caseSensitive: false);
final _year = RegExp(r'(?<![0-9])(18[89][0-9]|19[0-9][0-9]|20[0-9][0-9])(?![0-9]|x[0-9])', caseSensitive: false);
final _release = RegExp(
    r'(?<![a-z0-9])(2160p|1080p|1080i|720p|576p|480p|4k|uhd|bluray|blu-ray|bdrip|brrip|bdremux|web-dl|webdl|webrip|'
    r'hdtv|dvdrip|dvd|remux|x264|x265|h264|h265|h\.264|h\.265|hevc|avc|hdr|hdr10|dv|proper|repack|extended|unrated|'
    r'imax)(?![a-z0-9])',
    caseSensitive: false);
final _ext = RegExp(r'\.[a-z0-9]{2,5}$', caseSensitive: false);
final _nfoUnique = RegExp(r'''<uniqueid\b[^>]*\btype\s*=\s*["'](imdb|tmdb|tvdb)["'][^>]*>\s*([^<\s]+)\s*</uniqueid>''',
    caseSensitive: false);
final _nfoId = RegExp(r'<(imdb|tmdb|tvdb)id>\s*([^<\s]+)\s*<', caseSensitive: false);
final _nfoTmdbUrl = RegExp(r'themoviedb\.org/(?:movie|tv)/(\d{1,12})', caseSensitive: false);
final _nfoSeason = RegExp(r'<season>\s*(\d{1,4})\s*</season>', caseSensitive: false);
final _nfoEpisode = RegExp(r'<episode>\s*(\d{1,4})\s*</episode>', caseSensitive: false);
final _episodeNfo = RegExp(r'<episodedetails\b', caseSensitive: false);
final _idOk = {'imdb': RegExp(r'^tt\d{7,9}$'), 'tmdb': RegExp(r'^[1-9]\d{0,11}$'), 'tvdb': RegExp(r'^[1-9]\d{0,11}$')};

void _addId(Map<String, dynamic> ids, String kind, String value) {
  kind = kind.toLowerCase();
  value = value.trim();
  if (kind == 'imdb') value = value.toLowerCase();
  if (!ids.containsKey(kind) && _idOk[kind]!.hasMatch(value)) ids[kind] = kind == 'imdb' ? value : int.parse(value);
}

Map<String, dynamic> _tagIds(String text) {
  final ids = <String, dynamic>{};
  for (final m in _tag.allMatches(text)) {
    _addId(ids, m.group(1)!, m.group(2)!);
  }
  if (!ids.containsKey('imdb')) {
    final m = _bareImdb.firstMatch(text);
    if (m != null) _addId(ids, 'imdb', m.group(1)!);
  }
  return ids;
}

Map<String, dynamic> _nfoIds(String? nfo) {
  final ids = <String, dynamic>{};
  if (nfo == null || nfo.isEmpty) return ids;
  for (final m in _nfoUnique.allMatches(nfo)) {
    _addId(ids, m.group(1)!, m.group(2)!);
  }
  for (final m in _nfoId.allMatches(nfo)) {
    _addId(ids, m.group(1)!, m.group(2)!);
  }
  if (!ids.containsKey('imdb')) {
    final m = _bareImdb.firstMatch(nfo);
    if (m != null) _addId(ids, 'imdb', m.group(1)!);
  }
  if (!ids.containsKey('tmdb')) {
    final m = _nfoTmdbUrl.firstMatch(nfo);
    if (m != null) _addId(ids, 'tmdb', m.group(1)!);
  }
  return ids;
}

String _cleanName(String s) {
  s = s.replaceAll(_tag, ' ');
  return s.contains(' ') ? s.replaceAll('_', ' ') : s.replaceAll(RegExp(r'[._]'), ' ');
}

// Spaces, dashes, dots, commas and brackets trimmed from both ends, except a bracket that is part of the name:
// "The Office (US)" and "(500) Days of Summer" keep theirs (SPEC Appendix D).
const _pairs = {'(': ')', '[': ']', '{': '}'};
const _junk = ' \t\n\r\f\v-[](){}.,';
int _count(String s, String c) => c.allMatches(s).length;

String _tidy(String s) {
  s = s.replaceAll(RegExp(r'[ \t]+'), ' ').trim();
  while (s.isNotEmpty && _junk.contains(s[s.length - 1])) {
    final c = s[s.length - 1];
    String? opener;
    _pairs.forEach((o, cl) {
      if (cl == c) opener = o;
    });
    if (opener != null && _count(s, opener!) >= _count(s, c)) break;
    s = s.substring(0, s.length - 1);
  }
  while (s.isNotEmpty && _junk.contains(s[0])) {
    final close = _pairs[s[0]];
    if (close != null && _count(s, close) >= _count(s, s[0])) break;
    s = s.substring(1);
  }
  return s;
}

(String, int?) _titleYear(String name) {
  final s = _cleanName(name);
  final years = _year.allMatches(s).where((m) => _tidy(s.substring(0, m.start)).isNotEmpty).toList();
  if (years.isNotEmpty) {
    final m = years.last;
    return (_tidy(s.substring(0, m.start)), int.parse(m.group(1)!));
  }
  final r = _release.firstMatch(s);
  return (_tidy(r != null ? s.substring(0, r.start) : s), null);
}

/// What a video file is, from its path (SPEC Appendix D): {kind, key, ids, title, year, season, episode, by}.
/// [nfo] is the .nfo beside the video, [showNfo] the show folder's tvshow.nfo. `key` is null when only a search by
/// title and year, or the viewer, can tell.
Map<String, dynamic> identify(String path, {String? nfo, String? showNfo}) {
  final parts = path.split(RegExp(r'[\\/]')).where((p) => p.isNotEmpty).toList();
  final stem = (parts.isEmpty ? '' : parts.last).replaceAll(_ext, '');
  final folders = parts.isEmpty ? <String>[] : parts.sublist(0, parts.length - 1).reversed.toList();
  RegExpMatch? m = _sxxexx.firstMatch(stem) ?? _nxnn.firstMatch(stem);
  int? season, episode;
  var numbered = false;
  final epNfo = nfo != null && _episodeNfo.hasMatch(nfo);
  if (m != null) {
    season = int.parse(m.group(1)!);
    episode = int.parse(m.group(2)!);
  } else if (epNfo) {
    final s = _nfoSeason.firstMatch(nfo), e = _nfoEpisode.firstMatch(nfo);
    season = s == null ? null : int.parse(s.group(1)!);
    episode = e == null ? null : int.parse(e.group(1)!);
  }
  final inSeason = folders.isNotEmpty && _seasonDir.hasMatch(_tidy(folders[0]));
  if (m == null) {
    // a show named by date, or by a number with no season: an episode, though which one isn't known
    for (final d in _dated.allMatches(stem)) {
      if (inSeason || _tidy(_cleanName(stem.substring(0, d.start))).isNotEmpty) {
        m = d;
        break;
      }
    }
    if (m == null) {
      final n = _numbered.firstMatch(stem);
      if (n != null &&
          !_yearOnly.hasMatch(n.group(1)!) &&
          !_year.hasMatch(stem.substring(n.end)) &&
          _tidy(_cleanName(stem.substring(0, n.start).replaceFirst(_group, ''))).isNotEmpty &&
          (n.group(1)!.length > 2 || inSeason || (showNfo != null && showNfo.isNotEmpty) || _group.hasMatch(stem))) {
        m = n;
        numbered = true;
        if (season == null && episode == null) episode = int.parse(n.group(1)!);
      }
    }
  }
  final kind = m != null || inSeason || epNfo ? 'episode' : 'movie';
  var ids = <String, dynamic>{};
  var by = 'name';
  String title;
  int? year;
  String? key;
  if (kind == 'movie') {
    for (final text in [stem, ...folders.take(1)]) {
      ids = _tagIds(text);
      if (ids.isNotEmpty) break;
    }
    if (ids.isNotEmpty) {
      by = 'tag';
    } else {
      ids = _nfoIds(nfo);
      by = ids.isNotEmpty ? 'nfo' : 'name';
    }
    (title, year) = _titleYear(stem);
    if ((year == null || title.isEmpty) && folders.isNotEmpty) {
      final (ft, fy) = _titleYear(folders[0]);
      if (ft.isNotEmpty && (fy != null || title.isEmpty)) (title, year) = (ft, fy);
    }
    key = ids['imdb'] != null ? 'movies/${ids['imdb']}' : ids['tmdb'] != null ? 'movies/tmdb-${ids['tmdb']}' : null;
  } else {
    final showDir = inSeason && folders.length > 1 ? folders[1] : folders.isNotEmpty && !inSeason ? folders[0] : '';
    for (final text in folders.take(2)) {
      ids = _tagIds(text);
      if (ids.isNotEmpty) break;
    }
    if (ids.isNotEmpty) {
      by = 'tag';
    } else {
      ids = _nfoIds(showNfo);
      by = ids.isNotEmpty ? 'nfo' : 'name';
    }
    final before = m != null
        ? _tidy(_cleanName(numbered ? stem.substring(0, m.start).replaceFirst(_group, '') : stem.substring(0, m.start)))
        : '';
    (title, year) = before.isNotEmpty ? _titleYear(before) : ('', null);
    if (title.isEmpty && showDir.isNotEmpty) (title, year) = _titleYear(showDir);
    final show = ids['imdb'] as String? ??
        (ids['tmdb'] != null ? 'tmdb-${ids['tmdb']}' : null) ??
        (ids['tvdb'] != null ? 'tvdb-${ids['tvdb']}' : null);
    key = show != null && season != null && episode != null
        ? 'tv/$show/s${season.toString().padLeft(2, '0')}e${episode.toString().padLeft(2, '0')}'
        : null;
    if (key == null && by != 'name' && show == null) by = 'name';
  }
  return {
    'kind': kind, 'key': key, 'ids': ids, 'title': title, 'year': year, 'season': season, 'episode': episode, 'by': by,
  };
}

const hashChunk = 65536;

/// The OpenSubtitles hash (SPEC Appendix D) from the file's size and its first and last 64 KiB. Works the same
/// on the web, where ints are doubles: the sum is kept as two 32-bit halves.
String hashParts(int size, List<int> head, List<int> tail) {
  var lo = size % 0x100000000, hi = (size ~/ 0x100000000) % 0x100000000;
  for (final chunk in [head, tail]) {
    for (var i = 0; i < chunk.length; i += 8) {
      var wlo = 0, whi = 0;
      for (var b = 0; b < 4; b++) {
        wlo += (i + b < chunk.length ? chunk[i + b] : 0) << (8 * b);
        whi += (i + 4 + b < chunk.length ? chunk[i + 4 + b] : 0) << (8 * b);
      }
      final sum = lo + wlo;
      lo = sum % 0x100000000;
      hi = (hi + whi + (sum >= 0x100000000 ? 1 : 0)) % 0x100000000;
    }
  }
  return hi.toRadixString(16).padLeft(8, '0') + lo.toRadixString(16).padLeft(8, '0');
}

// ---------------------------------------------------------------- following playback (SPEC 10.2)

const playbackStates = ['playing', 'paused', 'buffering', 'stopped'];

/// A report further than this from the clock is a seek: jump to it.
const jumpMs = 1500;

/// A smaller difference is eased out over this long, so the clock never jumps or runs backwards.
const easeMs = 2000;

/// Playing with no report for this long: the screen is lost, and the clock stops.
const staleMs = 30000;

int _halfUp(double x) => x >= 0 ? (x + 0.5).floor() : -((-x + 0.5).floor());

int _byStart(Json a, Json b) {
  final d = (a['start_ms'] as num).compareTo(b['start_ms'] as num);
  return d != 0 ? d : '${a['id']}'.compareTo('${b['id']}');
}

/// Follows playback on another screen from its reports (SPEC 10.2), for a second screen such as a phone.
///
/// [report] each now-playing answer at your own monotonic clock's time in ms; [at] as often as you draw.
class Follower {
  List<Json> notes;
  String? item;
  String state = 'stopped';
  double rate = 1;
  int _pos = 0, _at = 0;
  double _err = 0;
  int? _last;
  List<dynamic> seen = [], skipped = [];

  Follower([List<dynamic>? notes]) : notes = _usableSorted(notes);

  static List<Json> _usableSorted(List<dynamic>? notes) =>
      (notes ?? const []).where(usable).map((n) => n as Json).toList()..sort(_byStart);

  Follower setNotes(List<dynamic>? notes) {
    final last = _last;
    this.notes = _usableSorted(notes);
    seen = [];
    skipped = [];
    if (last != null) _startFeed(last);
    return this;
  }

  int _clock(int at) {
    if (state != 'playing') return _pos;
    var dt = at - _at;
    if (dt > staleMs) dt = staleMs;
    final ease = dt >= 0 ? _err * max(0.0, 1 - dt / max(easeMs, rate > 0 ? -_err / rate : 0)) : _err;
    return max(0, _halfUp(_pos + dt * rate - ease));
  }

  String _status(int at) {
    if (item == null) return 'stopped';
    if (state == 'playing' && at - _at > staleMs) return 'lost';
    return state;
  }

  void _startFeed(int pos) {
    for (final n in notes) {
      final s = n['start_ms'] as int;
      if (s > pos) break;
      (pos < s + (n['duration_ms'] as int) ? seen : skipped).add(n['id']);
    }
    _last = pos;
  }

  Json _note(dynamic id) => notes.firstWhere((n) => n['id'] == id, orElse: () => {'start_ms': 0, 'id': ''});

  void _move(int to, bool jumped) {
    final from = _last;
    if (from == null) {
      _startFeed(to);
      return;
    }
    if (to < from) {
      bool keep(dynamic id) => (_note(id)['start_ms'] as int) <= to;
      seen = seen.where(keep).toList();
      skipped = skipped.where(keep).toList();
    } else {
      final done = {...seen, ...skipped};
      for (final n in notes) {
        final s = n['start_ms'] as int;
        if (from < s && s <= to && !done.contains(n['id'])) {
          (!jumped || to < s + (n['duration_ms'] as int) ? seen : skipped).add(n['id']);
        }
      }
    }
    int order(dynamic a, dynamic b) => _byStart(_note(a), _note(b));
    seen.sort(order);
    skipped.sort(order);
    _last = to;
  }

  /// One report. Returns what the clock did: start, stop, jump, state, ease or same.
  String report(int at, String? item, String state, int positionMs, [double rate = 1]) {
    if (!playbackStates.contains(state)) {
      throw ArgumentError('state must be one of ${playbackStates.join(', ')}');
    }
    final pos = max(0, positionMs);
    if (item == null || state == 'stopped') {
      final was = this.item;
      this.item = null;
      this.state = 'stopped';
      _pos = pos;
      _at = at;
      _err = 0;
      _last = null;
      seen = [];
      skipped = [];
      return was != null ? 'stop' : 'same';
    }
    if (item != this.item) {
      this.item = item;
      this.state = state;
      this.rate = rate;
      _pos = pos;
      _at = at;
      _err = 0;
      _last = null;
      seen = [];
      skipped = [];
      _startFeed(pos);
      return 'start';
    }
    final lost = _status(at) == 'lost';
    final before = _clock(at);
    _move(before, false);
    final diff = pos - before;
    final changed = state != this.state;
    this.state = state;
    this.rate = rate;
    _pos = pos;
    _at = at;
    if (lost || diff.abs() > jumpMs) {
      _err = 0;
      _move(pos, true);
      return 'jump';
    }
    if (changed || state != 'playing') {
      _err = 0;
      _move(pos, false);
      return changed ? 'state' : (diff == 0 ? 'same' : 'ease');
    }
    _err = diff.toDouble();
    return diff != 0 ? 'ease' : 'same';
  }

  /// {item, state, position_ms, current, seen, skipped} at [at]; state is also `lost`.
  Json at(int at) {
    final status = _status(at);
    final pos = _clock(at);
    if (item != null) _move(pos, false);
    final on = item != null
        ? notes.where((n) => (n['start_ms'] as int) <= pos && pos < (n['start_ms'] as int) + (n['duration_ms'] as int)).toList()
        : <Json>[];
    return {
      'item': item,
      'state': status,
      'position_ms': item != null ? pos : 0,
      'current': on.isNotEmpty ? on.last['id'] : null,
      'seen': [...seen],
      'skipped': [...skipped],
    };
  }
}

/// Which now-playing session a second screen follows (SPEC 10.2): {session, ask}.
Json pickSession(List<dynamic>? sessions, [String? player]) {
  final mine = (sessions ?? const []).whereType<Map>().where((s) => s['mine'] == true).toList();
  if (player != null) {
    for (final s in mine) {
      final p = s['player'];
      if (p is Map && p['id'] == player) return {'session': s, 'ask': []};
    }
  }
  if (mine.length == 1) return {'session': mine.first, 'ask': []};
  final playing = mine.where((s) => s['state'] == 'playing').toList();
  if (playing.length == 1) return {'session': playing.first, 'ask': []};
  return {'session': null, 'ask': playing.isNotEmpty ? playing : mine};
}
