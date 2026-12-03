import 'dart:convert';
import 'dart:io';

import 'package:factrack/factrack.dart' as factrack;
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:test/test.dart';

const distBase = 'https://raw.githubusercontent.com/cmgfender/factrack/dist';

MockClient fake(Map<String, Object> routes, List<String> seen) => MockClient((req) async {
      final url = req.url.toString();
      seen.add(url);
      for (final e in routes.entries) {
        if (url.startsWith(e.key)) {
          if (e.value == 'down') throw http.ClientException('refused');
          return http.Response(jsonEncode(e.value), 200);
        }
      }
      return http.Response('', 404);
    });

void main() {
  test('community is the default and needs no server', () async {
    final seen = <String>[];
    final t = await factrack.fetchTrack('tt1', level: 'light', client: fake({distBase: {'from': 'community'}}, seen));
    expect(t!['from'], 'community');
    expect(seen, ['$distBase/movies/tt1/official-light.en.json']);
  });

  test('server only asks the server', () async {
    final seen = <String>[];
    final t = await factrack.fetchTrack('tt1',
        source: 'server', server: 'http://srv/', client: fake({'http://srv': {'from': 'server'}}, seen));
    expect(t!['from'], 'server');
    expect(seen, ['http://srv/api/v1/tracks/movies/tt1?set=official&level=medium&lang=en&source=server']);
    expect(() => factrack.fetchTrack('tt1', source: 'server'), throwsArgumentError);
    expect(
        factrack.fetchBundle('tt1', source: 'server', server: 'http://srv', client: fake({'http://srv': 'down'}, [])),
        throwsA(predicate((e) => '$e'.contains("couldn't reach http://srv"))));  // says where it couldn't reach
  });

  test('both falls back to the community', () async {
    final seen = <String>[];
    var b = await factrack.fetchBundle('tt1',
        source: 'both', server: 'http://srv', client: fake({'http://srv': {'from': 'server'}}, seen));
    expect(b!['from'], 'server');
    expect(seen, ['http://srv/api/v1/tracks/movies/tt1/bundle?source=both']);
    b = await factrack.fetchBundle('tt1',
        source: 'both', server: 'http://srv', client: fake({'http://srv': 'down', distBase: {'from': 'community'}}, []));
    expect(b!['from'], 'community');
    b = await factrack.fetchBundle('tt1',
        source: 'both', server: 'http://srv', client: fake({distBase: {'from': 'community'}}, []));
    expect(b!['from'], 'community');
  });

  test('fetchTrack with cues comes back fitted, and a session fits as dialogue arrives', () async {
    final v = jsonDecode(File('../../tests/vectors/sync/01-logo-shift-split-and-reworded.json').readAsStringSync())
        as Map<String, dynamic>;
    final cues = factrack.parseSrt(v['dialogue_srt'] as String);
    final fitted = await factrack.fetchTrack('tt1', cues: cues, client: fake({distBase: v['track'] as Object}, []));
    expect(jsonEncode(fitted), jsonEncode(v['expected']['track']));
    final seen = <String>[];
    final s = await factrack.openSession('tt1', level: 'light', client: fake({distBase: v['track'] as Object}, seen));
    expect(s.fitted, false);
    s.addCues(cues);
    expect(s.fitted, true);
    expect((await s.change(level: 'heavy')).fitted, true);
    expect(seen, ['$distBase/movies/tt1/official-light.en.json', '$distBase/movies/tt1/official-heavy.en.json']);
  });

  test('ratings: a rate link per note, and nothing breaks without them', () async {
    const url = 'https://github.com/cmgfender/factrack/issues/9#issuecomment-1';
    final seen = <String>[];
    final r = await factrack.fetchRatings('tt1',
        client: fake({distBase: {'issue': 'x', 'notes': {'a': {'url': url, 'up': 3, 'down': 1}}}}, seen));
    expect(seen, ['$distBase/movies/tt1/ratings.json']);
    expect(factrack.rateUrl('a', r), url);
    expect(factrack.rateUrl('b', r), isNull);
    expect(factrack.rateUrl('a', {'notes': {'a': {'url': 'javascript:alert(1)'}}}), isNull);
    expect(await factrack.fetchRatings('tt1', client: fake({}, [])), {'notes': {}});
    expect(await factrack.fetchRatings('tt1', client: fake({distBase: 'down'}, [])), {'notes': {}});
    expect(factrack.rateUrl('a', null), isNull);
  });
}
