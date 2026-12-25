"""Sampled Yamaha C5 grand piano (Salamander Grand Piano, Tonejs/audio encoding).
The pilot's sampler: decoded recordings of every minor third, pitch-shifted by
linear resampling to the requested note."""
from __future__ import annotations

import functools
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

SR = 44100
BASE_MIDI = {"A": 21, "C": 24, "Ds": 27, "Fs": 30}
_NAME_RE = re.compile(r"^(A|C|Ds|Fs)(\d)$")
AUDIO_EXTENSIONS = (".mp3", ".wav", ".ogg", ".flac")


def sample_midi(name: str) -> int | None:
    m = _NAME_RE.match(name)
    if not m:
        return None
    octave = int(m.group(2)) if m.group(1) == "A" else int(m.group(2)) - 1
    return BASE_MIDI[m.group(1)] + 12 * octave


class PianoSampler:
    def __init__(self, samples_dir: Path, ffmpeg_bin: str = "ffmpeg", sr: int = SR):
        self.sr = sr
        self.ffmpeg = ffmpeg_bin
        self.files: dict[int, Path] = {}
        for path in sorted(Path(samples_dir).iterdir()):
            midi = sample_midi(path.stem) if path.suffix.lower() in AUDIO_EXTENSIONS else None
            if midi is not None:
                self.files[midi] = path
        if not self.files:
            raise FileNotFoundError(f"No Salamander piano samples (A0.mp3, C1.mp3, ...) in {samples_dir}")
        self.samples: dict[int, np.ndarray] = {}

    def nearest(self, midi: int) -> int:
        return min(self.files, key=lambda n: abs(n - midi))

    def prepare(self, pitches) -> None:
        needed = sorted({self.nearest(p) for p in pitches} - self.samples.keys())
        if not needed:
            return
        with ThreadPoolExecutor(max_workers=8) as pool:
            for midi, audio in pool.map(self._decode, needed):
                self.samples[midi] = audio

    def _decode(self, midi: int) -> tuple[int, np.ndarray]:
        source = self.files[midi]
        if source.suffix.lower() == ".wav":
            from scipy.io.wavfile import read

            sr, data = read(str(source))
            audio = data.astype(np.float32) / 32768.0
            if audio.ndim == 1:
                audio = np.stack([audio, audio], axis=1)
        else:
            decoded = subprocess.run(
                [self.ffmpeg, "-loglevel", "error", "-i", str(source),
                 "-ac", "2", "-ar", str(self.sr), "-f", "f32le", "pipe:1"],
                stdout=subprocess.PIPE, check=True,
            )
            audio = np.frombuffer(decoded.stdout, dtype="<f4").reshape(-1, 2).copy()
        if self.sr != SR and source.suffix.lower() == ".wav":
            ratio = self.sr / SR
            positions = np.arange(0, len(audio) - 1, ratio)
            lower = positions.astype(int)
            audio = audio[lower].astype(np.float32)
        return midi, audio

    @functools.lru_cache(maxsize=128)
    def note(self, midi: int) -> np.ndarray:
        reference = self.nearest(midi)
        source = self.samples[reference]
        ratio = 2 ** ((midi - reference) / 12)
        positions = np.arange(0, min(len(source) - 1, self.sr * 5), ratio)
        lower = positions.astype(int)
        fraction = (positions - lower)[:, None]
        return (source[lower] * (1 - fraction) + source[lower + 1] * fraction).astype(np.float32)
