"""tools/check_reference.py: a reference release that disagrees with most releases, or was timed on a TV recording,
is caught before its notes are published."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import check_reference as cr  # noqa: E402

WORDS = ("alpha bravo charlie delta echo foxtrot golf hotel india juliet kilo lima mike november oscar papa quebec "
         "romeo sierra tango uniform victor whiskey xray yankee zulu").split()


def srt(shift_ms=0, step_every_ms=None, step_ms=0, lines=80):
    """A subtitle file of distinct three-word lines every 10 s, moved by shift_ms (plus step_ms more after each
    step_every_ms, like a TV recording whose ad breaks were cut short)."""
    out = []
    for i in range(lines):
        t = 5_000 + i * 10_000
        s = t + shift_ms + (t // step_every_ms * step_ms if step_every_ms else 0)

        def ts(ms):
            return f"{ms // 3_600_000:02d}:{ms // 60_000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"
        text = f"{WORDS[i % 26]} {WORDS[(i // 26) % 26]} line {i}"
        out.append(f"{i + 1}\n{ts(s)} --> {ts(s + 2000)}\n{text}\n")
    return "\n".join(out)


TITLE = {"reference": {"release": "Show.S01E01.1080p.BluRay.x264-GROUP", "runtime_ms": 800_000}}


def test_a_reference_that_agrees_with_most_releases_passes():
    r = cr.check(TITLE, srt(), {"a": srt(0), "b": srt(120), "c": srt(-200), "d": srt(4000)})
    assert r["problems"] == []
    assert r["releases"]["b"]["median_ms"] == 120


def test_a_reference_early_against_the_majority_is_flagged():
    # the reference was cut ~1 s shorter at each break: every other release drifts later
    r = cr.check(TITLE, srt(), {"bluray": srt(1000, 200_000, 1000), "web": srt(1300, 200_000, 1000),
                                "dvd": srt(1100, 200_000, 1000)})
    assert len(r["problems"]) == 1 and "early" in r["problems"][0]
    assert r["releases"]["bluray"]["by_part_ms"] == [1000, 2000, 3000, 4000]


def test_the_same_release_twice_counts_once():
    r = cr.check(TITLE, srt(), {"one": srt(2000), "copy": srt(2000), "web": srt(0), "dvd": srt(-100)})
    assert r["releases"]["copy"]["same_as"] == "one"
    assert r["problems"] == []


def test_too_few_releases_is_said():
    r = cr.check(TITLE, srt(), {"a": srt(0), "b": srt(0)})
    assert "at least 3" in r["problems"][0]


def test_tv_recordings_and_unnamed_files_are_flagged():
    assert cr.release_problems("Show.S01E01.HDTV.x264-LOL")
    assert cr.release_problems("South.Park.S11E08.DSR.XviD-LOKi")
    assert cr.release_problems("Show s04e07 Episode Title.eng")
    assert cr.release_problems("Show.S02E01.720p.TV.x264")
    assert not cr.release_problems("Show.S04E07.BluRay.1080p.x264-decibeL")
    assert not cr.release_problems("The.Last.of.Us.S01E01.1080p.AMZN.WEB-DL.DDP5.1.H.264-NTb_track3_eng")
    assert not cr.release_problems("South Park S11E08 DVDRip-FoV")
    assert not cr.release_problems("Stranger.Things.S01E08.Chapter.Eight.The.Upside.Down.1080p.NF.WEBRip")


def test_command_line(tmp_path):
    (tmp_path / "title.json").write_text(json.dumps(TITLE))
    files = []
    for name, text in (("ref.srt", srt()), ("a.srt", srt(1500)), ("b.srt", srt(1600)), ("c.srt", srt(1400))):
        (tmp_path / name).write_text(text)
        files.append(str(tmp_path / name))
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_reference.py"), str(tmp_path), *files],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "1.5 s early" in r.stdout and "Traceback" not in r.stderr
