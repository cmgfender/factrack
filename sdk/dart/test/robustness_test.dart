// Odd inputs a player meets in the wild must not crash the library. Run: dart test
import 'package:factrack/factrack.dart';
import 'package:test/test.dart';

const note = {'id': 'a', 'start_ms': 1000, 'duration_ms': 5000, 'text': 'Hello'};

void main() {
  test('a title without notes shows nothing instead of crashing', () {
    for (final t in <Map<String, dynamic>?>[null, {}, {'notes': null}, {'notes': [null, 3, {'id': 'x'}]}]) {
      expect(notesAt(t, 2000), isEmpty);
      NoteTimeline(t, (_) => fail('nothing to show')).update(2000);
      if (t != null) expect(toSrt(t), '');
    }
    expect([999, 1000, 5999, 6000].map((ms) => notesAt({'notes': [note]}, ms).length), [0, 1, 1, 0]);
  });

  test('title paths only accept real ids', () {
    expect(() => titlePath('../etc/passwd'), throwsArgumentError);
    expect(() => titlePath(''), throwsArgumentError);
    expect(() => titlePath('tt1', season: 1), throwsArgumentError);
    expect(() => titlePath('tt1', episode: 2), throwsArgumentError);
    expect(() => titlePath('tt1', season: -1, episode: 2), throwsArgumentError);
    expect(titlePath('tmdb-42'), 'movies/tmdb-42');
    expect(titlePath('tt0903747', season: 1, episode: 2), 'tv/tt0903747/s01e02');
    expect(titlePath('tvdb-81189', season: 0, episode: 1), 'tv/tvdb-81189/s00e01');
    expect(() => titlePath('tvdb-81189'), throwsArgumentError);
  });

  test('odd subtitle input parses to cues or nothing', () {
    for (final t in ['', 'WEBVTT\n', '\u0000 -->']) {
      expect(parseSrt(t), isA<List<Cue>>());
    }
    // An hours figure too long for an int is skipped, not thrown; the next cue is still read.
    final absurd = '1\n${'9' * 5000}:00:01,000 --> 00:00:02,000\nnever\n\n2\n00:00:03,000 --> 00:00:04,000\nkept\n';
    expect(parseSrt(absurd).length, 1);
  });
}
