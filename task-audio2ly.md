# Task: Invert the piano toolset to an audio-to-LilyPond flow (MuScriptor large, local GPU)

You are working in my personal repo `vicch/piano` on Windows. The Python tooling lives in `tool/` (uv-managed, src layout). Read `tool/README.md` and `tool/pyproject.toml` first, and follow the existing architecture and code style exactly: four CLIs over a shared core (`src/music2ly`), heavy dependencies isolated in extras and imported lazily, external tools driven as subprocesses (the way `image2ly` drives `uvx homr` and `midi2ly` drives the MuseScore CLI), authoritative inputs in `sheet/<name>/` never modified, all generated artifacts under `sheet/<name>/<target>/`, `--steps` and `--resume` conventions, target selection via `--select`.

## Background and goal

I previously removed an audio-to-MIDI flow (`video2ly`) because I expected frontier AI models to solve transcription. They solved scanned-sheet conversion instead, so the image flow is now redundant, while audio transcription still needs a specialized model. I tested MuScriptor (Kyutai + Mirelo, July 2026, multi-instrument transcription) on a Hugging Face Space with MP3 input and the result was acceptable on my typical material: solo piano covers from YouTube, pedal-heavy, with reverb and production enhancement, e.g. a cover of 朴树《白桦林》.

Goal: invert the toolset. Remove the image flow, and add an end-to-end audio flow that runs MuScriptor **large** locally on my RTX 3080 GPU, then feeds the resulting MIDI into the existing `midi2ly` structuring and LilyPond engraving pipeline.

MuScriptor facts you can rely on (verify flags with `--help` before using them; do not invent flags):
- Code MIT, weights CC BY-NC 4.0, gated on Hugging Face: I must accept the license per model size and authenticate once (`uvx hf auth login`). Weights download and cache automatically on first use. Never vendor weights or code into this repo.
- Run via uvx without installing into this project: on Windows GPU, `uvx --torch-backend=cu128 muscriptor transcribe <audio> --model large -o <out.mid>`. On Linux/macOS the torch-backend flag is not needed. `uvx muscriptor serve` hosts the same web UI as the hosted Space.
- Model sizes: small 103M, medium 307M (default), large 1.4B (most accurate, wants a GPU). Default to large.
- It detects beats, time signature, and bar lines and writes them plus a tempo map into the MIDI. Optional quantization flags exist (`--bpm`, `--beats-per-bar`, `--first-downbeat`, `--quantize`, `--grid`, `--fill-gaps`, `--trim-leading-bars`, `--beat-scale`). `--format sheets` engraves MusicXML/PDF via MuseScore 4+.
- Limitations: no velocity (every note same velocity), no pedal track, audio processed in 5-second chunks (sustained notes crossing chunk boundaries can be split or re-attacked, durations can be shredded), same-pitch overlapping notes are merged by its tokenizer, output may contain multiple instrument tracks.

## Hard constraints

- Do NOT commit, push, tag, or create branches. I verify and commit manually. Before editing, check `git status`; if the tree is dirty, stop and report instead of proceeding.
- Do NOT touch anything under `sheet/` or `archive/` except reading. Do NOT change behavior of `ly2music` or the shared `music2ly` converter core. Minimal, surgical diffs.
- No new heavy Python dependencies in the core. MuScriptor stays external via uvx, like homr. `yt-dlp`, if used, goes in a new optional extra only.
- Tests must not need GPU, network, Hugging Face auth, or MuseScore. Mock subprocesses.
- If a step needs my action (HF license acceptance/auth, missing MuseScore/LilyPond/ffmpeg), stop at that step, tell me exactly what to do, and continue everything else that does not depend on it.

## Work items

### 1. Remove image2ly and scanprep
- Delete `tool/src/image2ly/`, `tool/src/scanprep/`, `tool/tests/test_image2ly.py`, `tool/tests/test_scanprep.py`.
- `tool/pyproject.toml`: remove `image2ly` and `scanprep` script entries; remove `image`, `scan`, and `all` extras; remove opencv/pillow from `dev` extra if nothing else uses them (check first). Update the project description.
- Update `tool/README.md` and `tool/setup.sh` and any other references so no dangling mentions remain. Grep the whole repo for `image2ly`, `scanprep`, `homr`, `oemer`, `opencv` and clean up every hit outside `sheet/` and `archive/`.
- Keep the shared `music2ly` core fully intact, including target selection; only remove image-specific target handling if it becomes dead code, and only if tests still pass.

### 2. Add `audio2ly` CLI (new package `tool/src/audio2ly/`, script entry in pyproject)
End-to-end: audio file -> MuScriptor large (local GPU) -> cleaned piano MIDI -> existing midi2ly pipeline (MuseScore structuring -> MusicXML chunks -> deterministic LilyPond). Reuse `midi2ly` pipeline functions; do not duplicate structuring/engraving logic.

Input handling, following existing conventions:
- Accept a piece name / directory under `sheet/` containing one audio file (`.mp3`, `.wav`, `.flac`, `.m4a`, `.ogg`), an explicit audio file path, or a `.mid`/`.midi` file (passthrough: skip transcription, run structuring directly).
- Accept a YouTube URL as an optional input only if `yt-dlp` is available (new `audio` extra); download best audio into the target work dir, never into `sheet/<name>/` root. If yt-dlp is missing, error clearly with the install command.
- Multiple targets: same `--select` behavior as midi2ly. Authoritative inputs untouched; all artifacts under `sheet/<name>/<target>/`: downloaded audio (if any), `transcribed.mid` (raw MuScriptor output), `cleaned.mid`, `transcription.json` report, then the usual midi2ly artifacts (`structured.musicxml`, `chunks/`, `<title>.ly`).
- `--steps transcribe,structure,lilypond` and `--resume` consistent with midi2ly semantics.

Transcription step:
- Build the MuScriptor command from config/env with sensible defaults: `MUSCRIPTOR_MODEL` (default `large`), `MUSCRIPTOR_TORCH_BACKEND` (default `cu128` on Windows, unset elsewhere), `MUSCRIPTOR_BIN` override for a locally installed binary. Use the existing `.env` config pattern in `music2ly/config.py` if it fits; extend it minimally.
- First run `uvx ... muscriptor transcribe --help` and confirm exact flag names, including any instrument-conditioning option to restrict output to piano; use it if present.
- Do NOT quantize by default. Preserve MuScriptor's detected tempo map and time signature. Add pass-through options `--bpm`, `--beats-per-bar`, `--first-downbeat`, `--quantize/--no-quantize`, `--grid` that forward to MuScriptor only when I set them.
- Stream subprocess output so I can see progress; on failure, surface stderr and the exact command run. If the failure looks like HF auth/license gating, print the exact remedy (accept license for the `large` model page, run `uvx hf auth login`) and stop that step cleanly.
- Record in `transcription.json`: model size, exact command, audio duration, detected tempo/time signature if readable from the MIDI, track list with note counts, and cleaning statistics below.

MIDI cleaning step (between transcription and structuring, using `mido`, already a core dependency):
- Select piano track(s); drop non-piano tracks and report what was dropped. If no track is identifiable as piano, keep all note tracks merged and say so in the report.
- Merge same-pitch notes that overlap or are separated by a gap under a threshold (default 30 ms, `--merge-gap-ms` to override): this repairs 5-second chunk shredding. Count merges in the report. Do not merge legitimately repeated notes above the threshold.
- Drop notes shorter than a threshold (default 30 ms, `--min-note-ms` to override) and count them. No velocity-based filtering: MuScriptor velocity is constant and meaningless.
- Preserve tempo map, time signature, and key signature events from the raw MIDI in `cleaned.mid`.
- Pedal: MuScriptor emits none. Do not invent pedal events in v1; note the absence in the report. (Pedal inference from harmony/barlines is a later iteration.)

### 3. README and docs
- Rewrite the relevant `tool/README.md` sections: three CLIs (`ly2music`, `midi2ly`, `audio2ly`), audio2ly pipeline description, prerequisites (uv, MuseScore, LilyPond, ffmpeg, NVIDIA GPU + CUDA-capable PyTorch via uvx flag, one-time HF license acceptance + auth), usage examples including the YouTube URL form and the MIDI passthrough form, the MIDI contract and known MuScriptor limitations, and the license note (code MIT, weights CC BY-NC, personal use).
- Keep the workspace-layout and target-selection documentation accurate after the removal.

### 4. Tests
- New `tool/tests/test_audio2ly.py`: CLI parsing; command construction for Windows vs non-Windows and env overrides; subprocess mocked (success, failure, auth-looking failure); MIDI cleaning on synthetic mido fixtures (track selection, merge threshold behavior including a repeated-note case that must NOT merge, short-note drop, tempo/time-signature preservation); MIDI passthrough path; steps/resume behavior.
- Full suite green: `uv run pytest` from `tool/`. Report the exact output.

### 5. End-to-end verification on this machine
- `uv sync --extra dev` (plus `--extra audio` if you added it), run the full test suite.
- Confirm GPU visibility (`nvidia-smi`) and that MuScriptor actually uses CUDA, not CPU fallback; report how you confirmed it. If it falls back to CPU, diagnose the torch backend flag before proceeding.
- Run audio2ly end-to-end on a real MP3 I provide in `sheet/` (ask me for the path if none is obvious; do not download copyrighted audio yourself beyond a URL I explicitly give you). Verify artifacts exist, the `.ly` compiles with LilyPond if installed, and report: note counts raw vs cleaned, merges/drops, detected tempo and time signature, runtime, and any warnings.
- Also run the existing midi2ly on one existing piece target to prove no regression from the removal.

## Report back (exact format)

End with a report I can paste to my advisor verbatim:
1. Summary of what changed, by work item.
2. `git diff --stat` and list of deleted/added files.
3. Test command and full result line (passed/failed counts).
4. E2E run: input file, model, GPU confirmation method, runtime, raw vs cleaned note counts, merges, drops, detected tempo/time signature, artifacts produced, LilyPond compile result.
5. Anything you could not do, decisions you made where the spec was ambiguous, and open questions.
6. Suggested commit message(s), split logically (removal vs audio2ly), but do not commit.

Work autonomously through the items in order. Ask me only when blocked on my action or on a genuinely ambiguous product decision; otherwise decide, document the decision in the report, and keep going.
