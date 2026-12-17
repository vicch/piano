from pathlib import Path
import music21
import pytest

from midi2ly.cli import build_parser, main
from midi2ly.models import MidiPaths, find_input_midi_files
from midi2ly.pipeline import run_pipeline
from midi2ly.structure import StructureResult, _mscore_command, resolve_midi_ops_file
from music2ly.config import Config


def _create_sample_parts(note_t: str, note_b: str, measure_count: int = 4):
    p1 = music21.stream.Part(id="P1")
    p2 = music21.stream.Part(id="P2")
    for i in range(1, measure_count + 1):
        m1 = music21.stream.Measure(number=i)
        m2 = music21.stream.Measure(number=i)
        if i == 1:
            m1.append(music21.clef.TrebleClef())
            m1.append(music21.meter.TimeSignature("4/4"))
            m2.append(music21.clef.BassClef())
            m2.append(music21.meter.TimeSignature("4/4"))
        m1.append(music21.note.Note(note_t, type="whole"))
        m2.append(music21.note.Note(note_b, type="whole"))
        p1.append(m1)
        p2.append(m2)
    return p1, p2


def _mock_structure_factory(calls: list | None = None, ops_files: list | None = None):
    def mock_midi_to_musicxml(
        midi_path, musicxml_path, *, mscore_bin=None, timeout=120.0, midi_ops_file=None
    ):
        if calls is not None:
            calls.append(Path(midi_path).name)
        if ops_files is not None:
            ops_files.append(midi_ops_file)
        p1, p2 = _create_sample_parts("C5", "C3", measure_count=4)
        score = music21.stream.Score()
        score.append(p1)
        score.append(p2)
        musicxml_path.parent.mkdir(parents=True, exist_ok=True)
        score.write("musicxml", fp=str(musicxml_path))
        return StructureResult(
            musicxml_path=musicxml_path,
            measure_count=4,
            treble=p1,
            bass=p2,
        )

    return mock_midi_to_musicxml


def _mock_translate_all_chunks(chunks, config, lilypond_chunks_dir, output_path, **kwargs):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(f'% Title: {kwargs.get("title")}\n\\score {{ }}\n', encoding="utf-8")
    return output_path


def test_cli_parser_defaults():
    parser = build_parser()
    args = parser.parse_args(["Foo Bar"])
    assert args.target == "Foo Bar"
    assert args.title is None
    assert args.chunk_seconds == 20.0
    assert args.steps == {"all"}
    assert args.midi_ops is None
    assert args.midi_measures_2x_less is True


def test_cli_parser_custom_options():
    parser = build_parser()
    args = parser.parse_args([
        "path/to/dir",
        "--title", "Custom Title",
        "--chunk-seconds", "15",
        "--steps", "musicxml",
        "--resume",
        "--midi-ops", "ops.xml",
        "--no-midi-measures-2x-less",
    ])
    assert args.target == "path/to/dir"
    assert args.title == "Custom Title"
    assert args.chunk_seconds == 15.0
    assert args.steps == {"musicxml"}
    assert args.resume is True
    assert args.midi_ops == Path("ops.xml")
    assert args.midi_measures_2x_less is False


def test_cli_parser_rejects_unknown_steps():
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["Foo Bar", "--steps", "extract,transcribe"])


def test_run_pipeline_end_to_end(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "Moonlight"
    piece_dir.mkdir(parents=True)
    work_dir = piece_dir / "Moonlight"
    work_dir.mkdir(parents=True)
    (piece_dir / "Moonlight.mid").write_text("fake midi")

    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory()
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)

    paths, title = MidiPaths.from_target("Moonlight")
    config = Config.load(chunk_seconds=20.0)

    result_paths = run_pipeline(paths, config, title=title)

    assert (work_dir / "structured.musicxml").exists()
    assert (work_dir / "chunks" / "chunk_001.musicxml").exists()
    assert (work_dir / "Moonlight.ly").exists()
    assert "% Title: Moonlight" in (work_dir / "Moonlight.ly").read_text(encoding="utf-8")


def test_run_pipeline_reads_external_midi_in_place(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    midi_file = tmp_path / "downloads" / "My Song.mid"
    midi_file.parent.mkdir(parents=True)
    midi_file.write_text("fake midi")

    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory()
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)

    paths, title = MidiPaths.from_target(midi_file)
    config = Config.load()

    run_pipeline(paths, config, title=title)

    work_dir = (tmp_path / "downloads" / "My Song").resolve()
    assert midi_file.read_text() == "fake midi"
    assert not (work_dir / "My Song.mid").exists()
    assert (work_dir / "structured.musicxml").exists()
    assert (work_dir / "My Song.ly").exists()


def test_run_pipeline_resume_skips_existing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "ResumeTest"
    piece_dir.mkdir(parents=True)
    work_dir = piece_dir / "ResumeTest"
    work_dir.mkdir(parents=True)
    (piece_dir / "ResumeTest.mid").write_text("fake midi")

    structure_calls: list[str] = []
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory(structure_calls)
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)

    paths, title = MidiPaths.from_target("ResumeTest")
    config = Config.load(chunk_seconds=20.0)

    # First run creates everything
    run_pipeline(paths, config, title=title)
    assert structure_calls == ["ResumeTest.mid"]
    assert (work_dir / "ResumeTest.ly").exists()

    # Second run with --resume skips both steps (artifacts already exist)
    paths2, title2 = MidiPaths.from_target("ResumeTest")
    run_pipeline(paths2, config, title=title2, resume=True)
    assert structure_calls == ["ResumeTest.mid"]


def test_run_pipeline_no_midi_raises(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    work_dir = tmp_path / "sheet" / "Empty"
    work_dir.mkdir(parents=True)

    paths, title = MidiPaths.from_target("Empty")
    config = Config.load()

    with pytest.raises(FileNotFoundError, match="No MIDI file found"):
        run_pipeline(paths, config, title=title)


def test_main_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "CliSong"
    piece_dir.mkdir(parents=True)
    work_dir = piece_dir / "CliSong"
    work_dir.mkdir(parents=True)
    (piece_dir / "CliSong.mid").write_text("fake midi")

    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory()
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)

    exit_code = main(["CliSong"])
    assert exit_code == 0
    assert (work_dir / "CliSong.ly").exists()


def test_resolve_midi_ops_file_generated_by_default(tmp_path, monkeypatch):
    monkeypatch.setattr("midi2ly.structure._MIDI_OPS_DIR", tmp_path / "ops")
    ops = resolve_midi_ops_file()
    assert ops is not None and ops.exists()
    text = ops.read_text(encoding="utf-8")
    assert "<MeasureCount2xLess>true</MeasureCount2xLess>" in text

    assert resolve_midi_ops_file(measures_2x_less=False) is None


def test_resolve_midi_ops_file_explicit_wins(tmp_path):
    ops_file = tmp_path / "custom.xml"
    ops_file.write_text("<MidiOptions></MidiOptions>", encoding="utf-8")
    assert resolve_midi_ops_file(ops_file, measures_2x_less=False) == ops_file

    with pytest.raises(FileNotFoundError):
        resolve_midi_ops_file(tmp_path / "missing.xml")


def test_mscore_command_includes_ops_flag(tmp_path):
    midi = tmp_path / "in.mid"
    out = tmp_path / "out.musicxml"
    ops = tmp_path / "ops.xml"

    without = _mscore_command(Path("mscore"), out, midi, None)
    assert without == ["mscore", "-o", str(out), str(midi)]

    with_ops = _mscore_command(Path("mscore"), out, midi, ops)
    assert with_ops == ["mscore", "-M", str(ops), "-o", str(out), str(midi)]


def test_run_pipeline_passes_midi_ops_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece_dir = tmp_path / "sheet" / "OpsSong"
    piece_dir.mkdir(parents=True)
    work_dir = piece_dir / "OpsSong"
    work_dir.mkdir(parents=True)
    (piece_dir / "OpsSong.mid").write_text("fake midi")

    ops_files: list = []
    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml",
        _mock_structure_factory(ops_files=ops_files),
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)

    paths, title = MidiPaths.from_target("OpsSong")
    config = Config.load(chunk_seconds=20.0)
    run_pipeline(paths, config, title=title)

    assert len(ops_files) == 1
    assert ops_files[0] is not None
    assert Path(ops_files[0]).exists()

    # Disabled: no ops file is generated, MuseScore runs with defaults
    ops_files.clear()
    config_off = Config.load(chunk_seconds=20.0, midi_measures_2x_less=False)
    (work_dir / "structured.musicxml").unlink()
    run_pipeline(paths, config_off, title=title)
    assert ops_files == [None]


def test_find_input_midi_files_skips_derived_midi(tmp_path):
    work_dir = tmp_path / "My Song"
    work_dir.mkdir()
    (work_dir / "transcription.mid").write_text("input")
    (work_dir / "My Song.mid").write_text("lilypond export")

    assert find_input_midi_files(work_dir) == [work_dir / "transcription.mid"]

    # Without a real input the derived MIDI is still returned
    (work_dir / "transcription.mid").unlink()
    assert find_input_midi_files(work_dir) == [work_dir / "My Song.mid"]


def test_config_load_midi_ops_env(monkeypatch):
    monkeypatch.setenv("MSCORE_MIDI_OPS", "custom_ops.xml")
    config = Config.load()
    assert config.midi_ops_file == Path("custom_ops.xml")
    assert config.midi_measures_2x_less is True

    monkeypatch.setenv("MSCORE_MIDI_OPS", "")
    config = Config.load(midi_measures_2x_less=False)
    assert config.midi_ops_file is None
    assert config.midi_measures_2x_less is False



