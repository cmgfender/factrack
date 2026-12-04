"""The command-line tools contributors and maintainers use: plain answers, nothing half-written left behind."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROOF = ["--source", "Wikipedia: Example", "--url", "https://en.wikipedia.org/w/index.php?oldid=1234567890",
         "--quote", "the lighthouse scene was filmed over three weeks on the coast of Maine in the spring"]


def run(tool, *args, cwd, stdin=""):
    return subprocess.run([sys.executable, str(ROOT / "tools" / tool), *args], cwd=cwd, input=stdin,
                          capture_output=True, text=True, timeout=60)


def new_note(tmp_path, *extra):
    return run("new_note.py", "tt0000001", "--title", "Example", "--at", "10:00", "--line", "Look at the light.",
               "--text", "The lighthouse scenes took three weeks to film on location in Maine.", *PROOF, *extra,
               cwd=tmp_path)


def test_a_group_name_as_category_asks_which_kind(tmp_path):
    r = new_note(tmp_path, "--category", "trivia")
    assert r.returncode == 1
    assert "Which kind of trivia?" in r.stdout and "production" in r.stdout
    assert not (tmp_path / "tracks").exists()
    r = new_note(tmp_path, "--category", "goof")
    assert "Which kind of goofs?" in r.stdout
    r = new_note(tmp_path, "--category", "nonsense")
    assert "isn't a kind of fact" in r.stdout and "Traceback" not in r.stderr


def test_a_kind_is_accepted_and_written(tmp_path):
    r = new_note(tmp_path, "--category", "location")
    assert r.returncode == 0, r.stdout + r.stderr
    (note,) = (tmp_path / "tracks/movies/tt0000001/notes").glob("*.json")
    assert json.loads(note.read_text())["category"] == "location"


def test_a_rejected_note_is_not_left_on_disk(tmp_path):
    r = run("new_note.py", "tt0000001", "--title", "Example", "--at", "10:00", "--line", "Look at the light.",
            "--text", "x", "--source", "Wikipedia: Example", "--url", "not a link", "--quote", "too short",
            cwd=tmp_path)
    assert r.returncode == 1 and "Not saved" in r.stdout and "✗" in r.stdout
    assert not (tmp_path / "tracks").exists() or not list((tmp_path / "tracks").rglob("*.json"))


def test_a_missing_answer_gets_a_plain_message(tmp_path):
    r = run("new_note.py", "tt0000001", "--title", "Example", cwd=tmp_path)
    assert r.returncode == 1 and "is missing" in r.stdout and "Traceback" not in r.stderr


def test_review_has_help_and_never_starts_on_a_wrong_folder(tmp_path):
    r = run("review.py", "--help", cwd=tmp_path)
    assert r.returncode == 0 and "--rank" in r.stdout
    r = run("review.py", "nowhere", cwd=tmp_path)
    assert r.returncode == 1 and "isn't a title folder" in r.stdout


def test_maintainers_can_rank_reviewed_notes_into_the_master(tmp_path):
    assert new_note(tmp_path, "--id", "light").returncode == 0
    d = tmp_path / "tracks/movies/tt0000001"
    r = run("new_note.py", "tt0000001", "--id", "bell", "--at", "40:00", "--line", "Ring it.", "--text",
            "The bell was cast for the film by a foundry that has made church bells since 1570.", *PROOF, cwd=tmp_path)
    assert r.returncode == 0, r.stdout
    r = run("review.py", str(d), "--rank", "--order", "bell", cwd=tmp_path)
    assert r.returncode == 1 and "No reviewed notes yet" in r.stdout  # only reviewed notes can be official
    r = run("review.py", str(d), cwd=tmp_path, stdin="y\n\ny\n\n")
    assert "Marked 2 reviewed" in r.stdout
    r = run("review.py", str(d), "--rank", cwd=tmp_path, stdin="2 1\n")
    assert r.returncode == 0, r.stdout
    assert json.loads((d / "title.json").read_text())["official"] == ["bell", "light"]
    r = run("validate.py", str(d), cwd=tmp_path)
    assert r.returncode == 0, r.stdout


IMDB = ["--source", "IMDb: Example trivia", "--url", "https://www.imdb.com/title/tt0000001/trivia/",
        "--quote", "the lighthouse scene was filmed over three weeks on the coast of Maine in the spring"]


def test_a_trivia_site_alone_is_not_proof(tmp_path):
    """The Last Samurai, 2026-12-02: shared AI notes cited only IMDb trivia. The tools refuse that now."""
    sys.path.insert(0, str(ROOT / "tools"))
    import validate
    assert validate.only_trivia_sites([{"url": "https://m.imdb.com/title/tt1/trivia"}])
    assert not validate.only_trivia_sites([{"url": "https://www.imdb.com/x"}, {"url": "https://en.wikipedia.org/wiki/X"}])
    assert not validate.trivia_site("https://en.wikipedia.org/wiki/IMDb") and not validate.trivia_site("https://notimdb.com")

    r = run("new_note.py", "tt0000001", "--title", "Example", "--at", "10:00", "--line", "Look at the light.",
            "--text", "The lighthouse scenes took three weeks to film on location in Maine.", "--category", "location",
            *IMDB, cwd=tmp_path)
    assert r.returncode == 1 and "trivia site" in r.stdout and "Not saved" in r.stdout
    assert not (tmp_path / "tracks").exists() or not list((tmp_path / "tracks").rglob("*.json"))

    # A note in the repo citing one is refused too, even next to an accepted source (2026-12-04): its proof quote
    # would republish the trivia site's text. Copies of Wikipedia count as well.
    assert new_note(tmp_path, "--category", "location").returncode == 0
    (p,) = (tmp_path / "tracks/movies/tt0000001/notes").glob("*.json")
    n = json.loads(p.read_text())
    good = dict(n["sources"][0])
    for url in ("https://www.imdb.com/title/tt0000001/trivia/", "https://tvtropes.org/pmwiki/pmwiki.php/Trivia/X",
                "https://kids.kiddle.co/X"):
        p.write_text(json.dumps(dict(n, sources=[good, dict(good, url=url)])))
        assert any("trivia site" in x for x in validate.check_file(p)), url
    p.write_text(json.dumps(dict(n, sources=[good])))
    assert not any("trivia site" in x for x in validate.check_file(p))
