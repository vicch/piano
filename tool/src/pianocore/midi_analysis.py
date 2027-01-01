"""MIDI inspection helpers (mido) shared by cleaning and the JSON report."""

from __future__ import annotations

from pathlib import Path

import mido


class TempoMap:
    """Convert absolute MIDI ticks to seconds using the file's tempo map."""

    def __init__(self, ticks_per_beat: int, tempo_events: list[tuple[int, int]]):
        self.ticks_per_beat = ticks_per_beat
        by_tick: dict[int, int] = {0: 500000}
        for tick, tempo in sorted(tempo_events):
            by_tick[tick] = tempo
        self.events = sorted(by_tick.items())

    def ticks_to_seconds(self, tick: int) -> float:
        seconds = 0.0
        previous_tick = 0
        tempo = 500000
        for event_tick, event_tempo in self.events:
            if event_tick > tick:
                break
            seconds += (event_tick - previous_tick) * tempo / (self.ticks_per_beat * 1_000_000)
            previous_tick = event_tick
            tempo = event_tempo
        seconds += (tick - previous_tick) * tempo / (self.ticks_per_beat * 1_000_000)
        return seconds


def collect_meta(midi: mido.MidiFile) -> dict:
    """Collect tempo/time-signature/key-signature meta events with absolute ticks."""
    tempo_events: list[tuple[int, int]] = []
    time_signatures: list[dict] = []
    key_signatures: list[dict] = []
    markers: list[dict] = []
    for track in midi.tracks:
        tick = 0
        for msg in track:
            tick += msg.time
            if not msg.is_meta:
                continue
            if msg.type == "set_tempo":
                tempo_events.append((tick, msg.tempo))
            elif msg.type == "time_signature":
                time_signatures.append(
                    {
                        "tick": tick,
                        "numerator": msg.numerator,
                        "denominator": msg.denominator,
                    }
                )
            elif msg.type == "key_signature":
                key_signatures.append({"tick": tick, "key": msg.key})
            elif msg.type == "marker":
                markers.append({"tick": tick, "text": msg.text})
    tempo_by_tick: dict[int, int] = {}
    for tick, tempo in sorted(tempo_events):
        tempo_by_tick[tick] = tempo
    tempo_events = sorted(tempo_by_tick.items())

    def _dedupe(items: list[dict]) -> list[dict]:
        seen: set[tuple] = set()
        unique: list[dict] = []
        for item in sorted(items, key=lambda d: d["tick"]):
            key = tuple(sorted(item.items()))
            if key not in seen:
                seen.add(key)
                unique.append(item)
        return unique

    return {
        "tempo_events": tempo_events,
        "time_signature_events": _dedupe(time_signatures),
        "key_signature_events": _dedupe(key_signatures),
        "markers": _dedupe(markers),
    }


def tempo_map_for(midi: mido.MidiFile) -> TempoMap:
    meta = collect_meta(midi)
    return TempoMap(midi.ticks_per_beat, meta["tempo_events"])


def analyze_midi(midi_path: Path) -> dict:
    """Summarize a MIDI file for stage reports (audio2midi / midi2xml)."""
    midi = mido.MidiFile(str(midi_path))
    meta = collect_meta(midi)
    tempo_map = TempoMap(midi.ticks_per_beat, meta["tempo_events"])

    tracks: list[dict] = []
    end_tick = 0
    for index, track in enumerate(midi.tracks):
        tick = 0
        name: str | None = None
        program: int | None = None
        note_count = 0
        for msg in track:
            tick += msg.time
            if msg.is_meta:
                if msg.type == "track_name":
                    name = msg.name
            elif msg.type == "program_change" and program is None:
                program = msg.program
            elif msg.type == "note_on" and msg.velocity > 0:
                note_count += 1
        end_tick = max(end_tick, tick)
        tracks.append(
            {
                "index": index,
                "name": name,
                "program": program,
                "note_count": note_count,
            }
        )

    tempo_events = meta["tempo_events"]
    tempo_bpms = [
        {"tick": tick, "bpm": round(float(mido.tempo2bpm(tempo)), 3)}
        for tick, tempo in tempo_events
    ]
    time_signatures = meta["time_signature_events"]
    time_signature = None
    if time_signatures:
        first = time_signatures[0]
        time_signature = f"{first['numerator']}/{first['denominator']}"

    return {
        "ticks_per_beat": midi.ticks_per_beat,
        "duration_seconds": round(tempo_map.ticks_to_seconds(end_tick), 3),
        "detected_tempo_bpm": tempo_bpms[0]["bpm"] if tempo_bpms else None,
        "detected_time_signature": time_signature,
        "tempo_events": tempo_bpms,
        "time_signature_events": time_signatures,
        "key_signatures": meta["key_signature_events"],
        "markers": meta["markers"],
        "tracks": tracks,
        "total_notes": sum(t["note_count"] for t in tracks),
    }
