# tool

Local Python project for working with piano scores. It ships four CLIs over a shared core (`src/music2ly`, MusicXML structuring, target selection, and deterministic MusicXML-to-LilyPond translation):

- **ly2music** — LilyPond score + MIDI to an expressive solo piano MP3 (score interpretation, performance engine, sampled renderer).
- **midi2ly** — MIDI piano file to LilyPond (MIDI pipeline).
- **image2ly** — Sheet music image (PNG/JPG) to LilyPond via OMR (image pipeline).
- **scanprep** — Raw low-quality scans/photocopies to clean, OMR-ready pages (adaptive image pre-processing for image2ly).

Install dependencies for the tool(s) you need; heavy dependencies are isolated in extras and imported lazily:

```bash
uv sync                   # shared core only — everything midi2ly needs (it drives the external MuseScore CLI)
uv sync --extra image     # image2ly stack (oemer); homr runs externally via `uvx homr`
uv sync --extra scan      # scanprep stack (opencv-python, numpy, pillow)
uv sync --extra all       # all stacks
uv sync --extra dev       # development and test dependencies (pytest)
```

## Workspace layout

`sheet/<name>/` holds the authoritative, read-only inputs for a piece (`.mid`, `.ly`, source page images, `.pdf`, ...). Each input target is identified by its opaque file stem `<name> (<source>)` (treated verbatim as `title`, never split or parsed). Tools never modify files in the piece directory directly: every generated intermediate and output goes under a sibling directory named after the target:

```
sheet/<name>/
├── <name> (<source_1>).mid      # authoritative file(s) (read-only for tools)
├── <name> (<source_1>).ly
├── <name> (<source_1>)/         # all tool outputs/intermediates for this target
│   ├── <name> (<source_1>).ly
│   ├── structured.musicxml / recognized.musicxml
│   ├── chunks/                  # intermediate chunks
│   ├── lilypond_chunks/         # engraved chunks
│   └── <name> (<source_1>).mp3 / .wav / .expressive.mid
└── <name> (<source_2>)/
    └── ...
```

A target directory belongs to one source type (either image/scan or audio/MIDI), so `image2ly` and `midi2ly` are never run on the same target. Re-runs overwrite within the target directory. Promote a generated file to `sheet/<name>/` when it becomes the decided input/output for later tools or for the repository.

### Multiple targets in one piece

A piece directory may contain more than one variant (for example `v1.mid`/`v1.ly` and `v2.mid`/`v2.ly`, or two numbered page sets). Tools detect the candidate targets automatically:

- MIDI-based tools (`ly2music`, `midi2ly`) treat each top-level `.mid`/`.midi` stem as one target, paired with a same-stem `.ly` when present.
- Image-based tools (`image2ly`, `scanprep`) group top-level images into page sets by stripping trailing page numbers (`page1.png`/`page2.png`, `Song (A) 1.png`, or numeric-only `1.png`/`2.png`).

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

### image2ly pipeline (3 steps)

1. **Recognize (`recognize`)** — Optical Music Recognition on the selected page images in natural page order via `homr` (default, run via `uvx homr`) or `oemer` → `recognized_001.musicxml`, `recognized_002.musicxml`, ... and merged `recognized.musicxml`
2. **Structure (`musicxml`)** — `music21` parses grand-staff MusicXML across all pages into continuous measures and splits it into chunks in `chunks/`
3. **Engrave (`lilypond`)** — Deterministic syntax engine translates MusicXML into clean, template-conforming LilyPond notation (`<title>.ly`)

### scanprep pipeline (adaptive, per page)

1. **Measure** — EXIF orientation, skew (long-line Hough evidence), staff-line spacing (row-ink autocorrelation), background unevenness, isolated-speck noise, dark photocopy borders
2. **Correct geometry** — deskew by the measured angle only when long-line evidence confirms it
3. **Correct tone** — divide out the paper background (morphological max-filter estimate that sees past noteheads and fat title blocks), floored so solid ink never blows out; skipped entirely on already-flat pages
4. **Normalize & restore** — paper-anchored gain to white, speck removal only when specks are measured, then the document-scanner restoration pass: ink-darkening contrast remap (gamma tilt), edge smoothing (melts jaggies/JPEG blocks), subtle unsharp-mask definition, white saturation that erases paper grain (the "clean scan" look), and grain-blob removal driven by an internal Sauvola threshold. All strengths are tweakable constants in `src/scanprep/enhance.py` (`CONTRAST_*`, `EDGE_SMOOTH_SIGMA`, `PAPER_WHITE_MARGIN`, `SHARPEN_*`, `DESPECKLE_AREA_SCALE`), which documents three ready-made combinations (fidelity / balanced / extreme) and how they trade off; disable per run with `--no-contrast` / `--no-whiten` / `--no-sharpen` / `--no-despeckle`
5. **Final page** — the cleaned page keeps the restored grayscale with its anti-aliased edges: solid dark notation on pure white paper, smooth like a professionally scanned document or PDF (hard 1-bit thresholding is what makes edges look crystallized). The internal Sauvola threshold (noise-adaptive k, window scaled to staff spacing) drives QC and despeckling; pass `--binary` for strict pure black-and-white output instead
6. **QC** — per-page metrics and every effective parameter recorded in `<name>/<target>/scanprep.json`, side-by-side `preview.png` contact sheet

Raw scans in `sheet/<name>/` are never moved or overwritten. Cleaned pages are written as `<stem>.png` under `sheet/<name>/<target>/`, alongside `preview.png` and `scanprep.json`. To feed `image2ly`, promote/copy the cleaned pages into `sheet/<name>/` (or point `image2ly` at a directory containing them). Re-runs are idempotent; with `--resume`, already-cleaned pages in the target work dir are skipped.

All kernel sizes derive from the measured staff spacing, so any scan resolution, exposure, or paper tone converges on the same output quality; nothing assumes one fixed scan profile. The restored page (`<stem>.png`) — dark notation, white paper, smooth anti-aliased edges — is the archival/OMR output; staff lines are content and are never removed.

## Prerequisites

| Dependency | Required for | Install |
|------------|--------------|---------|
| [uv](https://docs.astral.sh/uv/) | Python environment & package management | `curl -LsSf https://astral.sh/uv/install.sh \| sh` or `./setup.sh` |
| [MuseScore](https://musescore.org/) | MIDI → MusicXML structuring (`midi2ly`) | `brew install --cask musescore` / `apt install musescore3` / set `MSCORE_BIN` |
| [homr](https://github.com/homr-omr/homr) / `uvx` | OMR recognition (`image2ly` default) | Handled automatically via `uvx homr` when `uv` is installed |
| [LilyPond](https://lilypond.org/) (optional) | Compile generated `.ly` → PDF | `brew install lilypond` / `apt install lilypond` / Windows installer |
| [FFmpeg](https://ffmpeg.org/) | MP3 encoding (`ly2music`) | `brew install ffmpeg` / `apt install ffmpeg` / Windows installer, or set `FFMPEG_BIN` |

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
uv sync --extra dev   # or --extra all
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

### image2ly

Converts sheet music images (PNG or JPG) in a piece directory to LilyPond via OMR and deterministic translation. Supports single or multi-page scores:

Place your page images (e.g. `1.png`, `2.png` or `page1.png`, `page2.png`) inside `sheet/<name>/` and pass the piece name / directory:

```bash
# Process all page images inside sheet/Moonlight Sonata/
uv run image2ly "Moonlight Sonata"
```

You can also pass an explicit directory or a single image file directly:

```bash
uv run image2ly ../sheet/Moonlight\ Sonata/
uv run image2ly ../sheet/Moonlight\ Sonata/1.png --title "Moonlight Sonata"
```

If the piece directory contains multiple page sets, the tool prompts (or use `--select`). Generated files go under `sheet/<name>/<target>/`; input images stay untouched.

Resume after interruption (skips already recognized pages and generated steps):

```bash
uv run image2ly "Für Elise" --resume
```

Run specific steps:

```bash
uv run image2ly "Für Elise" --steps recognize
uv run image2ly "Für Elise" --steps musicxml
uv run image2ly "Für Elise" --steps lilypond
uv run image2ly "Für Elise" --steps musicxml,lilypond
```

Options:

- `--omr-backend {homr,oemer}` — OMR engine (default: `homr` via `uvx homr`).
- `--title`, `-t` — Song title override (default: opaque target name, e.g. page-set stem).
- `--select` — page-set name, stem, or 1-based index when a piece has multiple page sets.
- `--chunk-seconds 20` — Target chunk duration in seconds (default: 20).
- `--steps` — Comma-separated steps (`recognize,musicxml,lilypond` or `all`).
- `--resume` — Skip steps whose artifacts already exist.

Only top-level images are listed (target output subdirectories are never scanned); legacy files whose stem ends with `(original)` are ignored when listing pages.

### scanprep

Cleans raw, low-quality sheet-music scans (photocopies, phone photos, gray JPEGs) into uniform, OMR-ready pages, then feeds image2ly. Put the raw scans in `sheet/<name>/` and pass the piece directory name, exactly like image2ly:

```bash
# Raw scans sit in sheet/Innocent/ (Innocent 1.jpg, Innocent 2.jpg, ...)
uv run scanprep "Innocent"

# Promote the cleaned pages into sheet/Innocent/, then run OMR on them
# (or point image2ly at a directory containing them)
uv run image2ly "Innocent"
```

Raw scans remain untouched in `sheet/<name>/`; cleaned pages are written under `sheet/<name>/<target>/` as `<stem>.png` with the original stem, plus `preview.png` and `scanprep.json`. With `--resume` already-cleaned pages in the target work dir are skipped entirely.

A single image file works too (read in place; its piece directory is the file's parent):

```bash
uv run scanprep "path/to/Innocent 1.jpg"
```

Options (defaults adapt per page; these override the automatic decisions):

- `--title`, `-t` — Song title override (default: opaque target name, e.g. page-set stem).
- `--select` — page-set name, stem, or 1-based index when a piece has multiple page sets.
- `--no-deskew` / `--max-skew 3.0` — Skip rotation, or trust skew estimates up to N degrees.
- `--background-method {morph,gaussian}` — Paper-background estimator (default: `morph`, robust under fat title blocks).
- `--background-scale 4` — Background window size in staff-spacing units; raise it if the report warns about residual unevenness.
- `--paper-target 245` — Target paper brightness after correction.
- `--no-contrast` / `--no-whiten` / `--no-sharpen` / `--no-despeckle` — Skip restoration stages individually (strengths are constants in `src/scanprep/enhance.py`).
- `--binary` — Strict pure black-and-white output instead of the default smooth restored grayscale.
- `--sauvola-k 0.15` — Pin Sauvola sensitivity (default: auto — 0.15, or 0.22 on speckled pages).
- `--sauvola-window-scale 5` — Sauvola window in staff-spacing units.
- `--denoise {auto,on,off}` — Isolated-speck removal (default: `auto`, applied only when specks are measured).
- `--no-preview` — Skip the side-by-side contact sheet.
- `--resume` — Skip pages already cleaned in the target work dir.

## Output Artifacts

```
sheet/<name>/
├── <name> (<source>).*         # authoritative input files (never modified by tools)
└── <name> (<source>)/
    ├── <name> (<source>).ly    # Generated LilyPond score
    ├── <name> (<source>).expressive.mid / .wav / .mp3
    ├── structured.musicxml / recognized*.musicxml
    ├── chunks/                 # Segmented MusicXML chunks
    ├── lilypond_chunks/        # Engraved LilyPond chunks
    ├── <stem>.png              # Restored page masters (scanprep)
    ├── preview.png             # Original | clean contact sheet (scanprep)
    └── scanprep.json           # Per-page metrics + parameters (scanprep)
```

## Layout

```
src/
├── ly2music/       # LilyPond + MIDI -> expressive piano MP3
├── music2ly/       # shared MusicXML / MusicXML->LilyPond core + target selection
├── midi2ly/        # MIDI -> MusicXML -> LilyPond
├── image2ly/       # sheet image -> MusicXML (OMR) -> LilyPond
└── scanprep/       # raw scan -> clean, OMR-ready pages
salamander/         # Salamander grand piano samples (ly2music)
tests/              # all tool tests
```

## Testing

```bash
cd tool
uv run pytest
```

