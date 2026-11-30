import 'dart:convert';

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
        throwsA(isA<http.ClientException>()));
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
}
