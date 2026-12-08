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
import 'dart:math' show max;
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
  if (track != null && cues != null && cues.isNotEmpty) return sync(track, cues).track;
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
bool similar(String a, String b) {
  final wa = normalize(a), wb = normalize(b);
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
const _anywhereMinWords = 3; // a line looked for in the whole copy needs this many words
const _nearMinWords = 2; // a one-word near line ("No!") is said all through a film: never tried
const speeds = [1.0, 24000 / 25025, 25025 / 24000];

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
/// A null [expected] looks anywhere in the copy.
int? _match(String text, int? expected, List<List<MapEntry<int, String>>> groups) {
  for (final group in groups) {
    final hits = <int>{};
    for (final c in group) {
      if ((expected == null || (c.key - expected).abs() <= _windowMs) && similar(text, c.value)) hits.add(c.key);
    }
    if (hits.length == 1) return hits.first;
    if (hits.isNotEmpty) return _ambiguous;
  }
  return null;
}

List<MapEntry<String, int>> _anchors(Json note) {
  // Read tolerantly (SPEC 11.1): an anchor that isn't an object, a line whose text isn't a string or whose time
  // isn't a whole number from 0 up, is simply not a line to look for.
  final a = _obj(note['anchor']);
  bool time(dynamic v) => v is int && v >= 0;
  final out = [
    MapEntry(a['text'] is String ? a['text'] as String : '',
        time(a['cue_start_ms']) ? a['cue_start_ms'] as int : note['start_ms'] as int)
  ];
  for (final x in a['near'] is List ? a['near'] as List : const []) {
    if (x is Map && x['text'] is String && time(x['cue_start_ms']) &&
        normalize(x['text'] as String).length >= _nearMinWords) {
      out.add(MapEntry(x['text'] as String, x['cue_start_ms'] as int));
    }
  }
  return out.where((e) => e.key.isNotEmpty).toList();
}

/// Fit a compiled track to this copy using its own dialogue subtitles (from [parseSrt]).
/// Notes whose scene may be missing from this copy are hidden, never shown on the wrong scene.
SyncResult sync(Json track, List<Cue> cues) {
  final out = _clone(track);
  final notes = [
    for (final n in out['notes'] is List ? out['notes'] as List : const [])
      if (usable(n)) (n as Map).cast<String, dynamic>()
  ]..sort((a, b) {
      final d = (a['start_ms'] as int) - (b['start_ms'] as int);
      return d != 0 ? d : _cmpStr(a['id'] as String, b['id'] as String);
    });
  final singles = [for (final c in cues) MapEntry(c.startMs, c.text)];
  final pairs = [
    for (var i = 0; i + 1 < cues.length; i++)
      if (cues[i + 1].startMs - cues[i].endMs <= _joinGapMs) MapEntry(cues[i].startMs, '${cues[i].text} ${cues[i + 1].text}')
  ];
  final groups = [singles, pairs];
  final found = <int, List<int>>{};
  final absent = <int>{}; // notes with near lines, none of which this copy has: their scene was cut
  final byNear = <int>{}; // notes matched by one of their near lines rather than their anchor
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
        if (shift == null && normalize(a.key).length < _anywhereMinWords) {
          none++;
          continue;
        }
        final at = _match(a.key, shift == null ? null : a.value + shift, groups);
        if (at != null && at != _ambiguous) {
          found[i] = [a.value, at];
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
  final idx = found.keys.toList()..sort();
  var speed = 1.0;
  if (idx.isNotEmpty) {
    List<int>? bestKey;
    for (var k = 0; k < speeds.length; k++) {
      final offs = [for (final i in idx) found[i]![1] - (found[i]![0] * speeds[k]).truncate()];
      var jumps = 0;
      for (var j = 0; j + 1 < offs.length; j++) {
        if ((offs[j] - offs[j + 1]).abs() > _agreeMs) jumps++;
      }
      final spread = offs.reduce((a, b) => a > b ? a : b) - offs.reduce((a, b) => a < b ? a : b);
      final key = [jumps, spread, k];
      if (bestKey == null ||
          key[0] < bestKey[0] ||
          (key[0] == bestKey[0] && (key[1] < bestKey[1] || (key[1] == bestKey[1] && key[2] < bestKey[2])))) {
        bestKey = key;
        speed = speeds[k];
      }
    }
  } else {
    final r = _obj(track['reference'])['runtime_ms'] ?? track['reference_runtime_ms'];
    final ref = r is num ? r : null; // a runtime that isn't a number says nothing about the speed
    final ratio = (ref != null && ref != 0 && cues.isNotEmpty) ? cues.last.endMs / ref : 1.0;
    speed = speeds.firstWhere((sp) => (ratio - sp).abs() <= 0.01, orElse: () => 1.0);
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
    final gap = [_wrongLineMs, _wrongRatio * (p - q).abs()].reduce((a, b) => a > b ? a : b);
    if ((o - p).abs() > gap && (o - q).abs() > gap) wrong.add(t[1]);
  }
  final offsets = {for (final i in idx) if (!wrong.contains(i)) i: all[i]!};
  final kept0 = offsets.keys.toList();
  final vals = offsets.values.toList();
  final uniform = vals.isNotEmpty &&
      vals.reduce((a, b) => a > b ? a : b) - vals.reduce((a, b) => a < b ? a : b) <= _agreeMs;
  final kept = <Json>[], hidden = <String>[];
  for (var i = 0; i < notes.length; i++) {
    final n = notes[i];
    int shift;
    String method;
    if (offsets.containsKey(i)) {
      shift = offsets[i]!;
      method = 'anchor';
    } else if (kept0.isNotEmpty && absent.contains(i)) {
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
        hidden.add(n['id'] as String);
        continue;
      }
      method = 'neighbour';
    } else {
      shift = 0;
      method = 'scaled';
    }
    final start = ((n['start_ms'] as int) * speed).truncate() + shift;
    n['start_ms'] = start < 0 ? 0 : start;
    n['sync'] = {'method': method};
    kept.add(n);
  }
  out['notes'] = kept;
  if (cues.isNotEmpty) {
    out['reference'] = {..._obj(out['reference']), 'runtime_ms': cues.last.endMs};
    out.remove('editions'); // its maps start from the reference's clock, which these times no longer are on
  }
  return SyncResult(out, {
    'notes': kept.length,
    'anchored': offsets.length,
    'hidden': hidden,
    'speed': (speed * 10000).round() / 10000,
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
  for (final n in all) {
    final s = n['start_ms'] as int;
    final r = cut.map!.where((r) => r[0] <= s && s < r[1]).firstOrNull;
    if (r == null) {
      hidden.add(n['id'] as String);
      continue;
    }
    n['start_ms'] = s + r[2];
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
    if (cues == null || cues.isEmpty) {
      extra = [];
    } else {
      final before = {for (final n in extra) n['id']: n['start_ms'] as int};
      final fitted = sync({...community, 'notes': extra}, cues).track;
      extra = [];
      for (final n in (fitted['notes'] as List).cast<Json>()) {
        n.remove('sync');
        final moved = (n['start_ms'] as int) - before[n['id']]!;
        final anchor = n['anchor'] is Map ? n['anchor'] as Map : <String, dynamic>{};
        final near = anchor['near'] is List ? anchor['near'] as List : const [];
        for (final line in [anchor, ...near]) {
          if (line is Map && line['cue_start_ms'] is int) {
            final v = (line['cue_start_ms'] as int) + moved;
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
Json? mergeAll(List<Json?> bundles, [List<Cue>? cues]) {
  final list = bundles.whereType<Json>().toList();
  if (list.isEmpty) return null;
  if (list.every((b) => _runtimeOf(b) == _runtimeOf(list[0])) || cues == null || cues.isEmpty) {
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
  merged['reference'] = {..._obj(list[0]['reference']), 'runtime_ms': cues.last.endMs};
  for (final b in list) {
    merged = mergeBundles(merged, b, cues)!;
  }
  return (merged['notes'] as List).isNotEmpty ? merged : _clone(list[0]);
}

// ------------------------------------------------------------ subtitles in and out

// Whitespace exactly as JavaScript's \s. (Dart's String.trim also strips U+0085, which the spec doesn't.)
final _wsEnds = RegExp(r'^\s+|\s+$');
String _trim(String s) => s.replaceAll(_wsEnds, '');

final _time = RegExp(r'(?:(\d+):)?(\d{2}):(\d{2})[,.](\d{1,3})'); // WebVTT may leave out the hours
final _entity = RegExp(r'&(amp|lt|gt|quot|apos|nbsp|lrm|rlm);|&#([0-9]+);|&#[xX]([0-9a-fA-F]+);');
const _named = {'amp': '&', 'lt': '<', 'gt': '>', 'quot': '"', 'apos': "'", 'nbsp': '\u00a0', 'lrm': '\u200e', 'rlm': '\u200f'};
String _decode(String s) => s.replaceAllMapped(_entity, (m) {
      if (m[1] != null) return _named[m[1]]!;
      final cp = m[2] != null ? int.parse(m[2]!) : int.parse(m[3]!, radix: 16);
      return cp > 0 && cp <= 0x10FFFF && !(cp >= 0xD800 && cp <= 0xDFFF) ? String.fromCharCode(cp) : m[0]!;
    });
final _tags = RegExp(r'<[^>]+>|\{\\[^}]*\}');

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
      } else if (k == 'MPEGTS' && RegExp(r'^\d+$').hasMatch(v)) {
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
    final body = lines.sublist(t + 1).map((l) {
      final x = l.replaceAll(_tags, '');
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

// A line may not start with closing punctuation, or end with opening punctuation (kinsoku shori).
final _noStart = '、。，．・：；？！ー）」』】〕〉》〙〗｝］〟’”ゝゞヽヾぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ'.runes.toSet();
final _noEnd = '（「『【〔〈《〘〖｛［〝‘“'.runes.toSet();

/// How wide a line is: wide (Chinese and Japanese) characters count two, everything else one.
int columns(String text) => text.runes.fold(0, (n, r) => n + (_isWideRune(r) ? 2 : 1));

List<List<String>> _units(String text) {
  final out = <List<String>>[];
  for (final word in text.split(' ')) {
    var piece = '', sep = ' ';
    int? prev;
    for (final r in word.runes) {
      if (piece.isNotEmpty && (_isWideRune(r) || _isWideRune(prev!)) && !_noStart.contains(r) && !_noEnd.contains(prev)) {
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
  for (var w = _lineWidth; w > 0; w--) {
    final cand = wrap(text, w);
    if (cand.length == target) {
      best = cand;
      break;
    }
    if (cand.length > target) break;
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
  for (final note in notes) {
    final body = _plain(_clean(note['text'] as String));
    var text = _trim(prefix).isNotEmpty ? _clean(prefix + body) : body;
    if (unchecked(note) && _trim(label).isNotEmpty) text = _clean('$text (${_plain(_clean(label))})'); // SPEC 8.1 step 2
    final pl = pages(text);
    final sizes = [for (final p in pl) p.fold<int>(0, (n, l) => n + _cps(l))];
    final total = sizes.fold<int>(0, (a, b) => a + b) == 0 ? 1 : sizes.fold<int>(0, (a, b) => a + b);
    final start = note['start_ms'] as int, duration = note['duration_ms'] as int;
    var acc = 0;
    for (var i = 0; i < pl.length; i++) {
      final s = start + (duration * acc) ~/ total;
      acc += sizes[i];
      final e = i == pl.length - 1 ? start + duration : start + (duration * acc) ~/ total;
      out.add([s, e, pl[i]]);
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
      if (c.endMs > c.startMs) [c.startMs, c.endMs, 'd', c.lines.isNotEmpty ? c.lines : [c.text]],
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
    final body = [...t, ...d].join('\n');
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

  /// The copy's cut, used until dialogue arrives (SPEC 6.7).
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
      // HLS repeats a cue in every segment it spans
      if (_seen.add(jsonEncode([c.startMs, c.endMs, c.text]))) cues.add(c);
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
    final r = sync(u, cues);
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

String _tidy(String s) => s
    .replaceAll(RegExp(r'[ \t]+'), ' ')
    .trim()
    .replaceAll(RegExp(r'^[\s\-\[\](){}.,]+'), '')
    .replaceAll(RegExp(r'[\s\-\[\](){}.,]+$'), '');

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
  final m = _sxxexx.firstMatch(stem) ?? _nxnn.firstMatch(stem);
  int? season, episode;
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
    final before = m != null ? _tidy(_cleanName(stem.substring(0, m.start))) : '';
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
    final ease = dt >= 0 ? _err * max(0.0, 1 - dt / easeMs) : _err;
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

// ---------------------------------------------------------------- listening (SPEC 6.8)

const listenBits = 20,
    listenRun = 3,
    listenMinWords = 5,
    listenSpacingMs = 5000,
    listenElsewhereMs = 10000,
    listenConfirmMs = 20000,
    listenPaceMs = 300;

/// SPEC 6.8: the code of a run of words in the title at [path] (e.g. "movies/tt0085334").
int listenCode(String path, List<String> words) {
  var h = 0x811C9DC5;
  for (final b in utf8.encode('$path|${words.join(' ')}')) {
    final x = h ^ b;
    // x * 0x01000193 mod 2^32, without products past 2^53 (safe on the web too)
    h = (x * 0x193 + ((x & 0xFF) << 24)) & 0xFFFFFFFF;
  }
  return h >> (32 - listenBits);
}

List<List<int>> _runs(String path, List<String> w) => [
      for (var j = 0; j + listenRun <= w.length; j++) [j, listenCode(path, w.sublist(j, j + listenRun))]
    ];

/// SPEC 6.8: a listen file from the reference copy's dialogue (cues from [parseSrt], on the reference's clock).
Json makeListen(String path, List<Cue> cues, [String lang = 'en']) {
  final idx = [for (var i = 0; i < cues.length; i++) i]
    ..sort((a, b) {
      final d = cues[a].startMs - cues[b].startMs;
      if (d != 0) return d;
      final e = cues[a].endMs - cues[b].endMs;
      return e != 0 ? e : a - b;
    });
  final lines = <List<dynamic>>[];
  for (final i in idx) {
    final w = normalize(cues[i].text);
    final r = _runs(path, w);
    lines.add([cues[i].startMs, w.length >= listenMinWords ? r : <List<int>>[], {for (final x in r) x[1]}]);
  }
  final where = <int, List<int>>{};
  for (final l in lines) {
    for (final code in l[2] as Set<int>) {
      (where[code] ??= []).add(l[0] as int);
    }
  }
  final out = <Json>[];
  int? last;
  for (final l in lines) {
    final t = l[0] as int;
    if (last != null && t - last < listenSpacingMs) continue;
    final kept = [
      for (final r in l[1] as List<List<int>>)
        if (where[r[1]]!.every((o) => (o - t).abs() <= listenElsewhereMs)) [r[0], r[1]]
    ];
    if (kept.length >= 2) {
      out.add({'t': t, 'c': kept});
      last = t;
    }
  }
  return {'format': 'factrack-listen/0.1', 'lang': lang, 'lines': out};
}

/// The title's listen file (SPEC 6.8, 9.2), or null when the repository has none.
Future<Json?> fetchListen(String imdb,
    {int? season, int? episode, String lang = 'en', String base = dist, http.Client? client}) async {
  final path = titlePath(imdb, season: season, episode: episode);
  try {
    final got = await _getJson('$base/$path/listen.$lang.json', client);
    if (got is Map) return Map<String, dynamic>.from(got);
  } catch (_) {}
  return null;
}

/// Finds where a title is from what the phone hears (SPEC 6.8). [heard] the recogniser's words as
/// `[atMs, text]` pairs on your own monotonic clock; [at] gives the position on the reference's clock.
class Listener {
  final String path;
  final List<List<dynamic>> _lines = []; // [t, [[j, code], ...]]
  final Map<int, List<int>> _byCode = {};
  String state = 'listening';
  double speed = 1;
  int _at = 0, _t = 0;
  List<int>? _pending;

  Listener(Object? listen, this.path) {
    final ls = listen is Map && listen['lines'] is List ? listen['lines'] as List : const [];
    for (final ln in ls) {
      if (ln is! Map) continue;
      final cs = ln['c'] is List ? ln['c'] as List : const [];
      final codes = [
        for (final c in cs)
          if (c is List && c.length == 2 && c[0] is int && c[0] >= 0 && c[1] is int && c[1] >= 0)
            [c[0] as int, c[1] as int]
      ];
      final t = ln['t'];
      if (t is int && t >= 0 && codes.length >= 2) _lines.add([t, codes]);
    }
    final order = [for (var i = 0; i < _lines.length; i++) i]
      ..sort((a, b) {
        final d = (_lines[a][0] as int) - (_lines[b][0] as int);
        return d != 0 ? d : a - b;
      });
    final sorted = [for (final i in order) _lines[i]];
    _lines
      ..clear()
      ..addAll(sorted);
    for (var i = 0; i < _lines.length; i++) {
      for (final c in _lines[i][1] as List<List<int>>) {
        (_byCode[c[1]] ??= []).add(i);
      }
    }
  }

  List<num>? _find(List<MapEntry<int, String>> words) {
    final w = [for (final x in words) x.value];
    final hits = <int, List<List<int>>>{};
    for (var k = 0; k + listenRun <= w.length; k++) {
      final code = listenCode(path, w.sublist(k, k + listenRun));
      for (final i in _byCode[code] ?? const <int>[]) {
        final h = hits[i] ??= [];
        for (final c in _lines[i][1] as List<List<int>>) {
          if (c[1] == code) h.add([k, c[0]]);
        }
      }
    }
    final times = [for (final x in words) x.key];
    final gaps = <int>[
      for (var i = 0; i + 1 < times.length; i++)
        if (times[i + 1] > times[i]) times[i + 1] - times[i]
    ]..sort();
    final pace = gaps.isEmpty ? listenPaceMs : gaps[gaps.length ~/ 2].clamp(150, 600);
    List<num>? best; // [n, share, near, t, start]
    for (final i in hits.keys.toList()..sort()) {
      final hs = hits[i]!..sort((a, b) => a[0] != b[0] ? a[0] - b[0] : a[1] - b[1]);
      final total = (_lines[i][1] as List).length;
      for (final h0 in hs) {
        final group = [for (final h in hs) if (((h[0] - h[1]) - (h0[0] - h0[1])).abs() <= 2) h];
        final n = {for (final g in group) g[1]}.length;
        if (n >= 2 && n * 5 >= total * 2) {
          final t = _lines[i][0] as int;
          final start = times[group[0][0]] - group[0][1] * pace;
          final near = state != 'listening' ? -(t - (_t + (start - _at) / speed)).abs() : -t.toDouble();
          final share = n / total;
          if (best == null ||
              n > best[0] ||
              (n == best[0] && (share > best[1] || (share == best[1] && near > best[2])))) {
            best = [n, share, near, t, start];
          }
        }
      }
    }
    return best == null ? null : [best[3], best[4]];
  }

  double? _fits(int at, int t, int at0, int t0) {
    double? bestD, bestS;
    for (final s in speeds) {
      final d = (t - (t0 + (at - at0) / s)).abs();
      if (d <= _agreeMs && (bestD == null || d < bestD)) {
        bestD = d;
        bestS = s;
      }
    }
    return bestS;
  }

  /// Words just recognised, in order: `[atMs, text]` pairs. Returns none, sync, same, sure, doubt or move.
  String heard(List<dynamic> words) {
    final flat = <MapEntry<int, String>>[];
    for (final p in words) {
      final a = (p[0] as num).truncate();
      for (final x in normalize('${p[1]}')) {
        flat.add(MapEntry(a, x));
      }
    }
    final found = flat.isEmpty ? null : _find(flat);
    if (found == null) return 'none';
    final t = found[0] as int, at = found[1] as int;
    if (state == 'listening') {
      state = 'synced';
      _at = at;
      _t = t;
      speed = 1;
      _pending = null;
      return 'sync';
    }
    final s = state == 'synced'
        ? _fits(at, t, _at, _t)
        : ((t - (_t + (at - _at) / speed)).abs() <= _agreeMs ? speed : null);
    if (s != null) {
      _pending = null;
      if (state == 'synced' && at - _at >= listenConfirmMs) {
        state = 'sure';
        speed = s;
        _at = at;
        _t = t;
        return 'sure';
      }
      if (state == 'sure') {
        _at = at;
        _t = t;
      }
      return 'same';
    }
    final p = _pending;
    if (p != null && at != p[0]) {
      final s2 = _fits(at, t, p[0], p[1]);
      if (s2 != null) {
        final sure = at - p[0] >= listenConfirmMs;
        state = sure ? 'sure' : 'synced';
        speed = sure ? s2 : 1;
        _at = at;
        _t = t;
        _pending = null;
        return 'move';
      }
    }
    _pending = [at, t];
    return 'doubt';
  }

  /// `{state: listening | synced | sure, position_ms (null while listening), speed}`.
  Json at(int atMs) {
    if (state == 'listening') return {'state': 'listening', 'position_ms': null, 'speed': 1.0};
    final pos = _halfUp(_t + (atMs - _at) / speed);
    return {'state': state, 'position_ms': pos < 0 ? 0 : pos, 'speed': (speed * 10000).round() / 10000};
  }
}
