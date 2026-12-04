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
  test('quality: the repository\'s tiers, and {} without them (SPEC 3.8)', () async {
    final seen = <String>[];
    final q = {'en': {'tier': 'silver', 'next': [{'need': 'master'}]}};
    expect(await factrack.fetchQuality('tt1', season: 1, episode: 2, client: fake({distBase: q}, seen)), q);
    expect(seen, ['$distBase/tv/tt1/s01e02/quality.json']);
    expect(await factrack.fetchQuality('tt1', client: fake({}, [])), <String, dynamic>{});
    expect(await factrack.fetchQuality('tt1', client: fake({distBase: 'down'}, [])), <String, dynamic>{});
    expect(factrack.tiers, ['bronze', 'silver', 'gold', 'platinum']);
    expect(factrack.tierNames['platinum'], 'Platinum');
  });
  test('categories and spoilers work from any source', () async {
    Map<String, Object> note(String id, int start, String category, [Map<String, Object> extra = const {}]) => {
          'id': id, 'start_ms': start, 'duration_ms': 5000, 'text': 'Note $id.',
          'anchor': {'text': id, 'cue_start_ms': start}, 'lang': 'en', 'origin': 'human', 'reviewed': true,
          'category': category, ...extra
        };
    final bundle = {
      'format': 'factrack-bundle/0.2', 'title': 'T', 'ids': {'imdb': 'tt1'}, 'license': 'CC-BY-SA-4.0',
      'official': ['a', 'b', 'c'],
      'notes': [note('a', 0, 'continuity'), note('b', 400000, 'cast', {'spoiler': true}), note('c', 800000, 'music')]
    };
    ids(Map<String, dynamic>? t) => [for (final n in t!['notes'] as List) (n as Map)['id']];
    final seen = <String>[];
    final community = fake({'$distBase/movies/tt1/bundle.json': bundle, distBase: {'notes': []}}, seen);
    final t = await factrack.fetchTrack('tt1', categories: ['goofs'], client: community);
    expect(ids(t), ['a']);
    expect((t!['selection'] as Map)['categories'], factrack.expandCategories(['goofs']));
    expect(seen, ['$distBase/movies/tt1/bundle.json']); // the ready-made files hold every kind: pick here
    expect(ids(await factrack.fetchTrack('tt1', spoilers: false, client: community)), ['a', 'c']);
    expect(() => factrack.fetchTrack('tt1', categories: ['nope'], client: community), throwsArgumentError);
    final srv = <String>[];
    await factrack.fetchTrack('tt1',
        source: 'both', server: 'http://srv', categories: ['goofs', 'music'], spoilers: false,
        client: fake({'http://srv': {'from': 'server'}}, srv));
    expect(srv, ['http://srv/api/v1/tracks/movies/tt1?set=official&level=medium&lang=en&categories=goofs,music&spoilers=false&source=both']);
    seen.clear();
    final s = await factrack.openSession('tt1', spoilers: false, client: community);
    expect(ids(s.track), ['a', 'c']);
    expect(ids((await s.change(level: 'heavy')).track), ['a', 'c']);
    expect(ids((await s.change(categories: ['trivia'])).track), ['c']); // b is a spoiler
    await s.change(categories: [], spoilers: true); // every kind again: back to the ready-made file
    expect(seen.last, '$distBase/movies/tt1/official-heavy.en.json');
  });
}
