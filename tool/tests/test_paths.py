from pathlib import Path
import pytest

from midi2xml.models import Midi2XmlPaths as MidiPaths
from xml2ly.models import Xml2LyPaths
from pianocore.models import find_midi_files, natural_sort_key, slugify_title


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


def test_midi_paths_from_existing_custom_dir(tmp_path):
    custom_dir = tmp_path / "custom_song"
    custom_dir.mkdir()
    (custom_dir / "score.midi").write_text("")

    paths, title = MidiPaths.from_target(custom_dir)
    assert title == "score"
    assert paths.piece_dir == custom_dir.resolve()
    assert paths.work_dir == custom_dir.resolve() / "score"
    assert paths.source_midi == (custom_dir / "score.midi").resolve()
    assert paths.musicxml_path == paths.work_dir / "structured.musicxml"


def test_midi_paths_with_title_override(tmp_path):
    d = tmp_path / "my_dir"
    d.mkdir()
    (d / "song.mid").write_text("")
    paths, title = MidiPaths.from_target(d, title="Custom Title")
    assert title == "Custom Title"
    assert paths.work_dir == d.resolve() / "song"
    assert paths.musicxml_path == paths.work_dir / "structured.musicxml"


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
    assert paths.musicxml_path == work_dir / "structured.musicxml"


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
    assert paths.musicxml_path == paths.work_dir / "structured.musicxml"


def test_midi_paths_use_midi_stem_not_directory_name(tmp_path):
    d = tmp_path / "Für Elise (EveryonePiano 47)"
    d.mkdir()
    (d / "song.mid").write_text("")
    paths, title = MidiPaths.from_target(d)
    assert title == "song"
    assert paths.musicxml_path == d.resolve() / "song" / "structured.musicxml"


def test_mixed_audio_and_midi_directory_is_unambiguous_per_stage(tmp_path, monkeypatch):
    from audio2midi.models import AudioPaths
    from ly2audio.paths import resolve_target as resolve_ly

    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Mixed"
    piece.mkdir(parents=True)
    (piece / "song.mp3").write_bytes(b"audio")
    (piece / "song.mid").write_bytes(b"midi")
    (piece / "song.musicxml").write_text("", encoding="utf-8")
    (piece / "song.ly").write_text("", encoding="utf-8")

    audio_paths, audio_title = AudioPaths.from_target("Mixed")
    assert audio_title == "song"
    assert audio_paths.source_audio == (piece / "song.mp3").resolve()
    assert audio_paths.work_dir == (piece / "song").resolve()

    paths, title = MidiPaths.from_target("Mixed")
    assert title == "song"
    assert paths.source_midi == (piece / "song.mid").resolve()
    assert paths.work_dir == (piece / "song").resolve()

    xml_paths, xml_title = Xml2LyPaths.from_target("Mixed")
    assert xml_title == "song"
    assert xml_paths.source_musicxml == (piece / "song.musicxml").resolve()
    assert xml_paths.work_dir == (piece / "song").resolve()

    ly_paths = resolve_ly("Mixed")
    assert ly_paths.midi_path == (piece / "song.mid").resolve()
    assert ly_paths.ly_path == (piece / "song.ly").resolve()


def test_explicit_file_in_target_dir_reuses_target_dir_for_all_stages(tmp_path, monkeypatch):
    from audio2midi.models import AudioPaths
    from ly2audio.paths import resolve_target as resolve_ly

    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "白桦林"
    target = piece / "白桦林 (YouTube -x)"
    target.mkdir(parents=True)
    (target / "audio2midi.report.json").write_text("{}", encoding="utf-8")
    audio = target / "downloaded.webm"
    audio.write_bytes(b"audio")
    midi = target / "transcribed.mid"
    midi.write_bytes(b"midi")
    ly = target / "transcribed.ly"
    ly.write_text("", encoding="utf-8")
    musicxml = target / "structured.musicxml"
    musicxml.write_text("<score-partwise/>", encoding="utf-8")

    audio_paths, audio_title = AudioPaths.from_target(audio)
    assert audio_title == "白桦林 (YouTube -x)"
    assert audio_paths.work_dir == target.resolve()
    assert audio_paths.piece_dir == piece.resolve()
    assert audio_paths.source_audio == audio.resolve()

    midi_paths, midi_title = MidiPaths.from_target(midi)
    assert midi_title == "白桦林 (YouTube -x)"
    assert midi_paths.work_dir == target.resolve()
    assert midi_paths.piece_dir == piece.resolve()
    assert midi_paths.source_midi == midi.resolve()
    assert not (target / "transcribed").exists()

    custom_paths, custom_title = MidiPaths.from_target(midi, title="Custom")
    assert custom_title == "Custom"
    assert custom_paths.work_dir == target.resolve()

    xml_paths, xml_title = Xml2LyPaths.from_target(musicxml)
    assert xml_title == "白桦林 (YouTube -x)"
    assert xml_paths.work_dir == target.resolve()
    assert xml_paths.piece_dir == piece.resolve()
    assert xml_paths.source_musicxml == musicxml.resolve()
    assert xml_paths.output_path == target.resolve() / "白桦林 (YouTube -x).ly"

    xml_custom, xml_custom_title = Xml2LyPaths.from_target(musicxml, title="Custom")
    assert xml_custom_title == "Custom"
    assert xml_custom.work_dir == target.resolve()
    assert xml_custom.output_path == target.resolve() / "Custom.ly"

    ly_paths = resolve_ly(midi)
    assert ly_paths.work_dir == target.resolve()
    assert ly_paths.piece_dir == piece.resolve()
    assert ly_paths.title == "白桦林 (YouTube -x)"
    assert ly_paths.midi_path == midi.resolve()
    assert ly_paths.ly_path == ly.resolve()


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


def test_legacy_midi2ly_report_target_dir_still_reused(tmp_path, monkeypatch):
    from sheet2xml.models import Sheet2XmlPaths

    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Legacy"
    target = piece / "Legacy (Old Target)"
    target.mkdir(parents=True)
    (target / "midi2ly.report.json").write_text("{}", encoding="utf-8")
    midi = target / "transcribed.mid"
    midi.write_bytes(b"midi")
    musicxml = target / "structured.musicxml"
    musicxml.write_text("<score-partwise/>", encoding="utf-8")
    image = target / "page.png"
    image.write_bytes(b"image")

    midi_paths, midi_title = MidiPaths.from_target(midi)
    assert midi_title == "Legacy (Old Target)"
    assert midi_paths.work_dir == target.resolve()
    assert midi_paths.piece_dir == piece.resolve()

    xml_paths, xml_title = Xml2LyPaths.from_target(musicxml)
    assert xml_title == "Legacy (Old Target)"
    assert xml_paths.work_dir == target.resolve()
    assert xml_paths.output_path == target.resolve() / "Legacy (Old Target).ly"

    sheet_paths, sheet_title = Sheet2XmlPaths.from_target(image)
    assert sheet_title == "Legacy (Old Target)"
    assert sheet_paths.work_dir == target.resolve()
    assert sheet_paths.piece_dir == piece.resolve()
