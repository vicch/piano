# Phase 1 of 3: Split midi2ly into midi2xml + xml2ly (behavior-preserving)

You are working in my personal repo `vicch/piano` on Windows. Python tooling in `tool/` (uv-managed, src layout). Read `tool/README.md`, `tool/pyproject.toml`, and existing source first. Fresh session; this prompt plus the repo is all you need. Task files in repo root are history.

Context: MusicXML is becoming the key intermediate artifact for LilyPond production. Current stages: `audio2midi`, `midi2ly`, `ly2audio` over shared `pianocore`. This phase only splits `midi2ly` at its existing internal seam. Later phases (not now) add a sheet-image OMR stage feeding the same MusicXML seam. Do not anticipate them beyond what is specified.

Stage conventions (mandatory): atomic run start-to-finish, no `--steps`/`--resume`; uniform interface (positional target: piece name, piece directory, or explicit file; `--title/-t`, `--select`, `--env-file`; grouped `--help` with defaults); outputs under `sheet/<name>/<target>/`, authoritative inputs in `sheet/<name>/` never modified; explicit file input whose parent contains a `<stage>.report.json` reuses that parent as work dir, title derived from piece/target naming not file stem; failure safety via temp files/temp sibling dirs replaced only on success, failed rerun leaves previous outputs and previous `<stage>.report.json` byte-identical and writes `<stage>.failed.report.json`, next success removes stale failed report; report contains status, runtime, input/output SHA-256+sizes, every effective parameter incl. defaults/env, `available_parameters` mirroring `--help`, tool versions, exact external argv, statistics, warnings; ASCII-safe console; overwrite without prompting; refuse output path equal to input path; unknown `.env` keys warn and continue, missing explicit `--env-file` hard-fails.

## Scope

1. Baseline first: record current test count (`uv run pytest` from `tool/`) and capture golden outputs: run current `midi2ly` on the existing Baihu... transcribed MIDI under `sheet/` and on Minuet in G, save resulting `.ly` (and `structured.musicxml`) to a temp dir outside `sheet/`, record SHA-256. If those fixtures are not present, say so and use the best available real MIDI in repo; do not fabricate.
2. `midi2xml` (new): current midi2ly up to and including MuseScore structuring (`clean.py`, `structure.py` move/adapt). Outputs: `structured.musicxml` (exact filename, seam artifact), `cleaned.mid` only when cleaning ran, `midi2xml.report.json`. Cleaning behavior unchanged: auto-on only when sibling `audio2midi.report.json` status ok and recorded output hash matches input MIDI; `--clean/--no-clean`, `--merge-gap-ms`, `--min-note-ms` unchanged; report cleaning ran/reason/stats as now, plus `source_type: "midi-structured"`.
3. `xml2ly` (new): MusicXML -> `<title>.ly` + `xml2ly.report.json` via existing `pianocore/lilypond.py` + `pianocore/converter/`. Inputs: explicit `.musicxml`/`.xml`/`.mxl` file, piece name, or piece directory resolving MusicXML candidates like other stages resolve targets (multiple -> `--select`/prompt). Title/template/PianoStaff/output style identical to current midi2ly. Report records input MusicXML source type when a sibling stage report hash-matches it (`midi-structured` now; other values later), else `unknown`.
4. Chunking: current midi2ly writes `chunks/` + `lilypond_chunks/`. Determine from code whether chunking is load-bearing for converter correctness or historical. If not load-bearing, remove it; xml2ly converts whole score in one pass. If load-bearing, keep inside xml2ly only with temp-dir swap safety and document why in README. Report finding with evidence; do not guess silently.
5. Equivalence: `midi2xml` then `xml2ly` on golden inputs must produce `.ly` byte-identical to golden preferred; any diff explained line by line in report.
6. Remove `midi2ly` package, script entry, migrated tests. Update README stage graph, pyproject scripts, setup.sh/.env.example references. Do not touch audio2midi/ly2audio behavior. Touch pianocore only where split requires, say why.

Out of scope: sheet OMR, homr, new dependencies, converter feature fixes (tempo/key-change/single-staff handling is Phase 2), chaining tool.

## Constraints
- Do NOT commit/push/tag/branch. I verify and commit. `git status` first; dirty beyond untracked task file -> stop and report.
- Do NOT touch `sheet/`/`archive/` except reading and generated outputs under target dirs during E2E. Golden captures to temp.
- No new dependencies. Tests need no GPU/network/MuseScore; mock subprocesses.
- Focused diff; other issues listed in report, not fixed.

## Tests
Migrate test_midi2ly.py to test_midi2xml.py + test_xml2ly.py without losing assertions. Add: split equivalence fixture (golden .ly, MuseScore mocked or fixture MusicXML), cleaning auto-detection in midi2xml, xml2ly explicit file in target dir reuses dir/title, source_type recording, failed rerun preserves outputs + failed report for both stages. Full suite green; report baseline vs final exact lines.

## E2E
Golden diff result for both pieces; `--help` for midi2xml/xml2ly grouped with defaults; confirm `midi2ly` command no longer exists; compile one resulting .ly with LilyPond if available, report result.

## Report back
1. Summary + deviations. 2. Chunking finding with evidence. 3. `git diff --stat` + file list. 4. Test baseline vs final exact lines. 5. Golden diff + E2E evidence. 6. Blockers/ambiguities/other issues. 7. Suggested commit message, do not commit.

Work autonomously; ask only when blocked on my action or a genuinely ambiguous product decision.
