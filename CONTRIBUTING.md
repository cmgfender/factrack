# Contributing

## Add a note

A note is one fact, for one moment, with its proof. Three ways to add one, easiest first:

1. **The form.** [Add a trivia note](../../issues/new?template=note.yml) and press Submit. A bot checks it within a
   minute, turns it into a file and opens a pull request. If something needs fixing it says what; edit the issue and it
   checks again.
2. **factrack-server.** On a title's page, press **Share** on any note. The same form opens, already filled in.
3. **Git.** Run `python tools/new_note.py` (it asks for anything you leave out, writes
   `tracks/movies/{imdb}/notes/{id}.json` and checks it), then open a pull request with that one file.

### What makes a good note

- **Proof.** A link to the exact version of the page you read (on Wikipedia: Tools › Permanent link) and the sentence
  that supports the note, copied word for word. The note may say only what that sentence says.
- **Your own words.** Paste source text only into the proof, never into the note. Copying fails the checks.
- **The right moment.** The subtitle line spoken at that moment, copied exactly. Other copies of the film use it to
  find the same moment.
- **Short.** 200 characters at most; one or two sentences.
- **No spoilers** for anything that hasn't happened yet at that point.

Fewer solid notes beat many shaky ones.

## Translate a note

Add your language under `translations` in the note's file:

```json
"translations": {
  "es": { "text": "La primera vez que Andy pide un martillo de roca a Red tardó nueve horas en rodarse.", "origin": "human", "reviewed": false }
}
```

The proof stays in the original language. Apps that ask for `es` get every note that has Spanish text.

## For maintainers: review and rank

- **Review.** `python tools/review.py tracks/movies/tt0111161` shows each unreviewed note with its proof. Open the link,
  find the sentence, answer `y` if it supports everything the note says. That sets `"reviewed": true`.
- **Rank.** A title's `title.json` holds `official`: the note ids of the official master, best first. Light, Medium
  and Heavy all take notes from the top of this list, spaced out (see SPEC.md, "Picking notes"), so put the most
  surprising, scene-specific notes first. Only reviewed notes can be in the master; the checks enforce it.
- Notes not in the master still reach anyone who chooses "everything".

## The checks

Every pull request runs `python tools/validate.py`, which explains in plain English exactly what to fix, plus the
library tests. Run it yourself before pushing. When a pull request merges, the ready-to-play files on the `dist`
branch are rebuilt automatically.

## Changing the libraries or the spec

The Python library in `sdk/python` is the reference. If a rule changes on purpose, update SPEC.md and the Python
library, run `python tests/make_vectors.py`, and make the JavaScript and Dart libraries pass the new vectors
(`npm test` in `sdk/js`, `dart test` in `sdk/dart`).
