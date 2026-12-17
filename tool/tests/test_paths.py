from pathlib import Path
import pytest

from image2ly.models import (
    ImagePaths,
    find_image_files,
    natural_sort_key,
)
from midi2ly.models import MidiPaths
from music2ly.models import find_midi_files, slugify_title
from music2ly.targets import group_image_pages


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
    """Legacy "<stem> (original)<ext>" backups are skipped; only top-level
    files are listed, so target output subdirectories are never scanned."""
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


def test_group_image_pages_separates_scored_sets(tmp_path):
    d = tmp_path / "piece"
    files = [
        d / "Song (A) 1.png",
        d / "Song (A) 2.png",
        d / "Song (B) 1.png",
        d / "Song (B) 2.png",
        d / "Song (B) 3.png",
    ]
    candidates = group_image_pages(files, d)
    assert [(c.key, len(c.files)) for c in candidates] == [
        ("Song (A)", 2),
        ("Song (B)", 3),
    ]


def test_group_image_pages_groups_numeric_and_page_prefix(tmp_path):
    d = tmp_path / "piece"
    assert [c.key for c in group_image_pages([d / "1.png", d / "2.png", d / "10.png"], d)] == ["piece"]
    assert [c.key for c in group_image_pages([d / "page1.png", d / "page2.png"], d)] == ["page"]
    # v1/v2 are distinct targets, not pages of one set
    assert [c.key for c in group_image_pages([d / "v1.png", d / "v2.png"], d)] == ["v1", "v2"]


def test_image_paths_from_target_dir_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    target_dir = tmp_path / "sheet" / "Foo Bar"
    target_dir.mkdir(parents=True)
    (target_dir / "1.png").write_text("")
    (target_dir / "2.png").write_text("")

    paths, title = ImagePaths.from_target("Foo Bar")
    assert title == "Foo Bar"
    assert paths.piece_dir == target_dir.resolve()
    assert paths.work_dir == target_dir.resolve() / "Foo Bar"
    assert [f.name for f in paths.source_images] == ["1.png", "2.png"]
    assert paths.output_path == paths.work_dir / "Foo Bar.ly"
    assert [p.name for p in paths.page_musicxml_paths] == [
        "recognized_001.musicxml",
        "recognized_002.musicxml",
    ]
    assert [p.parent for p in paths.page_musicxml_paths] == [paths.work_dir] * 2


def test_image_paths_from_existing_custom_dir(tmp_path):
    custom_dir = tmp_path / "custom_song"
    custom_dir.mkdir()
    (custom_dir / "score 1.png").write_text("")
    (custom_dir / "score 2.png").write_text("")

    paths, title = ImagePaths.from_target(custom_dir)
    assert title == "score"
    assert paths.piece_dir == custom_dir.resolve()
    assert paths.work_dir == custom_dir.resolve() / "score"
    assert [f.name for f in paths.source_images] == ["score 1.png", "score 2.png"]
    assert paths.output_path == paths.work_dir / "score.ly"


def test_image_paths_with_title_override(tmp_path):
    d = tmp_path / "my_dir"
    d.mkdir()
    paths, title = ImagePaths.from_target(d, title="Custom Title")
    assert title == "Custom Title"
    assert paths.work_dir == d.resolve() / "my_dir"
    assert paths.output_path == paths.work_dir / "Custom Title.ly"


def test_image_paths_with_opaque_title(tmp_path):
    d = tmp_path / "Für Elise (EveryonePiano 47)"
    d.mkdir()
    paths, title = ImagePaths.from_target(d)
    assert title == "Für Elise (EveryonePiano 47)"
    assert paths.work_dir == d.resolve() / "Für Elise (EveryonePiano 47)"
    assert paths.output_path == paths.work_dir / "Für Elise (EveryonePiano 47).ly"


def test_image_paths_with_opaque_target_in_images(tmp_path):
    d = tmp_path / "Für Elise"
    d.mkdir()
    (d / "Für Elise (EveryonePiano 47) 1.png").write_text("")
    (d / "Für Elise (EveryonePiano 47) 2.png").write_text("")
    paths, title = ImagePaths.from_target(d)
    assert title == "Für Elise (EveryonePiano 47)"
    assert paths.work_dir == d.resolve() / "Für Elise (EveryonePiano 47)"
    assert paths.output_path == paths.work_dir / "Für Elise (EveryonePiano 47).ly"


def test_image_paths_multiple_page_sets_require_select(tmp_path):
    d = tmp_path / "sheet" / "sample"
    d.mkdir(parents=True)
    (d / "v1 1.png").write_text("")
    (d / "v2 1.png").write_text("")
    with pytest.raises(ValueError, match="Multiple page sets found"):
        ImagePaths.from_target(d)
    paths, title = ImagePaths.from_target(d, select="v2")
    assert title == "v2"
    assert [p.name for p in paths.source_images] == ["v2 1.png"]
    assert paths.work_dir.name == "v2"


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
    target_dir = tmp_path / "sheet" / "Foo Bar"
    target_dir.mkdir(parents=True)
    (target_dir / "song.mid").write_text("")

    paths, title = MidiPaths.from_target("Foo Bar")
    assert title == "song"
    assert paths.piece_dir == target_dir.resolve()
    assert paths.work_dir == target_dir.resolve() / "song"
    assert paths.source_midi == (target_dir / "song.mid").resolve()
    assert paths.musicxml_path == paths.work_dir / "structured.musicxml"
    assert paths.chunks_dir == paths.work_dir / "chunks"
    assert paths.output_path == paths.work_dir / "song.ly"


def test_midi_paths_from_existing_custom_dir(tmp_path):
    custom_dir = tmp_path / "custom_song"
    custom_dir.mkdir()
    (custom_dir / "score.midi").write_text("")

    paths, title = MidiPaths.from_target(custom_dir)
    assert title == "score"
    assert paths.piece_dir == custom_dir.resolve()
    assert paths.work_dir == custom_dir.resolve() / "score"
    assert paths.source_midi == (custom_dir / "score.midi").resolve()
    assert paths.output_path == paths.work_dir / "score.ly"


def test_midi_paths_with_title_override(tmp_path):
    d = tmp_path / "my_dir"
    d.mkdir()
    (d / "song.mid").write_text("")
    paths, title = MidiPaths.from_target(d, title="Custom Title")
    assert title == "Custom Title"
    assert paths.work_dir == d.resolve() / "song"
    assert paths.output_path == paths.work_dir / "Custom Title.ly"


def test_midi_paths_from_external_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    midi_file = tmp_path / "downloads" / "My Song.mid"
    midi_file.parent.mkdir(parents=True)
    midi_file.write_text("")

    paths, title = MidiPaths.from_target(midi_file)
    assert title == "My Song"
    work_dir = (tmp_path / "downloads" / "My Song").resolve()
    assert paths.work_dir == work_dir
    assert paths.source_midi == midi_file.resolve()
    assert paths.output_path == work_dir / "My Song.ly"


def test_midi_paths_from_file_in_piece_dir(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "My Song"
    piece_dir.mkdir(parents=True)
    midi_file = piece_dir / "My Song.mid"
    midi_file.write_text("")

    paths, title = MidiPaths.from_target(midi_file)
    assert title == "My Song"
    assert paths.piece_dir == piece_dir.resolve()
    assert paths.work_dir == piece_dir.resolve() / "My Song"
    assert paths.source_midi == midi_file.resolve()


def test_midi_paths_multiple_midis_require_select(tmp_path):
    d = tmp_path / "song"
    d.mkdir()
    (d / "v1.mid").write_text("")
    (d / "v2.mid").write_text("")

    with pytest.raises(ValueError, match="Multiple targets found"):
        MidiPaths.from_target(d)
    paths, title = MidiPaths.from_target(d, select="2")
    assert title == "v2"
    assert paths.source_midi == (d / "v2.mid").resolve()
    assert paths.work_dir == d.resolve() / "v2"


def test_midi_paths_with_opaque_target_name(tmp_path):
    d = tmp_path / "Für Elise"
    d.mkdir()
    (d / "Für Elise (EveryonePiano 47).mid").write_text("")
    paths, title = MidiPaths.from_target(d)
    assert title == "Für Elise (EveryonePiano 47)"
    assert paths.work_dir == d.resolve() / "Für Elise (EveryonePiano 47)"
    assert paths.output_path == paths.work_dir / "Für Elise (EveryonePiano 47).ly"


def test_midi_paths_use_midi_stem_not_directory_name(tmp_path):
    d = tmp_path / "Für Elise (EveryonePiano 47)"
    d.mkdir()
    (d / "song.mid").write_text("")
    paths, title = MidiPaths.from_target(d)
    assert title == "song"
    assert paths.output_path == d.resolve() / "song" / "song.ly"


def test_select_prompts_interactively_when_multiple_targets(tmp_path, monkeypatch, capsys):
    d = tmp_path / "sheet" / "sample"
    d.mkdir(parents=True)
    (d / "v1.mid").write_text("")
    (d / "v2.mid").write_text("")

    class _FakeStdin:
        def isatty(self):
            return True

        def readline(self):
            return "2\n"

    monkeypatch.setattr("sys.stdin", _FakeStdin())
    paths, title = MidiPaths.from_target(d)
    captured = capsys.readouterr()
    assert "Multiple targets found" in captured.err
    assert "[1] v1" in captured.err
    assert "[2] v2" in captured.err
    assert "Select target [1-2]" in captured.err
    assert title == "v2"
    assert paths.source_midi.name == "v2.mid"
