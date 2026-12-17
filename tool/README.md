# tool

Local Python project for working with piano scores. It ships four CLIs over a shared core (`src/music2ly`, MusicXML structuring and deterministic MusicXML-to-LilyPond translation):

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

1. **Recognize (`recognize`)** — Optical Music Recognition on all sheet images in the directory in natural page order via `homr` (default, run via `uvx homr`) or `oemer` → `recognized_001.musicxml`, `recognized_002.musicxml`, ... and merged `recognized.musicxml`
2. **Structure (`musicxml`)** — `music21` parses grand-staff MusicXML across all pages into continuous measures and splits it into chunks in `chunks/`
3. **Engrave (`lilypond`)** — Deterministic syntax engine translates MusicXML into clean, template-conforming LilyPond notation (`<title>.ly`)

### scanprep pipeline (adaptive, per page, in place)

1. **Measure** — EXIF orientation, skew (long-line Hough evidence), staff-line spacing (row-ink autocorrelation), background unevenness, isolated-speck noise, dark photocopy borders
2. **Correct geometry** — deskew by the measured angle only when long-line evidence confirms it
3. **Correct tone** — divide out the paper background (morphological max-filter estimate that sees past noteheads and fat title blocks), floored so solid ink never blows out; skipped entirely on already-flat pages
4. **Normalize & restore** — paper-anchored gain to white, speck removal only when specks are measured, then the document-scanner restoration pass: ink-darkening contrast remap (gamma tilt), edge smoothing (melts jaggies/JPEG blocks), subtle unsharp-mask definition, white saturation that erases paper grain (the "clean scan" look), and grain-blob removal driven by an internal Sauvola threshold. All strengths are tweakable constants in `src/scanprep/enhance.py` (`CONTRAST_*`, `EDGE_SMOOTH_SIGMA`, `PAPER_WHITE_MARGIN`, `SHARPEN_*`, `DESPECKLE_AREA_SCALE`), which documents three ready-made combinations (fidelity / balanced / extreme) and how they trade off; disable per run with `--no-contrast` / `--no-whiten` / `--no-sharpen` / `--no-despeckle`
5. **Final page** — the cleaned page keeps the restored grayscale with its anti-aliased edges: solid dark notation on pure white paper, smooth like a professionally scanned document or PDF (hard 1-bit thresholding is what makes edges look crystallized). The internal Sauvola threshold (noise-adaptive k, window scaled to staff spacing) drives QC and despeckling; pass `--binary` for strict pure black-and-white output instead
6. **QC** — per-page metrics and every effective parameter recorded in `scanprep/scanprep.json`, side-by-side `scanprep/preview.png` contact sheet

Processing is in place, mirroring image2ly's flow: for every image in the target directory the raw scan is moved as-is into an `original/` subdirectory (overwriting any same-named file there) and the cleaned page is written as `<stem>.png`, so `image2ly <dir>` afterwards picks up exactly the cleaned pages in natural page order. Re-runs are idempotent: a raw already in `original/` is always the raw source and is never moved twice. Legacy `1 (original).jpg` backups from older scanprep runs are still recognized and migrate into `original/`.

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
uv run ly2music "../sheet/Minuet in G"          # directory holding <piece>.mid and <piece>.ly
uv run ly2music "Minuet in G"                    # bare title: looked up under sheet/, output/
uv run ly2music "path/to/piece.mid"              # a MIDI file (uses the sibling .ly when present)
```

A piece directory needs exactly one MIDI file; the LilyPond file with the same stem is used when present (otherwise the MIDI is played as written, without repeats or notation marks). If no `.mid` exists yet, compile the score first: `lilypond "<piece>.ly"`.

Options:

- `--title`, `-t` — title used for the output folder and file names (default: directory or MIDI name).
- `--output`, `-o` — directory that receives `<title>/` (default: `output`).
- `--seed` — random seed of the performance (default: 1847).
- `--tempo` — base tempo in BPM, overriding the score's tempo marking.
- `--steps perform,render,encode` — run specific steps (default: all).
- `--resume` — skip steps whose artifacts already exist.
- `--env-file` — path to a custom `.env` file.

### midi2ly

Converts a MIDI piano file to LilyPond. The input layout follows image2ly: a sub-directory under `output/` holds all starting, intermediate, and final files for one project, and the MIDI file you drop there is the starting point of the pipeline.

Place your MIDI file (`.mid` / `.midi`) inside `output/<title>/` and pass the song title / directory name:

```bash
# My Song.mid sits in output/My Song/
uv run midi2ly "My Song"
```

You can also pass an explicit directory or a single MIDI file directly (the file is copied into `output/<title>/` first, exactly like image2ly does with images):

```bash
uv run midi2ly path/to/project/
uv run midi2ly path/to/song.mid --title "My Song"
```

Exactly one MIDI file is expected per project directory; multiple MIDI files are an error rather than a guess.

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

- `--title`, `-t` — Song title override (default: directory or MIDI file name).
- `--chunk-seconds 20` — Target chunk duration in seconds (default: 20).
- `--midi-measures-2x-less` / `--no-midi-measures-2x-less` — Treat MuseScore's detected beat as half its value when structuring MIDI (eighth notes instead of quarter notes; note values and tempo are halved). On by default: transcription MIDIs make MuseScore's beat detection lock onto the fastest pulse, so a waltz would import at 173 bpm with quarter-note arpeggios spread over two measures instead of ~86 bpm with one eighth-note arpeggio per measure. The setting only affects MuseScore's human-performance path; cleanly quantized MIDI is structured exactly as before. Disable it for a MIDI whose detected beat is already the notated beat.
- `--midi-ops PATH` — MuseScore MIDI import operations file passed via `-M` (all MIDI import options: quantization, tuplets, voices, ...). Default: a generated file from `--midi-measures-2x-less`; `MSCORE_MIDI_OPS` in `.env` overrides.
- `--steps` — Comma-separated steps (`musicxml,lilypond` or `all`).
- `--resume` — Skip steps whose artifacts already exist.
- `--env-file PATH` — path to custom `.env` file.

Re-runs skip the LilyPond-produced MIDI export (`<title>.mid`, stem equal to the project directory) when looking for the input MIDI, so a finished project can be converted again after dropping a fresh `transcription.mid`.

### image2ly

Converts sheet music images (PNG or JPG) in a directory to LilyPond via OMR and deterministic translation. Supports single or multi-page scores:

Place your page images (e.g. `1.png`, `2.png` or `page1.png`, `page2.png`) inside `output/<title>/` and pass the song title / directory name:

```bash
# Process all page images inside output/Moonlight Sonata/
uv run image2ly "Moonlight Sonata"
```

You can also pass an explicit directory or a single image file directly:

```bash
uv run image2ly path/to/sheet/images/
uv run image2ly path/to/single_page.png --title "Song Title"
```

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
- `--title`, `-t` — Song title override (default: directory name).
- `--chunk-seconds 20` — Target chunk duration in seconds (default: 20).
- `--steps` — Comma-separated steps (`recognize,musicxml,lilypond` or `all`).
- `--resume` — Skip steps whose artifacts already exist.

Only top-level images are listed (subdirectories like `original/` are never scanned); legacy files whose stem ends with `(original)` (old scanprep backups) are ignored when listing pages.

### scanprep

Cleans raw, low-quality sheet-music scans (photocopies, phone photos, gray JPEGs) into uniform, OMR-ready pages, then feeds image2ly. Put the raw scans in a directory under `output/` (or anywhere) and pass the directory name, exactly like image2ly:

```bash
# Raw scans sit in output/Innocent/ (Innocent 1.jpg, Innocent 2.jpg, ...)
uv run scanprep "Innocent"

# Afterwards run OMR on the cleaned pages — same directory, same title
uv run image2ly "Innocent"
```

Processing is in place: each raw `Innocent 1.jpg` is moved as-is into `original/Innocent 1.jpg` and the cleaned page is written as `Innocent 1.png` with the original stem, so image2ly run on the same directory picks up exactly the cleaned pages in natural page order. Re-runs re-process from the `original/` raws and never move twice; with `--resume` already-cleaned pages are skipped entirely.

A single image file works too (it is copied into `output/<title>/` like image2ly does, then cleaned in place):

```bash
uv run scanprep "path/to/Innocent 1.jpg"
```

Options (defaults adapt per page; these override the automatic decisions):

- `--title`, `-t` — Song title override (default: directory or file name).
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
- `--resume` — Skip pages already cleaned in place (raw backed up + page exists).

## Output Artifacts

```
output/<title>/
├── <title>.expressive.mid      # Performance as MIDI (ly2music)
├── <title>.wav                 # Rendered 44.1 kHz stereo audio (ly2music)
├── <title>.mp3                 # Final encoding (ly2music)
├── <title>.ly                  # Final merged LilyPond score (matches template/base.ly)
├── <input>.mid                  # Starting MIDI input (midi2ly)
├── structured.musicxml         # Structured MusicXML from MuseScore (midi2ly)
├── recognized_001.musicxml     # Page 1 OMR output (image2ly)
├── recognized_002.musicxml     # Page 2 OMR output (image2ly)
├── recognized.musicxml         # Merged grand-staff MusicXML (image2ly)
├── 1.png                       # Restored page masters, original stems (scanprep)
├── original/                   # Preserved raw scans, original filenames (scanprep)
│   └── 1.jpg
├── scanprep/                   # scanprep QC artifacts
│   ├── preview.png             # Original | clean contact sheet
│   └── scanprep.json           # Per-page metrics + effective parameters
├── chunks/                     # Segmented MusicXML chunks
│   ├── chunk_001.musicxml
│   └── chunk_001.json
└── lilypond_chunks/            # Deterministically engraved LilyPond chunks
    ├── chunk_001.ly
    └── ...
```

## Layout

```
src/
├── ly2music/       # LilyPond + MIDI -> expressive piano MP3
├── music2ly/       # shared MusicXML / MusicXML->LilyPond core
├── midi2ly/        # MIDI -> MusicXML -> LilyPond
├── image2ly/       # sheet image -> MusicXML (OMR) -> LilyPond
└── scanprep/       # raw scan -> clean, OMR-ready pages
salamander/         # Salamander grand piano samples (ly2music)
tests/              # all tool tests
output/             # per-piece working/output directories
```

## Testing

```bash
cd tool
uv run pytest
```
