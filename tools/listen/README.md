# Listen research tools (not part of the format)

Research for phone "Listen" mode: how well Apple's on-device speech recognition hears the lines a track carries.
Nothing here is used by apps. Listen files themselves are made with `tools/listen_codes.py` (SPEC 6.8).

1. `swiftc -O -parse-as-library Transcribe.swift -o transcribe` (macOS 26+).
2. Extract the film's audio (stereo AAC is fine), optionally mix in room noise with ffmpeg.
3. `./transcribe film.m4a > film.jsonl`
4. `python3 catch_rate.py ../../tracks/movies/<imdb> film.jsonl`
