# Contributing

## Add a note

A note is one fact, for one moment, with its proof. Three ways to add one, easiest first:

1. **The form.** [Add a trivia note](../../issues/new?template=note.yml) and press Submit. A bot checks it within a
   minute, turns it into a file and opens a pull request. If something needs fixing it says what; edit the issue and it
   checks again.
   If someone else's notes for the same title are merged first, the bot makes your pull request again on top of
   them and leaves out any note that now says the same thing; you don't have to do anything. One person can have 40
   of these waiting at a time.
2. **factrack-server.** On a title's page, press **Share** on any note and the same form opens, already filled in.
   Or press **Share my notes** to send every note of yours the community doesn't have yet, through the
   [Add several notes](../../issues/new?template=notes.yml) form: one submission, one pull request.
3. **Git.** Run `python tools/new_note.py` (it asks for anything you leave out, writes
   `tracks/movies/{imdb}/notes/{id}.json` and checks it), then open a pull request with that one file.

### Don't know when it happens?

Send it anyway. A well-sourced fact is worth having even if you don't know the exact moment, or don't have
subtitles to copy the line from. Leave **When it appears** and **Subtitle line** empty and fill in **Where it
happens** instead ("when Andy asks Red for a rock hammer"); with `tools/new_note.py`, leave out `--at` and `--line`
and add `--scene`. It is checked exactly like a note (your own words, proof), and saved in the title's `facts/`
folder as a **fact waiting for a time**. No app shows it until someone places it.

**Placing a fact** (giving it a time) is a great first contribution if you have the film:

- **No git:** open [Give a fact its time](../../issues/new?template=place.yml), name the fact, and give the time and
  the subtitle line in your copy.
- **With git and the subtitles:** `python tools/place.py tracks/movies/tt0111161 --subs your-copy.srt` suggests the
  lines that fit each fact best; pick one. Your copy doesn't need to be the one the title's notes were timed on: the
  times are converted using the notes already there. Then open a pull request.

`python tools/place.py tracks/movies/tt0111161` lists the facts waiting for a time.

**The bot tries first.** Each night it fetches subtitles for a few titles with waiting facts (one download per title)
and places every fact whose writer gave a line said at that moment, as they remember it, when that line is said
exactly once. It opens a pull request per title for a maintainer to check, listing the best lines it found for the
rest. So if you remember anything said in the scene, put it in **Subtitle line**, even if it isn't word for word.

### What makes a good note

- **Proof.** A link to the exact version of the page you read (on Wikipedia: Tools › Permanent link) and the sentence
  that supports the note, copied word for word. The note may say only what that sentence says.
- **Your own words.** Paste source text only into the proof, never into the note. Copying fails the checks. This
  matters most for IMDb and other trivia sites (see below).
- **The right moment.** The subtitle line spoken at that moment, copied exactly. Other copies of the film use it to
  find the same moment.
- **Short.** 200 characters at most; one or two sentences.
- **No spoilers** for anything that hasn't happened yet at that point.
- **The right kind.** Pick a category: trivia (behind the scenes, cast, music...), a goof (continuity error, crew in
  shot, anachronism...) or a detail (easter egg, reference, a fact about the line just spoken). With
  `tools/new_note.py`, `--category trivia` (or `goofs`, `details`) asks which kind; `--help` lists them all. Goofs need proof too:
  a source that describes the mistake, not just your own eyes.

Fewer solid notes beat many shaky ones.

### Films with more than one cut

One folder holds every cut. Time notes on the longest cut (usually the director's or extended cut) and name it in
`reference.edition`, so every scene can have notes; apps move them to a shorter cut with that copy's subtitles and
hide notes for scenes it doesn't have. Notes about such scenes should say so (for example, "This scene is only in the
Director's Cut"). For viewers without subtitles, add a map of each other cut:
`python tools/cut_map.py longest-cut.srt other-cut.srt --edition "Theatrical Cut" --title tracks/movies/tt0320661`
reads both cuts' dialogue and writes the cut's `editions` entry (SPEC 3.1, 6.7).

### Sources, and why you can't copy trivia

Factrack is shared under CC-BY-SA, so every note's words must be free to share. Most trivia sites, including IMDb,
don't allow that: their trivia text belongs to them.

- **Never copy trivia word for word** from IMDb or any other trivia site, and don't lightly reshuffle it either. Read
  it, then write the fact in your own words.
- **The proof quote is published with your note**, so apps can show it. Quote a source that allows it: Wikipedia is
  best, then interviews, articles and books, quoted briefly. Don't quote IMDb or other trivia sites. You can still use
  them to find a fact, then quote the source they cite (IMDb trivia often names one).
  The checks refuse a note that cites IMDb, TV Tropes or another trivia site as a source, even next to a good one,
  and any copy of Wikipedia (Kiddle, Wikiwand and the like): link Wikipedia itself.
- **Keep proof quotes short.** Quote only the sentence or two that proves the fact (400 characters at most), never
  whole paragraphs, especially from news sites and reviews.
- **No bulk imports.** Don't add notes for a whole film from one trivia page. One person, one fact, one note.
- **AI-written notes are held to the same rule.** factrack-server and other tools may use any source to write notes
  privately, but a note shared here must still be in fresh words with its proof attached.

The checks reject a note whose wording matches its own proof quote too closely (60% or more, word for word), but they
can't see every page on the web. Reviewers will reject notes that read like copied trivia.

### Your licence and sign-off

By sending a note (the forms, factrack-server's Share button or a pull request) you confirm that you wrote it, or
checked an AI draft against its proof, and that you license it under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/), like every note here (`tracks/LICENSE.md`). The forms
ask you to tick this. Code, the spec and the libraries are MIT.

Commits in a pull request need a sign-off line (`git commit -s`), which certifies the
[Developer Certificate of Origin](https://developercertificate.org/): that you have the right to submit the work under
this repository's licences.

## Translate a note

Add your language under `translations` in the note's file:

```json
"translations": {
  "es": { "text": "La primera vez que Andy pide un martillo de roca a Red tardó nueve horas en rodarse.", "origin": "human", "reviewed": false }
}
```

The proof stays in the original language. Apps that ask for `es` get every note that has Spanish text.

## For maintainers: review and rank

**The published master is ranked automatically** (SPEC 3.9): every checked note competes, strong proof first, then
what viewers think (👍/👎), then your order in `official`, and a note repeating a fact already in the master drops
out. So a title can take any number of facts and the best still lead. Your order matters most while a title has few
votes; to take a note out for everyone, delete it or uncheck it. `python tools/quality.py --report` grades the
ranked master, as apps see it.

- **Review.** `python tools/review.py tracks/movies/tt0111161` shows each unreviewed note, and each fact waiting for
  a time, with its proof. Open the link,
  find the sentence, answer `y` if it supports everything the note says. That sets `"reviewed": true`.
- **Rank.** `python tools/review.py tracks/movies/tt0111161 --rank` lists the reviewed notes, numbered, and asks
  for the master: type the numbers best first (e.g. `4 1 7`). That's saved as `official` in the title's
  `title.json`. Light, Medium and Heavy all take notes from the top of this list, spaced out (see SPEC.md, "Picking
  notes"), so put the most surprising, scene-specific notes first. Only reviewed notes can be in the master; the
  checks enforce it.
- **Hints.** `python tools/score.py tracks/movies/tt0111161` gives a first pass: notes to fix first (✗ a number
  or date the proof doesn't contain), things worth a look (? names the proof doesn't mention, likely repeats,
  crowded stretches, weak or non-permanent links), what to review next, the longest stretches with no note (where
  new notes help most), and a suggested master that keeps your
  order and slots new notes in by score. Review and `--rank` show the same hints, and `--rank` takes the suggestion
  with `s`. The bot posts the hints on each note pull request. The score can't tell how surprising a fact is; that's
  still your call, and nothing about it is stored in the notes.
- **Votes.** Every title has a "Rate the notes" issue (label `ratings`) with one comment per note, kept up to date by
  the bot. Anyone can react 👍 or 👎. `python tools/score.py <title> --votes` and `--rank` show the counts and
  suggest moves ("move X above Y") once a note has a few votes. Votes are opinions about which true notes are best:
  they never replace the proof check, but they do rank the published master (see above). Only accounts at least 30
  days old count, and someone voting down most of a title's notes doesn't count there. A fact leaves the master once
  at least 3 people (or a tenth of the title's voters) vote it down and under 35% like it.
- **Don't edit a bot pull request's branch unless you mean to keep it.** A `note/issue-N` branch with only the
  bot's commit is made again from the issue whenever its title changes on main. Once you add a commit of your own,
  the bot leaves the branch to you.
- With more titles than GitHub allows requests for in an hour (about 450), the votes are refreshed a few hundred
  titles per run, in turn; the counts already published stay until a title's turn comes.
- Notes not in the master still reach anyone who chooses "everything". Facts waiting for a time reach no one: a
  fact can be reviewed (its proof checked) but can't go in the master until it's placed. When reviewing a placing
  pull request, check the moment fits the fact.

## Quality tiers: Bronze, Silver, Gold, Platinum

Every title gets a tier in each language (SPEC 3.8), shown in apps as a small medal. It's worked out from the notes,
never stored in them, so it moves as soon as the work is done. `python tools/quality.py --report tracks/movies/tt0111161`
says where a title stands and exactly what its next tier needs; each pull request's checks show the tiers it moves.

- **Bronze → Silver:** check notes spread through the title (a checked fact in most 10-minute stretches).
- **Silver → Gold:** a ranked master that has a fact in most 5-minute stretches with no gap over 15 minutes, permanent
  Wikipedia links, every number in its quotes, and no fact twice.
- **Gold → Platinum:** check every note; a checked fact every 2.5 minutes or so, spoilers aside; the nightly timing
  check against real subtitles (`tools/check_timing.py`, opens a pull request); a reviewer's sign-off; and at least 10
  people rating the title, 80% of them liking it.

Adding notes never lowers a tier. Only checked notes count, and votes can only move a title between Gold and
Platinum.

**Reviewers.** Tiers rest on people checking notes, so a pull request that marks a note checked, changes what a
checked note says, changes a master, or adds a timing check or sign-off must be opened or approved by a reviewer
listed in `.github/factrack-reviewers.json` (the "Reviewer gate" check, `tools/gate.py`). Adding unchecked notes or
facts never needs one. To sign off a master, watch the title through on Heavy, then
`python tools/signoff.py tracks/movies/tt0111161 --by YOUR_LOGIN`: sign off only when every master note is worth
showing at its moment. Changing a master note later undoes the sign-off until someone signs again.

## The checks

Every pull request runs `python tools/validate.py`, which explains in plain English exactly what to fix, plus the
library tests. Run it yourself before pushing. Before publishing a new title, also check the release its notes are
timed to against at least three others (BluRay, WEB-DL, DVD, the most-downloaded file):
`python tools/check_reference.py tracks/tv/tt1610527/s04e07 reference.srt other1.srt other2.srt other3.srt`. It
flags a reference that most releases disagree with by more than 0.7 s, or one timed on a TV recording, since a copy
without subtitles plays the notes at the reference's times. When a pull request merges, the ready-to-play files on the `dist`
branch are rebuilt automatically.

## Listen codes (optional)

A title can also have `listen.en.json`: codes that let a phone find where the film is by listening to the room
(SPEC 6.8), so facts work beside Netflix, a disc or anything else. It holds codes only, never the film's words. Make
it from the subtitles that came with **your own copy** (the disc, or your media server's copy), never from a subtitle
site: `python tools/listen_codes.py tracks/movies/tt0085334 --subs your-copy.srt`. Your copy doesn't have to be the
reference; the notes' lines fit it first.

## Changing the libraries or the spec

The Python library in `sdk/python` is the reference. If a rule changes on purpose, update SPEC.md and the Python
library, run `python tests/make_vectors.py`, and make the JavaScript and Dart libraries pass the new vectors
(`npm test` in `sdk/js`, `dart test` in `sdk/dart`).

## Spoilers

If your note gives away something that happens later (a twist, the ending, who survives), mark it as a spoiler: the
form has a "Spoiler" question, and `tools/new_note.py` takes `--spoiler`. Apps let viewers watching for the first time
leave these out. A spoiler can still be a great note; it just needs the flag.

## Notes in other languages

Chinese and Japanese notes count each character as two columns, so they may hold about half as many characters
as an English note of the same length on screen, and need about twice as long per character to read.
