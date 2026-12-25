"""audio2midi stage: audio file (or YouTube URL) -> raw MuScriptor MIDI.

One atomic stage. It produces the raw transcription MIDI exactly as MuScriptor
wrote it plus audio2midi.report.json; cleaning, structuring and LilyPond
engraving belong to midi2ly.
"""
