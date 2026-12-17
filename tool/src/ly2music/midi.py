"""MIDI reading with mido: the authoritative source of pitches and rhythms."""
from __future__ import annotations

from dataclasses import dataclass, field

import mido


@dataclass
class Note:
    start: int
    end: int
    pitch: int
    velocity: int


@dataclass
class Track:
    index: int
    name: str
    notes: list[Note] = field(default_factory=list)


@dataclass
class MidiData:
    ppq: int
    tracks: list[Track]            # note-bearing tracks, in file order
    tempos: list[tuple[int, float]]
    time_signatures: list[tuple[int, int, int]]
    end_tick: int


def read_midi(path) -> MidiData:
    midi = mido.MidiFile(str(path))
    tracks: list[Track] = []
    tempos: list[tuple[int, float]] = []
    signatures: list[tuple[int, int, int]] = []
    end_tick = 0
    for index, track in enumerate(midi.tracks):
        tick = 0
        active: dict[tuple[int, int], list[int]] = {}
        data = Track(index=index, name=track.name or "")
        for msg in track:
            tick += msg.time
            if msg.type == "set_tempo":
                tempos.append((tick, mido.tempo2bpm(msg.tempo)))
            elif msg.type == "time_signature":
                signatures.append((tick, msg.numerator, msg.denominator))
            elif msg.type == "note_on" and msg.velocity > 0:
                active.setdefault((msg.channel, msg.note), []).append(tick)
            elif msg.type in ("note_off", "note_on"):
                starts = active.get((msg.channel, msg.note))
                if starts:
                    data.notes.append(Note(starts.pop(), tick, msg.note, msg.velocity))
        end_tick = max(end_tick, tick)
        data.notes.sort(key=lambda n: (n.start, n.pitch))
        if data.notes:
            tracks.append(data)
    tempos.sort()
    signatures.sort()
    return MidiData(midi.ticks_per_beat, tracks, tempos, signatures, end_tick)
