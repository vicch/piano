"""pianocore shared library: config, target selection, MusicXML handling,
deterministic MusicXML->LilyPond translation, and stage-report helpers.

The four executable stages (audio2midi, midi2xml, xml2ly, ly2audio) build on
this package; it has no CLI entry point of its own.
"""

__version__ = "0.1.0"
