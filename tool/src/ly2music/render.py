"""Instrument renderer: the pilot's mixing chain over the sampled piano.

Per note: damper release envelope, velocity-dependent tone colour (low-pass
blend), velocity gain and keyboard-position stereo pan. Over the mix: a small
recital-room ambience (synthetic impulse response) and peak normalisation that
preserves dynamics."""
from __future__ import annotations

import numpy as np
from scipy import signal

from ly2music.performance import Event
from ly2music.sampler import SR, PianoSampler


def room_impulse(rng: np.random.Generator, sr: int = SR) -> np.ndarray:
    size = int(sr * 1.65)
    time = np.arange(size) / sr
    impulse = rng.normal(0, 1, size)
    impulse *= np.exp(-time * 5.3)
    impulse[: int(0.018 * sr)] = 0
    impulse = signal.sosfilt(signal.butter(2, 5200, fs=sr, btype="low", output="sos"), impulse)
    impulse /= np.sqrt(np.sum(impulse ** 2))
    for delay, amount in [(0.021, 0.20), (0.034, 0.14), (0.047, 0.11), (0.069, 0.08)]:
        impulse[int(delay * sr)] += amount
    return impulse


def render(events: list[Event], sampler: PianoSampler, *, duration: float, seed: int = 1847,
           tail: float = 4.0, ambience: float = 0.095, peak: float = 0.92) -> np.ndarray:
    sr = sampler.sr
    rng = np.random.default_rng(seed + 1)
    sampler.prepare(event.midi for event in events)
    mix = np.zeros((int((duration + tail) * sr), 2), dtype=np.float32)

    for event in events:
        sample = sampler.note(event.midi)

        # Short damper decay, with slightly greater resonance in the lower register.
        release = 0.145 if event.hand == 0 else 0.19
        release += max(0, 60 - event.midi) * 0.0015
        count = min(len(sample), int((event.duration + release * 5) * sr))
        sound = sample[:count].copy()
        t = np.arange(count) / sr
        envelope = np.exp(-np.maximum(t - event.duration, 0) / release)

        # Velocity-dependent tone colour
        cutoff = np.clip(2600 + (event.velocity - 35) * 105, 2400, 9000)
        sos = signal.butter(2, cutoff, fs=sr, btype="low", output="sos")
        filtered = signal.sosfilt(sos, sound, axis=0)
        sound = 0.28 * sound + 0.72 * filtered

        gain = (event.velocity / 78) ** 1.65
        pan = np.clip((event.midi - 60) * 0.006, -0.17, 0.17)
        sound[:, 0] *= np.sqrt(1 - pan)
        sound[:, 1] *= np.sqrt(1 + pan)
        sound *= envelope[:, None] * gain

        start = int(event.onset * sr)
        if start >= len(mix):
            continue
        end = min(start + count, len(mix))
        mix[start:end] += sound[: end - start]

    # Intimate recital-room ambience
    impulse = room_impulse(rng, sr)
    for channel in range(2):
        wet = signal.fftconvolve(mix[:, channel], impulse)[: len(mix)]
        mix[:, channel] += ambience * wet

    # Preserve dynamics without heavy compression
    mix *= peak / max(np.max(np.abs(mix)), 1e-8)
    return mix


def write_wav(path, mix: np.ndarray, sr: int = SR) -> None:
    from scipy.io.wavfile import write

    write(str(path), sr, (np.clip(mix, -1, 1) * 32767).astype(np.int16))
