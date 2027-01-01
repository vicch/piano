"""MIDI cleaning in the midi2xml stage (optional, before structuring).

MuScriptor processes audio in 5-second chunks, so sustained notes crossing a
chunk boundary can be split or re-attacked; it also emits no velocity or pedal
information and may output several instrument tracks. Cleaning:
  - selects piano track(s), dropping and reporting non-piano tracks;
  - closes notes still open at end of track at the track end and counts them as
    ``unclosed_notes_closed``;
  - merges same-pitch overlapping notes or notes separated by a gap under
    ``merge_gap_ms`` (repairs chunk shredding) without merging legitimately
    repeated notes above the threshold;
  - drops notes shorter than ``min_note_ms`` (no velocity filtering: MuScriptor
    velocity is constant and meaningless);
  - preserves the tempo map, time signature and key signature events;
  - preserves pedal (CC64) and other performance controllers from the selected
    piano track(s), reporting what was preserved.
"""

from __future__ import annotations

import os
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from mido import Message, MetaMessage, MidiFile, MidiTrack

from pianocore.config import DEFAULT_MERGE_GAP_MS, DEFAULT_MIN_NOTE_MS
from pianocore.fs import remove_path, temp_output_path
from pianocore.midi_analysis import TempoMap, collect_meta

# General MIDI "Piano" family programs 0-7 (Acoustic Grand through Clavinet).
PIANO_PROGRAMS = set(range(8))
_PIANO_NAME_RE = re.compile(r"piano", re.IGNORECASE)


@dataclass
class _Note:
    pitch: int
    start: int
    end: int
    velocity: int
    channel: int
    track: int


@dataclass
class _PerfEvent:
    tick: int
    kind: str
    control: int | None
    value: int
    channel: int
    track: int


@dataclass
class _TrackData:
    index: int
    name: str | None
    programs: list[int]
    notes: list[_Note]
    perf_events: list[_PerfEvent] = field(default_factory=list)
    unclosed_notes_closed: int = 0

    def to_report(self) -> dict:
        return {
            "index": self.index,
            "name": self.name,
            "program": self.programs[0] if self.programs else None,
            "note_count": len(self.notes),
            "unclosed_notes_closed": self.unclosed_notes_closed,
            "preserved_controllers": len(self.perf_events),
        }


def _parse_tracks(midi: MidiFile) -> tuple[list[_TrackData], bool]:
    tracks: list[_TrackData] = []
    pedal_present = False
    for index, track in enumerate(midi.tracks):
        tick = 0
        name: str | None = None
        programs: list[int] = []
        active: dict[tuple[int, int], list[tuple[int, int]]] = defaultdict(list)
        notes: list[_Note] = []
        perf_events: list[_PerfEvent] = []
        unclosed = 0
        for msg in track:
            tick += msg.time
            if msg.is_meta:
                if msg.type == "track_name":
                    name = msg.name
                continue
            if msg.type == "program_change":
                if msg.program not in programs:
                    programs.append(msg.program)
            elif msg.type == "control_change":
                if msg.control == 64:
                    pedal_present = True
                perf_events.append(
                    _PerfEvent(
                        tick=tick,
                        kind="control_change",
                        control=msg.control,
                        value=msg.value,
                        channel=msg.channel,
                        track=index,
                    )
                )
            elif msg.type == "pitchwheel":
                perf_events.append(
                    _PerfEvent(
                        tick=tick,
                        kind="pitchwheel",
                        control=None,
                        value=msg.pitch,
                        channel=msg.channel,
                        track=index,
                    )
                )
            elif msg.type == "note_on" and msg.velocity > 0:
                active[(msg.channel, msg.note)].append((tick, msg.velocity))
            elif msg.type == "note_off" or (msg.type == "note_on" and msg.velocity == 0):
                stack = active.get((msg.channel, msg.note))
                if stack:
                    start, velocity = stack.pop(0)
                    notes.append(
                        _Note(
                            pitch=msg.note,
                            start=start,
                            end=tick,
                            velocity=velocity,
                            channel=msg.channel,
                            track=index,
                        )
                    )
        # Close notes still open at end of track instead of silently dropping them.
        for (channel, pitch), stack in active.items():
            for start, velocity in stack:
                notes.append(
                    _Note(
                        pitch=pitch,
                        start=start,
                        end=tick,
                        velocity=velocity,
                        channel=channel,
                        track=index,
                    )
                )
                unclosed += 1
        tracks.append(
            _TrackData(
                index=index,
                name=name,
                programs=programs,
                notes=notes,
                perf_events=perf_events,
                unclosed_notes_closed=unclosed,
            )
        )
    return tracks, pedal_present


def _is_piano_track(track: _TrackData) -> bool:
    if track.name and _PIANO_NAME_RE.search(track.name):
        return True
    return any(program in PIANO_PROGRAMS for program in track.programs)


def _merge_same_pitch(
    notes: list[_Note],
    tempo_map: TempoMap,
    merge_gap_ms: float,
) -> tuple[list[_Note], int]:
    gap_seconds = merge_gap_ms / 1000.0
    by_pitch: dict[int, list[_Note]] = defaultdict(list)
    for note in notes:
        by_pitch[note.pitch].append(note)

    merged: list[_Note] = []
    merges = 0
    for pitch in sorted(by_pitch):
        group = sorted(by_pitch[pitch], key=lambda n: (n.start, n.end, n.track, n.velocity))
        current = group[0]
        current_end = current.end
        for nxt in group[1:]:
            if nxt.start < current_end:
                merge = True
            else:
                gap = tempo_map.ticks_to_seconds(nxt.start) - tempo_map.ticks_to_seconds(
                    current_end
                )
                merge = gap < gap_seconds
            if merge:
                current_end = max(current_end, nxt.end)
                merges += 1
            else:
                merged.append(
                    _Note(
                        pitch=pitch,
                        start=current.start,
                        end=current_end,
                        velocity=current.velocity,
                        channel=current.channel,
                        track=current.track,
                    )
                )
                current = nxt
                current_end = nxt.end
        merged.append(
            _Note(
                pitch=pitch,
                start=current.start,
                end=current_end,
                velocity=current.velocity,
                channel=current.channel,
                track=current.track,
            )
        )
    merged.sort(key=lambda n: (n.start, n.pitch, n.end))
    return merged, merges


def _drop_short_notes(
    notes: list[_Note],
    tempo_map: TempoMap,
    min_note_ms: float,
) -> tuple[list[_Note], int]:
    kept: list[_Note] = []
    dropped = 0
    for note in notes:
        duration_ms = (
            tempo_map.ticks_to_seconds(note.end) - tempo_map.ticks_to_seconds(note.start)
        ) * 1000.0
        if duration_ms < min_note_ms:
            dropped += 1
        else:
            kept.append(note)
    return kept, dropped


def _append_timed(track: MidiTrack, events: list[tuple[int, int, object]]) -> None:
    last_tick = 0
    for tick, _order, msg in sorted(events, key=lambda item: (item[0], item[1])):
        copy = msg.copy(time=tick - last_tick)
        track.append(copy)
        last_tick = tick


def _write_cleaned_midi(
    raw_midi: MidiFile,
    out_path: Path,
    notes: list[_Note],
    perf_events: list[_PerfEvent],
) -> None:
    meta = collect_meta(raw_midi)
    tempo_events: list[tuple[int, int]] = meta["tempo_events"]
    time_signatures = meta["time_signature_events"]
    key_signatures = meta["key_signature_events"]
    markers = meta["markers"]

    cleaned = MidiFile(ticks_per_beat=raw_midi.ticks_per_beat, type=1)

    conductor = MidiTrack()
    conductor_events: list[tuple[int, int, object]] = []
    for tick, tempo in tempo_events:
        conductor_events.append((tick, 0, MetaMessage("set_tempo", tempo=tempo)))
    for item in time_signatures:
        conductor_events.append(
            (
                item["tick"],
                1,
                MetaMessage(
                    "time_signature",
                    numerator=item["numerator"],
                    denominator=item["denominator"],
                ),
            )
        )
    for item in key_signatures:
        conductor_events.append(
            (item["tick"], 2, MetaMessage("key_signature", key=item["key"]))
        )
    for item in markers:
        conductor_events.append((item["tick"], 3, MetaMessage("marker", text=item["text"])))
    _append_timed(conductor, conductor_events)
    cleaned.tracks.append(conductor)

    piano = MidiTrack()
    piano.append(MetaMessage("track_name", name="Piano", time=0))
    piano.append(Message("program_change", program=0, channel=0, time=0))
    piano_events: list[tuple[int, int, object]] = []
    # MuseScore ignores set_tempo in a conductor track without notes (MuScriptor
    # repeats it for the same reason), so the tempo map is repeated here too.
    for tick, tempo in tempo_events:
        piano_events.append((tick, 0, MetaMessage("set_tempo", tempo=tempo)))
    for event in perf_events:
        if event.kind == "control_change":
            piano_events.append(
                (
                    event.tick,
                    1,
                    Message(
                        "control_change",
                        control=event.control,
                        value=event.value,
                        channel=0,
                    ),
                )
            )
        elif event.kind == "pitchwheel":
            piano_events.append(
                (
                    event.tick,
                    1,
                    Message("pitchwheel", pitch=event.value, channel=0),
                )
            )
    for note in notes:
        velocity = max(1, min(127, note.velocity))
        piano_events.append(
            (note.end, 2, Message("note_off", note=note.pitch, velocity=0, channel=0))
        )
        piano_events.append(
            (
                note.start,
                3,
                Message("note_on", note=note.pitch, velocity=velocity, channel=0),
            )
        )
    _append_timed(piano, piano_events)
    cleaned.tracks.append(piano)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = temp_output_path(out_path, suffix=".mid")
    try:
        cleaned.save(str(temp_path))
        os.replace(temp_path, out_path)
    finally:
        remove_path(temp_path)


def _summarize_perf_events(events: list[_PerfEvent]) -> dict:
    control_values: dict[int, list[int]] = defaultdict(list)
    pitchwheel_count = 0
    for event in events:
        if event.kind == "control_change" and event.control is not None:
            control_values[event.control].append(event.value)
        elif event.kind == "pitchwheel":
            pitchwheel_count += 1
    control_changes = [
        {
            "control": control,
            "name": "sustain_pedal" if control == 64 else f"cc_{control}",
            "count": len(values),
            "min_value": min(values),
            "max_value": max(values),
        }
        for control, values in sorted(control_values.items())
    ]
    return {
        "preserved_total": len(events),
        "control_changes": control_changes,
        "pitchwheel_events": pitchwheel_count,
    }


def clean_midi(
    raw_midi_path: Path,
    cleaned_midi_path: Path,
    *,
    merge_gap_ms: float = DEFAULT_MERGE_GAP_MS,
    min_note_ms: float = DEFAULT_MIN_NOTE_MS,
) -> dict:
    """Clean a raw transcription MIDI and return the cleaning statistics dict."""
    raw = MidiFile(str(raw_midi_path))
    tempo_map = TempoMap(
        raw.ticks_per_beat, collect_meta(raw)["tempo_events"]
    )
    tracks, pedal_present = _parse_tracks(raw)
    note_tracks = [t for t in tracks if t.notes]
    if not note_tracks:
        raise ValueError(f"MIDI contains no notes: {raw_midi_path}")

    piano_tracks = [t for t in note_tracks if _is_piano_track(t)]
    if piano_tracks:
        selected_tracks = piano_tracks
        dropped_tracks = [t for t in note_tracks if t not in piano_tracks]
        fallback = False
        fallback_reason = None
    else:
        selected_tracks = note_tracks
        dropped_tracks = []
        fallback = True
        fallback_reason = (
            "No track identifiable as piano; kept all note tracks merged."
        )

    raw_notes_total = sum(len(t.notes) for t in tracks)
    selected_notes: list[_Note] = []
    perform_events: list[_PerfEvent] = []
    unclosed_closed = 0
    for track in selected_tracks:
        selected_notes.extend(track.notes)
        perform_events.extend(track.perf_events)
        unclosed_closed += track.unclosed_notes_closed

    merged_notes, merges = _merge_same_pitch(selected_notes, tempo_map, merge_gap_ms)
    final_notes, dropped_short = _drop_short_notes(merged_notes, tempo_map, min_note_ms)
    _write_cleaned_midi(raw, cleaned_midi_path, final_notes, perform_events)

    controllers = _summarize_perf_events(perform_events)
    sustain_events = next(
        (
            item["count"]
            for item in controllers["control_changes"]
            if item["name"] == "sustain_pedal"
        ),
        0,
    )
    if sustain_events:
        pedal_note = (
            f"Preserved {sustain_events} pedal (CC64) event(s) through cleaning."
        )
    elif pedal_present:
        pedal_note = (
            "Pedal (CC64) events exist only in dropped non-piano tracks; "
            "none were preserved."
        )
    else:
        pedal_note = (
            "No pedal (CC64) events in the raw MIDI; midi2xml does not add or "
            "infer pedal events in v1 (pedal inference is a later iteration)."
        )

    return {
        "raw_notes": raw_notes_total,
        "selected_tracks": [t.to_report() for t in selected_tracks],
        "selected_notes": len(selected_notes),
        "dropped_tracks": [t.to_report() for t in dropped_tracks],
        "piano_track_fallback": fallback,
        "piano_track_fallback_reason": fallback_reason,
        "unclosed_notes_closed": unclosed_closed,
        "merges": merges,
        "dropped_short_notes": dropped_short,
        "clean_notes": len(final_notes),
        "merge_gap_ms": merge_gap_ms,
        "min_note_ms": min_note_ms,
        "preserved_controllers": controllers,
        "pedal": {
            "present_in_raw": pedal_present,
            "preserved": sustain_events > 0,
            "event_count": sustain_events,
            "added": False,
            "note": pedal_note,
        },
    }
