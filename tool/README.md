# tool

Local Python project for working with piano scores. It ships five atomic stage CLIs plus two thin linear wrappers (`sheet2ly`, `audio2ly`) over a shared core (`src/pianocore`: config, target selection, MusicXML handling, deterministic MusicXML-to-LilyPond conversion, wrapper orchestration, atomic file and report helpers):

- **audio2midi** — solo-piano audio (or a YouTube URL with the optional `audio` extra) -> raw MuScriptor MIDI on the local GPU. One stage: transcribe only.
- **midi2xml** — MIDI piano file -> optional MIDI cleaning -> MuseScore structuring -> structured MusicXML.
- **sheet2xml** — sheet-music PDF/page images -> optional light scan prep -> homr optical music recognition -> recognized MusicXML (per page + merged), optionally a derived plain MIDI.
- **xml2ly** — structured or recognized MusicXML -> MusicXML chunks -> deterministic LilyPond score.
- **ly2audio** — LilyPond score + its MIDI file -> expressive solo piano MP3 (score interpretation, performance engine, sampled renderer).
- **sheet2ly** — thin wrapper: `sheet2xml -> xml2ly` in one eyes-closed run.
- **audio2ly** — thin wrapper: `audio2midi -> midi2xml -> xml2ly` in one eyes-closed run.

MusicXML is the seam between the MIDI/audio route and the sheet-image route: `midi2xml` and `sheet2xml` both produce plain grand-staff MusicXML (`structured.musicxml` / `recognized.musicxml`), and both feed the same `xml2ly` converter with the same report/artifact conventions. That keeps OMR and MuseScore structuring interchangeable without a second engraving path, and lets the per-stage intermediate manifest show exactly which side needs manual correction.

```text
audio file / YouTube URL
        |
        v
   audio2midi  ---> transcribed.mid + audio2midi.report.json
        |
        v
   [inspect / promote: verify the raw transcription; promote the chosen
    generated file into sheet/<name>/ if it becomes the decided input]
        |
        v
   midi2xml    ---> cleaned.mid (when cleaning ran) + structured.musicxml +
        |           midi2xml.report.json
        v
   xml2ly      ---> chunks/ + lilypond_chunks/ + <title>.ly +
        |           xml2ly.report.json
        v
   [edit the LilyPond score manually; compile <title>.ly to MIDI if edited]
        |
        v
    ly2audio   ---> <title>.mp3 + <title>.expressive.mid + <title>.wav +
                   ly2audio.report.json

sheet PDF / page images (alternative MusicXML route)
        |
        v
   sheet2xml   ---> (prepped_001.png ... with --prep) + recognized_001.musicxml ... +
        |           recognized.musicxml (+ recognized.mid with --midi) +
        |           sheet2xml.report.json
        v
   xml2ly      ---> chunks/ + lilypond_chunks/ + <title>.ly +
                   xml2ly.report.json

wrapper shortcuts: sheet2ly = sheet2xml -> xml2ly; audio2ly = audio2midi -> midi2xml -> xml2ly
```

The stage boundary (inspect/promote, edit LilyPond) is the checkpoint. Each stage is atomic: it runs from start to finish every time and is rerun with new tuning parameters instead of resuming.

Each CLI runs from start to finish every time. There is **no** `--steps` and no `--resume`: re-running a stage rebuilds its outputs from scratch and replaces the previous good outputs only after the new run succeeds.

Install dependencies for the stages you need; heavy dependencies are isolated in extras and imported lazily:

```bash
uv sync                                   # shared core only - everything midi2xml and xml2ly need (midi2xml drives the external MuseScore CLI)
uv sync --extra audio                     # optional YouTube URL download for audio2midi (yt-dlp); MuScriptor itself runs via `uvx`
uv sync --extra sheet                     # optional PDF rasterization and --prep scan cleanup for sheet2xml (pypdfium2 + Pillow + OpenCV + NumPy); homr itself runs via `uvx`
uv sync --extra dev                       # development and test dependencies (pytest)
uv sync --extra audio --extra dev         # both
```

## Workspace layout

`sheet/<name>/` holds the authoritative, read-only inputs for a piece (`.mid`, `.mp3`, `.wav`, `.ly`, `.pdf`, ...). Each input target is identified by its opaque file stem `<name> (<source>)` (treated verbatim as `title`, never split or parsed). Tools never modify files in the piece directory: generated artifacts go under a sibling directory named after the target:

```
sheet/<name>/
├── <name> (<source_1>).mp3      # authoritative input (read-only for tools)
├── <name> (<source_1>).mid
├── <name> (<source_1>).ly
├── <name> (<source_1>)/         # all generated artifacts for this target
│   ├── <downloaded audio>.<ext> # audio2midi URL input only (original format kept)
│   ├── transcribed.mid          # raw MuScriptor output (audio2midi)
│   ├── audio2midi.report.json   # audio2midi stage report
│   ├── cleaned.mid              # midi2xml cleaning output (only when cleaning ran)
│   ├── structured.musicxml      # midi2xml structuring output
│   ├── midi2xml.report.json     # midi2xml stage report
│   ├── recognized_001.musicxml  # sheet2xml per-page homr output
│   ├── recognized.musicxml      # sheet2xml merged seam artifact
│   ├── recognized.mid           # sheet2xml --midi derived plain two-track MIDI
│   ├── prepped_001.png          # sheet2xml --prep preprocessed page image
│   ├── sheet2xml.report.json    # sheet2xml stage report
│   ├── chunks/                  # xml2ly MusicXML chunks
│   ├── lilypond_chunks/         # xml2ly engraved LilyPond chunks
│   ├── <title>.ly               # xml2ly LilyPond output
│   ├── xml2ly.report.json       # xml2ly stage report
│   ├── sheet2ly.report.json     # sheet2ly wrapper manifest report (or .failed)
│   ├── audio2ly.report.json     # audio2ly wrapper manifest report (or .failed)
│   ├── <title>.expressive.mid   # ly2audio intermediates
│   ├── <title>.wav
│   ├── <title>.mp3              # ly2audio final output
│   └── ly2audio.report.json
└── <name> (<source_2>)/
    └── ...
```

Promote a generated file to `sheet/<name>/` manually when it becomes the decided input for the next stage or for the repository.

### Atomic writes and overwrite semantics

Each stage builds every new output as a temp file in the same directory (and, for `xml2ly`'s `chunks/` and `lilypond_chunks/`, as a temp sibling directory) and swaps it over the previous output only after the whole stage succeeds. Primary outputs are never deleted at the start of a run: a failed, timed-out or interrupted rerun leaves the previous good `transcribed.mid`, `cleaned.mid`, MusicXML (including `recognized_*.musicxml`/`recognized.musicxml`), `.ly`, chunk directories, MP3/intermediates and the last successful `<stage>.report.json` byte-identical. URL downloads likewise write to a temp name and replace the previous download only on success.

A failed run writes `<stage>.failed.report.json` (`"status": "failed"`, `"error"`, parameters attempted, and hashes of any artifacts actually left on disk), so the last successful report and provenance survive. The next successful run removes the stale `<stage>.failed.report.json`. If a final replace or cleanup fails (for example a file locked by another app on Windows), the error names the affected output path instead of being swallowed. A stage refuses to run if one of its output paths would overwrite its own input file. Inputs are never modified.

### Stage reports

Every run writes a report in the target work directory: `<stage>.report.json` on success (`audio2midi.report.json`, `midi2xml.report.json`, `sheet2xml.report.json`, `xml2ly.report.json`, `ly2audio.report.json`, `sheet2ly.report.json`, `audio2ly.report.json`) and `<stage>.failed.report.json` on failure (for example `midi2xml.failed.report.json`). Reports contain:

- the stage name, status (`ok` / `failed`), UTC timestamp and runtime in seconds;
- input path(s) with SHA-256 and size (URL inputs also record the URL and the downloaded file);
- output path(s) with SHA-256 and size (directories are expanded to their files; failed reports list what is actually on disk);
- every effective parameter value used, including defaults and env/config values that took effect, plus the effective `--select` value and `title_source` (`flag` or `derived`);
- `available_parameters`: each tuning parameter with its name, default and one-line description mirroring `--help`;
- external tool versions where obtainable (MuScriptor model size/options, version if obtainable, and exact MuScriptor argv; MuseScore version and exact MuseScore argv; FFmpeg version; music21 version for `xml2ly`; the `gpu_device_present` field reports nvidia-smi device presence, not proof that CUDA was used);
- `source_type` where relevant: `midi2xml` records `midi-structured`; `sheet2xml` records `sheet-omr`; `xml2ly` records the input MusicXML source type from a sibling stage report whose recorded output SHA-256 matches the input (`midi-structured` for `midi2xml` output, `sheet-omr` for `sheet2xml` output, otherwise `unknown`);
- stage statistics (audio duration, detected tempo/time signature and read-back MIDI track note counts for audio2midi; cleaning statistics and measure count for midi2xml; per-page input/output hashes, note/measure/rest counts, timings, argv, prep measurements, derived-MIDI labels/source hash and merged totals for sheet2xml; measure/chunk counts for xml2ly; note events, duration and warnings for ly2audio), plus a top-level `warnings` list where a stage produces manual-correction worklists (sheet2xml).
- wrapper reports (`sheet2ly`, `audio2ly`) additionally contain `manifest`/`stages` entries per stage with exact argv, inputs, every output artifact with size and short SHA-256 plus an inspect hint, key statistics, warnings, report path, and `final_output`; top-level `warnings` aggregates validator warnings from stages so the worklist size is visible immediately. Wrapper reports record the resolved target/title/select/env-file and forwarded parameter values; stage reports remain authoritative for effective parameters.

### Multiple targets in one piece

A piece directory may contain more than one variant (for example `v1.mid`/`v1.ly` and `v2.mid`/`v2.ly`, or two audio recordings). Each stage looks for its own input type, so a directory containing both audio and MIDI is unambiguous per stage:

- `audio2midi` treats each top-level audio file (`.mp3`, `.wav`, `.flac`, `.m4a`, `.ogg`, plus `.opus`/`.webm` for downloaded audio) as one target.
- `midi2xml` treats each top-level `.mid`/`.midi` stem as one target (skipping a LilyPond-produced `<piece>.mid` export when other MIDI inputs are present).
- `sheet2xml` treats each top-level PDF as one target (PDFs take precedence over loose page images in the same directory); without PDFs it groups page images into page sets by stripping trailing page numbers (`1.png`/`2.png`, `page1.png`), sorted naturally. An explicit image file processes that image only.
- `xml2ly` treats each top-level `.musicxml`/`.xml`/`.mxl` file as one target.
- `ly2audio` treats each top-level `.mid`/`.midi` stem as one target, paired with a same-stem `.ly` when present.

When multiple targets are present, interactive runs prompt:

```
Multiple targets found in sheet/sample:

  [1] v1  (.mid, .ly)
  [2] v2  (.mid, .ly)

Select target [1-2], or q to cancel:
```

Non-interactive runs (scripts, CI, piped stdin) never block: they exit with the numbered list and require `--select <name|index>`:

```bash
uv run ly2audio "sample" --select v1
```

Passing the exact file path (for example `sheet/sample/v1.mid` or `sheet/sample/v2.ly`) also targets it directly without prompting.

## Common CLI interface

All five stages share:

- `target` — bare piece name (looked up under `sheet/`), piece directory, or explicit input file path (a YouTube URL for `audio2midi`). If an explicit input file's parent directory is already a stage target work directory (it contains any `<stage>.report.json`, including legacy report directories), that directory is reused as the work directory and its name is used as the default title instead of the file stem (so `midi2xml ".../<target>/transcribed.mid"`, `sheet2xml ".../<target>/page.png"` and `xml2ly ".../<target>/structured.musicxml"` write into `.../<target>/` without `--title`). Piece-name and piece-directory resolution are unchanged.
- `--title`, `-t` — title override (default: opaque target name, e.g. input file stem or reused target directory name).
- `--select` — target name, stem, or 1-based index when multiple inputs are present.
- `--env-file PATH` — path to a `.env` file. Default: `.env` discovered from the working directory. A missing explicitly specified `--env-file` is a hard error. Unknown keys in an env file warn on stderr and are ignored (so unrelated entries like `HF_TOKEN` do not break tooling); `HF_TOKEN` and `HUGGING_FACE_HUB_TOKEN` are allowlisted silently. Precedence: explicit CLI/programmatic arguments > already-set process environment > `.env` file values.

`--help` groups tuning parameters with their defaults.

## Pipelines

### audio2midi pipeline (1 stage)

Turns a solo-piano audio recording into raw `transcribed.mid` via MuScriptor **large** running locally on the GPU, plus `audio2midi.report.json`.

1. **Download (URL input only)** — `yt-dlp` (optional `audio` extra) downloads the best audio into the target work directory, never the piece root, keeping the original format (`.opus`/`.m4a`/`.webm`/...); it is not re-encoded to MP3. The download goes to a hidden temp name and replaces the previous download only on success. Without `yt-dlp` the error names the exact `uv sync --extra audio` command.
2. **Transcribe** — MuScriptor via `uvx` (external; progress streamed to stderr). Defaults: model `large` (`MUSCRIPTOR_MODEL`), `--instruments acoustic_piano`, no quantization (MuScriptor's detected tempo map and time signature are preserved). Pass-through flags (`--bpm`, `--beats-per-bar`, `--first-downbeat`, `--quantize/--no-quantize`, `--grid`) are forwarded only when set. The raw MIDI is written to a temp file and renamed to `transcribed.mid` only on success. A timeout kills the whole process tree (on Windows `taskkill /T`, on POSIX the process group), so a timed-out `uvx` cannot leave a CUDA child process behind. The report records the exact MuScriptor argv and version when obtainable.

No MIDI passthrough: use `midi2xml` for MIDI input.

### midi2xml pipeline (1 stage, two internal phases)

Turns a MIDI piano file into structured MusicXML, optionally cleaning it first. Output is `structured.musicxml` plus `midi2xml.report.json`, and `cleaned.mid` only when cleaning ran.

1. **Cleaning (optional)** — controlled by `--clean/--no-clean` with default **auto**: cleaning runs only when a sibling `audio2midi.report.json` parses, has `status` `ok`/`success`, and its recorded `transcribed.mid` output SHA-256 matches the actual input MIDI's SHA-256 (`auto: audio2midi report matches input hash`). Otherwise it stays off with a reason: `auto: sibling report found but input hash differs (manually edited or different file)`, `auto: sibling report is a failed run`, or `auto: no audio2midi report next to input`. `--clean` or `--no-clean` overrides every auto case; the report records whether cleaning ran and why. `cleaned.mid` is produced only when cleaning ran.
   - Select piano track(s) (piano program 0-7 or "piano" in the track name); drop and report non-piano tracks. If none is identifiable as piano, keep all note tracks merged and say so in the report.
   - Notes still open at end of track are closed at the track end and counted as `unclosed_notes_closed` (not silently dropped).
   - Same-pitch notes that overlap or are separated by a gap under `--merge-gap-ms` (default 30 ms) are merged, repairing 5-second chunk shredding; repeated notes above the threshold are preserved. Count merges in the report.
   - Notes shorter than `--min-note-ms` (default 30 ms) are dropped and counted. No velocity filtering (MuScriptor velocity is constant and meaningless; original velocities are carried through).
   - Tempo map, time signature and key signature events are preserved in `cleaned.mid`. The tempo map is written to both the conductor track and the piano track because MuseScore ignores tempo meta events in a conductor track without notes.
   - Pedal (CC64) and other performance controllers (other control changes, pitch wheel) from the selected piano track(s) are preserved through cleaning and reported (`pedal`, `preserved_controllers`). No pedal events are added or inferred in v1: if the raw MIDI has none, the report says so; pedal inference from harmony/barlines is a later iteration.
2. **Structure** — MuseScore CLI (`mscore`) infers tempo/time signature, assigns hands across two staves, splits polyphonic voices, detects tuplets, and exports grand-staff MusicXML (`structured.musicxml`). The report records the MuseScore version and the exact external argv. `source_type` is recorded as `midi-structured`.

### sheet2xml pipeline (1 stage)

Turns a sheet-music PDF or page images into recognized MusicXML without MIDI. Outputs are `recognized_001.musicxml`, `recognized_002.musicxml`, ... (one per page), the merged `recognized.musicxml`, and `sheet2xml.report.json`; with `--prep` it also writes `prepped_001.png`..., and with `--midi` it derives `recognized.mid`.

1. **Pages and optional prep** — a PDF is rasterized at `--dpi` (default 300) via `pypdfium2` + `Pillow` from the optional `sheet` extra, imported lazily (if missing, the error names `uv sync --extra sheet`). Page images are passed as-is. With `--prep` (default off) each page goes through a light adaptive scan-cleanup subset: Hough-line deskew (trusted up to `--max-skew`, default 3 degrees), morphological-background illumination flattening (skipped when the background is flat), and isolated-noise removal (only lone dark pixels with no dark 3x3 neighbor, so 1px staff lines and musical dots survive). Kernel sizes derive from measured staff-line spacing; every step is measurement-gated and recorded as applied/skipped with per-page skew, staff spacing and noise in the report. Prepped PNGs stay in the work dir for manual inspection. `--prep` needs OpenCV/NumPy (in the `sheet` extra, lazily imported); without `--prep` sheet2xml never imports `cv2`. Use `--prep` for dirty scans/photos, and keep it off for clean digital pages (the default path leaves clean pages pixel-unchanged). Each page image is copied into a temporary directory under an ASCII filename (`image.<ext>`) because Windows OpenCV has trouble with non-ASCII paths; homr runs with cwd there.
2. **OMR** — `homr` runs as an external subprocess per page via `uvx` (not a Python dependency; AGPL). Fixed argv: `uvx --no-config --default-index https://pypi.org/simple --python 3.12 --from "homr[cpu]==1.0.0" homr image.<ext>` (verified with homr 1.0.0 on Windows on 2027-01-01: base `homr` lacks onnxruntime, `homr[cpu]` installs CPU ONNX Runtime, `--python 3.12` matches homr's `>=3.11,<3.16` requirement, `--no-config`/`--default-index` bypass local uv index config, and the version is pinned for reproducibility). Per-page `--timeout` defaults to 1800 s; a non-zero exit, timeout, or missing MusicXML aborts the stage with the exact argv and the last 2000 characters of stderr, never falling back to another engine. v1 is homr only: oemer is not installed in the `sheet` extra and there is no `--omr-backend` option.
3. **Merge** — homr emits a single-part two-staff MusicXML with `<backup>` interleaving; the grand-staff split separates RH/LH before merging, measures are renumbered sequentially across pages, and a per-page staff measure-count mismatch is reported as a warning naming page and staff counts instead of drifting silently.
4. **Derived MIDI (optional, `--midi`, default off)** — derives a plain quantized two-track `recognized.mid` (RH/LH tracks/channels) from the merged `recognized.musicxml`: tempo and time signature from the score, no humanize, no auto-pedal, repeats not unrolled, ties merged into sounding notes. The report labels it derived with the source MusicXML SHA-256 and note/tie statistics. Failure to derive MIDI fails the stage only when `--midi` was requested, preserving previous outputs/report.
5. **Validation (warnings, never fail stage)** — the report's top-level `warnings` list is a manual-correction worklist with measure numbers: per-measure beat-sum vs active time signature, broken tie chains, octave outliers vs staff, and cheap accidental sanity. A plausible pickup (first measure shorter than the time signature and complemented by a short final measure on the same page) suppresses the beat-sum warnings rather than flagging the split measure; a pickup split across separate pages is a documented false-positive case. Confidence scoring is not available through homr's supported CLI and is not fabricated; `statistics.confidence.available` is `false` with a note explaining the gap.

### xml2ly pipeline (1 stage, two internal phases)

Turns a MusicXML piano score into LilyPond (`<title>.ly`) plus `xml2ly.report.json`.

1. **Chunk** — music21 segments the score into `chunks/` (MusicXML + per-chunk JSON) under the target work directory. Results are staged in temp sibling directories and swapped into place only after the whole stage succeeds.
2. **Engrave** — a deterministic syntax engine translates each chunk into a fragment under `lilypond_chunks/` and merges them into template-conforming LilyPond notation (`<title>.ly`) with the same title/template/PianoStaff layout for both `midi2xml`'s `structured.musicxml` and `sheet2xml`'s `recognized.musicxml`.

Converter behavior: the score tempo is emitted as `\tempo 4 = <bpm>`; mid-score key and time signature changes are emitted in the measure stream (including changes at a chunk boundary) rather than only the first measure being treated as global; single-staff MusicXML is rejected clearly instead of duplicating the part into both hands; scores with more than two staves/parts are rejected clearly instead of silently dropping extra staves.

Chunking is **load-bearing for converter output**, not historical: the chunk MusicXML is re-notated through music21 (`makeNotation=True`) and translated per chunk. Converting `structured.musicxml` whole in one pass changes the LilyPond output (for the Baihu transcript golden, 13 of 63 lines differ: spurious empty voices/leading rests and misplaced clef changes), and a whole-score music21 re-export still differs from the chunked golden. Keeping chunking inside `xml2ly` preserves byte-identical `.ly` output from `midi2xml`'s `structured.musicxml`; `--chunk-seconds` controls the chunk size and the `chunks/`/`lilypond_chunks/` artifacts live with `xml2ly`.

`xml2ly.report.json` records `source_type` from a sibling stage report whose recorded output hash matches the input MusicXML (`midi-structured` for `midi2xml` output, `sheet-omr` for `sheet2xml` output, otherwise `unknown`).

### ly2audio pipeline (1 stage)

Turns a LilyPond score and its MIDI export into an expressive solo piano **MP3**, fully locally (no AI, no API). It replicates the pilot's three-layer approach:

1. **Score interpretation** — the `.mid` is the authoritative note source (pitches, rhythms); the `.ly` supplies what MIDI loses: repeat structure (volta repeats and alternative endings are unfolded), partial measures, tempo markings, dynamics and hairpins, ties, slurs, articulations and fermatas.
2. **Performance engine** — a deterministic, rule-based "virtual pianist" (`src/ly2audio/performance.py`): phrase-level tempo and dynamic arcs with small breaths at phrase ends, a ritardando into the final bar, repeated passages played slightly softer and faster, per-beat pulse shaping, metric strength per hand, a melody/accompaniment balance, independent hand timing, articulation by note length and slurs, and a little micro-timing noise (seeded, so a performance is reproducible).
3. **Instrument renderer** — a sampler over the Salamander (Yamaha C5) grand piano recordings in `salamander/`: pitch-shifting of the sampled minor thirds, velocity-dependent tone colour, damper release, keyboard-position stereo pan, a synthetic recital-room reverb, and dynamics-preserving normalisation. FFmpeg encodes the WAV to MP3. Intermediates are `<title>.expressive.mid` and `<title>.wav`; the final output is `<title>.mp3`.

## Prerequisites

| Dependency | Required for | Install |
|------------|--------------|---------|
| [uv](https://docs.astral.sh/uv/) | Python environment & package management | `curl -LsSf https://astral.sh/uv/install.sh \| sh` or `./setup.sh` |
| [MuseScore](https://musescore.org/) | MIDI -> MusicXML structuring (`midi2xml`) | `brew install --cask musescore` / `apt install musescore3` / set `MSCORE_BIN` |
| [MuScriptor](https://huggingface.co/MuScriptor) / `uvx` | Audio -> MIDI transcription (`audio2midi`) | Run externally via `uvx` (nothing to install into this project); weights download on first use |
| [homr](https://github.com/liebharc/homr) / `uvx` | Sheet image/PDF -> MusicXML OMR (`sheet2xml`) | Run externally via `uvx --from "homr[cpu]==1.0.0"` (fixed argv in the stage; nothing to install into this project); ONNX models download on first use |
| `pypdfium2` + `Pillow` + `OpenCV` + `NumPy` (optional `sheet` extra) | PDF page rasterization and `sheet2xml --prep` scan cleanup (image OMR without prep needs no extra) | `uv sync --extra sheet` |
| [NVIDIA GPU](https://www.nvidia.com/) + CUDA-capable PyTorch | Fast `large` model transcription (`audio2midi`) | Windows: `uvx --torch-backend=cu128` is used by default (`MUSCRIPTOR_TORCH_BACKEND` overrides); Linux/macOS: unset, uvx's default wheel is used; MuScriptor picks CUDA automatically when available |
| Hugging Face license + auth | Gated MuScriptor weights (`audio2midi`) | Accept the license at https://huggingface.co/MuScriptor/muscriptor-large (and `/small`, `/medium` as needed), then run `uvx hf auth login` or set `HF_TOKEN` |
| [LilyPond](https://lilypond.org/) (optional) | Compile generated `.ly` -> PDF | `brew install lilypond` / `apt install lilypond` / Windows installer |
| [FFmpeg](https://ffmpeg.org/) | MP3 encoding and audio sampling (`ly2audio`); audio probing (`audio2midi`) | `brew install ffmpeg` / `apt install ffmpeg` / Windows installer, or set `FFMPEG_BIN` |
| [yt-dlp](https://github.com/yt-dlp/yt-dlp) (optional) | YouTube URL input for `audio2midi` | `uv sync --extra audio` |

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

### audio2midi

```bash
# 白桦林 (YouTube -Yrgmqms4pk).mp3 sits in sheet/白桦林/
uv run audio2midi "白桦林"

# explicit audio file or directory
uv run audio2midi ../sheet/白桦林/白桦林.mp3
uv run audio2midi ../sheet/白桦林/

# YouTube URL (needs yt-dlp: uv sync --extra audio); audio is downloaded into
# sheet/<name>/<target>/ in its original format, never into the piece root.
# Without --title the video id is used as the piece/target name.
uv run audio2midi "https://www.youtube.com/watch?v=..." --title "白桦林"

# choose one of multiple audio targets non-interactively
uv run audio2midi "Piece" --select 2
```

Options:

- `--title`, `-t` — title override (default: opaque target name, e.g. file stem).
- `--select` — target name, stem, or 1-based index when a piece has multiple audio files.
- `--model` — MuScriptor model size (`small`, `medium`, `large`; default: `MUSCRIPTOR_MODEL` env or `large`).
- `--instruments` — MuScriptor `--instruments` value; empty string disables conditioning (default: `MUSCRIPTOR_INSTRUMENTS` env or `acoustic_piano`).
- `--bpm`, `--beats-per-bar`, `--first-downbeat`, `--quantize/--no-quantize`, `--grid` — forwarded to MuScriptor only when set (default: no quantization; MuScriptor's detected tempo map and time signature are preserved).
- `--env-file PATH` — path to custom `.env` file.

Artifacts go under `sheet/<name>/<target>/`: downloaded audio (if any, original format), `transcribed.mid` (raw MuScriptor output), `audio2midi.report.json`. Authoritative inputs in `sheet/<name>/` stay untouched.

If MuScriptor stops with a Hugging Face gating/authentication error, audio2midi prints the accept-license page for the selected model and `uvx hf auth login`, exits cleanly, and leaves the previous `transcribed.mid` and last successful report untouched (writing `audio2midi.failed.report.json` instead).

MuScriptor's tempo/meter detection also needs beat_this's `final0` checkpoint on first use (cached by torch.hub at `~/.cache/torch/hub/checkpoints/beat_this-final0.ckpt`, about 81 MB). audio2midi prefetches that same official file with a known SHA-256 check. If the checkpoint host's TLS certificate fails verification (for example an expired certificate), it retries that download without certificate verification and still verifies the pinned hash before MuScriptor uses it. Set `MUSCRIPTOR_SKIP_BEAT_CHECKPOINT=1` to opt out of the prefetch. This workaround was verified against MuScriptor 0.4.0 and should be removed once the checkpoint host's certificate is renewed.

### midi2xml

Converts a MIDI piano file to structured MusicXML. The input layout follows the authoritative `sheet/<name>/` convention.

```bash
# My Song.mid sits in sheet/My Song/
uv run midi2xml "My Song"
uv run midi2xml ../sheet/My\ Song/
uv run midi2xml ../sheet/My\ Song/My\ Song.mid

# Cleaning is auto-enabled on a MuScriptor transcript when audio2midi.report.json
# is a sibling AND its recorded transcribed.mid hash matches the input, and stays
# disabled on a manually sourced or manually edited MIDI. Because the input file
# is inside the audio2midi target work directory, midi2xml reuses that directory
# and derives the default title from it (no nested transcribed/ directory):
uv run midi2xml ../sheet/白桦林/白桦林\ \(YouTube\ -Yrgmqms4pk\)/transcribed.mid

# Force cleaning on/off explicitly, or adjust the cleaning thresholds:
uv run midi2xml "My Song" --clean
uv run midi2xml "My Song" --no-clean
uv run midi2xml "My Song" --merge-gap-ms 30 --min-note-ms 30
```

Options:

- `--title`, `-t` — song title override (default: opaque target name, e.g. MIDI file stem or reused target directory name).
- `--select` — target name, stem, or 1-based index when a piece has multiple MIDI inputs.
- `--clean/--no-clean` — run MIDI cleaning before structuring (default: **auto** - on only when a sibling `audio2midi.report.json` is successful and its recorded `transcribed.mid` hash matches the input MIDI; off otherwise).
- `--merge-gap-ms 30` — merge same-pitch notes overlapping or separated by a gap under this threshold (default: 30 ms).
- `--min-note-ms 30` — drop notes shorter than this after cleaning (default: 30 ms).
- `--midi-measures-2x-less` / `--no-midi-measures-2x-less` — treat MuseScore's detected beat as half its value when structuring MIDI (eighth notes instead of quarter notes; note values and tempo are halved). On by default: transcription MIDIs make MuseScore's beat detection lock onto the fastest pulse, so a waltz would import at 173 bpm with quarter-note arpeggios spread over two measures instead of ~86 bpm with one eighth-note arpeggio per measure. The setting only affects MuseScore's human-performance path; cleanly quantized MIDI is structured exactly as before. Disable it for a MIDI whose detected beat is already the notated beat.
- `--midi-ops PATH` — MuseScore MIDI import operations file passed via `-M` (all MIDI import options: quantization, tuplets, voices, ...). Default: a generated file from `--midi-measures-2x-less`; `MSCORE_MIDI_OPS` in `.env` overrides.
- `--env-file PATH` — path to custom `.env` file.

Outputs go under `sheet/<name>/<target>/`: `structured.musicxml`, `midi2xml.report.json`, and `cleaned.mid` when cleaning ran.

### sheet2xml

Converts sheet-music PDF pages or page images to recognized MusicXML.

```bash
# PDF or grouped image page set in sheet/Water/
uv run sheet2xml "Water"
uv run sheet2xml ../sheet/Water/

# explicit PDF (all pages) or explicit image (that image only)
uv run sheet2xml ../sheet/Water/score.pdf
uv run sheet2xml ../sheet/Water/page\ 1.png

# select one of multiple PDFs/page sets non-interactively
uv run sheet2xml "Water" --select 1
```

Options:

- `--title`, `-t` — song title override (default: opaque target name, e.g. PDF/page-set stem or reused target directory name).
- `--select` — target name, stem, or 1-based index when a piece has multiple PDFs or page sets.
- `--dpi 300` — PDF rasterization resolution in DPI (images are passed as-is; default: 300).
- `--prep` — run light adaptive scan prep before OMR (deskew, illumination flatten, isolated-noise removal; default: off; needs the `sheet` extra).
- `--max-skew 3` — trust deskew estimates up to this many degrees (default: 3; only with `--prep`).
- `--timeout 1800` — per-page homr timeout in seconds (default: 1800).
- `--midi` — derive a plain quantized two-track `recognized.mid` (RH/LH) from merged `recognized.musicxml` (default: off).
- `--env-file PATH` — path to custom `.env` file.

Outputs go under `sheet/<name>/<target>/`: `recognized_001.musicxml` ... per page, merged `recognized.musicxml`, `sheet2xml.report.json` (per-page hashes/counts/timings/argv/prep measurements, merged totals, homr version, validator warnings, `source_type: "sheet-omr"`), plus `prepped_001.png`... with `--prep` and `recognized.mid` with `--midi`.

### xml2ly

Converts a MusicXML piano score to LilyPond. Input may be a piece name, piece directory, or explicit `.musicxml`/`.xml`/`.mxl` file.

```bash
# piece name or directory with top-level MusicXML
uv run xml2ly "My Song"
uv run xml2ly ../sheet/My\ Song/

# explicit MusicXML inside a stage target work directory reuses that directory
# and derives the default title from the target name (not the file stem)
uv run xml2ly ../sheet/白桦林/白桦林\ \(YouTube\ -Yrgmqms4pk\)/structured.musicxml

# sheet-image route: recognized.musicxml from sheet2xml
uv run xml2ly ../sheet/水晶/水晶\ \(EveryonePiano\ 313\)/recognized.musicxml

# choose one of multiple MusicXML inputs non-interactively
uv run xml2ly "My Song" --select 1
```

Options:

- `--title`, `-t` — song title override (default: opaque target name, e.g. MusicXML file stem or reused target directory name).
- `--select` — target name, stem, or 1-based index when a piece has multiple MusicXML inputs.
- `--chunk-seconds 20` — target chunk duration in seconds (default: 20). Chunking is kept because it is load-bearing for byte-identical converter output.
- `--env-file PATH` — path to custom `.env` file.

Outputs go under `sheet/<name>/<target>/`: `<title>.ly`, `chunks/`, `lilypond_chunks/`, and `xml2ly.report.json`.

### sheet2ly (linear wrapper)

Runs `sheet2xml -> xml2ly` in one command, from scratch, in order. There is no resume, checkpoint skipping, `--force`, or `--dry-run`; rerunning a whole piece is the intended workflow.

```bash
uv run sheet2ly "Water"
uv run sheet2ly ../sheet/Water/score.pdf --title "Water" --sheet-prep --sheet-midi
uv run sheet2ly "Water" --sheet-max-skew 2.5 --xml-chunk-seconds 15
```

Minimal forwarded knobs: `--sheet-prep`, `--sheet-max-skew`, `--sheet-midi`, `--xml-chunk-seconds`; target options `--title/-t`, `--select`, `--env-file`. Help is grouped by stage and states that any other knob belongs to the atomic stage (`uv run sheet2xml --help`, `uv run xml2ly --help`).

### audio2ly (linear wrapper)

Runs `audio2midi -> midi2xml -> xml2ly` in one command, from scratch, in order (no resume/force/dry-run).

```bash
uv run audio2ly "白桦林"
uv run audio2ly ../sheet/My\ Song/My\ Song.mp3 --audio-model large
uv run audio2ly "My Song" --midi-no-clean --midi-merge-gap-ms 45 --xml-chunk-seconds 15
```

Minimal forwarded knobs: `--audio-model`, `--audio-instruments`, `--midi-clean`/`--midi-no-clean`, `--midi-merge-gap-ms`, `--xml-chunk-seconds`; target options `--title/-t`, `--select`, `--env-file`.

### Wrapper target resolution, failure safety, and manifest

Both wrappers resolve the target/title/select/env-file once, then invoke each stage as a subprocess (`python -m <stage> ...`) with its own report, failure safety, and exit code; later stages receive explicit files inside the shared work directory so every artifact lands together. The wrapper records exact argv per stage in `<wrapper>.report.json` (or `<wrapper>.failed.report.json`, preserving the previous successful wrapper report).

On success and failure the wrapper prints an aligned ASCII-only plain-text manifest and writes the same structured inventory into the wrapper report. Per stage it shows status/runtime, exact argv, input paths with size/short SHA-256, every output artifact path with size and short SHA-256 plus an inspect hint (MusicXML -> open in MuseScore; MIDI -> play/import; `.ly` -> compile/read; report -> parameters and warnings; prepped image -> open in an image viewer), key statistics (notes, measures, chunks, cleaning merges/drops, derived-MIDI counts, validator warning count), warnings count plus report pointer (warnings are verbatim in the wrapper report and aggregated at top level), and the stage report path. The final `.ly` is highlighted as `FINAL OUTPUT`.

On failure the wrapper stops at the first failing stage, exits with that stage's exit code, prints the failed stage name, its failed report path, the exact single-stage reproduce command, and the partial manifest marking the failed stage and every stage not run. Stages build temps first and swap last; per-file OS replaces are not a cross-file transaction, so a crash during the final swap window can leave mixed-generation files (reported as a known limitation rather than hidden).

### ly2audio

```bash
uv run ly2audio "../sheet/Minuet in G"          # piece dir holding <name> (<source>).mid and <name> (<source>).ly
uv run ly2audio "Minuet in G"                    # bare piece name: looked up under sheet/
uv run ly2audio "../sheet/Minuet in G/piece.mid" # a MIDI/LilyPond file (sibling .ly used when present)
uv run ly2audio "sample" --select v1             # choose one of multiple targets non-interactively
uv run ly2audio "Minuet in G" --seed 7 --tempo 96
```

A piece is identified by a top-level `.mid`/`.midi` (with a same-stem `.ly` used when present; otherwise the MIDI is played as written, without repeats or notation marks). If no `.mid` exists yet, compile the score first: `lilypond "<name> (<source>).ly"`.

Options:

- `--title`, `-t` — title override (default: opaque target name, e.g. MIDI file stem).
- `--select` — target name, stem, or 1-based index when a piece has multiple inputs.
- `--seed` — random seed of the performance (default: 1847).
- `--tempo` — base tempo in BPM, overriding the score's tempo marking.
- `--env-file PATH` — path to custom `.env` file.

Outputs go to `sheet/<name>/<target>/`: `<title>.mp3`, plus intermediates `<title>.expressive.mid`, `<title>.wav`, and `ly2audio.report.json`.

### Environment (`.env` or shell), all optional

- `MSCORE_BIN` — MuseScore binary path (`midi2xml`).
- `MSCORE_MIDI_OPS` — MuseScore MIDI import operations file (`midi2xml`).
- `FFMPEG_BIN` — FFmpeg binary (`ly2audio`, audio probing).
- `SALAMANDER_DIR` — Salamander grand piano samples directory (default: `salamander/` next to the project).
- `MUSCRIPTOR_MODEL` — MuScriptor model size (default `large`).
- `MUSCRIPTOR_TORCH_BACKEND` — uvx `--torch-backend` value (default `cu128` on Windows, unset elsewhere).
- `MUSCRIPTOR_BIN` — path to a locally installed `muscriptor` binary (overrides `uvx`; run as `$MUSCRIPTOR_BIN transcribe ...`).
- `MUSCRIPTOR_INSTRUMENTS` — MuScriptor `--instruments` value (default `acoustic_piano`; set empty to disable conditioning).
- `MUSCRIPTOR_SKIP_BEAT_CHECKPOINT` — set to `1` to skip the beat_this checkpoint prefetch.

### MuScriptor limitations and license

MuScriptor code is MIT licensed; its model weights are **CC BY-NC 4.0**, gated on Hugging Face, and intended here for personal non-commercial use. Weights are downloaded and cached automatically on first use by MuScriptor (under `~/.cache/muscriptor/`); nothing is vendored into this repository. You must accept the license once per model size (for example https://huggingface.co/MuScriptor/muscriptor-large) and authenticate (`uvx hf auth login`, or `HF_TOKEN`).

Known transcription limitations: no velocity information (every note has the same velocity); no pedal track; audio is processed in 5-second chunks, so sustained notes crossing chunk boundaries can be split or re-attacked and durations can be shredded (mitigated by cleaning's merge threshold); same-pitch overlapping notes are merged by MuScriptor's tokenizer; output may contain multiple instrument tracks (default `--instruments acoustic_piano` restricts decoding to piano); beat/meter detection is best-effort and falls back to a placeholder 120 BPM with no time signature when no beats are found.

### sheet-image route

```bash
# one command, eyes-closed
uv run sheet2ly "Water" --sheet-prep --sheet-midi
# or stage by stage
uv run sheet2xml "Water"                              # -> recognized.musicxml + sheet2xml.report.json
uv run xml2ly "../sheet/Water/<target>/recognized.musicxml"  # -> <title>.ly + xml2ly.report.json
```

For dirty scans/photos enable `--prep` (deskew up to `--max-skew`, illumination flatten, isolated-noise removal); for clean digital pages keep `--prep` off (default) so pages pass through unchanged. `--midi` additionally derives a plain quantized two-track `recognized.mid`; it is labeled derived with the source MusicXML hash and is optional.

`xml2ly.report.json` records `source_type: "sheet-omr"` when the sibling `sheet2xml.report.json` hash-matches `recognized.musicxml`. Sheet OMR is an alternative MusicXML producer; `recognized.mid` is only a derived plain MIDI when requested with `--midi` and is not consumed by `xml2ly`.

**Known OMR limitations:** `--prep` is deliberately limited to deskew/illumination/isolated-noise (no restoration presets, binary output, preview, contrast/sharpen/despeckle knobs, or perspective warp; clean digital pages should leave `--prep` off); OMR accuracy on dense piano scores is limited and manual correction is expected; validator warnings are heuristic manual-correction worklists, not automatic fixes (pickup suppression is per-page; a pickup split across pages can still warn); homr exposes no confidence score through its supported CLI, so none is reported; single-staff MusicXML and MusicXML with extra staves beyond the piano grand staff are rejected by `xml2ly` rather than guessed.

## Typical end-to-end flow

Each stage is atomic and independently callable. Wrappers are the normal eyes-closed shortcuts:

```bash
# audio or YouTube route in one command (audio2midi -> midi2xml -> xml2ly)
uv run audio2ly "白桦林" --title "白桦林"
# sheet image/PDF route in one command (sheet2xml -> xml2ly)
uv run sheet2ly "Water" --sheet-prep
```

Or stage by stage when debugging a single step:

```bash
uv run audio2midi "白桦林"                      # -> sheet/白桦林/<target>/transcribed.mid + audio2midi.report.json
uv run midi2xml "../sheet/白桦林/<target>/transcribed.mid"   # cleaning auto-enables via sibling report
uv run xml2ly "../sheet/白桦林/<target>/structured.musicxml" # -> <title>.ly + xml2ly.report.json
uv run ly2audio "../sheet/白桦林/<target>/<title>.mid"      # only after compiling <title>.ly to MIDI
```

The wrapper manifests show every intermediate so you only need to open a single-stage report when an eyes-closed run is wrong. Changing a `midi2xml`/`sheet2xml` option needs that stage and `xml2ly` re-run (or the wrapper re-run), while changing `xml2ly`'s `--chunk-seconds` only needs `xml2ly` (or the wrapper). `xml2ly.report.json` records `source_type: "midi-structured"` when the sibling `midi2xml.report.json` hash-matches `structured.musicxml` (and `"sheet-omr"` for a `sheet2xml.report.json` hash-match on `recognized.musicxml`). A failed rerun leaves all previous artifacts and reports byte-identical and writes `*.failed.report.json`; the next success removes it.

## Layout

```
src/
├── pianocore/       # shared config, target selection, MusicXML / MusicXML->LilyPond core, atomic/report helpers
├── audio2midi/      # audio (or YouTube URL) -> raw MuScriptor MIDI
├── midi2xml/        # MIDI -> (optional cleaning) -> MuseScore -> structured.musicxml
├── sheet2xml/       # PDF/page images -> optional prep -> homr OMR -> recognized MusicXML (+ derived MIDI)
├── xml2ly/          # MusicXML -> MusicXML chunks -> deterministic LilyPond
├── sheet2ly/        # thin wrapper: sheet2xml -> xml2ly
├── audio2ly/        # thin wrapper: audio2midi -> midi2xml -> xml2ly
└── ly2audio/        # LilyPond + MIDI -> expressive piano MP3
salamander/          # Salamander grand piano samples (ly2audio)
tests/               # all tool tests
```

## Testing

```bash
cd tool
uv run pytest
```
