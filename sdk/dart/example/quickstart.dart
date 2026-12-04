// The whole integration, no server and no account: cd sdk/dart && dart run example/quickstart.dart
import 'dart:io';

import 'package:factrack/factrack.dart' as factrack;

Future<void> main() async {
  // 1. Get the notes for a film by its IMDb id (here The Shawshank Redemption).
  final track = await factrack.fetchTrack('tt0111161', level: 'medium');
  if (track == null) {
    stderr.writeln('Nobody has written notes for this title yet');
    exit(1);
  }
  // 2. Whenever your player's position changes, ask which note to show.
  //    Here: two seconds into each of the first three notes, and a minute after the first, between notes.
  final moments = [for (final n in (track['notes'] as List).take(3)) ((n as Map)['start_ms'] as int) + 2000];
  for (final ms in [...moments, moments.first + 60000]..sort()) {
    final notes = factrack.notesAt(track, ms);
    final clock = '${ms ~/ 60000}:${(ms ~/ 1000 % 60).toString().padLeft(2, '0')}';
    print('At $clock: ${notes.isEmpty ? '(nothing on screen)' : notes.first['text']}');
  }
}
