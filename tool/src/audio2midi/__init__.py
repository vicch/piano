"""audio2midi stage: audio file (or YouTube URL) -> raw MuScriptor MIDI.

One atomic stage. It produces the raw transcription MIDI exactly as MuScriptor
wrote it plus audio2midi.report.json; cleaning and structuring belong to
midi2xml, and LilyPond engraving belongs to xml2ly.
"""
