from pathlib import Path
import music21
import pytest

from midi2ly.cli import build_parser, main
from midi2ly.models import MidiPaths
from midi2ly.pipeline import run_pipeline
from midi2ly.structure import StructureResult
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


def _mock_structure_factory(calls: list | None = None):
    def mock_midi_to_musicxml(midi_path, musicxml_path, *, mscore_bin=None, timeout=120.0):
        if calls is not None:
            calls.append(Path(midi_path).name)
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


def test_cli_parser_custom_options():
    parser = build_parser()
    args = parser.parse_args([
        "path/to/dir",
        "--title", "Custom Title",
        "--chunk-seconds", "15",
        "--steps", "musicxml",
        "--resume",
    ])
    assert args.target == "path/to/dir"
    assert args.title == "Custom Title"
    assert args.chunk_seconds == 15.0
    assert args.steps == {"musicxml"}
    assert args.resume is True


def test_cli_parser_rejects_unknown_steps():
    parser = build_parser()
    with pytest.raises(SystemExit):
        parser.parse_args(["Foo Bar", "--steps", "extract,transcribe"])


def test_run_pipeline_end_to_end(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    work_dir = tmp_path / "output" / "Moonlight"
    work_dir.mkdir(parents=True)
    (work_dir / "Moonlight.mid").write_text("fake midi")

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


def test_run_pipeline_copies_external_midi_into_work_dir(tmp_path, monkeypatch):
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

    work_dir = (tmp_path / "output" / "My Song").resolve()
    assert (work_dir / "My Song.mid").exists()
    assert (work_dir / "My Song.mid").read_text() == "fake midi"
    assert (work_dir / "structured.musicxml").exists()
    assert (work_dir / "My Song.ly").exists()


def test_run_pipeline_resume_skips_existing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    work_dir = tmp_path / "output" / "ResumeTest"
    work_dir.mkdir(parents=True)
    (work_dir / "ResumeTest.mid").write_text("fake midi")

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
    work_dir = tmp_path / "output" / "Empty"
    work_dir.mkdir(parents=True)

    paths, title = MidiPaths.from_target("Empty")
    config = Config.load()

    with pytest.raises(FileNotFoundError, match="No MIDI file found"):
        run_pipeline(paths, config, title=title)


def test_main_cli(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    work_dir = tmp_path / "output" / "CliSong"
    work_dir.mkdir(parents=True)
    (work_dir / "CliSong.mid").write_text("fake midi")

    monkeypatch.setattr(
        "midi2ly.pipeline.midi_to_musicxml", _mock_structure_factory()
    )
    monkeypatch.setattr("midi2ly.pipeline.translate_all_chunks", _mock_translate_all_chunks)

    exit_code = main(["CliSong"])
    assert exit_code == 0
    assert (work_dir / "CliSong.ly").exists()
