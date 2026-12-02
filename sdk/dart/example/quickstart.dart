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
  for (final minutes in [2.2, 10, 40]) {
    final notes = factrack.notesAt(track, (minutes * 60000).round());
    print('At $minutes min: ${notes.isEmpty ? '(nothing on screen)' : notes.first['text']}');
  }
}
