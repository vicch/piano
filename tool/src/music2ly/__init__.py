"""music2ly shared library: MusicXML chunking and deterministic MusicXML->LilyPond translation.

Common building blocks reused by the audio2ly (audio transcription) and
midi2ly (MIDI) tools. Tool-specific input stages live in their own packages;
this package owns the source-agnostic MusicXML and LilyPond machinery plus
configuration.
"""

__version__ = "0.1.0"
