"""tools/score.py: the first-pass hints maintainers rank with. They only suggest, so the tests pin what must never
slip: a number the proof doesn't hold is caught, the maintainer's order is kept, and nothing is written."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import score  # noqa: E402

PIN = "https://en.wikipedia.org/w/index.php?oldid=1234567890"


def note(i, start, text, quote, reviewed=True, category="production", url=PIN, line="Look at the light."):
    return {"format": "factrack-note/0.2", "id": i, "start_ms": start, "duration_ms": 6000,
            "anchor": {"text": line, "cue_start_ms": start}, "lang": "en", "text": text, "category": category,
            "sources": [{"name": "Wikipedia: Example", "url": url, "quote": quote}], "origin": "ai",
            "reviewed": reviewed}


def title_dir(tmp_path, notes, official):
    d = tmp_path / "tracks/movies/tt0000001"
    (d / "notes").mkdir(parents=True)
    (d / "title.json").write_text(json.dumps({
        "format": "factrack-title/0.2", "title": "Example", "ids": {"imdb": "tt0000001"},
        "reference": {"runtime_ms": 7_200_000}, "license": "CC-BY-SA-4.0", "official": official}))
    for n in notes:
        (d / "notes" / f"{n['id']}.json").write_text(json.dumps(n))
    return d


def test_a_number_the_proof_doesnt_hold_must_be_fixed():
    n = note("x", 0, "Custer had about 210 men, against around 2,000 warriors.",
             "Custer led about 210 men of the 7th Cavalry to their deaths on June 25, 1876.")
    nums, _ = score.unsupported(n)
    assert nums == ["2000"]
    fix, _ = score.flags(n)
    assert fix and "2000" in fix[0]


def test_numbers_match_however_they_are_written():
    n = note("x", 0, "It cost $25 million and took seven weeks, with 1,200 extras in the 1990s.",
             "a budget of 25 million dollars; filming lasted 7 weeks with 1200 extras in 1990")
    assert score.unsupported(n)[0] == []


def test_names_are_only_for_checking_and_characters_are_fine():
    n = note("x", 0, "Here Andy meets Tim Robbins's stand-in from Colorado.", "Robbins used a stand-in.")
    nums, names = score.unsupported(n, known="Andy, get me a rock hammer.")
    assert nums == [] and names == ["Colorado"]
    fix, check = score.flags(n, known="Andy")
    assert fix == [] and any("Colorado" in c for c in check)


def test_suggestion_keeps_the_maintainers_order_and_slots_new_notes_in(tmp_path):
    notes = [
        note("a", 60_000, "The hallway was a real prison corridor.", "the hallway was a real prison corridor",
             category="reception"),
        note("b", 1_200_000, "The tower was built in nine days.", "the tower was built in nine days",
             category="reception"),
        note("c", 2_400_000, "Look closely: the clock in the background was never changed, an easter egg.",
             "the clock in the background was never changed between takes as an easter egg",
             category="easter-egg"),
        note("d", 3_600_000, "The crew used 3,000 extras.", "the crew hired hundreds of extras"),  # unsupported
        note("e", 4_800_000, "The final shot was filmed at dawn.", "the final shot was filmed at dawn",
             reviewed=False),
    ]
    d = title_dir(tmp_path, notes, ["b", "a", "d"])
    before = {p.name: p.read_text() for p in d.rglob("*.json")}
    a = score.analyse(d)
    assert a["suggested"] == ["c", "b", "a"]  # the maintainer's b-before-a stays; c (scene-bound) slots in above
    assert "d" not in a["suggested"] and a["dropped"] == ["d"]  # flagged: out of the suggestion
    assert "e" not in a["suggested"] and a["queue"] == ["e"]  # not reviewed: in the queue, not the master
    assert set(a["preview"]) == {"light", "medium", "heavy"}
    assert {p.name: p.read_text() for p in d.rglob("*.json")} == before  # suggests only, never writes


def test_a_reworded_repeat_is_flagged(tmp_path):
    notes = [note("a", 60_000, "The squirrel chase took three days to film with trained squirrels.",
                  "the squirrel chase took three days to film"),
             note("b", 90_000, "Filming the squirrel chase took three days.",
                  "the squirrel chase took three days to film")]
    a = score.analyse(title_dir(tmp_path, notes, []))
    assert len(a["repeat_of"]) == 1
    drop = next(iter(a["repeat_of"]))
    assert any("likely repeat" in c for c in a["check"][drop])
    assert drop not in a["suggested"]


def test_crowded_stretch_is_flagged(tmp_path):
    notes = [note(f"n{k}", 600_000 + k * 10_000, f"Fact number {k} about the bridge set.",
                  f"fact number {k} about the bridge set") for k in range(score.CROWD_MAX + 1)]
    a = score.analyse(title_dir(tmp_path, notes, []))
    assert a["crowded"] and all(any("crowded" in c for c in a["check"][n["id"]]) for n in notes)


def test_the_bot_comment_and_report_run(tmp_path):
    d = title_dir(tmp_path, [note("a", 60_000, "The crew used 3,000 extras.", "the crew hired many extras")], [])
    r = subprocess.run([sys.executable, str(ROOT / "tools/score.py"), str(d), "--new", "a", "--markdown"],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    assert "`a`" in r.stdout and "needs a fix" in r.stdout and "3000" in r.stdout
    r = subprocess.run([sys.executable, str(ROOT / "tools/score.py"), str(d)], capture_output=True, text=True,
                       timeout=60)
    assert r.returncode == 0 and "Fix first" in r.stdout


def test_every_title_in_the_repo_scores():
    r = subprocess.run([sys.executable, str(ROOT / "tools/score.py"), "--all"], capture_output=True, text=True,
                       timeout=120)
    assert r.returncode == 0, r.stderr


def test_room_for_more_lists_the_longest_empty_stretches(tmp_path):
    notes = [note("a", 120_000, "The hallway was a real corridor.", "the hallway was a real corridor"),
             note("b", 600_000, "The tower took nine days to build.", "the tower took nine days to build")]
    a = score.analyse(title_dir(tmp_path, notes, ["a", "b"]))  # runtime 2:00:00
    assert a["room"][0] == (600_000, 7_140_000) and a["room"][1] == (120_000, 600_000)
    assert all(hi - lo >= score.ROOM_MS for lo, hi in a["room"])
