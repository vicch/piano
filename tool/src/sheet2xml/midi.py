"""Derive a plain quantized two-track MIDI from merged recognized MusicXML.

RH/LH become the two tracks (channels 0/1), tempo and time signature come
from the score, no humanize and no auto-pedal are applied, repeats are not
unrolled, and ties are merged into single sounding notes.
"""

from __future__ import annotations

from pathlib import Path

import mido

from pianocore.converter import MusicXMLParser
from pianocore.musicxml import load_grand_staff

TICKS_PER_BEAT = 480
DEFAULT_VELOCITY = 80


def _tie_type(element) -> str | None:
    tie = getattr(element, "tie", None)
    if tie is None:
        return None
    value = getattr(tie, "type", None)
    return value if isinstance(value, str) else None


def _part_events(part) -> tuple[list[dict], int]:
    raw: list[tuple[int, int, int, str | None]] = []
    for element in part.flatten().notes:
        start = int(round(float(element.offset) * TICKS_PER_BEAT))
        duration = float(element.duration.quarterLength)
        end = int(round((float(element.offset) + duration) * TICKS_PER_BEAT))
        if end <= start:
            continue
        tie = _tie_type(element)
        if getattr(element, "isChord", False):
            for chord_note in element.notes:
                raw.append((chord_note.pitch.midi, start, end, tie))
        elif getattr(element, "pitch", None) is not None:
            raw.append((element.pitch.midi, start, end, tie))

    raw.sort(key=lambda item: (item[1], item[0]))
    sounding: list[dict] = []
    active: dict[int, int] = {}
    for midi_pitch, start, end, tie in raw:
        if tie in ("stop", "continue") and midi_pitch in active:
            index = active[midi_pitch]
            if end > sounding[index]["end"]:
                sounding[index]["end"] = end
            if tie == "stop":
                active.pop(midi_pitch, None)
            continue
        index = len(sounding)
        sounding.append(
            {
                "midi": midi_pitch,
                "start": start,
                "end": end,
                "velocity": DEFAULT_VELOCITY,
            }
        )
        if tie in ("start", "continue"):
            active[midi_pitch] = index
    return sounding, len(raw)


def _write_track(mid, name: str, channel: int, events: list[dict], *, meta: bool, tempo_bpm: float, time_signature: tuple[int, int]) -> None:
    track = mido.MidiTrack()
    mid.tracks.append(track)
    track.append(mido.MetaMessage("track_name", name=name, time=0))
    if meta:
        track.append(
            mido.MetaMessage(
                "set_tempo", tempo=mido.bpm2tempo(tempo_bpm), time=0
            )
        )
        track.append(
            mido.MetaMessage(
                "time_signature",
                numerator=int(time_signature[0]),
                denominator=int(time_signature[1]),
                time=0,
            )
        )
    track.append(
        mido.Message("program_change", channel=channel, program=0, time=0)
    )
    messages: list[tuple[int, int, str, dict]] = []
    for event in events:
        messages.append((event["start"], 1, "note_on", event))
        messages.append((event["end"], 0, "note_off", event))
    messages.sort(key=lambda item: (item[0], item[1], item[3]["midi"]))
    last_tick = 0
    for tick, _order, kind, event in messages:
        delta = max(0, tick - last_tick)
        last_tick = tick
        if kind == "note_on":
            track.append(
                mido.Message(
                    "note_on",
                    channel=channel,
                    note=event["midi"],
                    velocity=event["velocity"],
                    time=delta,
                )
            )
        else:
            track.append(
                mido.Message(
                    "note_off",
                    channel=channel,
                    note=event["midi"],
                    velocity=0,
                    time=delta,
                )
            )
    track.append(mido.MetaMessage("end_of_track", time=0))


def derive_midi_from_musicxml(
    musicxml_path: Path,
    out_midi_path: Path,
) -> dict:
    """Write a plain two-track MIDI for the merged MusicXML and return stats."""
    musicxml_path = Path(musicxml_path)
    out_midi_path = Path(out_midi_path)
    score_ir = MusicXMLParser.parse_file(musicxml_path)
    treble, bass, _ = load_grand_staff(musicxml_path)

    rh_events, rh_raw = _part_events(treble)
    lh_events, lh_raw = _part_events(bass)

    tempo_bpm = float(score_ir.tempo)
    time_signature = (
        int(score_ir.time_signature.beats),
        int(score_ir.time_signature.beat_type),
    )
    mid = mido.MidiFile(type=1, ticks_per_beat=TICKS_PER_BEAT)
    _write_track(
        mid,
        "RH",
        0,
        rh_events,
        meta=True,
        tempo_bpm=tempo_bpm,
        time_signature=time_signature,
    )
    _write_track(
        mid,
        "LH",
        1,
        lh_events,
        meta=False,
        tempo_bpm=tempo_bpm,
        time_signature=time_signature,
    )
    out_midi_path.parent.mkdir(parents=True, exist_ok=True)
    mid.save(str(out_midi_path))

    return {
        "derived": True,
        "source_musicxml": str(musicxml_path.resolve()),
        "source_musicxml_sha256": None,
        "rh_notes": len(rh_events),
        "lh_notes": len(lh_events),
        "total_notes": len(rh_events) + len(lh_events),
        "raw_note_events": rh_raw + lh_raw,
        "ties_merged": max(0, (rh_raw + lh_raw) - (len(rh_events) + len(lh_events))),
        "tempo_bpm": tempo_bpm,
        "time_signature": f"{time_signature[0]}/{time_signature[1]}",
        "ticks_per_beat": TICKS_PER_BEAT,
        "tracks": ["RH", "LH"],
        "repeats_unrolled": False,
        "humanized": False,
        "auto_pedal": False,
    }
