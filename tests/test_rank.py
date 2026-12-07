"""Ranking the master (SPEC 3.9): logic tests. Each says what a sensible person expects, and why.

Charles, 2026-12-06: "A movie can have 1 million facts. Best rated and sourced win out, then user preference."
"""
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sdk" / "python" / "src"))
import factrack_client as fc  # noqa: E402

M = 60_000
OLD = "https://en.wikipedia.org/w/index.php?title=T&oldid=1"
WORDS = ("harbor violin glacier lantern meadow falcon copper willow thunder orchid canyon ember marble saddle pepper "
         "quartz ribbon tundra velvet walnut zephyr anchor bramble cobalt dahlia fennel garnet hollow indigo").split()
_r = random.Random(1)
_T: dict = {}


def text(i):
    if i not in _T:  # distinct facts never share words
        _T[i] = " ".join(f"{w}{i}" for w in _r.sample(WORDS, 6)).capitalize() + "."
    return _T[i]


def note(i, t, rev=True, url=OLD, txt=None, sp=False):
    tx = txt or text(i)
    n = {"id": f"n{i}", "start_ms": t, "duration_ms": 8000, "lang": "en", "text": tx, "category": "production",
         "anchor": {"text": "line", "cue_start_ms": t}, "sources": [{"name": "W", "url": url, "quote": tx}],
         "origin": "ai", "reviewed": rev}
    if sp:
        n["spoiler"] = True
    return n


def title(notes, official=(), rt=120 * M):
    return {"format": "factrack-bundle/0.2", "title": "T", "ids": {"imdb": "tt0000001"}, "license": "CC-BY-SA-4.0",
            "reference": {"runtime_ms": rt}, "notes": notes, "official": list(official)}


def votes(**kw):
    return {"notes": {k: {"up": u, "down": d} for k, (u, d) in kw.items()}}


def master(b, r=None):
    return fc.rank(b, r)["master"]


def pos(b, r, i):
    m = master(b, r)
    return m.index(i) if i in m else None


def picks(b, r, level, spoilers=True, hidden=()):
    p = dict(b, official=master(b, r), notes=[n for n in b["notes"] if n["id"] not in hidden])
    return [n["id"] for n in fc.compile_track(p, "official", level, spoilers=spoilers)["notes"]]


TWO = title([note(1, 10 * M), note(2, 11 * M)])
THIRTY = title([note(i, i * 4 * M) for i in range(30)])


def test_no_votes_keeps_the_maintainers_order_minus_unchecked_and_repeats():
    b = title([note(1, 10 * M), note(2, 20 * M), note(3, 30 * M, rev=False), note(4, 40 * M)], ["n4", "n1", "n3"])
    assert master(b) == ["n4", "n1", "n2"]  # n3 unchecked; n2, checked but unplaced, comes after the placed ones
    assert fc.rank(b)["out"] == {"n3": "unchecked"}


def test_one_vote_nudges_but_never_throws():
    assert pos(TWO, votes(n2=(1, 0)), "n2") == 0  # a 👍 moves a note above its unvoted twin
    assert pos(TWO, votes(n1=(0, 1)), "n1") == 1  # a 👎 sinks it below unvoted notes...
    assert "n1" in master(TWO, votes(n1=(0, 1)))  # ...but one person can't remove a fact


def test_one_down_vote_doesnt_hide_a_fact_from_everyone_but_the_viewers_own_hide_does():
    b = title([note(1, 56 * M)] + [note(i, i * 3 * M) for i in range(2, 30) if abs(i * 3 - 56) > 1])
    assert "n1" in picks(b, votes(n1=(0, 1)), "heavy")
    assert "n1" not in picks(b, votes(n1=(0, 1)), "heavy", hidden={"n1"})


def test_voted_off_takes_three_people_and_a_clear_majority():
    assert "n1" not in master(TWO, votes(n1=(0, 3)))
    assert "n1" not in picks(TWO, votes(n1=(0, 3)), "heavy")
    assert "n1" in master(TWO, votes(n1=(0, 2)))   # 2 people aren't enough
    assert "n1" in master(TWO, votes(n1=(2, 3)))   # 40% liked it: divisive, not voted off
    assert "n1" not in master(TWO, votes(n1=(1, 3)))  # 25% liked it
    assert fc.rank(TWO, votes(n1=(0, 3)))["out"]["n1"] == "voted-off"


def test_on_a_busy_title_voting_a_fact_off_takes_a_tenth_of_its_voters():
    r = votes(n1=(1, 3)) | {"voters": 64}
    assert "n1" in master(TWO, r)
    r = votes(n1=(1, 7)) | {"voters": 65}
    assert "n1" not in master(TWO, r)


def test_divisive_notes_rank_below_unvoted_ones():
    assert pos(TWO, votes(n1=(50, 50)), "n1") == 1


def test_proof_beats_popularity():
    weak = title([note(1, 10 * M, url="https://grinch.fandom.com/wiki/X"), note(2, 11 * M)])
    assert pos(weak, votes(n1=(100, 0)), "n1") == 1
    plain = title([note(1, 10 * M, url="https://en.wikipedia.org/wiki/T"), note(2, 11 * M)])
    assert pos(plain, votes(n1=(100, 0)), "n1") == 1
    n = note(1, 10 * M)
    n["text"] = "Shot in 47 days. " + n["text"]  # a number no quote holds
    assert pos(title([n, note(2, 11 * M)]), votes(n1=(100, 0)), "n1") == 1


def test_a_fact_told_twice_is_kept_once_the_best_telling_wins():
    a = "Jim Carrey wore yak hair suit dyed green every single filming day"
    b = "Every filming day Jim Carrey wore a green dyed yak hair suit"
    t = title([note(1, 10 * M, txt=a), note(2, 70 * M, txt=b)])
    r = fc.rank(t, votes(n2=(5, 0)))
    assert r["master"] == ["n2"] and r["out"] == {"n1": "repeats:n2"}
    t = title([note(1, 10 * M, txt=a), note(2, 70 * M, txt=b, url="https://x.fandom.com/a")])
    assert master(t, votes(n2=(50, 0))) == ["n1"]  # the popular telling has weak proof


def test_proven_favourites_beat_new_facts_but_new_facts_beat_disliked_ones():
    assert pos(THIRTY, votes(n3=(6, 0)), "n3") == 0
    assert pos(THIRTY, votes(n3=(30, 3)), "n3") == 0
    assert pos(THIRTY, votes(n4=(30, 0), n3=(1, 0)), "n4") < pos(THIRTY, votes(n4=(30, 0), n3=(1, 0)), "n3")
    assert pos(THIRTY, votes(n3=(3, 5)), "n3") == 29


def test_unchecked_notes_never_lead_however_loved():
    spam = [note(1000 + i, (i * 7919) % (120 * M), rev=False) for i in range(500)]
    b = title(THIRTY["notes"] + spam)
    r = {"notes": {s["id"]: {"up": 500, "down": 0} for s in spam}}
    assert all(int(i[1:]) < 1000 for i in master(b, r))
    assert all(int(i[1:]) < 1000 for i in picks(b, r, "light"))


def test_bad_vote_data_counts_as_no_votes():
    r = {"notes": {"n3": {"up": "x", "down": -5}, "ghost": {"up": 9}, 7: {}, "n4": None}, "voters": "lots",
         "counted": []}
    assert master(THIRTY, r) == master(THIRTY)
    assert master(THIRTY, "nonsense") == master(THIRTY)


def test_counted_votes_win_over_raw_counts():
    # raw reactions include new accounts and a grudge voter; the counted ones don't
    r = {"notes": {"n1": {"up": 0, "down": 9}}, "counted": {"n1": {"up": 1, "down": 0}}}
    assert "n1" in master(TWO, r) and pos(TWO, r, "n1") == 0


def test_spoilers_hidden_the_next_fact_fills_in():
    b = title([note(1, 10 * M, sp=True), note(2, 11 * M)])
    assert picks(b, votes(n1=(20, 0)), "light", spoilers=False) == ["n2"]


def test_signoff_survives_votes_reordering_the_master_but_not_a_fact_leaving_it():
    def fp(r):
        return fc.master_fingerprint(dict(THIRTY, official=master(THIRTY, r)), "en")
    assert fp(None) == fp(votes(n9=(1, 0))) == fp(votes(n9=(40, 0), n2=(0, 2)))
    assert fp(None) != fp(votes(n9=(0, 3)))


def test_ranking_scales():
    big = title([note(i, (i * 104729) % (120 * M), txt=f"Fact{i} alpha{i} bravo{i} charlie{i} delta{i}.")
                 for i in range(20_000)])
    t = time.time()
    assert len(master(big)) == 20_000
    assert time.time() - t < 20


def test_gold_still_needs_strong_proof_spread_through_the_title():
    assert fc.quality(dict(THIRTY, official=master(THIRTY)), "en")["tier"] == "gold"
    plain = title([note(i, i * 4 * M, url="https://en.wikipedia.org/wiki/T") for i in range(30)])
    assert fc.quality(dict(plain, official=master(plain)), "en")["tier"] == "silver"
