"""midi2ly pipeline: MIDI file â†’ LilyPond sheet music.

Pipeline: MIDI (authoritative input in sheet/<name>/) -> MuseScore CLI
(structured.musicxml) -> chunk -> deterministic translate
(reusing music2ly.lilypond) -> merged LilyPond score.
"""

__version__ = "0.1.0"


