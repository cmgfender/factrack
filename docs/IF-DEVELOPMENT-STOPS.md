# If development stops

Factrack is built so the notes and the apps that show them keep working with nobody maintaining anything. This page
is for whoever wants to keep it going: a user, a fork, or a group that picks it up later.

## What keeps working on its own

- **The notes.** They are plain JSON files in this repository, licensed CC BY-SA 4.0 ([`tracks/LICENSE.md`](../tracks/LICENSE.md)).
  Anyone may copy, host and build on them, as long as they credit Factrack and share changes alike.
- **The ready-made files** on the `dist` branch are static. GitHub serves them at
  `https://raw.githubusercontent.com/cmgfender/factrack/dist/...` for as long as the repository exists.
- **Apps already installed** keep reading those files. Nothing calls home, needs an account or checks a licence.
- **The server image** (`ghcr.io/cmgfender/factrack-server:latest`) keeps running. Its dependencies are pinned to exact
  versions, so a rebuild gets the same set. Community notes are free and need no AI at all.

## Things that can break, and the fix

| What happened | What to do |
| --- | --- |
| The AI model was retired | Pick another model in the server's Settings. Claude, Gemini, any OpenAI-compatible or local (Ollama) model works too, or turn AI off and use community notes only. |
| This repository was deleted or archived | Use a fork. In the server: Settings > Advanced settings > Community notes > Community repository, enter the fork's `owner/name`. In the libraries, pass `base=` (files URL) and `repo=` (where shared notes go). |
| GitHub stops serving raw files | Build the files yourself (below) and host the folder anywhere that serves static files. Point the server's Community tracks URL, or the libraries' `base`, at it. |
| Nobody reviews pull requests | Fork, review and merge there, and point readers at the fork. The server can read several repositories at once, so you can add yours next to the original. |
| The server image won't pull | Build it from source: `docker build -t factrack-server .` in a copy of factrack-server. |

## Taking over the notes

1. Fork this repository (or copy it anywhere git runs).
2. Check everything still passes: `pip install jsonschema && python tools/validate.py`.
3. Build the files apps read: `python tools/build.py dist`. This writes `dist/index.json` and every title's
   `bundle.json` and ready-to-play tracks. The `check.yml` workflow does this on every push to `main` and publishes
   the folder to the `dist` branch; on another host, run the same command and upload the folder.
4. Tell people the new `owner/name` (or files URL). Changing it is one setting.

The issue form, `tools/issue_to_note.py` and the `note-from-issue.yml` workflow turn a filled-in form into a pull
request. They need nothing but GitHub Actions. On another host, contributors can use `tools/new_note.py` instead.

## Writing a new app or library

Everything an app needs is in [`SPEC.md`](../SPEC.md), with the Python library in `sdk/python` as the reference.
`tests/vectors/` pins the exact output for picking notes, fitting them to a copy, rendering subtitles and building
contribute links. A new library is correct when it reproduces every vector. Follow the "Versions and compatibility"
section so old files and old apps keep working.
