from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

from pianocore.musicxml import split_grand_staff_xml

_ALLOWED_ACCIDENTALS = {
    "sharp",
    "flat",
    "natural",
    "double-sharp",
    "flat-flat",
    "sharp-sharp",
    "natural-sharp",
    "natural-flat",
    "quarter-sharp",
    "quarter-flat",
    "three-quarters-sharp",
    "three-quarters-flat",
}
_PITCH_CLASSES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}


def _pitch_label(step: str, alter: float, octave: int) -> str:
    suffix = "#" if alter == 1 else "b" if alter == -1 else ""
    if alter not in (0, 1, -1):
        suffix = f"({alter:+g})"
    return f"{step}{suffix}{octave}"


def _midi_number(step: str, alter: float, octave: int) -> int | None:
    pc = _PITCH_CLASSES.get(step.upper())
    if pc is None:
        return None
    return (octave + 1) * 12 + pc + int(round(alter))


def _tie_types(note: ET.Element) -> tuple[bool, bool]:
    start = False
    stop = False
    for tie in note.findall("tie"):
        value = tie.get("type")
        if value == "start":
            start = True
        elif value == "stop":
            stop = True
        elif value == "continue":
            start = True
            stop = True
    for tied in note.findall("notations/tied"):
        value = tied.get("type")
        if value == "start":
            start = True
        elif value == "stop":
            stop = True
        elif value == "continue":
            start = True
            stop = True
    return start, stop


class MusicXMLValidator:
    """Collects manual-correction warnings for OMR MusicXML pages.

    Warnings never fail the stage. Open tie state is carried across pages so a
    tie that legitimately continues on the next page is not reported broken.
    """

    def __init__(self) -> None:
        self._open_ties: dict[tuple, tuple[int, str, int, str]] = {}

    def validate_page(self, musicxml_path: Path, page_number: int) -> list[str]:
        try:
            return self._validate_page(Path(musicxml_path), page_number)
        except Exception as exc:  # validation must never fail the stage
            return [
                f"validator: page {page_number}: could not inspect MusicXML "
                f"({type(exc).__name__}: {exc})"
            ]

    def _validate_page(self, musicxml_path: Path, page_number: int) -> list[str]:
        warnings: list[str] = []
        raw = musicxml_path.read_text(encoding="utf-8")
        split = split_grand_staff_xml(raw)
        root = ET.fromstring(split if split is not None else raw)
        parts = root.findall("part")
        if not parts:
            return [f"validator: page {page_number}: MusicXML has no parts"]

        for staff_index, part in enumerate(parts, start=1):
            self._validate_part(part, page_number, staff_index, warnings)
        return warnings

    def _validate_part(
        self,
        part: ET.Element,
        page_number: int,
        staff_index: int,
        warnings: list[str],
    ) -> None:
        divisions = 1
        beats = 4
        beat_type = 4
        timings: list[tuple[str, float, float, int, int]] = []
        for measure_index, measure in enumerate(part.findall("measure"), start=1):
            measure_number = measure.get("number") or str(measure_index)
            attributes = measure.find("attributes")
            if attributes is not None:
                div_text = attributes.findtext("divisions")
                if div_text:
                    try:
                        divisions = max(1, int(float(div_text.strip())))
                    except ValueError:
                        pass
                time_el = attributes.find("time")
                if time_el is not None:
                    beats_text = time_el.findtext("beats")
                    beat_type_text = time_el.findtext("beat-type")
                    try:
                        if beats_text:
                            beats = int(float(beats_text.strip()))
                        if beat_type_text:
                            beat_type = int(float(beat_type_text.strip()))
                    except ValueError:
                        pass

            total, expected = self._measure_timing(measure, divisions, beats, beat_type)
            timings.append((measure_number, total, expected, beats, beat_type))
            self._validate_notes(
                measure, measure_number, page_number, staff_index, warnings
            )

        suppressed: set[int] = set()
        if len(timings) >= 2:
            first, last = timings[0], timings[-1]
            first_total, first_expected = first[1], first[2]
            last_total, last_expected = last[1], last[2]
            if (
                first_expected > 0
                and last_expected == first_expected
                and 0 < first_total < first_expected - 1e-6
                and 0 < last_total < last_expected - 1e-6
                and abs(first_total + last_total - first_expected) <= 1e-6
            ):
                suppressed = {0, len(timings) - 1}

        for idx, (measure_number, total, expected, beats, beat_type) in enumerate(timings):
            if expected > 0 and abs(total - expected) > 1e-6 and idx not in suppressed:
                warnings.append(
                    f"beat-sum: page {page_number}, measure {measure_number}, staff {staff_index}: "
                    f"{total:g}/{expected:g} divisions (time {beats}/{beat_type})"
                )

    def _measure_timing(
        self,
        measure: ET.Element,
        divisions: int,
        beats: int,
        beat_type: int,
    ) -> tuple[float, float]:
        if beat_type <= 0:
            return 0.0, 0.0
        expected = beats * 4.0 / beat_type * divisions
        total = 0.0
        for child in measure:
            if child.tag == "note":
                if child.find("grace") is not None:
                    continue
                if child.find("chord") is not None:
                    continue
                duration_text = child.findtext("duration")
                if duration_text:
                    try:
                        total += float(duration_text.strip())
                    except ValueError:
                        pass
            elif child.tag == "backup":
                duration_text = child.findtext("duration")
                if duration_text:
                    try:
                        total -= float(duration_text.strip())
                    except ValueError:
                        pass
            elif child.tag == "forward":
                duration_text = child.findtext("duration")
                if duration_text:
                    try:
                        total += float(duration_text.strip())
                    except ValueError:
                        pass
        return total, expected

    def _validate_notes(
        self,
        measure: ET.Element,
        measure_number: str,
        page_number: int,
        staff_index: int,
        warnings: list[str],
    ) -> None:
        outliers: list[str] = []
        accidental_issues: list[str] = []

        for note in measure.findall("note"):
            if note.find("rest") is not None:
                continue
            pitch_el = note.find("pitch")
            if pitch_el is None:
                continue
            step = (pitch_el.findtext("step") or "C").strip().upper()
            alter_text = pitch_el.findtext("alter")
            try:
                alter = float(alter_text.strip()) if alter_text else 0.0
            except ValueError:
                alter = 0.0
            try:
                octave = int((pitch_el.findtext("octave") or "4").strip())
            except ValueError:
                octave = 4
            label = _pitch_label(step, alter, octave)

            midi = _midi_number(step, alter, octave)
            if midi is not None:
                if staff_index == 1 and (midi < 48 or midi > 96):
                    outliers.append(label)
                elif staff_index >= 2 and (midi < 24 or midi > 72):
                    outliers.append(label)

            accidental = note.findtext("accidental")
            if accidental:
                accidental = accidental.strip()
                if accidental not in _ALLOWED_ACCIDENTALS:
                    accidental_issues.append(f"{label} unknown accidental {accidental!r}")
                elif accidental in {"sharp", "flat"} and alter == 0:
                    accidental_issues.append(f"{label} {accidental} with alter 0")
                elif accidental == "natural" and alter != 0:
                    accidental_issues.append(
                        f"{label} natural with alter {alter:+g}"
                    )
            if abs(alter) > 2:
                accidental_issues.append(f"{label} alter {alter:+g}")
            elif abs(alter) > 0 and abs(alter) != 1:
                accidental_issues.append(f"{label} non-integer alter {alter:+g}")

            voice = (note.findtext("voice") or "1").strip()
            start, stop = _tie_types(note)
            key = (staff_index, voice, step, alter, octave)
            if stop:
                if key in self._open_ties:
                    self._open_ties.pop(key)
                else:
                    warnings.append(
                        f"broken-tie: page {page_number}, measure {measure_number}, "
                        f"staff {staff_index}: tie stop without start for {label}"
                    )
            if start:
                if key in self._open_ties:
                    old_page, old_measure, old_staff, old_label = self._open_ties[key]
                    warnings.append(
                        f"broken-tie: page {page_number}, measure {measure_number}, "
                        f"staff {staff_index}: overlapping tie start for {label} "
                        f"(previous start page {old_page}, measure {old_measure}, staff {old_staff})"
                    )
                self._open_ties[key] = (page_number, measure_number, staff_index, label)

        if outliers:
            warnings.append(
                f"octave-outlier: page {page_number}, measure {measure_number}, "
                f"staff {staff_index}: {', '.join(outliers)}"
            )
        if accidental_issues:
            warnings.append(
                f"accidental: page {page_number}, measure {measure_number}, "
                f"staff {staff_index}: {'; '.join(accidental_issues)}"
            )

    def finish(self) -> list[str]:
        warnings: list[str] = []
        for _key, (page, measure, staff, label) in sorted(
            self._open_ties.items(), key=lambda item: (item[1][0], item[1][1])
        ):
            warnings.append(
                f"broken-tie: page {page}, measure {measure}, staff {staff}: "
                f"tie start without stop by end of score for {label}"
            )
        self._open_ties.clear()
        return warnings


def page_xml_counts(musicxml_path: Path) -> dict:
    """Per-page note/rest/measure counts from the OMR MusicXML."""
    raw = Path(musicxml_path).read_text(encoding="utf-8")
    root = ET.fromstring(raw)
    parts = root.findall("part")
    measures = max((len(part.findall("measure")) for part in parts), default=0)
    pitched = 0
    rests = 0
    for note in root.findall(".//note"):
        if note.find("rest") is not None:
            rests += 1
        elif note.find("pitch") is not None:
            pitched += 1
    return {
        "measures": measures,
        "note_count": pitched,
        "rest_count": rests,
    }
