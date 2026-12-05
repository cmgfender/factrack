"""tools/cut_map.py and the `editions` checks in tools/validate.py (SPEC 3.1, 6.7)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "sdk" / "python" / "src"))
import cut_map  # noqa: E402
import factrack_client as fk  # noqa: E402
import validate  # noqa: E402

def lines(n):
    """n lines of dialogue that share few words, one every 10 s."""
    def word(k):
        return "".join("bcdfghjklmnprstvz"[(k * 7 + j * 3) % 17] + "aeiou"[(k + j) % 5] for j in range(3)) + str(k)
    return [{"start_ms": i * 10000 + 2000, "end_ms": i * 10000 + 5000,
             "text": " ".join(word(i * 5 + j) for j in range(5)), "lines": []} for i in range(n)]


def test_map_finds_cut_scenes_and_logo_shift():
    ref = lines(600)  # 100 minutes
    cut = [(100, 160), (400, 430)]  # lines 100-159 and 400-429 are not in the other cut
    other = []
    for i, c in enumerate(ref):
        if any(a <= i < b for a, b in cut):
            continue
        gone = sum((b - a) * 10000 for a, b in cut if b <= i)
        other.append(dict(c, start_ms=c["start_ms"] + 4000 - gone, end_ms=c["end_ms"] + 4000 - gone))
    ranges, rep = cut_map.cut_map(ref, other)
    assert [r[2] for r in ranges] == [4000, 4000 - 600000, 4000 - 900000]
    assert ranges[0][0] == 0 and ranges[1][0] > 99 * 10000 + 5000 and ranges[1][0] <= 160 * 10000 + 2000
    edition = {"edition": "Theatrical Cut", "runtime_ms": other[-1]["end_ms"], "map": ranges}
    track = {"reference": {"runtime_ms": ref[-1]["end_ms"], "edition": "Director's Cut"}, "editions": [edition],
             "notes": [{"id": f"n{i}", "start_ms": ref[i]["start_ms"], "duration_ms": 6000, "text": "x"}
                       for i in (50, 130, 200, 415, 500)]}
    moved, stats = fk.to_cut(track, "theatrical")
    assert stats["hidden"] == ["n130", "n415"]
    by_text = {c["text"]: c["start_ms"] for c in other}
    for n in moved["notes"]:  # each kept note lands on its own line in the other cut
        i = int(n["id"][1:])
        assert n["start_ms"] == by_text[ref[i]["text"]]
    assert validate.edition_problems({"reference": track["reference"], "editions": [edition]}) == []


def test_validate_catches_bad_maps():
    ref = {"runtime_ms": 9000000, "edition": "Director's Cut"}
    bad = {"edition": "Directors cut", "runtime_ms": 100, "map": [[0, 50, 0], [40, 90, 0], [100, 200, -150], [300, 400, 0]]}
    got = validate.edition_problems({"reference": ref, "editions": [bad]})
    assert any("same name" in p for p in got)
    assert any("not overlap" in p for p in got)
    assert any("before 0" in p for p in got)
    assert any("after that cut's runtime" in p for p in got)
    assert validate.edition_problems({"reference": {}, "editions": [{"edition": "X", "runtime_ms": 1, "map": [[0, 1, 0]]}]}) \
        == ["a title with editions should name its own cut in reference.edition"]


def test_cut_lands_on_the_missing_lines_not_the_silence_before_them():
    # 200 s with no dialogue (a battle), then a 60 s scene the other cut doesn't have, then dialogue again.
    ref = [c for i, c in enumerate(lines(300)) if not 100 <= i < 120]
    other = []
    for c in ref:
        i = (c["start_ms"] - 2000) // 10000
        if 120 <= i < 126:
            continue
        gone = 60000 if i >= 126 else 0
        other.append(dict(c, start_ms=c["start_ms"] - gone, end_ms=c["end_ms"] - gone))
    ranges, _ = cut_map.cut_map(ref, other)
    assert [r[2] for r in ranges] == [0, -60000]
    assert 119 * 10000 + 5000 <= ranges[0][1] <= 120 * 10000 + 2000  # the silence stays, at its own time
    assert 125 * 10000 + 5000 <= ranges[1][0] <= 126 * 10000 + 2000
