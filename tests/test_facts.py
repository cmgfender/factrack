"""Facts sent without a time (SPEC 3.7): checked like notes, never published to apps, placed later."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build  # noqa: E402
import issue_to_note  # noqa: E402
import place  # noqa: E402
import validate  # noqa: E402

PROOF = ["--source", "Wikipedia: Example", "--url", "https://en.wikipedia.org/w/index.php?oldid=1234567890",
         "--quote", "the lighthouse scene was filmed over three weeks on the coast of Maine in the spring"]
TEXT = "The lighthouse scenes took three weeks to film on location in Maine."
T = "tracks/movies/tt0000001"


def tool(name, *args, cwd):
    return subprocess.run([sys.executable, str(ROOT / "tools" / name), *args], cwd=cwd, input="",
                          capture_output=True, text=True, timeout=60)


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def new_fact(repo, *extra, text=TEXT):
    r = tool("new_note.py", "tt0000001", "--title", "Example", "--text", text, *PROOF, *extra, cwd=repo)
    assert r.returncode == 0, r.stdout + r.stderr
    return r


def srt(cues):
    def ts(ms):
        return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"
    return "\n".join(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n" for i, (a, b, t) in enumerate(cues, 1))


LINES = [(60_000 * k, 60_000 * k + 2500, line) for k, line in enumerate([
    "Where are we going tonight?", "Down to the harbour to see the boats.", "Look at the light up there.",
    "Climb the lighthouse steps with me.", "The keeper has been gone for years now.", "I hear the foghorn calling.",
    "Hold the rail, the stairs are wet.", "Nobody has lit that lamp since the war.", "We should head back before dark.",
    "Tomorrow we sail out past the point."], start=1)]


def test_a_note_without_a_time_is_saved_as_a_fact(repo):
    r = new_fact(repo, "--scene", "when they climb the lighthouse")
    assert "no time yet" in r.stdout and "place.py" in r.stdout
    (f,) = (repo / T / "facts").glob("*.json")
    fact = json.loads(f.read_text())
    assert fact["format"] == "factrack-fact/0.2" and "start_ms" not in fact
    assert fact["where"] == {"scene": "when they climb the lighthouse"}
    assert not list((repo / T / "notes").glob("*.json"))
    assert validate.check_title_dir(repo / T) == []


def test_a_time_without_a_line_is_kept_as_a_hint(repo):
    new_fact(repo, "--at", "4:10")
    (f,) = (repo / T / "facts").glob("*.json")
    assert json.loads(f.read_text())["where"] == {"about_ms": 250_000}


def test_a_fact_follows_the_same_proof_rules(repo):
    r = tool("new_note.py", "tt0000001", "--title", "Example", "--text",
             "the lighthouse scene was filmed over three weeks on the coast of Maine in the spring", *PROOF, cwd=repo)
    assert r.returncode == 1 and "reword it" in r.stdout
    assert not list(repo.rglob("facts/*.json"))


def test_facts_are_never_published(repo):
    new_fact(repo)
    out = repo / "dist"
    idx = build.build(repo / "tracks", out)
    assert idx["titles"] == []  # only a fact: nothing an app can show yet
    assert not (out / "movies/tt0000001").exists()
    tool("new_note.py", "tt0000001", "--at", "3:00", "--line", "Look at the light up there.", "--text",
         "The lamp room was a set built on a soundstage, not the real lighthouse.", *PROOF[:4], "--quote",
         "the lamp room interior was a set constructed on a soundstage rather than the real lighthouse", cwd=repo)
    idx = build.build(repo / "tracks", out)
    (entry,) = idx["titles"]
    assert entry["notes"] == 1 and entry["facts"] == 1
    bundle = json.loads((out / "movies/tt0000001/bundle.json").read_text())
    assert [n["text"] for n in bundle["notes"]] == ["The lamp room was a set built on a soundstage, not the real lighthouse."]
    assert validate.schema_problems(idx) == []


def test_the_checks_keep_facts_and_notes_apart(repo):
    new_fact(repo)
    (f,) = (repo / T / "facts").glob("*.json")
    fid = f.stem
    title = json.loads((repo / T / "title.json").read_text())
    (repo / T / "title.json").write_text(json.dumps(dict(title, official=[fid])))
    assert any("no time yet" in p for p in validate.check_title_dir(repo / T))
    (repo / T / "title.json").write_text(json.dumps(title))
    (repo / T / "notes" / f.name).write_text(f.read_text())  # a fact left in notes/, and the same id twice
    problems = validate.check_title_dir(repo / T)
    assert any("goes in facts/" in p for p in problems) and any("already exists" in p for p in problems)


def test_place_with_a_time_and_line(repo):
    new_fact(repo, "--id", "lighthouse-weeks", "--scene", "the lighthouse")
    r = tool("place.py", T, "--fact", "lighthouse-weeks", "--at", "4:00", "--line", "Climb the lighthouse steps with me.",
             cwd=repo)
    assert r.returncode == 0, r.stdout + r.stderr
    note = json.loads((repo / T / "notes/lighthouse-weeks.json").read_text())
    assert note["format"] == "factrack-note/0.2" and note["start_ms"] == 240_000 and "where" not in note
    assert note["anchor"]["text"] == "Climb the lighthouse steps with me." and note["text"] == TEXT
    assert not (repo / T / "facts").exists()
    assert validate.check_title_dir(repo / T) == []
    again = tool("place.py", T, "--fact", "lighthouse-weeks", "--at", "4:00", "--line", "x", cwd=repo)
    assert again.returncode == 1 and "no fact called" in again.stdout


def test_a_refused_placing_leaves_the_fact_as_it_was(repo):
    new_fact(repo, "--id", "lighthouse-weeks")
    before = (repo / T / "facts/lighthouse-weeks.json").read_text()
    title = json.loads((repo / T / "title.json").read_text())
    (repo / T / "title.json").write_text(json.dumps(dict(title, reference={"runtime_ms": 60_000})))
    path, problems = place.place(repo / T, "lighthouse-weeks", 300_000, "Climb the lighthouse steps with me.")
    assert path is None and any("after the end" in p for p in problems)
    assert (repo / T / "facts/lighthouse-weeks.json").read_text() == before
    assert not (repo / T / "notes/lighthouse-weeks.json").exists()


def test_place_from_subtitles_of_the_reference_copy(repo):
    new_fact(repo, "--id", "lighthouse-weeks")
    (repo / "copy.srt").write_text(srt(LINES))
    r = tool("place.py", T, "--subs", "copy.srt", "--fact", "lighthouse-weeks", "--line", "climb the lighthouse steps",
             cwd=repo)
    assert r.returncode == 0, r.stdout + r.stderr
    note = json.loads((repo / T / "notes/lighthouse-weeks.json").read_text())
    assert note["start_ms"] == 240_000 and len(note["anchor"]["near"]) == 4
    # the first notes of a title: the copy they were placed on becomes the reference
    assert json.loads((repo / T / "title.json").read_text())["reference"]["runtime_ms"] == LINES[-1][1]


def test_place_from_another_copy_converts_the_time(repo):
    """Placing on a copy with 7 seconds of extra logos: the time is stored as it is in the reference copy."""
    (repo / "ref.srt").write_text(srt(LINES))
    for k, (line, fid) in enumerate([("Where are we going tonight?", "a"), ("I hear the foghorn calling.", "b"),
                                     ("Tomorrow we sail out past the point.", "c")]):
        new_fact(repo, "--id", fid, text=f"Fact number {k} about the lighthouse film shoot in Maine.")
        assert tool("place.py", T, "--subs", "ref.srt", "--fact", fid, "--line", line, cwd=repo).returncode == 0
    new_fact(repo, "--id", "lighthouse-weeks")
    shifted = [(a + 7000, b + 7000, t) for a, b, t in LINES]
    (repo / "mine.srt").write_text(srt(shifted))
    r = tool("place.py", T, "--subs", "mine.srt", "--fact", "lighthouse-weeks", "--line",
             "Climb the lighthouse steps with me.", cwd=repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "match 3 of the 3 notes" in r.stdout
    note = json.loads((repo / T / "notes/lighthouse-weeks.json").read_text())
    assert note["start_ms"] == 240_000 and note["anchor"]["cue_start_ms"] == 240_000


def test_place_refuses_subtitles_of_another_film(repo):
    (repo / "ref.srt").write_text(srt(LINES))
    new_fact(repo, "--id", "a", text="Fact number one about the lighthouse film shoot in Maine.")
    tool("place.py", T, "--subs", "ref.srt", "--fact", "a", "--line", "Where are we going tonight?", cwd=repo)
    new_fact(repo, "--id", "lighthouse-weeks")
    (repo / "other.srt").write_text(srt([(1000, 3000, "Completely different words here."),
                                         (5000, 8000, "Nothing like the lighthouse film at all.")]))
    r = tool("place.py", T, "--subs", "other.srt", "--fact", "lighthouse-weeks", "--at", "0:05", cwd=repo)
    assert r.returncode == 1 and "can't be converted" in r.stdout
    assert (repo / T / "facts/lighthouse-weeks.json").exists()


def test_suggestions_use_the_writers_hints():
    cues = [{"start_ms": a, "end_ms": b, "text": t} for a, b, t in LINES]
    copy = place.Copy(cues, {}, [])
    fact = {"text": "The keeper's cottage was empty for decades.", "where": {"line": "the keeper is gone for years"}}
    best, _ = place.suggest(copy, fact, [])[0]
    assert copy.cues[best]["text"] == "The keeper has been gone for years now."
    nothing = place.suggest(copy, {"text": "Zzz qqq."}, [60_000, 120_000])  # no hints: the longest empty stretches
    assert nothing and all("stretch with no note" in why for _, why in nothing)


# ---------------------------------------------------------------- the issue forms

def form(**answers):
    labels = {v: k for k, v in issue_to_note.FIELDS.items()}
    return "\n\n".join(f"### {labels[k]}\n\n{v or '_No response_'}" for k, v in answers.items())


def issue(body):
    return {"user": {"login": "someone"}, "body": body}


def one_note(time="", line="", scene=""):
    b = form(imdb="tt0000001", title="Example", time=time, line=line, scene=scene, text=TEXT,
             source="Wikipedia: Example", url="https://en.wikipedia.org/w/index.php?oldid=1234567890",
             quote="the lighthouse scene was filmed over three weeks on the coast of Maine in the spring",
             category="location", origin="Me", spoiler="No")
    return issue_to_note.one(issue_to_note.parse_form(b), issue(b))


def test_the_note_form_without_a_time_makes_a_fact(repo):
    r = one_note(scene="when they climb the lighthouse")
    assert r["ok"], r
    assert "/facts/" in r["paths"][0] and r["what"] == "fact without a time"
    fact = json.loads(Path(r["paths"][0]).read_text())
    assert fact["where"]["scene"] == "when they climb the lighthouse" and fact["author"] == "someone"
    again = one_note(time="4:00", line="Climb the lighthouse steps with me.")  # the same fact, now with a time
    assert not again["ok"] and again.get("already")


def test_the_note_form_with_a_time_still_makes_a_note(repo):
    r = one_note(time="4:00", line="Climb the lighthouse steps with me.")
    assert r["ok"] and "/notes/" in r["paths"][0] and r["what"] == "note"


def test_the_place_form_gives_a_fact_its_time(repo):
    r = one_note(scene="the lighthouse")
    fid = Path(r["paths"][0]).stem
    b = form(imdb="tt0000001", fact=fid, time="4:00", line="Climb the lighthouse steps with me.", runtime="0:11:00")
    f = issue_to_note.parse_form(b)
    assert "fact" in f
    p = issue_to_note.place_one(f, issue(b))
    assert p["ok"], p
    note = json.loads((repo / T / "notes" / f"{fid}.json").read_text())
    assert note["start_ms"] == 240_000 and note["author"] == "someone"
    assert json.loads((repo / T / "title.json").read_text())["reference"]["runtime_ms"] == 660_000
    twice = issue_to_note.place_one(f, issue(b))
    assert not twice["ok"] and "already has its time" in twice["problems"][0]
    bad = form(imdb="tt0000001", fact="no-such-fact", time="4:00", line="x")
    assert "no fact called" in issue_to_note.place_one(issue_to_note.parse_form(bad), issue(bad))["problems"][0]


def test_several_notes_mix_notes_and_facts(repo):
    src = {"name": "Wikipedia: Example", "url": "https://en.wikipedia.org/w/index.php?oldid=1",
           "quote": "Principal photography lasted nineteen days, entirely on location in the Mojave, with the crew camping on site."}
    notes = [{"time": "0:10:00", "line": "We should go now.", "text": "Filming took under three weeks, all of it outdoors.",
              "source": src},
             {"text": "Most of the crew camped on location the whole time.", "scene": "the desert camp", "source": src}]
    b = form(imdb="tt0000001", title="Example", notes=json.dumps(notes))
    r = issue_to_note.several(issue_to_note.parse_form(b), issue(b))
    assert r["ok"], r
    assert r["what"] == "1 note and 1 fact without a time"


def test_every_form_field_is_read_by_the_bot():
    import yaml
    for name in ("note.yml", "notes.yml", "place.yml"):
        f = yaml.safe_load((ROOT / ".github/ISSUE_TEMPLATE" / name).read_text(encoding="utf-8"))
        for b in f["body"]:
            if b.get("id") and b["type"] != "checkboxes":
                assert b["attributes"]["label"] in issue_to_note.FIELDS, (name, b["attributes"]["label"])


# ---------------------------------------------------------------- the nightly placing bot

import auto_place  # noqa: E402


class FakeOpenSubtitles:
    """Answers like api.opensubtitles.com: login, search, download (a link), then the file."""

    def __init__(self, files, quota=10):
        self.files, self.quota, self.calls = files, quota, []

    def __call__(self, req, timeout=0):
        import io
        import urllib.error
        url, self.calls = req.full_url, self.calls + [req.full_url]
        if url.endswith("/login"):
            body = {"token": "t"}
        elif "/subtitles?" in url:
            body = {"data": [{"attributes": {"release": rel, "download_count": n, "hearing_impaired": hi,
                                             "files": [{"file_id": fid}]}} for fid, (rel, n, hi, _) in self.files.items()]}
        elif url.endswith("/download"):
            if self.quota <= 0:
                raise urllib.error.HTTPError(url, 406, "limit", {}, None)
            self.quota -= 1
            body = {"link": f"https://dl.example/{json.loads(req.data)['file_id']}"}
        else:
            return io.BytesIO(self.files[int(url.rsplit("/", 1)[1])][3].encode())
        return io.BytesIO(json.dumps(body).encode())


def test_the_bot_places_only_facts_whose_line_it_finds_once(repo):
    new_fact(repo, "--id", "steps", "--line", "climb the lighthouse steps with me")
    new_fact(repo, "--id", "scene-only", "--scene", "the lighthouse", text="The keeper's cottage was a real building in Maine.")
    cues = place.parse_srt(srt(LINES))
    r = auto_place.place_title(repo / T, cues, "Blu-ray")
    assert [p["id"] for p in r["placed"]] == ["steps"] and r["placed"][0]["at"] == 240_000
    assert [f["id"] for f in r["left"]] == ["scene-only"] and r["left"][0]["options"]
    assert "scene-only" in auto_place.markdown(r) and (repo / T / "facts/scene-only.json").exists()
    assert json.loads((repo / T / "title.json").read_text())["reference"]["release"] == "Blu-ray"
    assert validate.check_title_dir(repo / T) == []


def test_a_short_line_said_twice_is_not_placed(repo):
    new_fact(repo, "--id", "lamp", "--line", "look at the light")
    cues = place.parse_srt(srt(LINES + [(700_000, 702_000, "Look at the light up there.")]))
    r = auto_place.place_title(repo / T, cues)
    assert not r["placed"] and [o["at"] for o in r["left"][0]["options"]] == [180_000, 700_000]
    lamp = json.loads((repo / T / "facts/lamp.json").read_text())
    lamp["where"]["about_ms"] = 690_000  # "around 11:30", as the note form keeps a time given without its line
    (repo / T / "facts/lamp.json").write_text(json.dumps(lamp))
    r = auto_place.place_title(repo / T, cues)  # the time they gave tells the two apart
    assert [(p["id"], p["at"]) for p in r["placed"]] == [("lamp", 700_000)]


def test_the_bot_picks_a_clean_subtitle_and_stops_at_the_quota(repo, monkeypatch):
    new_fact(repo, "--id", "steps", "--line", "climb the lighthouse steps with me")
    fake = FakeOpenSubtitles({1: ("HI release", 900, True, srt(LINES)), 2: ("Blu-ray", 500, False, srt(LINES))}, quota=1)
    api = auto_place.OpenSubtitles("key", "u", "p", opener=fake)
    api.login()
    title = json.loads((repo / T / "title.json").read_text())
    fid, rel = auto_place.best_file(api.search(title, "en"), None)
    assert (fid, rel) == (2, "Blu-ray")  # not the hearing-impaired one, even though it's more downloaded
    assert "imdb_id=1" in fake.calls[1]
    assert "Climb the lighthouse steps" in api.download(fid)
    with pytest.raises(auto_place.Quota):
        api.download(fid)


def test_a_title_is_tried_once_per_set_of_remembered_lines(repo):
    new_fact(repo, "--id", "scene-only", "--scene", "the lighthouse")
    assert auto_place.waiting(repo, set()) == []  # nothing the bot could place: no download spent on it
    new_fact(repo, "--id", "steps", "--line", "climb the lighthouse steps with me", text="Fact about the steps of the old lighthouse.")
    (d,) = auto_place.waiting(repo, set())
    fp = auto_place.fingerprint(d)
    assert auto_place.waiting(repo, set(), {"movies/tt0000001": fp}) == []
    assert auto_place.waiting(repo, {"movies/tt0000001"}) == []
    new_fact(repo, "--id", "foghorn", "--line", "I hear the foghorn", text="The foghorn sound was recorded at Portland Head.")
    assert auto_place.waiting(repo, set(), {"movies/tt0000001": fp}) == [d]  # a new line: worth one more try


def _one(**over):
    answers = dict(imdb="tt0000001", title="Example", time="25:40", line="I wonder.", text=TEXT,
                   source="Wikipedia: Example", url="https://en.wikipedia.org/w/index.php?oldid=1234567890",
                   quote="the lighthouse scene was filmed over three weeks on the coast of Maine in the spring",
                   category="location", origin="Me", spoiler="No")
    answers.update(over)
    b = form(**answers)
    return issue_to_note.one(issue_to_note.parse_form(b), issue(b))


def test_an_answer_that_starts_with_a_dash_is_still_an_answer(tmp_path, monkeypatch):
    """A subtitle line like "-Why?" or a title like "-30-" was read as an option and refused with a message
    about the kind of fact."""
    monkeypatch.chdir(tmp_path)
    r = _one(line="-Why?", title="-30-")
    assert r["ok"], r
    note = json.loads(Path(r["paths"][0]).read_text(encoding="utf-8"))
    assert note["anchor"]["text"] == "-Why?"
    assert json.loads((tmp_path / "tracks/movies/tt0000001/title.json").read_text())["title"] == "-30-"


@pytest.mark.parametrize("time", ["inf", "nan", "-5", "99:99:99:99", "1e9"])
def test_a_time_that_is_not_a_time_gets_a_plain_answer(tmp_path, monkeypatch, time):
    monkeypatch.chdir(tmp_path)
    r = _one(time=time)
    assert not r["ok"] and "When it appears should look like" in r["problems"][0], r
    assert not list(tmp_path.rglob("notes/*.json"))


@pytest.mark.parametrize("episode", ["Season 1 episode 2", "1x02", "S99999E1"])
def test_an_episode_that_cannot_be_read_is_not_filed_as_a_movie(tmp_path, monkeypatch, episode):
    monkeypatch.chdir(tmp_path)
    r = _one(episode=episode)
    assert not r["ok"] and "S01E02" in r["problems"][0], r
    assert not (tmp_path / "tracks").exists()


def test_a_note_a_day_into_the_film_is_refused():
    import validate
    n = {"id": "x", "start_ms": 25 * 3600 * 1000, "duration_ms": 6000, "text": "A fact."}
    assert any("24 hours" in p for p in validate.note_problems(n))
