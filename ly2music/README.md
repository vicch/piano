# ly2music

Turns a LilyPond score and its MIDI export into an expressive solo piano **MP3**, fully locally (no AI, no
API). It replicates the pilot's three-layer approach:

1. **Score interpretation** — the `.mid` is the authoritative note source (pitches, rhythms); the `.ly`
   supplies what MIDI loses: repeat structure (volta repeats and alternative endings are unfolded),
   partial measures, tempo markings, dynamics and hairpins, ties, slurs, articulations and fermatas.
2. **Performance engine** — a deterministic, rule-based "virtual pianist" (`performance.py`): phrase-level
   tempo and dynamic arcs with small breaths at phrase ends, a ritardando into the final bar, repeated
   passages played slightly softer and faster, per-beat pulse shaping, metric strength per hand, a
   melody/accompaniment balance, independent hand timing, articulation by note length and slurs, and a
   little micro-timing noise (seeded, so a performance is reproducible).
3. **Instrument renderer** — the pilot's sampler over the Salamander (Yamaha C5) grand piano recordings
   in `salamander/`: pitch-shifting of the sampled minor thirds, velocity-dependent tone colour, damper
   release, keyboard-position stereo pan, a synthetic recital-room reverb, and dynamics-preserving
   normalisation. FFmpeg encodes the WAV to MP3.

## Setup

```bash
cd ly2music
uv sync            # Python deps (mido, numpy, scipy)
```

FFmpeg must be on `PATH` (or set `FFMPEG_BIN` in `.env`, see `.env.example`). `SALAMANDER_DIR` overrides
the sample folder.

## Usage

```bash
uv run ly2music "../music/Minuet in G"          # directory holding <piece>.mid and <piece>.ly
uv run ly2music "Minuet in G"                    # bare title: looked up under music/, song/, output/
uv run ly2music "path/to/piece.mid"              # a MIDI file (uses the sibling .ly when present)
```

A piece directory needs exactly one MIDI file; the LilyPond file with the same stem is used when present
(otherwise the MIDI is played as written, without repeats or notation marks). If no `.mid` exists yet,
compile the score first: `lilypond "<piece>.ly"`.

Options:

- `--title`, `-t` — title used for the output folder and file names (default: directory or MIDI name).
- `--output`, `-o` — directory that receives `<title>/` (default: `output`).
- `--seed` — random seed of the performance (default: 1847).
- `--tempo` — base tempo in BPM, overriding the score's tempo marking.
- `--steps perform,render,encode` — run specific steps (default: all).
- `--resume` — skip steps whose artifacts already exist.
- `--env-file` — path to a custom `.env` file.

## Output

```
output/<title>/
├── <title>.expressive.mid   # the performance as MIDI (inspect or edit it in a DAW)
├── <title>.wav               # rendered 44.1 kHz stereo audio
└── <title>.mp3               # final encoding
```

## Layout

```
src/ly2music/
├── cli.py, paths.py, config.py, pipeline.py   # command line, piece discovery, steps
├── lilypond.py    # .ly scanner: bars, repeats, tempo, dynamics, per-note flags
├── midi.py        # .mid reader (notes, tempo, time signatures)
├── score.py       # unified score on the LilyPond bar grid
├── performance.py # performance engine (Profile holds the interpretive constants)
├── sampler.py     # Salamander piano sampler
├── render.py      # mixing, tone colour, release, pan, room ambience, WAV
└── encode.py      # MP3 encoding
```

## Testing

```bash
uv run pytest
```
