"""Performance engine: turns the written score into a human-sounding performance
(events with onset, duration and velocity), following the pilot's model:

  * phrase-level tempo and dynamic arcs, with small breaths at phrase ends
  * a ritardando into the final bar and a broader slowing in the bar before it
  * repeated passages played slightly softer and a touch faster
  * per-beat pulse shaping and a metric strength hierarchy for each hand
  * independent hand timing, rhythmic-role emphasis, articulation, micro-noise

Notes are never changed; only when and how hard they are struck.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction

import mido
import numpy as np

from ly2music.score import Score

PULSE = {
    2: [1.024, 0.976], 3: [1.024, 0.981, 0.995], 4: [1.024, 0.981, 1.005, 0.990],
    6: [1.024, 0.981, 0.995, 1.012, 0.981, 0.995],
}
MELODY_HIERARCHY = {2: [3, -2], 3: [3, -2, -1], 4: [3, -1, 0, -2], 6: [3, -2, -1, 1, -2, -1]}
ACCOMPANIMENT_HIERARCHY = {2: [2, -1], 3: [2, -1, -2], 4: [2, -1, 0, -2], 6: [2, -1, -1, 1, -1, -1]}
BREATH = [0.018, 0.045, 0.012]
PRE_FINAL = [0.025, 0.075, 0.13]
VELOCITY_ARC = [2.0, 3.0, -1.0, -6.0]
TEMPO_ARC = (1.02, 0.955)


@dataclass
class Profile:
    seed: int = 1847
    phrase_bars: int = 4
    lead_in: float = 0.38
    accompaniment_offset: float = -16.0
    hand_delay: tuple = ((0.006, 0.006), (-0.003, 0.005))
    velocity_noise: float = 1.6
    articulation_noise: float = 0.014
    beat_noise: float = 0.006
    bar_tempo_noise: float = 0.65
    repeat_velocity: tuple = (-3.0, -2.0)
    repeat_tempo: float = 1.012
    final_tempo: float = 0.92
    final_velocity: float = -13.0
    fermata: float = 1.5


@dataclass
class Event:
    onset: float
    midi: int
    duration: float
    velocity: float
    hand: int


def _resample(points: list[float], n: int) -> np.ndarray:
    if n == len(points):
        return np.array(points, dtype=float)
    if n == 1:
        return np.array([sum(points) / len(points)])
    return np.interp(np.linspace(0, len(points) - 1, n), np.arange(len(points)), points)


def _table(table: dict, n: int, fallback: list[int]) -> list[int]:
    return table.get(n) or [fallback[i % len(fallback)] for i in range(n)]


def _pulse(n: int) -> list[float]:
    if n in PULSE:
        return PULSE[n]
    base = [1.024 if i % 2 == 0 else 0.988 for i in range(n)]
    mean = sum(base) / n
    return [b / mean for b in base]


def phrases(score: Score, phrase_bars: int) -> list[tuple[int, int]]:
    """(position, length) of the phrase each performed bar belongs to. A phrase ends
    at an alternative ending, at the pickup bar that opens a piece, or every
    `phrase_bars` bars, whichever comes first."""
    seq = score.sequence
    first_partial = len(score.bars) > 1 and score.bars[0] < score.bars[1]
    is_end = [
        k == len(seq) - 1
        or (score.ending_by_bar and score.ending_by_bar[bar])
        or (k == 0 and first_partial)
        for k, (bar, _) in enumerate(seq)
    ]
    out: list[tuple[int, int]] = []
    start = 0
    while start < len(seq):
        end = start
        while not is_end[end] and end - start + 1 < phrase_bars and end + 1 < len(seq):
            end += 1
        out.extend((k - start, end - start + 1) for k in range(start, end + 1))
        start = end + 1
    return out


def perform(score: Score, profile: Profile | None = None) -> tuple[list[Event], float]:
    profile = profile or Profile()
    rng = np.random.default_rng(profile.seed)
    by_bar: dict[int, list] = defaultdict(list)
    for note in score.notes:
        by_bar[note.bar].append(note)
    phrase_of = phrases(score, profile.phrase_bars)
    starts = score.bar_starts
    events: list[Event] = []
    clock = profile.lead_in
    last = len(score.sequence) - 1

    for k, (bar, repeat) in enumerate(score.sequence):
        bar_length = float(score.bars[bar])
        slot = 0.5 if (bar_length * 2).is_integer() and not bar_length.is_integer() else 1.0
        n = max(1, round(bar_length / slot))
        final, pre_final = k == last, k == last - 1
        pos, plen = phrase_of[k]
        frac = pos / (plen - 1) if plen > 1 else 1.0

        bpm = (score.tempo_by_bar[bar] or score.base_bpm) * (
            TEMPO_ARC[0] + (TEMPO_ARC[1] - TEMPO_ARC[0]) * frac
        )
        velocity = score.velocity_at(starts[bar]) + float(
            np.interp(frac, np.linspace(0, 1, len(VELOCITY_ARC)), VELOCITY_ARC)
        )
        if repeat > 0:
            second = score.volta_by_bar and score.volta_by_bar[bar] >= 2
            velocity += profile.repeat_velocity[1 if second else 0]
            bpm *= profile.repeat_tempo
        if final:
            bpm *= profile.final_tempo
            velocity += profile.final_velocity
        bpm += rng.normal(0, profile.bar_tempo_noise)

        beat = 60 / bpm * slot
        pulse = np.array(_pulse(n), dtype=float)
        if not final and pos == plen - 1:
            pulse = pulse * (1 + _resample(BREATH, n))
        if pre_final:
            pulse = pulse * (1 + _resample(PRE_FINAL, n))
        if final:
            pulse = pulse * np.array([1.09 + 0.11 * i / max(1, n - 1) for i in range(n)])
        durations = pulse * beat * rng.normal(1, profile.beat_noise, n)
        beat_starts = np.r_[0, np.cumsum(durations)]
        bar_time = float(beat_starts[-1])

        def time_at(x: float, b=int(0)) -> float:
            b = min(max(int(x / slot), 0), n - 1)
            local = x / slot - b
            if b == n - 1 and local >= 1:
                return bar_time + (local - 1) * durations[-1]
            return float(beat_starts[b] + local * durations[b])

        melody: dict[int, list] = defaultdict(list)
        for note in by_bar[bar]:
            if note.hand == 0:
                melody[min(max(int(float(note.x) / slot), 0), n - 1)].append(note)
        emphasis: dict[int, dict[int, float]] = {}
        for b, group in melody.items():
            group.sort(key=lambda note: float(note.x))
            if len(group) >= 3:
                values = [2.0 - i for i in range(len(group))]
            elif len(group) == 2 and abs(float(group[1].x) / slot - b - 0.75) < 1e-3:
                values = [1.0, -5.0]
            elif len(group) == 2:
                values = [0.0, -2.0]
            else:
                values = [0.0]
            emphasis[b] = {id(note): v for note, v in zip(group, values)}

        melody_hierarchy = _table(MELODY_HIERARCHY, n, [3, -1, 0, -1])
        accompaniment_hierarchy = _table(ACCOMPANIMENT_HIERARCHY, n, [2, -1, 0, -1])
        for note in by_bar[bar]:
            x = float(note.x)
            b = min(max(int(x / slot), 0), n - 1)
            hand = note.hand
            onset = clock + time_at(x) + rng.normal(*profile.hand_delay[hand])
            end = clock + time_at(x + float(note.length))

            strength = velocity + rng.normal(0, profile.velocity_noise)
            strength += (accompaniment_hierarchy if hand else melody_hierarchy)[b]
            if hand:
                strength += profile.accompaniment_offset
            else:
                strength += emphasis[b].get(id(note), 0.0)
            strength += 6 * ("accent" in note.arts) + 9 * ("marcato" in note.arts) + 2 * ("espressivo" in note.arts)

            beats = float(note.length)
            if hand == 0:
                articulation = 0.93
                if beats <= 0.25:
                    articulation = 0.87
                if beats >= 2:
                    articulation = 0.975
                if note.slur and not note.slur_end:
                    articulation = 1.06
            else:
                articulation = 0.99 if beats >= 2 else 0.78
                if note.slur or note.tied:
                    articulation = 0.91
            if "staccato" in note.arts:
                articulation = 0.55
            if "tenuto" in note.arts:
                articulation = max(articulation, 0.98)
            articulation *= rng.normal(1, profile.articulation_noise)
            duration = (end - onset) * articulation
            if "fermata" in note.arts:
                duration *= profile.fermata
            events.append(Event(onset, note.pitch, duration, float(np.clip(strength, 30, 85)), hand))

        clock += bar_time
    return events, clock


def write_expressive_midi(events: list[Event], path, ppq: int = 1000) -> None:
    """Expressive performance as MIDI: 1 tick = 1 ms (60 bpm), one track per hand."""
    mid = mido.MidiFile(ticks_per_beat=ppq)
    for hand, name in ((0, "melody"), (1, "accompaniment")):
        track = mido.MidiTrack()
        track.name = name
        track.append(mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(60), time=0))
        pending: list[tuple[int, int, mido.Message]] = []
        for event in sorted((e for e in events if e.hand == hand), key=lambda e: e.onset):
            start = int(round(event.onset * ppq))
            end = max(start + 1, int(round((event.onset + event.duration) * ppq)))
            velocity = int(np.clip(round(event.velocity), 1, 127))
            pending.append((start, 0, mido.Message("note_on", note=event.midi, velocity=velocity, channel=hand)))
            pending.append((end, 1, mido.Message("note_off", note=event.midi, velocity=0, channel=hand)))
        previous = 0
        for tick, _, msg in sorted(pending, key=lambda p: (p[0], p[1])):
            track.append(msg.copy(time=tick - previous))
            previous = tick
        track.append(mido.MetaMessage("end_of_track", time=0))
        mid.tracks.append(track)
    mid.save(str(path))
