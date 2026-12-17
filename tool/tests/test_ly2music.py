from fractions import Fraction

import mido
import pytest

from ly2music.lilypond import read_lilypond, tokenize, unfold_repeats
from ly2music.models import find_files
from ly2music.paths import PiecePaths, resolve_target
from ly2music.performance import Profile, perform
from ly2music.score import build_score

MINUET = r'''
\version "2.24.3"
#(define title      "Minuet in G")
#(define source     "A First Book of Classical Music")

\score {
  \new PianoStaff <<
    \chords { s4 | a2.:m | }
    \new Staff {
      \language "english" \clef treble \key g \major \time 3/4
      \tempo "Andantino"
      \partial 4 b'8.[ c''16] |
      \repeat volta 2 {
        d''8.[ cs''16] d''2 | b'4 a'!8[ g'8] r4 |
      } \alternative {
        { d'4 r4 b'8.[ c''16] | }
        { \partial 2 g'4 r4 | \bar "|." }
      }
    }
    \new Dynamics { s4\mp }
    \new Staff {
      \clef bass \key g \major \time 3/4
      r4 |
      \repeat volta 2 { g,4 b,4 d4 | g4 f!4 e4~ | }
      \alternative { { d4 d'4 r4 | } { g,4( g8) r8 | } }
    }
  >>
  \layout {}
  \midi {}
}
'''


def _write(tmp_path, text, name="song.ly"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_tokenizer_skips_comments_strings_and_scheme():
    tokens = tokenize('%{ a %} c4-"x" % c')
    assert tokens == [('word', 'c4'), ('punct', '-'), ('str', '"x"')]


def test_scanner_reads_structure(tmp_path):
    ly = read_lilypond(_write(tmp_path, MINUET))
    assert ly.title == "Minuet in G"
    assert ly.staves == 2
    bars = ly.bars
    assert [float(b.length) for b in bars] == [1, 3, 3, 3, 2]
    assert [b.tag for b in bars] == [
        ("plain", 0, 0), ("body", 1, 0), ("body", 1, 0), ("alt", 1, 1), ("alt", 1, 2),
    ]
    assert float(ly.total_beats) == 12
    assert unfold_repeats(bars) == [(0, 0), (1, 0), (2, 0), (3, 0), (1, 1), (2, 1), (4, 1)]
    treble = [e for e in ly.events if e.staff == 0]
    assert [(float(e.onset), e.pitches, float(e.dur)) for e in treble[:3]] == [
        (0, (71,), 0.75), (0.75, (72,), 0.25), (1, (74,), 0.75),
    ]
    assert any(e.tie for e in ly.events if e.staff == 1)
    slur = [e for e in ly.events if e.staff == 1 and e.slur]
    assert {e.pitches for e in slur} == {(43,), (55,)}
    assert ly.dynamics == [(Fraction(0), "mark", 62)]
    assert ly.tempo_marks == [(Fraction(0), None, '"Andantino"')]


def test_scanner_handles_variables_tuplets_grace_and_hairpins(tmp_path):
    text = r'''
Riff = { c8 g'8 c'8 }
\score { \new PianoStaff <<
  \new Dynamics { s1\p s2\< s2\! }
  \new Staff { \time 4/4 Riff \times 2/3 { c8 d e } \grace d16 e4 r2 | }
>> }
'''
    ly = read_lilypond(_write(tmp_path, text))
    assert [float(b.length) for b in ly.bars] == [4]
    onsets = sorted(float(e.onset) for e in ly.events if e.staff == 0)
    assert onsets[:3] == [0, 0.5, 1]
    assert float(ly.events[-1].onset) == 3.5


def _minuet_midi(tmp_path):
    """MIDI export of the MINUET fixture: pickup, body, first and second ending."""
    ly_path = _write(tmp_path, MINUET)
    mid = mido.MidiFile(ticks_per_beat=384)
    for notes in (
        [(0, 71, 288), (288, 72, 96), (384, 74, 288), (672, 73, 96), (768, 74, 1152), (2688, 62, 1152), (3840, 67, 768)],
        [(384, 43, 1152), (1536, 55, 768), (2304, 52, 1152), (3840, 43, 768)],
    ):
        track = mido.MidiTrack()
        pending = []
        for start, pitch, length in notes:
            pending.append((start, 0, mido.Message("note_on", note=pitch, velocity=90)))
            pending.append((start + length, 1, mido.Message("note_off", note=pitch, velocity=0)))
        previous = 0
        for tick, _, msg in sorted(pending, key=lambda item: (item[0], item[1])):
            track.append(msg.copy(time=tick - previous))
            previous = tick
        mid.tracks.append(track)
    midi_path = tmp_path / "song.mid"
    mid.save(str(midi_path))
    return ly_path, midi_path


def test_build_score_aligns_midi_with_lilypond(tmp_path):
    from ly2music.midi import read_midi

    ly_path, midi_path = _minuet_midi(tmp_path)
    score = build_score(read_midi(midi_path), read_lilypond(ly_path))
    assert score.warnings == []
    assert len(score.sequence) == 7
    assert score.base_bpm == 92
    assert [n.hand for n in score.notes if n.pitch == 71] == [0]
    assert {n.hand for n in score.notes if n.pitch == 43} == {1}
    events, duration = perform(score, Profile())
    assert duration > 5
    assert perform(score, Profile())[0] == events
    assert perform(score, Profile(seed=7))[0] != events


def test_perform_unfolds_repeats(tmp_path):
    from ly2music.midi import read_midi

    ly_path, midi_path = _minuet_midi(tmp_path)
    score = build_score(read_midi(midi_path), read_lilypond(ly_path))
    events, _ = perform(score, Profile())
    # d'' sounds in both body bars, so four times over the two passes;
    # each ending is played once
    assert sorted(e.midi for e in events).count(74) == 4
    assert sorted(e.midi for e in events).count(62) == 1
    assert sorted(e.midi for e in events).count(67) == 1
    velocities = [e.velocity for e in events if e.midi == 74]
    assert velocities[1] < velocities[0]


def test_resolve_target_directory_and_name(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "Minuet in G"
    piece.mkdir(parents=True)
    (piece / "Minuet in G (Book).mid").write_text("")
    (piece / "Minuet in G (Book).ly").write_text("")
    (piece / "notes.txt").write_text("")

    assert [p.name for p in find_files(piece, {".mid", ".midi"})] == ["Minuet in G (Book).mid"]
    paths = resolve_target("sheet/Minuet in G")
    assert isinstance(paths, PiecePaths)
    assert paths.piece_dir == piece.resolve()
    assert paths.title == "Minuet in G (Book)"
    assert paths.ly_path.name == "Minuet in G (Book).ly"
    assert paths.work_dir == (piece / "Minuet in G (Book)").resolve()
    assert paths.mp3_path == paths.work_dir / "Minuet in G (Book).mp3"
    assert paths.artifacts.keys() == {"perform", "render", "encode"}
    assert resolve_target("Minuet in G").ly_path == paths.ly_path
    assert resolve_target("Minuet in G", title="Dance").mp3_path.name == "Dance.mp3"
    assert resolve_target(piece / "Minuet in G (Book).mid").title == "Minuet in G (Book)"
    assert resolve_target(piece / "Minuet in G (Book).ly").midi_path.name == "Minuet in G (Book).mid"


def test_resolve_target_selects_multiple_inputs(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    piece = tmp_path / "sheet" / "sample"
    piece.mkdir(parents=True)
    (piece / "v1.mid").write_text("")
    (piece / "v1.ly").write_text("")
    (piece / "v2.mid").write_text("")
    (piece / "v2.ly").write_text("")

    with pytest.raises(ValueError, match="Multiple targets found"):
        resolve_target("sample")
    chosen = resolve_target("sample", select="v2")
    assert chosen.midi_path.name == "v2.mid"
    assert chosen.ly_path.name == "v2.ly"
    assert chosen.work_dir.name == "v2"
    assert not (piece / "v2").exists()


def test_resolve_target_errors(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="not found"):
        resolve_target("Nowhere")
    empty = tmp_path / "sheet" / "Empty"
    empty.mkdir(parents=True)
    with pytest.raises(ValueError, match="No MIDI file"):
        resolve_target("Empty")
    (empty / "a.mid").write_text("")
    (empty / "b.mid").write_text("")
    with pytest.raises(ValueError, match="Multiple targets found"):
        resolve_target("Empty")

