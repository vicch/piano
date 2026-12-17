"""midi2ly pipeline: MIDI file → LilyPond sheet music.

Pipeline: MIDI (user-provided, in output/<title>/) -> MuseScore CLI
(structured.musicxml) -> chunk -> deterministic translate
(reusing music2ly.lilypond) -> merged LilyPond score.
"""

__version__ = "0.1.0"
