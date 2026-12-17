from pathlib import Path
import pytest

from image2ly.models import (
    ImagePaths,
    find_image_files,
    natural_sort_key,
)
from midi2ly.models import MidiPaths
from music2ly.models import find_midi_files, slugify_title


def test_slugify_title():
    assert slugify_title("My Song") == "My Song"
    assert slugify_title("It's A Small World") == "It's A Small World"
    assert slugify_title("  Passacaglia  ") == "Passacaglia"
    assert slugify_title("看见") == "看见"
    assert slugify_title('A/B: "C"?') == "AB C"


def test_slugify_title_empty():
    with pytest.raises(ValueError):
        slugify_title("   ")


def test_natural_sort_key():
    files = [
        Path("page10.png"),
        Path("page2.png"),
        Path("page1.png"),
        Path("page20.png"),
    ]
    sorted_files = sorted(files, key=natural_sort_key)
    assert [f.name for f in sorted_files] == [
        "page1.png",
        "page2.png",
        "page10.png",
        "page20.png",
    ]


def test_find_image_files(tmp_path):
    d = tmp_path / "sheet_images"
    d.mkdir()
    (d / "p2.png").write_text("")
    (d / "p1.jpg").write_text("")
    (d / "p10.png").write_text("")
    (d / "ignore.txt").write_text("")
    (d / "ignore.musicxml").write_text("")

    found = find_image_files(d)
    assert [f.name for f in found] == ["p1.jpg", "p2.png", "p10.png"]


def test_find_image_files_skips_original_backups(tmp_path):
    """scanprep preserves raws in an original/ subdirectory (never scanned,
    since only top-level files are listed) plus legacy "<stem> (original)<ext>"
    backups; image2ly must only ever see the cleaned pages."""
    d = tmp_path / "song"
    d.mkdir()
    (d / "1.png").write_text("")
    (d / "1 (original).jpg").write_text("")
    (d / "2 (original).png").write_text("")
    (d / "original").mkdir()
    (d / "original" / "2.jpg").write_text("")
    (d / "original" / "3.jpg").write_text("")

    assert [f.name for f in find_image_files(d)] == ["1.png"]

    from music2ly.models import find_image_files as find_all

    assert [f.name for f in find_all(d, include_originals=True)] == [
        "1 (original).jpg",
        "1.png",
        "2 (original).png",
    ]


def test_image_paths_from_target_dir_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    # Target is "Foo Bar", default output root is "output"
    target_dir = tmp_path / "output" / "Foo Bar"
    target_dir.mkdir(parents=True)
    (target_dir / "1.png").write_text("")
    (target_dir / "2.png").write_text("")

    paths, title = ImagePaths.from_target("Foo Bar")
    assert title == "Foo Bar"
    assert paths.work_dir == target_dir.resolve()
    assert [f.name for f in paths.source_images] == ["1.png", "2.png"]
    assert paths.output_path == target_dir.resolve() / "Foo Bar.ly"
    assert [p.name for p in paths.page_musicxml_paths] == [
        "recognized_001.musicxml",
        "recognized_002.musicxml",
    ]


def test_image_paths_from_existing_custom_dir(tmp_path):
    custom_dir = tmp_path / "custom_song"
    custom_dir.mkdir()
    (custom_dir / "score 1.png").write_text("")
    (custom_dir / "score 2.png").write_text("")

    paths, title = ImagePaths.from_target(custom_dir)
    assert title == "custom_song"
    assert paths.work_dir == custom_dir.resolve()
    assert [f.name for f in paths.source_images] == ["score 1.png", "score 2.png"]
    assert paths.output_path == custom_dir.resolve() / "custom_song.ly"


def test_image_paths_with_title_override(tmp_path):
    d = tmp_path / "my_dir"
    d.mkdir()
    paths, title = ImagePaths.from_target(d, title="Custom Title")
    assert title == "Custom Title"
    assert paths.output_path == d.resolve() / "Custom Title.ly"


def test_image_paths_with_sequence_in_title(tmp_path):
    d = tmp_path / "Für Elise (EveryonePiano 47)"
    d.mkdir()
    paths, title = ImagePaths.from_target(d)
    assert title == "Für Elise"
    assert paths.output_path == d.resolve() / "Für Elise (EveryonePiano 47).ly"


def test_image_paths_with_sequence_in_images(tmp_path):
    d = tmp_path / "Für Elise"
    d.mkdir()
    (d / "Für Elise (EveryonePiano 47) 1.png").write_text("")
    (d / "Für Elise (EveryonePiano 47) 2.png").write_text("")
    paths, title = ImagePaths.from_target(d)
    assert title == "Für Elise"
    assert paths.output_path == d.resolve() / "Für Elise (EveryonePiano 47).ly"


def test_find_midi_files(tmp_path):
    d = tmp_path / "song"
    d.mkdir()
    (d / "song.mid").write_text("")
    (d / "other.MIDI").write_text("")
    (d / "ignore.txt").write_text("")
    (d / "ignore.musicxml").write_text("")
    (d / "chunks").mkdir()
    (d / "chunks" / "nested.mid").write_text("")

    found = find_midi_files(d)
    assert [f.name for f in found] == ["other.MIDI", "song.mid"]


def test_midi_paths_from_target_dir_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target_dir = tmp_path / "output" / "Foo Bar"
    target_dir.mkdir(parents=True)
    (target_dir / "song.mid").write_text("")

    paths, title = MidiPaths.from_target("Foo Bar")
    assert title == "Foo Bar"
    assert paths.work_dir == target_dir.resolve()
    assert paths.source_midi == (target_dir / "song.mid").resolve()
    assert paths.musicxml_path == target_dir.resolve() / "structured.musicxml"
    assert paths.chunks_dir == target_dir.resolve() / "chunks"
    assert paths.output_path == target_dir.resolve() / "Foo Bar.ly"


def test_midi_paths_from_existing_custom_dir(tmp_path):
    custom_dir = tmp_path / "custom_song"
    custom_dir.mkdir()
    (custom_dir / "score.midi").write_text("")

    paths, title = MidiPaths.from_target(custom_dir)
    assert title == "custom_song"
    assert paths.work_dir == custom_dir.resolve()
    assert paths.source_midi == (custom_dir / "score.midi").resolve()
    assert paths.output_path == custom_dir.resolve() / "custom_song.ly"


def test_midi_paths_with_title_override(tmp_path):
    d = tmp_path / "my_dir"
    d.mkdir()
    (d / "song.mid").write_text("")
    paths, title = MidiPaths.from_target(d, title="Custom Title")
    assert title == "Custom Title"
    assert paths.output_path == d.resolve() / "Custom Title.ly"


def test_midi_paths_from_external_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    midi_file = tmp_path / "downloads" / "My Song.mid"
    midi_file.parent.mkdir(parents=True)
    midi_file.write_text("")

    paths, title = MidiPaths.from_target(midi_file)
    assert title == "My Song"
    work_dir = (tmp_path / "output" / "My Song").resolve()
    assert paths.work_dir == work_dir
    assert paths.source_midi == midi_file.resolve()
    assert paths.output_path == work_dir / "My Song.ly"


def test_midi_paths_from_file_already_in_output(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    work_dir = tmp_path / "output" / "My Song"
    work_dir.mkdir(parents=True)
    midi_file = work_dir / "My Song.mid"
    midi_file.write_text("")

    paths, title = MidiPaths.from_target(midi_file)
    assert title == "My Song"
    assert paths.work_dir == work_dir.resolve()
    assert paths.source_midi == midi_file.resolve()


def test_midi_paths_multiple_midis_raise(tmp_path):
    d = tmp_path / "song"
    d.mkdir()
    (d / "a.mid").write_text("")
    (d / "b.mid").write_text("")

    with pytest.raises(ValueError, match="Multiple MIDI files"):
        MidiPaths.from_target(d)


def test_midi_paths_with_sequence_in_midi_name(tmp_path):
    d = tmp_path / "Für Elise"
    d.mkdir()
    (d / "Für Elise (EveryonePiano 47).mid").write_text("")
    paths, title = MidiPaths.from_target(d)
    assert title == "Für Elise"
    assert paths.output_path == d.resolve() / "Für Elise (EveryonePiano 47).ly"


def test_midi_paths_with_sequence_in_title(tmp_path):
    d = tmp_path / "Für Elise (EveryonePiano 47)"
    d.mkdir()
    (d / "song.mid").write_text("")
    paths, title = MidiPaths.from_target(d)
    assert title == "Für Elise"
    assert paths.output_path == d.resolve() / "Für Elise (EveryonePiano 47).ly"
