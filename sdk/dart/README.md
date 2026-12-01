# factrack (Dart / Flutter)

Timed movie trivia for Flutter players such as Plezy. One file, `lib/factrack.dart`; depends only on `package:http`.

```sh
dart pub add factrack   # or: flutter pub add factrack
```

```dart
import 'package:factrack/factrack.dart' as factrack;

// Simplest: one GET of a prebuilt track.
final track = await factrack.fetchTrack('tt0111161', level: 'light');   // light | medium | heavy

// Already lined up with the viewer's copy, with or without a server (source: 'both', server: 'http://nas:8642').
final fitted = await factrack.fetchTrack('tt0111161', cues: factrack.parseSrt(dialogueSrt));

// Subtitles arriving while it plays (HLS WebVTT segments): a session re-fits on each piece.
final session = await factrack.openSession('tt0111161');
session.addSubtitles(segmentVtt);   // then show session.track

// Or offer choices and fit notes to the viewer's exact copy.
final bundle = await factrack.fetchBundle('tt0111161');
var t = factrack.compileTrack(bundle!, set: 'official', level: 'medium', lang: 'en');
t = factrack.sync(t, factrack.parseSrt(dialogueSrt)).track;

// Show it.
final timeline = factrack.NoteTimeline(t, (note) => setState(() => current = note));
player.stream.position.listen((p) => timeline.update(p.inMilliseconds));
```

`dart test` checks it against the shared vectors in `../../tests/vectors`.
