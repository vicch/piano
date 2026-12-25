"""LilyPond reader: a light-weight scanner that walks a .ly file's music and records
what the performance engine needs from the notation (the MIDI stays the note source):
bar structure (partials, volta repeats and alternatives), tempo marks, dynamics and
per-note flags (ties, slurs, articulations, fermatas) with their beat positions.

Only the subset of LilyPond syntax emitted by the pianocore templates is handled;
anything unknown is skipped without taking time.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

ZERO = Fraction(0)
ONE = Fraction(1)
_UNSET = object()

DYNAMICS = {
    "\\ppppp": 20, "\\pppp": 25, "\\ppp": 30, "\\pp": 40, "\\p": 50, "\\mp": 62,
    "\\mf": 74, "\\f": 86, "\\ff": 98, "\\fff": 110, "\\ffff": 116,
    "\\fp": 76, "\\sf": 84, "\\sfz": 84, "\\fz": 84,
}
ARTICULATIONS = {
    "-.": "staccato", "-!": "staccato", "-^": "marcato", "--": "marcato",
    "->": "accent", "-_": "tenuto", "\\staccato": "staccato", "\\marcato": "marcato",
    "\\accent": "accent", "\\tenuto": "tenuto", "\\fermata": "fermata",
    "\\shortfermata": "fermata", "\\longfermata": "fermata", "\\espressivo": "espressivo",
}
STATEMENT_CMDS = {"\\set", "\\unset", "\\override", "\\revert", "\\tweak"}
MODIFIER_CMDS = {"\\once", "\\temporary", "\\single", "\\hideNotes", "\\unHideNotes"}
GRACE_CMDS = {"\\grace", "\\acciaccatura", "\\appoggiatura", "\\slashedGrace"}
SKIP_BLOCK_CMDS = {"\\header", "\\paper", "\\layout", "\\midi"}
STAFF_TYPES = {"Staff", "DrumStaff", "RhythmicStaff", "TabStaff"}
SKIP_CONTEXTS = {"ChordNames", "Lyrics", "FiguredBass", "Devnull", "FretBoards"}
DURATION_CMDS = {"\\breve": Fraction(8), "\\longa": Fraction(16), "\\maxima": Fraction(32)}

TEMPO_WORDS = (
    ("prestissimo", 200), ("presto", 176), ("vivace", 150), ("allegretto", 112),
    ("allegro", 132), ("moderato", 104), ("andantino", 92), ("andante", 80),
    ("adagietto", 72), ("adagio", 68), ("larghetto", 60), ("largo", 50), ("grave", 40),
)

_WORD_DELIMITERS = set('{}<>|~()[]\\%#"-^=') | set(" \t\r\n")
_EVENT_RE = re.compile(r"^([a-g](?:[a-z]{1,2})?)([,']*)([!?]?)(\d[^,']*)?$")
_REST_RE = re.compile(r"^([rsRq])(\d[^,']*)?$")
_DURATION_RE = re.compile(r"^(\d+)(\.*)(?:\*(\d+)(?:/(\d+))?)?$")
_ALTERS = {"": 0, "s": 1, "is": 1, "f": -1, "es": -1, "ss": 2, "ff": -2, "x": 2}


# ---------------------------------------------------------------- tokens

def tokenize(text: str) -> list[tuple[str, str]]:
    """Split LilyPond source into (kind, text) tokens: cmd, str, scheme, word, punct."""
    tokens: list[tuple[str, str]] = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c.isspace():
            i += 1
        elif c == "%":
            if text.startswith("%{", i):
                end = text.find("%}", i + 2)
                i = n if end < 0 else end + 2
            else:
                end = text.find("\n", i)
                i = n if end < 0 else end
        elif c == '"':
            start = i
            i = _skip_string(text, i)
            tokens.append(("str", text[start:i]))
        elif c == "#":
            start = i
            i += 1
            if text.startswith("#'", i):
                i += 1
            if i < n and text[i] == "(":
                depth = 0
                while i < n:
                    if text[i] == '"':
                        i = _skip_string(text, i)
                        continue
                    if text[i] == "(":
                        depth += 1
                    elif text[i] == ")":
                        depth -= 1
                        if depth == 0:
                            i += 1
                            break
                    i += 1
            elif i < n and text[i] == '"':
                i = _skip_string(text, i)
            else:
                while i < n and text[i] not in _WORD_DELIMITERS:
                    i += 1
            tokens.append(("scheme", text[start:i]))
        elif c == "\\":
            if i + 1 < n and text[i + 1].isalpha():
                j = i + 1
                while j < n and text[j].isalnum():
                    j += 1
                tokens.append(("cmd", text[i:j]))
                i = j
            else:
                tokens.append(("punct", text[i:i + 2]))
                i += 2
        elif text.startswith("<<", i):
            tokens.append(("punct", "<<"))
            i += 2
        elif text.startswith(">>", i):
            tokens.append(("punct", ">>"))
            i += 2
        elif text.startswith("-->", i):
            tokens.append(("punct", "->"))
            i += 3
        elif c == "-" and i + 1 < n and text[i + 1] in ".^_>":
            tokens.append(("punct", text[i:i + 2]))
            i += 2
        elif c == "-" and i + 1 < n and text[i + 1].isdigit():
            j = i + 1
            while j < n and text[j].isdigit():
                j += 1
            tokens.append(("punct", text[i:j]))
            i = j
        elif c in "{}<>|~()[]-^=,.":
            tokens.append(("punct", c))
            i += 1
        else:
            j = i
            while j < n and text[j] not in _WORD_DELIMITERS:
                j += 1
            if j == i:
                j += 1
            tokens.append(("word", text[i:j]))
            i = j
    return tokens


def _skip_string(text: str, i: int) -> int:
    j = i + 1
    while j < len(text):
        if text[j] == "\\":
            j += 2
        elif text[j] == '"':
            return j + 1
        else:
            j += 1
    return j


# ---------------------------------------------------------------- model

@dataclass
class Bar:
    length: Fraction
    partial: bool = False
    kind: str = "plain"       # plain | body | alt | unfold
    volta: int = 0
    alt: int = 0
    count: int = 0

    @property
    def tag(self) -> tuple:
        return (self.kind, self.volta, self.alt)


@dataclass
class NoteEv:
    onset: Fraction
    dur: Fraction
    pitches: tuple[int, ...]
    staff: int
    tie: bool = False
    tied_from: bool = False
    slur: int = 0
    slur_end: bool = False
    arts: tuple[str, ...] = ()


@dataclass
class LilyScore:
    events: list[NoteEv] = field(default_factory=list)
    tempo_marks: list[tuple[Fraction, float | None, str]] = field(default_factory=list)
    dynamics: list[tuple[Fraction, str, float | None]] = field(default_factory=list)
    title: str = ""
    staves: int = 0
    staff_bars: dict[int, list[Bar]] = field(default_factory=dict)

    @property
    def bars(self) -> list[Bar]:
        """Bars of the staff that carries the bar structure: the one written with
        explicit partial measures, else the one with the most bars."""
        if not self.staff_bars:
            return []
        staves = self.staff_bars
        with_partial = [s for s, bars in staves.items() if any(b.partial for b in bars)]
        if with_partial:
            return staves[with_partial[0]]
        return staves[max(staves, key=lambda s: len(staves[s]))]

    @property
    def total_beats(self) -> Fraction:
        return sum((b.length for b in self.bars), ZERO)

    @property
    def bar_starts(self) -> list[Fraction]:
        starts, pos = [], ZERO
        for bar in self.bars:
            starts.append(pos)
            pos += bar.length
        return starts


def unfold_repeats(bars: list[Bar]) -> list[tuple[int, int]]:
    """Written bars -> performed bars as (bar index, pass), following LilyPond's
    unfolded-repeat semantics (the first alternative is replayed when there are
    fewer alternatives than repeats)."""
    out: list[tuple[int, int]] = []
    i, n = 0, len(bars)
    while i < n:
        bar = bars[i]
        if bar.kind in ("body", "unfold"):
            j = i
            while j < n and bars[j].kind == bar.kind and bars[j].volta == bar.volta:
                j += 1
            alts: dict[int, list[int]] = {}
            k = j
            if bar.kind == "body":
                while k < n and bars[k].kind == "alt" and bars[k].volta == bar.volta:
                    alts.setdefault(bars[k].alt, []).append(k)
                    k += 1
            for p in range(max(1, bar.count)):
                out.extend((x, p) for x in range(i, j))
                if alts:
                    key = sorted(alts)[min(p, len(alts) - 1)]
                    out.extend((x, p) for x in alts[key])
            i = k
        else:
            out.append((i, 0))
            i += 1
    return out


def tempo_from_word(text: str) -> float | None:
    words = text.strip().strip('"').lower()
    for word, bpm in TEMPO_WORDS:
        if word in words:
            return float(bpm)
    return None


def pitch_midi(name: str) -> int:
    return 48 + {"c": 0, "d": 2, "e": 4, "f": 5, "g": 7, "a": 9, "b": 11}[name[0]] + _ALTERS.get(name[1:], 0)


# ---------------------------------------------------------------- scanner

class _Scanner:
    def __init__(self, tokens: list[tuple[str, str]]):
        self.toks = tokens
        self.i = 0
        self.score = LilyScore()
        self.pos = ZERO
        self.bar_start = ZERO
        self.sig_len = Fraction(3)
        self.bar_len = Fraction(3)
        self.partial_bar = False
        self.last_dur = ONE
        self.scale = ONE
        self.tags: dict = {}
        self.staff: int | None = None
        self.shadow = 0
        self.slur = 0
        self.last_event: NoteEv | None = None
        self.prev_event: NoteEv | None = None
        self.pending_repeat: tuple[str, int, int] | None = None
        self.pending_alt = False
        self.last_volta = 0
        self.alt_counter = 0
        self.alt_volta = 0
        self.pending_ctx: object = _UNSET
        self.pending_scale: Fraction | None = None
        self.pending_grace = False
        self.pending_after = False
        self.child_return = False
        self.definitions: dict[str, tuple] = {}

    # -- helpers -----------------------------------------------------------
    def peek(self) -> tuple[str, str] | None:
        return self.toks[self.i] if self.i < len(self.toks) else None

    def take(self) -> tuple[str, str]:
        tok = self.toks[self.i]
        self.i += 1
        return tok

    def skip_block(self) -> None:
        """Skip the balanced { ... } / << ... >> block that starts at the next delimiter."""
        depth = 0
        while self.i < len(self.toks):
            tok = self.take()
            if tok[0] == "punct" and tok[1] in ("{", "<<", "<"):
                depth += 1
            elif tok[0] == "punct" and tok[1] in ("}", ">>", ">"):
                depth -= 1
                if depth == 0:
                    return

    def skip_value(self) -> None:
        """Skip one value: a string/scheme/word, or a braced block or markup."""
        tok = self.peek()
        if tok is None:
            return
        if tok[0] in ("scheme", "str", "word") or (tok[0] == "cmd"):
            self.take()
            return
        if tok[0] == "punct" and tok[1] in ("{", "<<"):
            self.skip_block()
            return
        if tok[0] == "punct":
            self.take()

    @staticmethod
    def parse_duration(text: str) -> Fraction | None:
        m = _DURATION_RE.match(text)
        if not m:
            return None
        base, dots, mul_num, mul_den = m.groups()
        unit = Fraction(4, int(base))
        dur = unit
        for k in range(len(dots)):
            dur += unit / (2 ** (k + 1))
        if mul_num:
            dur *= Fraction(int(mul_num), int(mul_den or 1))
        return dur

    def _add(self, dur: Fraction) -> None:
        self.pos += dur * self.scale
        if self.shadow or self.staff is None or dur == ZERO:
            return
        while self.pos - self.bar_start >= self.bar_len:
            self.score.staff_bars.setdefault(self.staff, []).append(
                Bar(self.bar_len, self.partial_bar, **self.tags)
            )
            self.bar_start += self.bar_len
            if self.partial_bar:
                self.partial_bar = False
                self.bar_len = self.sig_len

    def _event(self, pitches: tuple[int, ...], dur: Fraction | None) -> None:
        if dur is None:
            dur = self.last_dur
        self.last_dur = dur
        grace = self.pending_grace
        self.pending_grace = self.pending_after
        self.pending_after = False
        ev = NoteEv(
            onset=self.pos,
            dur=ZERO if grace else dur * self.scale,
            pitches=pitches,
            staff=-1 if self.staff is None else self.staff,
            slur=self.slur,
        )
        prev = self.prev_event if self.staff is not None else None
        if grace:
            ev.tied_from = True
        elif (
            prev is not None and prev.tie and prev.onset + prev.dur == ev.onset
            and (set(prev.pitches) & set(pitches))
        ):
            ev.tied_from = True
        self.last_event = ev
        if self.staff is not None:
            self.prev_event = ev
            if not grace:
                self.score.events.append(ev)
        if not grace:
            self._add(dur)

    def _attach(self, text: str) -> None:
        """Attachment (dynamic, articulation, slur, tie) on the preceding event."""
        ev = self.last_event
        if text in DYNAMICS:
            self._dynamic("mark", DYNAMICS[text])
        elif text in ("\\<", "\\cresc"):
            self._dynamic("cresc", None)
        elif text in ("\\>", "\\decresc", "\\dim"):
            self._dynamic("decresc", None)
        elif text in ("\\!", "\\endDecresc", "\\endCresc"):
            self._dynamic("end", None)
        elif text in ARTICULATIONS:
            if ev is not None:
                ev.arts += (ARTICULATIONS[text],)
        elif text == "~":
            if ev is not None:
                ev.tie = True
        elif text in ("(", "\\("):
            self.slur += 1
            if ev is not None:
                ev.slur = self.slur
        elif text in (")", "\\)"):
            if self.slur > 0:
                self.slur = 0
                if ev is not None:
                    ev.slur_end = True

    def _dynamic(self, kind: str, level: float | None) -> None:
        if self.shadow:
            return
        pos = ev.onset if (ev := self.last_event) is not None else self.pos
        self.score.dynamics.append((pos, kind, level))

    def _tempo(self) -> None:
        text = ""
        tok = self.peek()
        if tok is not None and tok[0] == "str":
            text = self.take()[1]
        elif tok is not None and tok[1] == "\\markup":
            text = "markup"
            self.take()
            self.skip_value()
        elif tok is not None and tok[0] == "scheme":
            self.take()
        bpm = None
        tok = self.peek()
        if tok is not None and tok[0] == "word" and _DURATION_RE.match(tok[1]):
            nxt = self.toks[self.i + 1] if self.i + 1 < len(self.toks) else None
            if nxt is not None and nxt[1] == "=":
                self.take()
                self.take()
                num = self.peek()
                if num is not None and num[0] == "word":
                    bpm = float(re.match(r"[\d.]+", num[1]).group())
                    self.take()
        if not self.shadow:
            self.score.tempo_marks.append((self.pos, bpm, text))

    def _rhythmic(self, tok: tuple[str, str]) -> bool:
        """Handle a note, rest, skip or duration token; False when it is none of them."""
        kind, text = tok
        if kind == "cmd":
            if text in DURATION_CMDS:
                self._event((), DURATION_CMDS[text])
                return True
            if text == "\\skip":
                nxt = self.peek()
                self._event((), self.parse_duration(nxt[1]) if nxt and nxt[0] == "word" else None)
                return True
            return False
        m = _EVENT_RE.match(text)
        if m:
            name, octave, _acc, dur = m.groups()
            if name[1:] not in _ALTERS:
                return False
            written = self.parse_duration(dur) if dur else None
            if dur and written is None:
                return False
            pitch = pitch_midi(name) + 12 * (octave.count("'") - octave.count(","))
            self._event((pitch,), written)
            return True
        m = _REST_RE.match(text)
        if m:
            written = self.parse_duration(m.group(2)) if m.group(2) else None
            if m.group(2) and written is None:
                return False
            self._event((), written)
            return True
        if kind == "word" and _DURATION_RE.match(text) and self.last_event is not None:
            return True  # whitespace-separated duration of the previous event
        return False

    # -- main walk ---------------------------------------------------------
    def run(self, text: str) -> LilyScore:
        m = re.search(r'\(define\s+title\s+"([^"]*)"', text) or re.search(
            r'\btitle\s*=\s*"([^"]*)"', text
        )
        self.score.title = m.group(1) if m else ""
        self._collect_definitions()
        score_at = next((k for k, t in enumerate(self.toks) if t == ("cmd", "\\score")), None)
        if score_at is not None:
            self.i = score_at + 1
            while self.i < len(self.toks) and self.toks[self.i][1] != "{":
                self.take()
            if self.i < len(self.toks):
                self.take()
                self.parse("}")
        else:
            self.parse(None)
        return self.score

    def parse(self, stop: str | None, special: str | None = None) -> None:
        outer_staff, outer_scale = self.staff, self.scale
        while self.i < len(self.toks):
            kind, text = self.toks[self.i]
            if kind == "punct":
                if text in ("}", ">>"):
                    if text == ">>" and stop == "\\\\":
                        break
                    self.i += 1
                    if text == stop:
                        break
                    continue
                if text in ("{", "<<"):
                    if self.child_return:
                        # direct child block of a << ... >> group: one whole context
                        self.child_return = False
                        self.i += 1
                        self._block(parallel=text == "<<", parent=special)
                        break
                    self.i += 1
                    if self.pending_grace or self.pending_ctx in SKIP_CONTEXTS:
                        self.pending_grace = False
                        self.pending_ctx = _UNSET
                        self.skip_block()
                        continue
                    self._block(parallel=text == "<<", parent=special)
                    continue
                if text == "<":
                    self.i += 1
                    self._chord()
                    continue
                self.i += 1
                if text not in ("[", "]"):
                    self._attach(text)
                continue
            self.i += 1
            if kind in ("str", "scheme") or text in MODIFIER_CMDS:
                continue
            if self._rhythmic((kind, text)):
                continue
            if kind == "word" and text in self.definitions:
                self._expand(text, special)
            if text == "\\repeat":
                self._repeat()
            elif text == "\\alternative":
                self.pending_alt = True
            elif text == "\\partial":
                self._partial()
            elif text == "\\time":
                self._time()
            elif text == "\\tempo":
                self._tempo()
            elif text in GRACE_CMDS:
                self.pending_grace = True
            elif text == "\\afterGrace":
                self.pending_after = True
            elif text in ("\\times", "\\tuplet"):
                nxt = self.peek()
                if nxt is not None and nxt[0] == "word" and "/" in nxt[1]:
                    num, den = nxt[1].split("/")[:2]
                    if num.isdigit() and den.isdigit():
                        # \times 2/3 plays 2 in the time of 3; \tuplet 3/2 plays 3 in 2
                        self.pending_scale = (
                            Fraction(int(num), int(den)) if text == "\\times"
                            else Fraction(int(den), int(num))
                        )
                        self.take()
                        nxt = self.peek()
                        if nxt is not None and nxt[0] == "word" and _DURATION_RE.match(nxt[1]):
                            self.take()
            elif text in ("\\new", "\\context"):
                self._new_context()
            elif text == "\\relative":
                nxt = self.peek()
                if nxt is not None and nxt[0] == "word" and _EVENT_RE.match(nxt[1]):
                    self.take()
            elif text == "\\transpose":
                for _ in range(2):
                    nxt = self.peek()
                    if nxt is not None and nxt[0] == "word" and _EVENT_RE.match(nxt[1]):
                        self.take()
            elif text in SKIP_BLOCK_CMDS or text == "\\with":
                self.skip_value()
            elif text in ("\\markup", "\\markuplist"):
                self.skip_value()
            elif text in STATEMENT_CMDS:
                self._statement()
            elif text in ("\\clef", "\\bar", "\\ottava", "\\key", "\\accidentalStyle",
                          "\\stringNumber", "\\textMark", "\\mark"):
                self.skip_value()
            else:
                self._attach(text)
        self.staff, self.scale = outer_staff, outer_scale

    def _block(self, parallel: bool, parent: str | None) -> None:
        special, saved = None, self.tags
        if self.pending_repeat is not None:
            kind, volta, count = self.pending_repeat
            self.pending_repeat = None
            self.last_volta = volta
            special = kind
            self.tags = {"kind": kind, "volta": volta, "alt": 0, "count": count}
        elif self.pending_alt:
            self.pending_alt = False
            special = "alt_container"
            self.alt_counter, self.alt_volta = 0, self.last_volta
        elif parent == "alt_container" and not parallel:
            self.alt_counter += 1
            special = "alt_child"
            self.tags = {"kind": "alt", "volta": self.alt_volta, "alt": self.alt_counter, "count": 0}
        scale, pending = self.scale, self.pending_scale
        self.pending_scale = None
        if pending is not None:
            self.scale = pending
        if self.pending_ctx is not _UNSET:
            self.staff = self.pending_ctx
            self.pending_ctx = _UNSET
        if parallel:
            self._parallel(special)
        else:
            self.parse("}", special)
        self.tags, self.scale = saved, scale

    def _parallel(self, special: str | None) -> None:
        """Inside << ... >>: every direct child block (one per context, e.g. the
        treble staff, the dynamics and the bass staff of a PianoStaff) starts at the
        same beat, as does every \\\\ -separated voice; later voices are not recorded."""
        def snap():
            return (self.pos, self.bar_start, self.bar_len, self.partial_bar,
                    self.last_dur, self.slur, self.last_event, self.prev_event)

        def restore(state):
            (self.pos, self.bar_start, self.bar_len, self.partial_bar,
             self.last_dur, self.slur, self.last_event, self.prev_event) = state

        start = snap()
        best, first, voice = start, True, False
        while True:
            tok = self.peek()
            if tok is None or tok[1] == ">>":
                break
            if not first:
                restore(start)
            if tok == ("punct", "\\\\"):
                self.i += 1
                first, voice = False, True
                continue
            if voice:
                self.shadow += 1
            self.child_return = True
            self.parse(None, special)
            if voice:
                self.shadow -= 1
            state = snap()
            best = state if state[0] > best[0] else best
            first = False
        restore(best)

    def _chord(self) -> None:
        pitches: list[int] = []
        inner: Fraction | None = None
        while self.i < len(self.toks):
            kind, text = self.toks[self.i]
            if kind == "punct" and text == ">":
                self.i += 1
                break
            self.i += 1
            if kind == "word":
                m = _EVENT_RE.match(text)
                if m and m.group(1)[1:] in _ALTERS:
                    octs = m.group(2)
                    pitches.append(pitch_midi(m.group(1)) + 12 * (octs.count("'") - octs.count(",")))
                    if inner is None and m.group(4):
                        inner = self.parse_duration(m.group(4))
        nxt = self.peek()
        written = False
        if nxt is not None and nxt[0] == "word" and _DURATION_RE.match(nxt[1]):
            inner = self.parse_duration(self.take()[1])
            written = True
        if pitches or written or inner is not None:
            self._event(tuple(pitches), inner)

    def _repeat(self) -> None:
        nxt = self.peek()
        rtype = self.take()[1] if nxt is not None and nxt[0] == "word" else ""
        count = 1
        nxt = self.peek()
        if nxt is not None and nxt[0] == "word" and nxt[1].isdigit():
            count = int(self.take()[1])
        if rtype == "volta":
            self.pending_repeat = ("body", self.last_volta + 1, max(2, count))
        elif rtype == "unfold":
            self.pending_repeat = ("unfold", self.last_volta + 1, max(1, count))

    def _partial(self) -> None:
        nxt = self.peek()
        dur = self.parse_duration(nxt[1]) if nxt is not None and nxt[0] in ("word", "cmd") else None
        if nxt is not None and nxt[0] in ("word", "cmd"):
            self.take()
        if dur is not None:
            self.bar_start = self.pos
            self.bar_len = dur
            self.partial_bar = True

    def _time(self) -> None:
        nxt = self.peek()
        if nxt is not None and nxt[0] == "word" and "/" in nxt[1]:
            num, den = nxt[1].split("/")[:2]
            if num.isdigit() and den.isdigit():
                self.sig_len = Fraction(4 * int(num), int(den))
                self.bar_len = self.sig_len
            self.take()
        else:
            self.skip_value()

    def _expand(self, name: str, special: str | None) -> None:
        """Play a music variable defined at top level (NAME = { ... })."""
        toks, i, last_dur = self.toks, self.i, self.last_dur
        self.toks, self.i = self.definitions[name]
        tok = self.peek()
        if tok is not None and tok[1] in ("{", "<<"):
            self.i += 1
            self._block(parallel=tok[1] == "<<", parent=special)
        else:
            self._expand_value(special)
        self.toks, self.i, self.last_dur = toks, i, last_dur

    def _expand_value(self, special: str | None) -> None:
        kind, text = self.take()
        if kind == "cmd" and text in GRACE_CMDS:
            self.pending_grace = True
        elif kind == "cmd" and text not in ("\\markup",):
            self._attach(text)
        elif not self._rhythmic((kind, text)):
            pass

    def _collect_definitions(self) -> None:
        toks = self.toks
        end = next((k for k, t in enumerate(toks) if t == ("cmd", "\\score")), len(toks))
        for j in range(end - 2):
            if toks[j][0] == "word" and toks[j + 1] == ("punct", "="):
                self.definitions[toks[j][1]] = (toks, j + 2)

    def _new_context(self) -> None:
        nxt = self.peek()
        ctx_type = nxt[1] if nxt is not None and nxt[0] == "word" else ""
        if nxt is not None and nxt[0] == "word":
            self.take()
        while (tok := self.peek()) is not None and tok[1] in ("=", "\\with"):
            self.take()
            self.skip_value()
        if ctx_type in STAFF_TYPES:
            self.score.staves += 1
            self.pending_ctx = self.score.staves - 1
        elif ctx_type in SKIP_CONTEXTS:
            self.pending_ctx = ctx_type
        elif ctx_type == "Dynamics":
            self.pending_ctx = None

    def _statement(self) -> None:
        """Skip \\set / \\override / \\revert ... up to the end of its value."""
        while (tok := self.peek()) is not None:
            if tok[1] == "=":
                self.take()
                nxt = self.peek()
                if nxt is not None and nxt[1] in ("{", "<<"):
                    self.skip_block()
                else:
                    self.skip_value()
                    nxt = self.peek()
                    if nxt is not None and nxt[0] == "punct" and nxt[1] == "'":
                        self.take()
                return
            if tok[1] == "." or tok[0] in ("word", "cmd", "scheme"):
                self.take()
                continue
            return


def read_lilypond(path: Path) -> LilyScore:
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return _Scanner(tokenize(text)).run(text)
