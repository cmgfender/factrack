import 'dart:async';
import 'dart:convert';

import 'package:factrack/factrack.dart' as factrack;
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:test/test.dart';

/// SPEC 12: a file over 16 MB, or a bundle of more than 10,000 notes, is refused, read no further than that.
void main() {
  test('a file that never ends is refused after 16 MB', () async {
    var pulled = 0;
    Stream<List<int>> endless() async* {
      while (true) {
        pulled += 1 << 20;
        yield List<int>.filled(1 << 20, 32);
      }
    }

    final client = MockClient.streaming((req, body) async => http.StreamedResponse(endless(), 200));
    await expectLater(factrack.fetchBundle('tt1', client: client), throwsA(predicate((e) => '$e'.contains('16 MB'))));
    expect(pulled, lessThanOrEqualTo(factrack.maxFileBytes + (2 << 20)));
  });

  test('a file that says it is too big is refused at once', () async {
    final client = MockClient.streaming((req, body) async =>
        http.StreamedResponse(Stream.value(utf8.encode('{}')), 200, contentLength: factrack.maxFileBytes + 1));
    await expectLater(factrack.fetchBundle('tt1', client: client), throwsA(predicate((e) => '$e'.contains('16 MB'))));
  });

  test('a bundle of more than 10,000 notes is refused', () async {
    final many = jsonEncode({'notes': List.filled(factrack.maxNotes + 1, <String, Object>{})});
    final client = MockClient((req) async => http.Response(many, 200));
    await expectLater(factrack.fetchBundle('tt1', client: client), throwsA(predicate((e) => '$e'.contains('notes'))));
    final ok = MockClient((req) async => http.Response('{"notes": []}', 200));
    expect(await factrack.fetchBundle('tt1', client: ok), {'notes': []});
  });
}
