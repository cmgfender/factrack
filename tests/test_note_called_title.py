"""A note can be called "title" (a fact about a film's name): notes/title.json is that note, not another title folder."""
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build  # noqa: E402
import gate  # noqa: E402
import quality  # noqa: E402
import ratings  # noqa: E402
import validate  # noqa: E402

TITLE = "movies/tt0111161"


def test_every_tool_reads_it_as_a_note(tmp_path):
    tracks = tmp_path / "tracks"
    folder = tracks / TITLE
    shutil.copytree(ROOT / "tracks" / TITLE, folder)
    first = sorted((folder / "notes").glob("*.json"))[0]
    about, note = json.loads((folder / "title.json").read_text("utf-8")), json.loads(first.read_text("utf-8"))
    about["official"] = ["title" if i == note["id"] else i for i in about.get("official", [])]
    (folder / "title.json").write_text(json.dumps(about), "utf-8")
    (folder / "notes" / "title.json").write_text(json.dumps(dict(note, id="title")), "utf-8")
    first.unlink()

    assert validate.title_dirs(tracks) == [folder]
    assert validate.main([str(tracks)]) == 0
    assert quality._dirs([str(tracks)]) == [folder]
    assert list(gate._titles(tracks)) == [TITLE]
    assert [rel for rel, _, _ in ratings.titles(tmp_path)] == [TITLE]
    build.build(tracks, tmp_path / "dist")
    assert "title" in {n["id"] for n in json.loads((tmp_path / "dist" / TITLE / "bundle.json").read_text("utf-8"))["notes"]}
