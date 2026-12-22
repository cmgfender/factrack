// Every vector in tests/vectors must come out exactly as the Python reference says. Run: dart test
import 'dart:convert';
import 'dart:io';

import 'package:factrack/factrack.dart';
import 'package:test/test.dart';

final vec = Directory('../../tests/vectors');

List<File> files(String sub, String ext) =>
    (Directory('${vec.path}/$sub').listSync().whereType<File>().where((f) => f.path.endsWith(ext)).toList()
      ..sort((a, b) => a.path.compareTo(b.path)));

dynamic load(File f) => jsonDecode(f.readAsStringSync());

/// JSON with keys sorted and whole-valued doubles written as ints, so 1.0 == 1 and key order doesn't matter.
String canon(dynamic v) {
  if (v is Map) {
    final keys = v.keys.map((k) => k as String).toList()..sort();
    return '{${keys.map((k) => '${jsonEncode(k)}:${canon(v[k])}').join(',')}}';
  }
  if (v is List) return '[${v.map(canon).join(',')}]';
  if (v is double && v == v.truncateToDouble()) return v.toInt().toString();
  return jsonEncode(v);
}

void main() {
  for (final f in files('render', '.json')) {
    test('render ${f.uri.pathSegments.last}', () {
      final want = File(f.path.replaceAll(RegExp(r'\.json$'), '.srt')).readAsStringSync();
      expect(toSrt(load(f) as Map<String, dynamic>), want);
      expect(toVtt(load(f) as Map<String, dynamic>),
          File(f.path.replaceAll(RegExp(r'\.json$'), '.vtt')).readAsStringSync());
    });
  }
  for (final f in files('compile', '.json')) {
    test('compile ${f.uri.pathSegments.last}', () {
      final v = load(f) as Map<String, dynamic>;
      (v['expected'] as Map<String, dynamic>).forEach((key, want) {
        final parts = key.split('.');
        final sl = parts[0].split('-');
        final got = compileTrack(v['bundle'] as Map<String, dynamic>, set: sl[0], level: sl[1], lang: parts[1]);
        expect(canon(got), canon(want), reason: key);
      });
    });
  }
  for (final f in files('sync', '.json')) {
    test('sync ${f.uri.pathSegments.last}', () {
      final v = load(f) as Map<String, dynamic>;
      final got = sync(v['track'] as Map<String, dynamic>, parseSrt(v['dialogue_srt'] as String));
      expect(canon(got.track), canon(v['expected']['track']));
      expect(canon(got.stats), canon(v['expected']['stats']));
    });
  }

  for (final f in files('session', '.json')) {
    test('session ${f.uri.pathSegments.last}', () {
      final v = load(f) as Map<String, dynamic>;
      final s = Session(v['track'] as Map<String, dynamic>,
          tsZero: v['ts_zero'] as int, edition: v['edition'] as String?, durationMs: v['duration_ms'] as int?);
      final states = [
        {'track': s.track, 'fitted': s.fitted, 'stats': s.stats}
      ];
      for (final feed in v['feeds'] as List) {
        s.addSubtitles(feed as String);
        states.add({'track': s.track, 'fitted': s.fitted, 'stats': s.stats});
      }
      expect(canon(states), canon(v['expected']));
    });
  }

  test('moving to another cut without dialogue (SPEC 6.7)', () {
    for (final c in load(File('${vec.path}/cut.json')) as List) {
      final got = toCut(c['track'] as Map<String, dynamic>,
          edition: c['edition'] as String?, durationMs: c['duration_ms'] as int?);
      expect(canon({'track': got.track, 'stats': got.stats}), canon(c['expected']), reason: c['name'] as String);
    }
  });

  test('X-TIMESTAMP-MAP in HLS WebVTT segments', () {
    for (final c in load(File('${vec.path}/parse-timestamp-map.json')) as List) {
      final got = parseSrt(c['text'] as String, tsZero: c['ts_zero'] as int)
          .map((q) => {'start_ms': q.startMs, 'end_ms': q.endMs, 'text': q.text, 'lines': q.lines})
          .toList();
      expect(canon(got), canon(c['expected']));
    }
  });

  test('contribute links fill the community form exactly like the reference', () {
    for (final c in load(File('${vec.path}/contribute.json')) as List) {
      final params = contributeParams(c['note'] as Map<String, dynamic>, c['title'] as Map<String, dynamic>);
      expect([for (final e in params) [e.key, e.value]], c['params']);
      final url = Uri.parse(contributeUrl(c['note'] as Map<String, dynamic>, c['title'] as Map<String, dynamic>));
      expect('${url.origin}${url.path}', 'https://github.com/cmgfender/factrack/issues/new');
      expect(url.queryParameters, {for (final p in c['params'] as List) p[0]: p[1]});
    }
  });

  test('category filters pick exactly like the reference', () {
    for (final c in load(File('${vec.path}/compile-options.json')) as List) {
      final a = c['args'] as Map<String, dynamic>;
      final got = compileTrack(c['bundle'] as Map<String, dynamic>,
          set: a['set'] as String,
          level: a['level'] as String,
          lang: a['lang'] as String,
          categories: (a['categories'] as List).cast<String>(),
          spoilers: a['spoilers'] as bool? ?? true);
      expect(canon(got), canon(c['expected']));
    }
    expect(() => compileTrack({'notes': []}, categories: ['bloopers']), throwsArgumentError);
  });
  test('several repositories merge exactly like the reference', () {
    final v = load(File('${vec.path}/merge.json')) as Map<String, dynamic>;
    for (final c in (v['merge_all'] as List).cast<Map<String, dynamic>>()) {
      final bundles = (c['bundles'] as List).map((b) => b as Map<String, dynamic>?).toList();
      final cues = c['srt'] == null ? null : parseSrt(c['srt'] as String);
      expect(canon(mergeAll(bundles, cues)), canon(c['expected']), reason: c['name'] as String);
    }
    for (final c in (v['merge_bundles'] as List).cast<Map<String, dynamic>>()) {
      final got = mergeBundles(c['own'] as Map<String, dynamic>, c['community'] as Map<String, dynamic>,
          parseSrt(c['srt'] as String));
      expect(canon(got), canon(c['expected']), reason: c['name'] as String);
    }
  });
  for (final f in files('render-combined', '.json')) {
    test('combined ${f.uri.pathSegments.last}', () {
      final v = load(f) as Map<String, dynamic>;
      final cues = parseSrt(v['dialogue_srt'] as String);
      expect(toCombinedSrt(v['track'] as Map<String, dynamic>, cues), v['expected_srt']);
      expect(toCombinedSrt(v['track'] as Map<String, dynamic>, cues, italic: false), v['expected_srt_no_italic']);
    });
  }

  test('identify finds a title from a file path exactly like the reference', () {
    for (final c in load(File('${vec.path}/identify.json')) as List) {
      final got = identify(c['path'] as String, nfo: c['nfo'] as String?, showNfo: c['show_nfo'] as String?);
      expect(canon(got), canon(c['expected']), reason: c['path'] as String);
    }
  });

  test('the OpenSubtitles hash matches the reference', () {
    for (final c in load(File('${vec.path}/hash.json')) as List) {
      final size = c['size'] as int;
      final data = List<int>.generate(size, (i) => (i * 31 + 7) & 255);
      final n = size < hashChunk ? size : hashChunk;
      expect(hashParts(size, data.sublist(0, n), data.sublist(size - n)), c['expected']);
    }
  });

  test('Follower and pickSession follow playback exactly like the reference', () {
    final v = load(File('${vec.path}/follow.json')) as Map;
    for (final c in v['follow'] as List) {
      final f = Follower(c['notes'] as List);
      for (final st in c['steps'] as List) {
        final r = st['report'];
        if (r != null) {
          expect(
              f.report(st['at'] as int, r['item'] as String?, r['state'] as String, r['position_ms'] as int,
                  ((r['rate'] ?? 1) as num).toDouble()),
              st['did'],
              reason: '${c['name']} @${st['at']}');
        } else {
          expect(f.at(st['at'] as int), st['expected'], reason: '${c['name']} @${st['at']}');
        }
      }
    }
    for (final c in v['pick'] as List) {
      expect(pickSession(c['sessions'] as List, c['player'] as String?), c['expected']);
    }
  });

  // tests/vectors/fit.json gives the dialogue as cues, so that cues no parser writes are covered too. A cue this
  // library's Cue type can't hold (not an object, a time that isn't a whole number) is left out here.
  final fit = load(File('${vec.path}/fit.json')) as Map<String, dynamic>;
  List<Cue>? cuesOf(dynamic list) => list is! List
      ? null
      : [
          for (final c in list)
            if (c is Map && c['start_ms'] is int && c['end_ms'] is int && c['text'] is String)
              Cue(c['start_ms'] as int, c['end_ms'] as int, c['text'] as String,
                  c['lines'] is List ? (c['lines'] as List).cast<String>() : const [])
        ];
  dynamic cueJson(Cue c, Map like) =>
      {'start_ms': c.startMs, 'end_ms': c.endMs, 'text': c.text, if (like.containsKey('lines')) 'lines': c.lines};
  for (final c in (fit['sync'] as List).cast<Map<String, dynamic>>()) {
    test('fit sync ${c['name']}', () {
      final got = sync(c['track'] as Map<String, dynamic>, cuesOf(c['cues']),
          edition: c['edition'] as String?, durationMs: c['duration_ms'] as int?);
      expect(canon(got.stats), canon(c['expected']['stats']));
      expect(canon(got.track), canon(c['expected']['track']));
    });
  }
  test('fit: merging two and several bundles', () {
    for (final c in (fit['merge_bundles'] as List).cast<Map<String, dynamic>>()) {
      final got = mergeBundles(c['own'] as Map<String, dynamic>?, c['community'] as Map<String, dynamic>?, cuesOf(c['cues']));
      expect(canon(got), canon(c['expected']), reason: c['name'] as String);
    }
    for (final c in (fit['merge_all'] as List).cast<Map<String, dynamic>>()) {
      final got = mergeAll((c['bundles'] as List).cast<Map<String, dynamic>?>(), cuesOf(c['cues']));
      expect(canon(got), canon(c['expected']), reason: c['name'] as String);
    }
  });
  test('fit: fittingCues keeps playable dialogue in time order', () {
    for (final c in (fit['fitting_cues'] as List).cast<Map<String, dynamic>>()) {
      final want = c['expected'] as List;
      final got = fittingCues(cuesOf(c['cues']));
      expect(got.length, want.length, reason: c['name'] as String);
      for (var i = 0; i < got.length; i++) {
        expect(canon(cueJson(got[i], want[i] as Map)), canon(want[i]), reason: c['name'] as String);
      }
    }
  });
  test("fit: dialogue + trivia skips cues that can't be shown", () {
    for (final c in (fit['combined'] as List).cast<Map<String, dynamic>>()) {
      expect(toCombinedSrt(c['track'] as Map<String, dynamic>, cuesOf(c['cues'])!), c['expected_srt'], reason: c['name'] as String);
    }
  });
  test('fit: a session keeps only playable cues', () {
    for (final c in (fit['session'] as List).cast<Map<String, dynamic>>()) {
      final s = Session(c['track'] as Map<String, dynamic>);
      final states = [
        {'track': s.track, 'fitted': s.fitted, 'stats': s.stats}
      ];
      for (final feed in c['feeds'] as List) {
        s.addCues(cuesOf(feed)!);
        states.add({'track': jsonDecode(jsonEncode(s.track)), 'fitted': s.fitted, 'stats': s.stats});
      }
      expect(canon(states), canon(c['expected']), reason: c['name'] as String);
    }
  });
}
