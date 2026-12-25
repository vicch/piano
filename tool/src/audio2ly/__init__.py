"""audio2ly: audio file -> MuScriptor transcription -> cleaned MIDI -> LilyPond.

Pipeline: audio (or a downloaded YouTube URL, or a MIDI file for passthrough)
-> MuScriptor large transcription (local GPU, run externally via uvx)
-> piano-MIDI cleaning (track selection, chunk-shred merge, short-note drop)
-> existing midi2ly pipeline (MuseScore structuring -> MusicXML chunks ->
deterministic LilyPond translation).
"""
