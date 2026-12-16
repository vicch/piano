"""Unified score: MIDI notes positioned on the LilyPond bar grid, with the notation's
repeat structure, tempo, dynamics and note flags attached."""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass, field
from fractions import Fraction

from ly2music.lilypond import Bar, LilyScore, unfold_repeats, tempo_from_word
from ly2music.midi import MidiData

ZERO = Fraction(0)
DEFAULT_BPM = 92.0
DEFAULT_VELOCITY = 62.0
LILYPOND_DEFAULT_BPM = 60.0   # LilyPond's MIDI export tempo when no metronome mark exists
HAIRPIN_STEP = 14.0


@dataclass
class PNote:
    bar: int
    x: Fraction          # beats from the start of its bar
    length: Fraction     # beats
    pitch: int
    hand: int            # 0 = melody, 1 = accompaniment
    slur: bool = False
    slur_end: bool = False
    tied: bool = False
    arts: tuple[str, ...] = ()


@dataclass
class Score:
    title: str
    bars: list[Fraction]
    sequence: list[tuple[int, int]]
    notes: list[PNote]
    base_bpm: float
    tempo_by_bar: list[float | None]
    dynamic_points: list[tuple[Fraction, float]]
    volta_by_bar: list[int] = field(default_factory=list)
    ending_by_bar: list[bool] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def bar_starts(self) -> list[Fraction]:
        starts, pos = [], ZERO
        for length in self.bars:
            starts.append(pos)
            pos += length
        return starts

    def velocity_at(self, pos: Fraction) -> float:
        pts = self.dynamic_points
        if not pts:
            return DEFAULT_VELOCITY
        k = bisect_right([p for p, _ in pts], pos) - 1
        return pts[max(0, k)][1]


def build_score(midi: MidiData, ly: LilyScore | None, *, tempo_override: float | None = None) -> Score:
    warnings: list[str] = []
    ppq = midi.ppq
    total = Fraction(midi.end_tick, ppq)
    ly_bars = ly.bars if ly is not None else []
    usable = (
        ly is not None
        and len(ly_bars) > 0
        and abs(sum((b.length for b in ly_bars), ZERO) - total)
        < max(Fraction(1, 4), total / 40)
        and len(ly.staff_bars) == len(midi.tracks)
    )
    if ly is not None and not usable:
        warnings.append(
            "LilyPond score does not line up with the MIDI; playing the MIDI as written "
            "(no repeat unfolding, no notation marks)."
        )
    if usable:
        lengths = [b.length for b in ly_bars]
        sequence = unfold_repeats(ly_bars)
    else:
        lengths = _midi_bars(midi, total)
        sequence = [(i, 0) for i in range(len(lengths))]
        ly = None
    starts = _starts(lengths)

    notes: list[PNote] = []
    hands = _hands(midi)
    flags = _ly_index(ly) if ly is not None else {}
    for staff, (track, hand) in enumerate(zip(midi.tracks, hands)):
        for note in track.notes:
            start = Fraction(note.start, ppq)
            end = Fraction(note.end, ppq)
            bar = min(bisect_right(starts, start) - 1, len(starts) - 1)
            single = hand
            if single is None:   # single track: every note but the top one is accompaniment
                same = [n for n in track.notes if n.start == note.start]
                single = 0 if len(same) == 1 or note.pitch == max(n.pitch for n in same) else 1
            pnote = PNote(bar, start - starts[bar], end - start, note.pitch, single)
            ev = _match(flags, (staff, start), note.pitch)
            if ev is not None:
                pnote.slur = ev.slur > 0
                pnote.slur_end = ev.slur_end
                pnote.tied = ev.tie or ev.tied_from
                pnote.arts = ev.arts
            notes.append(pnote)

    title = (ly.title if ly is not None else "") or (midi.tracks[0].name if midi.tracks else "")
    base, tempo_by_bar = _tempo(midi, ly, lengths, starts)
    if tempo_override is not None and base:
        ratio = tempo_override / base
        base = tempo_override
        tempo_by_bar = [None if b is None else b * ratio for b in tempo_by_bar]
    return Score(
        title=title.strip(),
        bars=lengths,
        sequence=sequence,
        notes=notes,
        base_bpm=base,
        tempo_by_bar=tempo_by_bar,
        dynamic_points=_dynamics(ly, total) if ly is not None else [],
        volta_by_bar=[b.volta if b.kind in ("body", "alt") else 0 for b in ly_bars] if usable else [],
        ending_by_bar=[b.kind == "alt" for b in ly_bars] if usable else [],
        warnings=warnings,
    )


def _starts(lengths: list[Fraction]) -> list[Fraction]:
    starts, pos = [], ZERO
    for length in lengths:
        starts.append(pos)
        pos += length
    return starts


def _hands(midi: MidiData):
    """Track -> hand. With several staves the lowest on average is the accompaniment."""
    n = len(midi.tracks)
    if n <= 1:
        return [None] * n
    means = [
        sum(note.pitch for note in t.notes) / len(t.notes)
        for t in midi.tracks
    ]
    low = means.index(min(means))
    return [1 if i == low else 0 for i in range(n)]


def _midi_bars(midi: MidiData, total: Fraction) -> list[Fraction]:
    """Bar grid from the MIDI's time signatures alone (pickup length inferred)."""
    sigs = midi.time_signatures or [(0, 4, 4)]
    lengths: list[Fraction] = []
    onsets = [Fraction(n.start, midi.ppq) for t in midi.tracks for n in t.notes]
    for k, (tick, num, den) in enumerate(sigs):
        bar = Fraction(4 * num, den)
        seg_start = Fraction(tick, midi.ppq)
        seg_end = Fraction(sigs[k + 1][0], midi.ppq) if k + 1 < len(sigs) else total
        offset = seg_start + bar - _pickup(onsets, seg_start, bar) if k == 0 else seg_start
        while offset < seg_end:
            lengths.append(min(bar, seg_end - offset))
            offset += bar
    return lengths or [total]


def _pickup(onsets: list[Fraction], start: Fraction, bar: Fraction) -> Fraction:
    """Pickup length that best puts the note onsets on whole beats / downbeats."""
    best, best_score = ZERO, -1.0
    p = ZERO
    while p < bar:
        score = 0.0
        for onset in onsets:
            q = (onset - (start + bar - p)) % bar
            score += 3.0 if q == 0 else 1.0 if q.denominator == 1 else 0.0
        if score > best_score + 1e-9:
            best, best_score = p, score
        p += Fraction(1, 2)
    return best


def _ly_index(ly: LilyScore) -> dict[tuple[int, Fraction], list]:
    index: dict[tuple[int, Fraction], list] = {}
    for ev in ly.events:
        if ev.dur > ZERO or ev.tie:
            index.setdefault((ev.staff, ev.onset), []).append(ev)
    return index


def _match(index: dict, key, pitch: int):
    events = index.get(key)
    if not events:
        return None
    for ev in events:
        if pitch in ev.pitches:
            return ev
    return None


def _tempo(midi: MidiData, ly: LilyScore | None, lengths, starts):
    marks = ly.tempo_marks if ly is not None else []
    bpm_marks = [bpm for _, bpm, _ in marks if bpm is not None]
    base = bpm_marks[0] if bpm_marks else None
    if base is None and marks:
        base = next((b for b in (tempo_from_word(t) for _, _, t in marks) if b), None)
    if base is None and midi.tempos and abs(midi.tempos[0][1] - LILYPOND_DEFAULT_BPM) > 0.5:
        base = midi.tempos[0][1]
    if base is None:
        base = DEFAULT_BPM
    tempo_by_bar: list[float | None] = []
    pos = ZERO
    for length in lengths:
        current = None
        for mpos, bpm, _ in marks:
            if mpos <= pos and bpm is not None:
                current = bpm
        tempo_by_bar.append(current)
        pos += length
    return float(base), tempo_by_bar


def _dynamics(ly: LilyScore, total: Fraction) -> list[tuple[Fraction, float]]:
    """Piecewise-linear dynamic level (velocity) from marks and hairpins."""
    events = sorted(ly.dynamics, key=lambda e: e[0])
    if not events:
        return [(ZERO, DEFAULT_VELOCITY), (total, DEFAULT_VELOCITY)]
    points: list[tuple[Fraction, float]] = [(ZERO, DEFAULT_VELOCITY)]
    current = DEFAULT_VELOCITY
    hairpin: tuple[str, Fraction, float] | None = None
    for pos, kind, level in events:
        if kind == "mark" and level is not None:
            if hairpin is not None:
                points.append((hairpin[1], hairpin[2]))
            points.append((pos, level))
            current, hairpin = level, None
        elif kind in ("cresc", "decresc"):
            points.append((pos, current))
            hairpin = (kind, pos, current)
        elif kind == "end" and hairpin is not None:
            current = hairpin[2] + (HAIRPIN_STEP if hairpin[0] == "cresc" else -HAIRPIN_STEP)
            points.append((pos, current))
            hairpin = None
    points.sort(key=lambda p: p[0])
    return points
