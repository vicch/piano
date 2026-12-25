from __future__ import annotations

from pathlib import Path

import mido

TPB = 480
TEMPO_120 = 500000


def write_midi(
    path: Path,
    tracks: list[dict],
    *,
    ticks_per_beat: int = TPB,
    tempo_events: list[tuple[int, int]] | None = None,
    time_signature: tuple[int, int] | None = (4, 4),
    key_signature: str | None = None,
) -> Path:
    midi = mido.MidiFile(type=1, ticks_per_beat=ticks_per_beat)
    meta = mido.MidiTrack()
    meta_events: list[tuple[int, int, mido.MetaMessage]] = []
    for tick, tempo in tempo_events if tempo_events is not None else [(0, TEMPO_120)]:
        meta_events.append((tick, 0, mido.MetaMessage("set_tempo", tempo=tempo)))
    if time_signature is not None:
        meta_events.append(
            (
                0,
                1,
                mido.MetaMessage(
                    "time_signature",
                    numerator=time_signature[0],
                    denominator=time_signature[1],
                ),
            )
        )
    if key_signature is not None:
        meta_events.append((0, 2, mido.MetaMessage("key_signature", key=key_signature)))
    last_tick = 0
    for tick, _order, msg in sorted(meta_events, key=lambda item: (item[0], item[1])):
        meta.append(msg.copy(time=tick - last_tick))
        last_tick = tick
    midi.tracks.append(meta)

    for spec in tracks:
        track = mido.MidiTrack()
        if spec.get("name"):
            track.append(mido.MetaMessage("track_name", name=spec["name"], time=0))
        program = spec.get("program")
        channel = spec.get("channel", 0)
        if program is not None:
            track.append(
                mido.Message("program_change", program=program, channel=channel, time=0)
            )
        events: list[tuple[int, int, mido.Message]] = []
        for entry in spec.get("notes", []):
            start, duration, pitch, velocity = entry
            events.append(
                (
                    start,
                    3,
                    mido.Message(
                        "note_on", note=pitch, velocity=velocity, channel=channel
                    ),
                )
            )
            if duration is not None:
                events.append(
                    (
                        start + duration,
                        2,
                        mido.Message(
                            "note_off", note=pitch, velocity=0, channel=channel
                        ),
                    )
                )
        for tick, control, value in spec.get("controls", []):
            events.append(
                (
                    tick,
                    1,
                    mido.Message(
                        "control_change",
                        control=control,
                        value=value,
                        channel=channel,
                    ),
                )
            )
        for tick, pitch in spec.get("pitchwheel", []):
            events.append(
                (
                    tick,
                    1,
                    mido.Message("pitchwheel", pitch=pitch, channel=channel),
                )
            )
        last_tick = 0
        for tick, _order, msg in sorted(events, key=lambda item: (item[0], item[1])):
            track.append(msg.copy(time=tick - last_tick))
            last_tick = tick
        midi.tracks.append(track)
    path.parent.mkdir(parents=True, exist_ok=True)
    midi.save(str(path))
    return path


def read_notes(path: Path) -> list[tuple[int, int, int]]:
    midi = mido.MidiFile(str(path))
    notes: list[tuple[int, int, int]] = []
    for track in midi.tracks:
        tick = 0
        open_notes: dict[tuple[int, int], list[int]] = {}
        for msg in track:
            tick += msg.time
            if msg.is_meta:
                continue
            if msg.type == "note_on" and msg.velocity > 0:
                open_notes.setdefault((msg.channel, msg.note), []).append(tick)
            elif msg.type == "note_off" or (
                msg.type == "note_on" and msg.velocity == 0
            ):
                stack = open_notes.get((msg.channel, msg.note))
                if stack:
                    start = stack.pop(0)
                    notes.append((msg.note, start, tick))
    return sorted(notes)


def read_control_changes(path: Path) -> list[tuple[int, int, int, int]]:
    midi = mido.MidiFile(str(path))
    events: list[tuple[int, int, int, int]] = []
    for track in midi.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if not msg.is_meta and msg.type == "control_change":
                events.append((msg.control, msg.value, tick, msg.channel))
    return sorted(events, key=lambda item: (item[2], item[0], item[1]))


def read_pitchwheels(path: Path) -> list[tuple[int, int]]:
    midi = mido.MidiFile(str(path))
    events: list[tuple[int, int]] = []
    for track in midi.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if not msg.is_meta and msg.type == "pitchwheel":
                events.append((msg.pitch, tick))
    return events
