"""The beat tracker (blender/beats.py) against click tracks whose tempo and phase are known.

    python3 -m unittest tests.test_beats

Five synthetic tracks, 92.5 to 140 BPM, a 900 Hz click per beat in light noise. The tempo must be within 0.15 BPM
and the first beat within 15 ms (the x3d.dance lab's own listener: tempo within 0.02 %, phase within 40 ms).
"""
import sys
import tempfile
import unittest
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "blender"))
import beats  # noqa: E402

RATE = 22050
TRACKS = ((123.0, 0.37), (92.5, 0.05), (140.0, 0.6), (100.5, 0.21), (118.0, 0.44))


def click_track(path, bpm, first, seconds=30.0, seed=1):
    t = np.arange(int(RATE * seconds)) / RATE
    x = 0.02 * np.random.default_rng(seed).standard_normal(len(t))
    for k in range(int((seconds - first) * bpm / 60)):
        s = int((first + k * 60 / bpm) * RATE)
        n = np.arange(min(800, len(t) - s))
        x[s:s + len(n)] += np.sin(2 * np.pi * 900 * n / RATE) * np.exp(-n / 120)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((x / np.abs(x).max() * 30000).astype(np.int16).tobytes())


class BeatTrackerTests(unittest.TestCase):
    def test_tempo_and_phase_on_known_click_tracks(self):
        with tempfile.TemporaryDirectory() as tmp:
            for bpm, first in TRACKS:
                with self.subTest(bpm=bpm, first=first):
                    path = Path(tmp) / "click.wav"
                    click_track(path, bpm, first)
                    found = beats.analyse(path)
                    period = 60 / bpm
                    error = (found["first_beat_s"] - first + period / 2) % period - period / 2
                    self.assertLess(abs(found["bpm"] - bpm), 0.15, found)
                    self.assertLess(abs(error), 0.015, f"phase off by {error * 1000:.1f} ms")
                    self.assertTrue(found["confident"], found["phase_confidence"])

    def test_noise_is_not_a_confident_beat(self):
        """The negative control: white and pink noise must not be called a beat (the threshold came from 16 of them)."""
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "noise.wav"
            for seed in (3, 11):
                for kind in ("white", "pink"):
                    with self.subTest(seed=seed, kind=kind):
                        x = np.random.default_rng(seed).standard_normal(RATE * 20)
                        if kind == "pink":
                            x = np.cumsum(x)
                            x -= np.convolve(x, np.ones(200) / 200, "same")
                        with wave.open(str(path), "wb") as w:
                            w.setnchannels(1)
                            w.setsampwidth(2)
                            w.setframerate(RATE)
                            w.writeframes((x / np.abs(x).max() * 30000).astype(np.int16).tobytes())
                        found = beats.analyse(path)
                        self.assertFalse(found["confident"], found["phase_confidence"])


if __name__ == "__main__":
    unittest.main()
