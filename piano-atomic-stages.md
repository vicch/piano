# Task: Refactor piano tooling into three atomic stages (audio2midi, midi2ly, ly2audio)

You are working in my personal repo `vicch/piano` on Windows (RTX 3080). Python tooling lives in `tool/` (uv-managed, src layout, Python >=3.10,<3.13). Read `tool/README.md`, `tool/pyproject.toml`, and the existing source before changing anything. This is a fresh session: everything you need is in this prompt plus the repo itself. Do not assume context from any earlier task file; if `task-audio2ly.md` exists in the repo root, treat it as history, not as the current spec. This prompt supersedes it.

## Current state (verify against the repo; report any mismatch)

- Three CLIs over a shared core: `audio2ly` (audio -> MuScriptor transcription -> MIDI cleaning -> midi2ly structuring -> LilyPond, with `--steps`/`--resume`), `midi2ly` (MIDI -> MuseScore structuring -> MusicXML chunks -> deterministic LilyPond), `ly2music` (LilyPond + MIDI -> expressive solo piano MP3 via score interpretation, a rule-based performance engine, and a Salamander sample renderer). Shared core package is `src/music2ly` (config, target selection, MusicXML handling, deterministic MusicXML-to-LilyPond converter).
- Workspace convention: `sheet/<name>/` holds authoritative, read-only inputs for a piece, identified by opaque file stem `<name> (<source>)`. Tools never modify files in the piece directory; generated artifacts go under `sheet/<name>/<target>/`. Re-runs overwrite within the target directory. I manually promote a generated file into `sheet/<name>/` when it becomes the decided input for the next stage. Multiple targets are selected interactively or with `--select <name|index>`; non-interactive runs never block.
- Transcription uses MuScriptor (Kyutai + Mirelo, multi-instrument model; code MIT, weights CC BY-NC 4.0, gated on Hugging Face, already authenticated on this machine). It runs externally via uvx, not as a project dependency: on Windows GPU, `uvx --torch-backend=cu128 muscriptor transcribe <audio> --model large --instruments acoustic_piano -o <out.mid>`. Model sizes small 103M / medium 307M / large 1.4B; large is the default. It detects beats, time signature, and bar lines and writes a tempo map into the MIDI. Limitations: no velocity, no pedal track, 5-second chunk processing can split sustained notes, output may contain multiple instrument tracks.
- `audio2ly/beat_checkpoint.py` exists because MuScriptor's beat detection (beat_this) downloads a checkpoint from a host whose TLS certificate expired, crashing transcription. The module pre-fetches the official checkpoint into the torch.hub cache with pinned size and SHA-256, retrying without certificate verification only on cert failure. Keep this workaround, with the fixes listed below.
- MIDI cleaning currently lives in `audio2ly/clean.py`: piano track selection, same-pitch merge for overlaps/gaps under 30 ms, drop notes under 30 ms, tempo/time/key preservation, pedal-absence reporting. The core merge logic is correct; keep it, with the fixes below.
- Tests: pytest in `tool/tests/`, currently green (75 passed at last run), mocked subprocesses, no GPU/network/MuseScore needed.

## Design goal: atomic stages, no resume

I want three individually executable stages. Each stage is atomic: it runs from start to finish every time, produces a manually verifiable output plus a report, and can be rerun with different tuning parameters. There is NO `--resume` and NO `--steps` within a stage; picking up from an intermediate phase is explicitly not wanted. Rerunning a stage from the start is the intended recovery and retuning mechanism. The stage boundary, where I inspect the output and decide to promote it, is the checkpoint.

The stages:

1. **audio2midi** - audio (mp3/wav/flac/m4a/ogg file, piece directory, or YouTube URL) -> raw transcription MIDI. The heavy, GPU-intensive, non-deterministic step (MuScriptor large by default). Output is the raw MIDI exactly as transcribed, no cleaning. This replaces the transcription half of `audio2ly`; the structuring half goes away from this stage.
2. **midi2ly** - MIDI -> LilyPond. Rather deterministic translation: optional MIDI cleaning (see below) -> MuseScore structuring -> MusicXML -> chunks -> deterministic LilyPond. Cheap to rerun, so all cleaning/structuring tuning knobs live here.
3. **ly2audio** - manually edited LilyPond score plus its generated MIDI (LilyPond as reference for repeats, dynamics, tempo markings) -> expressive MP3 with human playing touches. This is `ly2music` renamed; behavior unchanged apart from the interface cleanup below.

Naming rules:
- `foo2bar` names are reserved for the three executable stages. Shared library/foundation packages must NOT use that convention. Rename the shared core `src/music2ly` to `src/pianocore`. Rename packages `audio2ly` -> `audio2midi`, `ly2music` -> `ly2audio`; `midi2ly` keeps its name. Update pyproject script entries, imports, tests, README, setup.sh, .env.example. Grep for `audio2ly`, `ly2music`, `music2ly` and leave no dangling references outside `sheet/` and `archive/`.
- No end-to-end chaining tool. Do not add a wrapper that runs multiple stages.

## Uniform stage interface

All three stages share:
- Target resolution: bare piece name (looked up under `sheet/`), piece directory, or explicit input file path. audio2midi additionally accepts a YouTube URL. Each stage looks for its own input type in a piece directory (audio2midi: audio files; midi2ly: .mid/.midi; ly2audio: .mid/.midi with same-stem .ly), so a directory containing both audio and MIDI is unambiguous per stage. Multiple candidates: interactive prompt, or `--select <name|index>`; non-interactive runs exit with the numbered list.
- `--title/-t` override, `--select`, `--env-file`, consistent with current conventions.
- Authoritative inputs in `sheet/<name>/` are never modified. All outputs go under `sheet/<name>/<target>/`. A stage refuses to run if an output path would overwrite its own input file.
- Overwrite semantics: rerunning a stage overwrites its own previous outputs, no prompting, no existence-based skipping. Writes are atomic: write to a temp file in the same directory, then rename; a failed run leaves no partial output and does not leave a stale output masquerading as fresh (delete or replace the stage's primary output at start, or write-temp-then-rename so failure leaves the previous output clearly timestamped in the report; pick one, document it).
- Stage report: every run writes `<stage>.report.json` in the target directory (e.g. `audio2midi.report.json`) containing: stage name, timestamp, input path(s) with SHA-256 hash and size, output path(s) with hash and size, every effective parameter value used (including defaults I did not set, and env/config values that took effect), external tool versions where obtainable (MuScriptor model size, MuseScore version, LilyPond version if invoked), runtime seconds, and stage-specific statistics. The report exists partly so I can rediscover the tuning knobs later: also include an `available_parameters` section listing each tuning parameter with its default and one-line description, mirroring `--help`. `--help` for each stage must group tuning parameters clearly with defaults shown.

## Stage specifics

### audio2midi
- Input: audio file / piece directory / YouTube URL. URL download via yt-dlp only if the `audio` extra is installed (`uv sync --extra audio`); download into the target work dir, never `sheet/<name>/` root; keep the original downloaded format (opus/m4a/webm) instead of re-encoding to MP3; if yt-dlp is missing, error with the exact install command. No MIDI passthrough in this stage; that concept is deleted.
- Transcription: build the MuScriptor command from config/env with current defaults (`MUSCRIPTOR_MODEL` default `large`, `MUSCRIPTOR_TORCH_BACKEND` default `cu128` on Windows and unset elsewhere, `MUSCRIPTOR_BIN`, instruments default `acoustic_piano`). Verify flags against `muscriptor transcribe --help`; do not invent flags. No quantization by default; preserve detected tempo map and time signature. Pass-through tuning flags forwarded only when set: `--bpm`, `--beats-per-bar`, `--first-downbeat`, `--quantize/--no-quantize`, `--grid`, plus `--model` and `--instruments` overrides on the CLI.
- Fix the known `MUSCRIPTOR_BIN` bug: when set, argv must be `[bin, "transcribe", ...]`, not `[bin, "muscriptor", "transcribe", ...]`. The existing test asserts the wrong argv; fix the test.
- Stream subprocess output; on failure surface stderr and the exact command. Auth/license failure detection prints the exact remedy (accept license at the model page for the chosen size, `uvx hf auth login`) and exits cleanly. Timeout must kill the whole process tree, not just the uvx parent (Windows: the torch child must not orphan and hold the GPU).
- beat_checkpoint: keep the workaround but (a) add an opt-out env var `MUSCRIPTOR_SKIP_BEAT_CHECKPOINT=1`, (b) add a comment recording which MuScriptor version it was verified against and that it should be removed once the checkpoint host certificate is renewed, (c) document it in the README (writes to torch.hub cache, contacts the checkpoint host on first run), (d) add unit tests for cache-hit, hash-mismatch, and cert-retry paths with mocked download. Skip the checkpoint fetch when the opt-out is set.
- Output: `transcribed.mid` (raw, uncleaned) plus `audio2midi.report.json` with model, exact command, audio duration, detected tempo/time signature and track note counts read back from the MIDI, GPU confirmation if obtainable.
- Console output must be ASCII-safe (no arrow characters or other non-ASCII that can crash under a cp1252 console). Apply this to all stages.

### midi2ly
- Input: MIDI file / piece directory. Output: `<title>.ly`, `structured.musicxml`, `chunks/`, `lilypond_chunks/`, `midi2ly.report.json`, and `cleaned.mid` when cleaning ran.
- Cleaning moves here from audio2ly (`clean.py` -> midi2ly package). Rationale: cleaning thresholds are tuning knobs; retuning must not rerun GPU transcription.
- Cleaning control: `--clean/--no-clean`. Default: clean ON when the input MIDI has a sibling `audio2midi.report.json` in the same directory (i.e. it came from audio2midi), OFF otherwise (manually edited or externally sourced MIDI must not be silently altered). The report must state whether cleaning ran and why (flag vs auto-detection). Tuning flags: `--merge-gap-ms` (default 30), `--min-note-ms` (default 30).
- Cleaning fixes: notes still open at end of track must be closed at track end and counted in the report as `unclosed_notes_closed`, not silently dropped. Keep FIFO pairing, tempo-map-aware merging, tempo duplication into the piano track for MuseScore, and pedal reporting. If the raw MIDI contains pedal (CC64) or other performance controllers, preserve them through cleaning instead of dropping; report what was preserved.
- Structuring/engraving unchanged: MuseScore CLI import with existing options (`--midi-measures-2x-less` default on, `--midi-ops`, `--chunk-seconds`), music21 chunking, deterministic LilyPond translation. Remove `--steps`/`--resume`; always run clean (if enabled) -> structure -> engrave in one go.

### ly2audio
- Rename of ly2music; score interpretation, performance engine, renderer unchanged. Remove `--steps`/`--resume`; always run perform -> render -> encode in one go. Keep `--seed`, `--tempo` tuning flags. Output `<title>.mp3` plus intermediates (`.expressive.mid`, `.wav`) and `ly2audio.report.json`.

### pianocore (shared library)
- Renamed from music2ly: config, target selection, MusicXML handling, LilyPond converter, plus shared helpers the stages need (atomic write, report writing, input hashing, ASCII-safe logging) if factoring them there is cleaner than duplicating. No CLI entry point. Config loading must not silently swallow unknown keys or silently fall back when a specified `--env-file` does not exist; error clearly.

## Hard constraints

- Do NOT commit, push, tag, or create branches. I verify and commit manually. Check `git status` first; if the tree is dirty, stop and report.
- Do NOT touch anything under `sheet/` or `archive/` except reading. Do not change the LilyPond converter's output behavior, the performance engine, or the renderer; this is a stage-boundary and interface refactor, not a behavior change, except where this prompt explicitly says otherwise.
- No new heavy dependencies. MuScriptor and MuseScore stay external subprocesses; yt-dlp stays in the `audio` extra; core deps unchanged.
- Tests must not need GPU, network, Hugging Face auth, or MuseScore. Mock subprocesses.
- If a step needs my action, stop at that step, tell me exactly what to do, and continue everything else.

## Tests

- Rename/update test files to match stages (`test_audio2midi.py`, `test_midi2ly.py`, `test_ly2audio.py`, core tests as appropriate). Update existing tests for removed `--steps`/`--resume` and renamed packages; delete tests for deleted behavior (MIDI passthrough, resume skipping).
- New/updated coverage: uniform target resolution per stage including mixed audio+MIDI directory; report contents (effective parameters, available_parameters, input/output hashes); atomic write failure leaves no partial output; cleaning auto-detection on/off and flag override; unclosed-note closing and counting; pedal preservation; MUSCRIPTOR_BIN argv; beat_checkpoint unit tests; download keeps original format (mocked yt-dlp command).
- Full suite green: `uv run pytest` from `tool/`. Report exact output.

## README

Rewrite `tool/README.md` around the stage model: the three stages with a workflow diagram (audio -> audio2midi -> [inspect/promote] -> midi2ly -> [edit LilyPond] -> ly2audio), what each stage consumes and produces, the manual verification/promotion gates, rerun-with-tuning as the recovery model (explicitly: no resume), per-stage tuning parameters with defaults, prerequisites (uv, MuseScore, LilyPond, ffmpeg, NVIDIA GPU, one-time HF license/auth, beat checkpoint workaround note), MuScriptor limitations and license note, workspace layout and target selection. Keep it accurate and not bloated.

## End-to-end verification on this machine

- `uv sync --extra dev` and `uv sync --extra audio --extra dev` succeed; full test suite green.
- Run audio2midi on the existing 《白桦林》 MP3 (find it under `sheet/` or `tool/output/`; ask me if not obvious; do not download audio beyond a URL I give you). Confirm CUDA use, report runtime, note counts, detected tempo/time signature, artifacts.
- Run midi2ly on the resulting `transcribed.mid` (cleaning should auto-enable via the sibling report), verify `cleaned.mid`, MusicXML, and a LilyPond file that compiles if LilyPond is installed. Then rerun midi2ly with a changed `--merge-gap-ms` and confirm only midi2ly reran (no transcription) and the report reflects the new parameter.
- Run midi2ly on an existing manually sourced MIDI target (e.g. Minuet in G) and confirm cleaning stays OFF by default there.
- Run ly2audio on an existing piece target and confirm MP3 output.
- Confirm `--help` for all three stages shows grouped tuning parameters with defaults, and that `--steps`/`--resume` no longer exist anywhere.

## Report back (exact format)

End with a report I can paste to my advisor verbatim:
1. Summary of what changed, by stage/package, including every rename.
2. `git diff --stat` and list of deleted/added/renamed files.
3. Test command and full result line (passed/failed counts).
4. E2E runs: for each stage, input, parameters used, runtime, artifacts, key statistics (note counts, merges, detected tempo/meter, compile result), and the cleaning auto-detection evidence for both midi2ly cases.
5. Decisions you made where the spec was ambiguous, anything you could not do, open questions.
6. Suggested commit message(s), split logically, but do not commit.

Work autonomously in order. Ask me only when blocked on my action or a genuinely ambiguous product decision; otherwise decide, document it in the report, and keep going.
