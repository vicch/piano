# Phase 2 of 3: Add sheet2xml (homr OMR) + xml2ly robustness for OMR MusicXML

Prerequisite: Phase 1 is committed. Stages now: `audio2midi`, `midi2xml`, `xml2ly`, `ly2audio` over shared `pianocore`. Verify this from the repo before starting; if midi2ly still exists, stop and report, Phase 1 has not landed.

You are working in my personal repo `vicch/piano` on Windows. Python tooling in `tool/` (uv-managed, src layout). Read `tool/README.md`, `tool/pyproject.toml`, existing source first. Fresh session; this prompt plus repo and git history is all you need.

Context: MusicXML is the key intermediate artifact. `midi2xml` produces `structured.musicxml` from MIDI; `xml2ly` converts MusicXML to LilyPond. This phase adds the sheet-image route producing MusicXML that xml2ly consumes directly. Piano only; no multi-instrument, no expressive/humanized MIDI, no auto-pedal, no repeat unrolling. MIDI is not a goal on this route.

Stage conventions (mandatory, same as existing stages): atomic, no `--steps`/`--resume`; uniform interface (positional target, `--title/-t`, `--select`, `--env-file`, grouped `--help` with defaults); outputs under `sheet/<name>/<target>/`, authoritative inputs never modified; explicit file in a target dir (parent has `<stage>.report.json`) reuses that dir and title derivation; failure safety temp-then-replace, failed rerun preserves previous outputs/report byte-identical, writes `<stage>.failed.report.json`, next success removes it; report with status/runtime/input-output SHA-256+sizes/every effective parameter/`available_parameters`/tool versions/exact external argv/statistics/warnings; ASCII-safe console; overwrite without prompting; refuse output=input path; unknown `.env` keys warn, missing explicit `--env-file` fails.

History reference: commit `f485e61` (2026-12-18) has deleted `image2ly`/`scanprep`. Read via `git show f485e61:tool/src/image2ly/omr.py` etc. Revive ideas, not the shell.

## Scope A: sheet2xml stage

- Inputs: explicit image (png/jpg/jpeg/webp/bmp/tiff/tif), explicit PDF, piece name, or piece directory. Directory: scan top-level images, group page sets by stripping trailing page numbers (`1.png`/`2.png`, `page1.png`), natural sort, multiple sets -> `--select`/prompt via existing `pianocore/targets.py` patterns. Single explicit file = that file only. PDF rendered 300 DPI via `pypdfium2`+`pillow` in new `sheet` extra, lazily imported; if broken on Windows, report and propose alternative, do not silently pick heavy deps.
- OMR: homr, external subprocess, not a core dependency. Old code used PATH `homr` else uvx with TensorFlow-era pins (TF 2.22 crashed on Windows). homr is now ONNX-based. Verify current homr Windows install/run empirically (PyPI metadata, `uvx homr --help` or equivalent), simplest working invocation, pin only what demonstrably breaks unpinned, comment with version+date verified. Force public PyPI index in uvx (user uv config may use private registry). Report exact argv + homr version.
- Keep old execution details: page image copied to temp dir under ASCII filename (Windows OpenCV non-ASCII issue), cwd=temp dir, detect new MusicXML, move to target, per-page `--timeout` default 1800s, failure error includes stderr tail 2000 chars, one page failing aborts stage with failure-safety rules. No automatic backend fallback. `--omr-backend {homr,oemer}` only if oemer still installs cleanly via git pin in `sheet` extra; else drop and say so.
- Outputs: per-page `recognized_001.musicxml`..., merged `recognized.musicxml` (seam artifact), `sheet2xml.report.json` with `source_type: "sheet-omr"`, page hashes, per-page note/measure counts, merged totals, backend/version, warnings.
- Merge: homr emits single-part two-staff with `<backup>` interleaving; apply grand-staff separation idea from `f485e61:tool/src/music2ly/musicxml.py` `split_grand_staff_xml` so RH/LH survive and merger does not flatten hands. Correct measure renumbering across pages. Staff/page measure-count mismatch -> report warning naming page+staff, never silent drift.
- Validator warnings in report, never failing stage: per-measure beat-sum vs time signature, broken tie chains, octave outliers vs staff, cheap accidental sanity. Measure numbers listed; this is my manual-correction worklist.
- Confidence: only if homr exposes it via supported interface; do not fork/monkey-patch homr. If unavailable, state gap in report+README.
- No MIDI by default, no `--prep` in this phase (Phase 3).

## Scope B: xml2ly accepts OMR MusicXML

Same code path for `recognized.musicxml` and `structured.musicxml`. Fix converter defects: tempo emitted as `\tempo` (old code commented it out); mid-score key/time changes honored (not first-measure global); extra staves beyond grand staff -> clear warning/error, never silent ignore; single-staff input never duplicated into both hands (warn+single staff or fail clearly; choose, document, test). Output style/template identical across routes. xml2ly report source_type recognizes `sheet-omr` sibling report hash match.

## Small Phase 1 leftovers (include in this phase)
- Update stale `midi2ly` wording in audio2midi help/docstrings (`src/audio2midi/__init__.py`, `cli.py`, `models.py`, `pipeline.py`) and matching test assertion to reference `midi2xml`/`xml2ly` correctly. Wording only, no behavior change.
- Add legacy `midi2ly.report.json` back to `STAGE_REPORT_FILENAMES` in `pianocore/targets.py` so old target directories still auto-reuse, with a test.

## Constraints
- Do NOT commit/push/tag/branch. `git status` first; dirty beyond untracked task file -> stop/report.
- Do NOT touch `sheet/`/`archive/` except reading + generated target outputs in E2E.
- No new core deps; `sheet` extra only, lazy imports. Tests: no GPU/network/homr/MuseScore, mock subprocesses.
- Do not change audio2midi/midi2xml/ly2audio behavior.
- Focused diff; other issues in report only.

## Tests
Add test_sheet2xml.py: page-set grouping/natural sort, homr argv construction mocked (ASCII temp names, MusicXML detection, stderr tail), multi-page merge single-part two-staff fixture with renumbering + mismatch warning, validator warnings (beat-sum, broken tie), failed rerun preservation, PDF rendering with generated minimal PDF. xml2ly additions: tempo emitted, key/time change, single-staff, extra-staff warning, sheet-omr source_type. Full suite green; baseline vs final exact lines.

## E2E
Real homr run on an existing sheet image under `sheet/` if present (read-only input), else render one page from an existing piece PDF/score to temp PNG. Report homr version, argv, runtime, pages/measures/notes, validator warnings. Then xml2ly on `recognized.musicxml`, compile .ly with LilyPond if available. PDF input run if piece PDF exists. If no suitable image and none producible, say explicitly, limit to mocked tests + homr help/version verification; never fabricate a run.

## Report back
1. Summary+deviations. 2. homr Windows verification evidence (version/invocation/pins). 3. `git diff --stat`+files. 4. Tests baseline vs final. 5. E2E numbers or explicit could-not-run. 6. Blockers/ambiguities/other issues. 7. Suggested commit message, do not commit.

Work autonomously; ask only when blocked on my action or genuinely ambiguous product decision.
