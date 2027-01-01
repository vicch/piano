# Phase 3 of 3: streamline wrappers sheet2ly/audio2ly + sheet2xml prep/derived MIDI + polish

Prerequisite: Phases 1-2 committed. Stages: `audio2midi`, `sheet2xml`, `midi2xml`, `xml2ly`, `ly2audio` over `pianocore`. Verify from repo; if sheet2xml or xml2ly missing, stop and report.

You are working in my personal repo `vicch/piano` on Windows. Python tooling in `tool/` (uv-managed, src layout). Read README/pyproject/source first. Fresh session; this prompt plus repo/history suffices.

Stage conventions (mandatory): atomic, no `--steps`/`--resume`; uniform interface; outputs `sheet/<name>/<target>/`, authoritative inputs never modified; target-dir reuse for explicit files; failure safety temp-then-replace, failed report separate, previous outputs preserved; full report (hashes, effective+available parameters, versions, argv, stats, warnings); ASCII-safe; overwrite without prompting; refuse output=input.

History: `f485e61:tool/src/scanprep/enhance.py` (~547 lines adaptive scan repair) and `cli.py`. Revive a light subset only.

## Scope

0. Streamline wrappers `sheet2ly` and `audio2ly` (main scope). My workflow is linear: normally I run input to LilyPond eyes-closed and inspect intermediates only when output is wrong. Keep knobs minimal: rerunning a whole piece (even ~8 minutes GPU transcription) is acceptable, so NO checkpoint skipping, NO --force/--force-stage/--dry-run, NO resume logic of any kind. Every wrapper run executes every stage from scratch, in order. The ergonomic value is one command plus a clear intermediate-artifact manifest for manual fault localization.
   - `sheet2ly` = sheet2xml -> xml2ly. `audio2ly` = audio2midi -> midi2xml -> xml2ly. Thin orchestrators only, never reimplementations: shared logic in `pianocore` (non-foo2bar module name), each wrapper a thin CLI, stages invoked as subprocesses (`sys.executable -m <stage>` or console scripts) keeping their own report, failure safety, exit code. Wrapper records exact argv per stage.
   - One target resolution at wrapper level: positional target, `--title`, `--select`, `--env-file` resolved once; same work dir passed explicitly to every stage so all artifacts land together.
   - Parameter forwarding, minimal: only knobs I plausibly tune per piece, prefixed by stage, e.g. `--sheet-prep`, `--midi-merge-gap-ms`, `--midi-clean/--midi-no-clean`, `--xml-chunk-seconds`; audio2midi model/instruments only if already CLI knobs there. Do not mirror every stage flag. `--help` grouped by stage with defaults and a line saying: for any other knob, run the atomic stage directly. Forwarded values recorded in wrapper report; stage reports authoritative for effective parameters.
   - Failure: stop at first failing stage, exit with its code, print stage name, failed report path, exact single-stage command to reproduce/debug, and manifest of intermediates produced so far (see below) marking the failed stage and stages not run.
   - Manifest, the core deliverable: on success AND failure, wrapper prints a clear per-stage intermediate inventory and writes it into `<wrapper>.report.json` (or `.failed.report.json`, preserving previous successful wrapper report). Per stage: stage name, status, runtime, exact argv, input path(s), every output artifact path with size and short SHA-256, key statistics from stage report (notes, measures, chunks, cleaning merges/drops, validator warning count), warnings verbatim or count+pointer, report path, and one-line "how to inspect" hint per artifact type (e.g. MusicXML: open in MuseScore; MIDI: play/import; .ly: compile/read; report: parameters and warnings). Final .ly highlighted as final output. Console manifest must be readable at a glance in a terminal: aligned plain text, ASCII only, no JSON dump. Purpose: after an eyes-closed run, I can see exactly what each step produced and open the right intermediate to find where it went wrong, without hunting through the work dir or reading three report files first.
   - Also aggregate validator warnings at top level of wrapper report so correction worklist length is visible immediately.
1. `sheet2xml --prep`, default off. Only: deskew (Hough, trust cap 3 degrees, `--max-skew` knob), illumination correction (morphological background estimate, skipped when background flat), isolated-noise removal (must not touch 1px staff lines/dots). Kernel sizes derived from measured staff-line spacing as old code did. No restoration presets, no preview, no binary/Sauvola output, no contrast/whiten/sharpen/despeckle knobs. Clean pages with prep on should be near-unchanged; each step gated by measurement (flat background -> skip, no skew -> skip, low noise -> skip). Deps (opencv/pillow/numpy) in `sheet` extra, lazy import; stages other than sheet2xml never require them; sheet2xml without `--prep` must not import cv2. Per-page measurements (skew, staff spacing, noise, steps applied/skipped) into report. Prepped page images kept in work dir as `prepped_001.png`... for manual inspection.
2. `sheet2xml --midi`, default off: derive plain quantized two-track MIDI `recognized.mid` from merged `recognized.musicxml` (RH/LH tracks, tempo/time signature from score, no humanize, no auto-pedal, repeats not unrolled, ties merged into sounding notes). Report labels it derived with source MusicXML hash. Failure to derive MIDI fails the stage only if `--midi` was requested, with failure-safety rules.
3. Documentation: README final stage graph (audio2midi, sheet2xml, midi2xml, xml2ly, ly2audio), MusicXML-as-seam rationale 3-5 lines, each stage input/output/report, homr verified version/invocation, `sheet` extra install, `--prep`/`--midi` guidance (prep for dirty scans/photos, off for clean digital pages), known gaps: OMR accuracy on dense piano scores, manual correction expected, confidence availability status from Phase 2. Remove any stale midi2ly/image2ly/scanprep references.
4. Phase 2 polish items: pin homr version in uvx invocation (`homr[cpu]==1.0.0` or current verified) for reproducibility, comment updated; harden sequential partial-swap windows in stages/wrappers where cheap (build all temps first, swap last, report mixed-generation risk if unavoidable). Validator: suppress beat-sum warning for first measure when it is a plausible pickup (shorter than time signature and final measure complements it) if cheap to detect reliably, else document false-positive case in README.
5. Small consistency pass only where Phases 1-2 left obvious seams: `--help` grouping/defaults uniform across five stages, report field naming uniform. List anything larger in report instead of fixing.

Out of scope: new OMR backends, confidence extraction via homr internals, expressive MIDI, wrapper-level resume inside a stage, changes to audio2midi/midi2xml/ly2audio behavior.

## Constraints
- Do NOT commit/push/tag/branch. `git status` first; dirty beyond untracked task file -> stop/report.
- Do NOT touch `sheet/`/`archive/` except reading + generated target outputs in E2E.
- No new core deps. Tests: no GPU/network/homr; synthetic images for prep, fixture MusicXML for MIDI derivation, mock homr.
- Focused diff.

## Tests
Wrappers: stages always all run in order (no skipping), failure stops chain with stage exit code, reproduce command, and partial manifest marking failed/not-run stages; manifest content per stage (artifacts, sizes, hashes, stats, warnings, inspect hints) in console text and wrapper report; parameter forwarding argv construction; wrapper report aggregation. Mock stage subprocesses.
Prep: synthetic skewed/uneven-lit/noisy staff image -> deskew angle recovered, illumination flattened, isolated noise removed while dots/staff lines preserved, clean image near-unchanged, gating skips recorded, cv2 not imported when prep off (assert via import hook or subprocess check). MIDI: two tracks RH/LH, tie merging, tempo/time signature carried, repeat not unrolled. Failed rerun preservation with --prep/--midi. Full suite green, baseline vs final exact lines.

## E2E
sheet2ly eyes-closed run on existing fixture and audio2ly run on a short/existing audio fixture if available without an 8-minute transcription (state explicitly if audio E2E limited to mocked stages to avoid GPU rerun in verification; wrapper itself always runs all stages). Show full console manifest verbatim in report.
sheet2xml with `--prep --midi` on same real page used in Phase 2 if available: report measurements, steps applied, recognized.mid track/note counts, validator warnings vs Phase 2 run if comparable. Also `--prep` off regression run or mocked equivalent proving default path unchanged. If no real page available, say so; synthetic-only E2E stated explicitly.

## Report back
1. Summary+deviations. 2. `git diff --stat`+files. 3. Tests baseline vs final. 4. E2E evidence. 5. Blockers/ambiguities/other issues. 6. Suggested commit message, do not commit.

Work autonomously; ask only when blocked on my action or genuinely ambiguous product decision.
