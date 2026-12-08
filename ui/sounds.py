"""짧은 효과음 (Pass / Fail / 그룹 마무리). 소리 파일은 처음 쓸 때 직접 합성해서 캐시에 저장."""
from __future__ import annotations

import wave

import numpy as np

from core.paths import cache_dir

RATE = 44100


def _tone(freqs, dur, decay, noise=0.0, vol=0.5):
    t = np.arange(int(RATE * dur)) / RATE
    env = np.exp(-t / decay) * np.minimum(1, t / 0.002)          # 2ms 부드러운 시작
    sig = sum(np.sin(2 * np.pi * f * t) for f in freqs) / len(freqs)
    if noise:
        sig = sig + noise * np.random.default_rng(1).standard_normal(len(t)) * np.exp(-t / 0.01)
    return sig * env * vol


SPECS = {
    "pass": lambda: np.concatenate([_tone([1320, 2640], 0.045, 0.018), _tone([1760, 3520], 0.09, 0.03)]),
    "fail": lambda: _tone([180, 360], 0.12, 0.04, noise=0.4, vol=0.7),
    "group": lambda: np.concatenate([_tone([660], 0.07, 0.03), _tone([990], 0.07, 0.03), _tone([1320], 0.16, 0.06)]),
}


def sound_file(name: str):
    path = cache_dir() / "sounds" / f"{name}.wav"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        data = (np.clip(SPECS[name](), -1, 1) * 32767).astype("<i2")
        with wave.open(str(path), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(RATE)
            w.writeframes(data.tobytes())
    return path


class Sounds:
    """play('pass') 등. 소리 장치가 없으면 조용히 아무것도 안 함."""

    def __init__(self, parent=None):
        self._effects = {}
        try:
            from PySide6.QtCore import QUrl
            from PySide6.QtMultimedia import QSoundEffect
            for name in SPECS:
                e = QSoundEffect(parent)
                e.setSource(QUrl.fromLocalFile(str(sound_file(name))))
                e.setVolume(0.6)
                self._effects[name] = e
        except Exception:
            self._effects = {}

    def play(self, name: str) -> None:
        e = self._effects.get(name)
        if e is not None:
            e.stop()
            e.play()
