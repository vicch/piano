# tool

Local Python project for working with piano scores. It ships three CLIs over a shared core (`src/music2ly`, MusicXML structuring helpers, target selection, and deterministic MusicXML-to-LilyPond translation):

- **ly2music** — LilyPond score + MIDI to an expressive solo piano MP3 (score interpretation, performance engine, sampled renderer).
- **midi2ly** — MIDI piano file to LilyPond (MIDI pipeline).
- **audio2ly** — Solo-piano audio (or a YouTube URL with the optional `audio` extra, or a MIDI file for passthrough) to LilyPond: MuScriptor transcription on the local GPU, MIDI cleaning, then the existing midi2ly structuring/engraving pipeline.

Install dependencies for the tool(s) you need; heavy dependencies are isolated in extras and imported lazily:

```bash
uv sync                   # shared core only — everything midi2ly needs (it drives the external MuseScore CLI)
uv sync --extra audio     # optional YouTube URL download for audio2ly (yt-dlp); MuScriptor itself runs via `uvx`
uv sync --extra dev       # development and test dependencies (pytest)
```

## Workspace layout

`sheet/<name>/` holds the authoritative, read-only inputs for a piece (`.mid`, `.mp3`, `.wav`, `.ly`, `.pdf`, ...). Each input target is identified by its opaque file stem `<name> (<source>)` (treated verbatim as `title`, never split or parsed). Tools never modify files in the piece directory directly: every generated intermediate and output goes under a sibling directory named after the target:

```
sheet/<name>/
├── <name> (<source_1>).mid      # authoritative file(s) (read-only for tools)
├── <name> (<source_1>).mp3
├── <name> (<source_1>).ly
├── <name> (<source_1>)/         # all tool outputs/intermediates for this target
│   ├── <downloaded audio>.mp3   # audio2ly URL input only (never written to the piece root)
│   ├── transcribed.mid          # raw MuScriptor output (audio2ly)
│   ├── cleaned.mid              # cleaned piano MIDI (audio2ly)
│   ├── transcription.json       # model/command/timing/cleaning report (audio2ly)
│   ├── <name> (<source_1>).ly
│   ├── structured.musicxml
│   ├── chunks/                  # intermediate chunks
│   ├── lilypond_chunks/         # engraved chunks
│   └── <name> (<source_1>).mp3 / .wav / .expressive.mid
└── <name> (<source_2>)/
    └── ...
```

A target directory belongs to one input, so a piece normally uses either `audio2ly` (audio input) or `midi2ly` (MIDI input) on a given target; `audio2ly` also accepts a `.mid`/`.midi` file as a passthrough that skips transcription. Re-runs overwrite within the target directory. Promote a generated file to `sheet/<name>/` when it becomes the decided input/output for later tools or for the repository.

### Multiple targets in one piece

A piece directory may contain more than one variant (for example `v1.mid`/`v1.ly` and `v2.mid`/`v2.ly`, or two audio recordings). Tools detect the candidate targets automatically:

- MIDI-based tools (`ly2music`, `midi2ly`) treat each top-level `.mid`/`.midi` stem as one target, paired with a same-stem `.ly` when present.
- `audio2ly` treats each top-level audio file (`.mp3`, `.wav`, `.flac`, `.m4a`, `.ogg`) as one target, paired with a same-stem `.ly` when present; if no audio file is found it falls back to the same MIDI targets as `midi2ly` (passthrough).

When multiple targets are present, interactive runs prompt:

```
Multiple targets found in sheet/sample:

  [1] v1  (.mid, .ly)
  [2] v2  (.mid, .ly)

Select target [1-2], or q to cancel:
```

Non-interactive runs (scripts, CI, piped stdin) never block: they exit with the numbered list and require `--select <name|index>`:

```bash
uv run ly2music "sample" --select v1
```

Passing the exact file path (for example `sheet/sample/v1.mid` or `sheet/sample/v2.ly`) also targets it directly without prompting.

## Pipelines

### ly2music pipeline (3 steps)

Turns a LilyPond score and its MIDI export into an expressive solo piano **MP3**, fully locally (no AI, no API). It replicates the pilot's three-layer approach:

1. **Score interpretation** — the `.mid` is the authoritative note source (pitches, rhythms); the `.ly` supplies what MIDI loses: repeat structure (volta repeats and alternative endings are unfolded), partial measures, tempo markings, dynamics and hairpins, ties, slurs, articulations and fermatas.
2. **Performance engine** — a deterministic, rule-based "virtual pianist" (`src/ly2music/performance.py`): phrase-level tempo and dynamic arcs with small breaths at phrase ends, a ritardando into the final bar, repeated passages played slightly softer and faster, per-beat pulse shaping, metric strength per hand, a melody/accompaniment balance, independent hand timing, articulation by note length and slurs, and a little micro-timing noise (seeded, so a performance is reproducible).
3. **Instrument renderer** — a sampler over the Salamander (Yamaha C5) grand piano recordings in `salamander/`: pitch-shifting of the sampled minor thirds, velocity-dependent tone colour, damper release, keyboard-position stereo pan, a synthetic recital-room reverb, and dynamics-preserving normalisation. FFmpeg encodes the WAV to MP3.

### midi2ly pipeline (2 steps)

1. **Structure (`musicxml`)** — MuseScore CLI (`mscore`) infers tempo/time signature, assigns hands across two staves, splits polyphonic voices, detects tuplets, and exports grand-staff MusicXML (`structured.musicxml`), then `music21` splits it into manageable chunks in `chunks/`
2. **Engrave (`lilypond`)** — Deterministic syntax engine translates MusicXML into clean, template-conforming LilyPond notation (`<title>.ly`)

### audio2ly pipeline (3 steps)

Turns a solo-piano audio recording into LilyPond via MuScriptor **large** running locally on the GPU, cleaning, and the existing midi2ly pipeline:

1. **Transcribe (`transcribe`)** — MuScriptor transcribes the audio (external tool, run via `uvx`; progress streamed) to raw `transcribed.mid`. Defaults: model `large` (`MUSCRIPTOR_MODEL`), `--instruments acoustic_piano` to restrict decoding to piano, no quantization (MuScriptor's detected tempo map and time signature are preserved). Optional pass-through flags (`--bpm`, `--beats-per-bar`, `--first-downbeat`, `--quantize/--no-quantize`, `--grid`) are forwarded only when set. Then MIDI cleaning with `mido` produces `cleaned.mid`: piano track(s) selected and non-piano note tracks dropped/reported (all note tracks merged if none is identifiable as piano); same-pitch notes that overlap or are separated by a gap under `--merge-gap-ms` (default 30 ms) merged to repair 5-second chunk shredding; notes shorter than `--min-note-ms` (default 30 ms) dropped; tempo map, time signature, and key signature events preserved. `transcription.json` records the model, exact command, audio duration, detected tempo/time signature from the MIDI, raw track list with note counts, and cleaning statistics.
2. **Structure (`structure`)** — the existing midi2ly structuring step runs MuseScore on `cleaned.mid` → `structured.musicxml` and `chunks/`
3. **Engrave (`lilypond`)** — the existing deterministic MusicXML → LilyPond translation → `<title>.ly`

For a `.mid`/`.midi` input, transcription and cleaning are skipped (MIDI passthrough): the input is fed straight into the midi2ly structuring and engraving steps.

### MIDI contract after cleaning (`cleaned.mid`)

- Single piano track (`program 0` Acoustic Grand Piano, channel 0) named `Piano`; non-piano note tracks dropped and listed in `transcription.json`.
- Same-pitch notes with overlap or gap under `--merge-gap-ms` are merged; repeated notes with a larger gap are preserved. No velocity-based filtering (MuScriptor velocity is constant and meaningless; original velocities are carried through).
- No pedal events are added or inferred in v1: MuScriptor emits no pedal track (recorded in `transcription.json`; pedal inference from harmony/barlines is a later iteration).
- Tempo map, time signature, and key signature events from the raw MIDI are preserved. The tempo map is written to both the conductor track and the piano track because MuseScore ignores tempo meta events in a conductor track without notes.

### MuScriptor limitations and license

MuScriptor code is MIT licensed; its model weights are **CC BY-NC 4.0**, gated on Hugging Face, and intended here for personal non-commercial use. Weights are downloaded and cached automatically on first use by MuScriptor (under `~/.cache/muscriptor/`); nothing is vendored into this repository. You must accept the license once per model size (for example https://huggingface.co/MuScriptor/muscriptor-large) and authenticate (`uvx hf auth login`, or `HF_TOKEN`).

Known transcription limitations: no velocity information (every note has the same velocity); no pedal track; audio is processed in 5-second chunks, so sustained notes crossing chunk boundaries can be split or re-attacked and durations can be shredded (mitigated by cleaning's merge threshold); same-pitch overlapping notes are merged by MuScriptor's tokenizer; output may contain multiple instrument tracks (default `--instruments acoustic_piano` restricts decoding to piano); beat/meter detection is best-effort and falls back to a placeholder 120 BPM with no time signature when no beats are found.

## Prerequisites

| Dependency | Required for | Install |
|------------|--------------|---------|
| [uv](https://docs.astral.sh/uv/) | Python environment & package management | `curl -LsSf https://astral.sh/uv/install.sh \| sh` or `./setup.sh` |
| [MuseScore](https://musescore.org/) | MIDI → MusicXML structuring (`midi2ly`, `audio2ly`) | `brew install --cask musescore` / `apt install musescore3` / set `MSCORE_BIN` |
| [MuScriptor](https://huggingface.co/MuScriptor) / `uvx` | Audio → MIDI transcription (`audio2ly`) | Run externally via `uvx` (nothing to install into this project); weights download on first use |
| [NVIDIA GPU](https://www.nvidia.com/) + CUDA-capable PyTorch | Fast `large` model transcription (`audio2ly`) | Windows: `uvx --torch-backend=cu128` is used by default (`MUSCRIPTOR_TORCH_BACKEND` overrides); Linux/macOS: unset, uvx's default wheel is used; MuScriptor picks CUDA automatically when available |
| Hugging Face license + auth | Gated MuScriptor weights (`audio2ly`) | Accept the license at https://huggingface.co/MuScriptor/muscriptor-large (and `/small`, `/medium` as needed), then run `uvx hf auth login` or set `HF_TOKEN` |
| [LilyPond](https://lilypond.org/) (optional) | Compile generated `.ly` → PDF | `brew install lilypond` / `apt install lilypond` / Windows installer |
| [FFmpeg](https://ffmpeg.org/) | MP3 encoding (`ly2music`); audio extraction for YouTube URLs (`audio2ly`) | `brew install ffmpeg` / `apt install ffmpeg` / Windows installer, or set `FFMPEG_BIN` |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) (optional) | YouTube URL input for `audio2ly` | `uv sync --extra audio` |

## Setup

### macOS / Linux

```bash
cd tool
chmod +x setup.sh
./setup.sh
```

### Manual / Windows

```bash
cd tool
uv sync --extra dev            # add --extra audio for YouTube URL downloads
```

## Usage

### ly2music

```bash
uv run ly2music "../sheet/Minuet in G"          # piece dir holding <name> (<source>).mid and <name> (<source>).ly
uv run ly2music "Minuet in G"                    # bare piece name: looked up under sheet/
uv run ly2music "../sheet/Minuet in G/piece.mid" # a MIDI/LilyPond file (sibling .ly used when present)
uv run ly2music "sample" --select v1             # choose one of multiple targets non-interactively
```

A piece is identified by a top-level `.mid`/`.midi` (with a same-stem `.ly` used when present; otherwise the MIDI is played as written, without repeats or notation marks). If no `.mid` exists yet, compile the score first: `lilypond "<name> (<source>).ly"`.

Options:

- `--title`, `-t` — title override (default: opaque target name, e.g. MIDI file stem).
- `--select` — target name, stem, or 1-based index when a piece has multiple inputs.
- `--seed` — random seed of the performance (default: 1847).
- `--tempo` — base tempo in BPM, overriding the score's tempo marking.
- `--steps perform,render,encode` — run specific steps (default: all).
- `--resume` — skip steps whose artifacts already exist.
- `--env-file` — path to a custom `.env` file.

Outputs go to `sheet/<name>/<target>/`.

### midi2ly

Converts a MIDI piano file to LilyPond. The input layout follows the authoritative `sheet/<name>/` convention; the MIDI file you drop there is the starting point of the pipeline.

Place your MIDI file (`.mid` / `.midi`) inside `sheet/<name>/` and pass the piece name or directory:

```bash
# My Song.mid sits in sheet/My Song/
uv run midi2ly "My Song"
```

You can also pass an explicit directory or a single MIDI file directly:

```bash
uv run midi2ly ../sheet/My Song/
uv run midi2ly ../sheet/My\ Song/My\ Song.mid
```

Exactly one MIDI target is expected per selected piece target; if multiple MIDI files are present, the tool prompts (or use `--select`). Generated files go under `sheet/<name>/<target>/`; the input `.mid` stays untouched.

Resume after interruption (skips steps whose artifacts already exist):

```bash
uv run midi2ly "My Song" --resume
```

Run specific steps:

```bash
uv run midi2ly "My Song" --steps musicxml
uv run midi2ly "My Song" --steps lilypond
```

Options:

- `--title`, `-t` — Song title override (default: opaque target name, e.g. MIDI file stem).
- `--select` — target name, stem, or 1-based index when a piece has multiple MIDI inputs.
- `--chunk-seconds 20` — Target chunk duration in seconds (default: 20).
- `--midi-measures-2x-less` / `--no-midi-measures-2x-less` — Treat MuseScore's detected beat as half its value when structuring MIDI (eighth notes instead of quarter notes; note values and tempo are halved). On by default: transcription MIDIs make MuseScore's beat detection lock onto the fastest pulse, so a waltz would import at 173 bpm with quarter-note arpeggios spread over two measures instead of ~86 bpm with one eighth-note arpeggio per measure. The setting only affects MuseScore's human-performance path; cleanly quantized MIDI is structured exactly as before. Disable it for a MIDI whose detected beat is already the notated beat.
- `--midi-ops PATH` — MuseScore MIDI import operations file passed via `-M` (all MIDI import options: quantization, tuplets, voices, ...). Default: a generated file from `--midi-measures-2x-less`; `MSCORE_MIDI_OPS` in `.env` overrides.
- `--steps` — Comma-separated steps (`musicxml,lilypond` or `all`).
- `--resume` — Skip steps whose artifacts already exist.
- `--env-file PATH` — path to custom `.env` file.

### audio2ly

Converts solo-piano audio to LilyPond: MuScriptor transcription on the local GPU, piano-MIDI cleaning, then MuseScore structuring and deterministic LilyPond engraving (the midi2ly pipeline).

Put the audio file (`.mp3`, `.wav`, `.flac`, `.m4a`, `.ogg`) inside `sheet/<name>/` and pass the piece name or directory:

```bash
# 白桦林.mp3 sits in sheet/白桦林/
uv run audio2ly "白桦林"

# explicit audio file or directory
uv run audio2ly ../sheet/白桦林/白桦林.mp3
uv run audio2ly ../sheet/白桦林/

# YouTube URL (needs yt-dlp: uv sync --extra audio); audio is downloaded into
# sheet/<name>/<target>/, never into the piece root. Without --title the video
# id is used as the piece/target name.
uv run audio2ly "https://www.youtube.com/watch?v=..." --title "白桦林"

# MIDI passthrough: skip transcription and cleaning, run structure + lilypond directly
uv run audio2ly ../sheet/白桦林/白桦林.mid

# choose one of multiple audio/MIDI targets non-interactively
uv run audio2ly "Piece" --select 2

# resume after interruption (skips existing artifacts) or run specific steps
uv run audio2ly "白桦林" --resume
uv run audio2ly "白桦林" --steps transcribe
uv run audio2ly "白桦林" --steps structure,lilypond
```

Artifacts go under `sheet/<name>/<target>/`: downloaded audio (if any), `transcribed.mid` (raw MuScriptor output), `cleaned.mid`, `transcription.json`, then the usual midi2ly artifacts (`structured.musicxml`, `chunks/`, `lilypond_chunks/`, `<title>.ly`). Authoritative inputs in `sheet/<name>/` stay untouched.

Options:

- `--title`, `-t` — Song title override (default: opaque target name, e.g. file stem).
- `--select` — target name, stem, or 1-based index when a piece has multiple inputs.
- `--model` — MuScriptor model size (`small`, `medium`, `large`; default: `MUSCRIPTOR_MODEL` env or `large`).
- `--chunk-seconds 20` — Target chunk duration in seconds (default: 20).
- `--midi-ops PATH`, `--midi-measures-2x-less` — same as `midi2ly`.
- `--bpm`, `--beats-per-bar`, `--first-downbeat`, `--quantize/--no-quantize`, `--grid` — forwarded to MuScriptor only when set (default: no quantization, MuScriptor's detected tempo map and time signature are preserved).
- `--merge-gap-ms 30` — merge same-pitch notes overlapping or separated by a gap under this threshold during cleaning (repairs chunk shredding).
- `--min-note-ms 30` — drop notes shorter than this after cleaning.
- `--steps` — Comma-separated steps (`transcribe,structure,lilypond` or `all`).
- `--resume` — Skip steps whose artifacts already exist.
- `--env-file PATH` — path to custom `.env` file.

Environment (`.env` or shell), all optional:

- `MUSCRIPTOR_MODEL` — model size (default `large`).
- `MUSCRIPTOR_TORCH_BACKEND` — uvx `--torch-backend` value (default `cu128` on Windows, unset elsewhere).
- `MUSCRIPTOR_BIN` — path to a locally installed `muscriptor` binary (overrides `uvx`).
- `MUSCRIPTOR_INSTRUMENTS` — MuScriptor `--instruments` value (default `acoustic_piano`; set empty to disable conditioning).

If MuScriptor stops with a Hugging Face gating/authentication error, audio2ly prints the accept-license page for the selected model and `uvx hf auth login`, then exits without writing a partial `transcribed.mid`.

MuScriptor's tempo/meter detection also needs beat_this's `final0` checkpoint on first use (cached by torch.hub at `~/.cache/torch/hub/checkpoints/beat_this-final0.ckpt`, about 81 MB). audio2ly prefetches that same official file with a known SHA-256 check. If the checkpoint host's TLS certificate fails verification (for example an expired certificate), it retries that download without certificate verification and still verifies the pinned hash before MuScriptor uses it.

## Output Artifacts

```
sheet/<name>/
├── <name> (<source>).*          # authoritative input files (never modified by tools)
└── <name> (<source>)/
    ├── <downloaded audio>.mp3   # audio2ly URL downloads only
    ├── transcribed.mid          # raw MuScriptor output (audio2ly)
    ├── cleaned.mid              # cleaned piano MIDI fed to midi2ly (audio2ly)
    ├── transcription.json       # model/command/timing/track/cleaning report (audio2ly)
    ├── <name> (<source>).ly     # Generated LilyPond score
    ├── <name> (<source>).expressive.mid / .wav / .mp3
    ├── structured.musicxml      # MuseScore structuring output (midi2ly / audio2ly)
    ├── chunks/                  # Segmented MusicXML chunks
    └── lilypond_chunks/         # Engraved LilyPond chunks
```

## Layout

```
src/
├── ly2music/       # LilyPond + MIDI -> expressive piano MP3
├── music2ly/       # shared MusicXML / MusicXML->LilyPond core, config + target selection
├── midi2ly/        # MIDI -> MusicXML -> LilyPond
└── audio2ly/       # audio -> MuScriptor -> cleaned MIDI -> midi2ly -> LilyPond
salamander/         # Salamander grand piano samples (ly2music)
tests/              # all tool tests
```

## Testing

```bash
cd tool
uv run pytest
```
