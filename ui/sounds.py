"""짧은 효과음 (Pass / Fail / 그룹 마무리). 소리 파일은 처음 쓸 때 직접 합성해서 캐시에 저장."""
from __future__ import annotations

import wave

import numpy as np

from core.paths import cache_dir

RATE = 44100


def _t(dur):
    return np.arange(int(RATE * dur)) / RATE


def _bar(f, ratios, amps, decay, dur):
    """나무·실로폰처럼 맞는 막대 소리: 배음이 정수배가 아니고, 높은 배음일수록 빨리 사라짐."""
    t = _t(dur)
    sig = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-t * r ** 0.7 / decay) for r, a in zip(ratios, amps))
    return sig * np.minimum(1, t / 0.0008)


def _click(dur=0.004, vol=0.25):
    """채(말렛)가 닿는 순간의 짧은 '틱'."""
    n = int(RATE * dur)
    noise = np.random.default_rng(3).standard_normal(n)
    noise = np.diff(noise, prepend=0)                     # 고음 위주
    return noise * np.exp(-np.arange(n) / (n / 4)) * vol


def _mix(*parts):
    n = max(len(x) for x in parts)
    out = np.zeros(n)
    for x in parts:
        out[: len(x)] += x
    return out / max(1e-9, np.abs(out).max()) * 0.8


def _svf_bandpass(x, cutoff, q=1.2):
    """상태 변수 필터(밴드패스). cutoff 는 숫자 하나 또는 샘플마다 다른 값(훑는 소리용)."""
    cut = np.broadcast_to(np.asarray(cutoff, float), x.shape)
    low = band = 0.0
    out = np.empty_like(x)
    damp = 1.0 / q
    for i, v in enumerate(x):
        f = 2 * np.sin(np.pi * min(cut[i], RATE / 6) / RATE)
        low += f * band
        high = v - low - damp * band
        band += f * high
        out[i] = band
    return out


def _noise(dur, seed=7):
    return np.random.default_rng(seed).standard_normal(int(RATE * dur))


def _tak(pitch=1.0):
    """'탁': 짧고 단단한 딱 소리 — 높은 잡음 순간 + 짧은 몸통 울림."""
    t = _t(0.07)
    snap = _svf_bandpass(_noise(0.07, 11), 2600 * pitch, q=1.6) * np.exp(-t / 0.004)
    f = 420 * pitch * (1 + 0.6 * np.exp(-t / 0.006))              # 몸통: 살짝 내려가는 음
    body = np.sin(2 * np.pi * np.cumsum(f) / RATE) * np.exp(-t / 0.02) * 0.6
    return _mix(snap * 3, body)


def _whoosh():
    """'푸슉': 바람 빠지듯 훑어 내려가는 소리 (휴지통으로 버리는 느낌)."""
    dur = 0.26
    t = _t(dur)
    cutoff = 600 + 3400 * np.exp(-t / 0.07)                      # 높은 곳에서 낮은 곳으로
    env = np.minimum(1, t / 0.018) * np.exp(-np.maximum(0, t - 0.018) / 0.06)
    air = _svf_bandpass(_noise(dur, 5), cutoff, q=0.9) * env
    puff = np.sin(2 * np.pi * 90 * t) * np.exp(-t / 0.03) * 0.25   # 끝에 살짝 '퍽'
    return _mix(air, puff)


def _double_tak():     # 그룹 마무리: '탁-탁' (두 번째가 조금 높게)
    gap = np.zeros(int(RATE * 0.055))
    return _mix(np.concatenate([_tak(0.9) * 0.8, gap, _tak(1.25)]))


SPECS = {"pass": _tak, "fail": _whoosh, "group": _double_tak}
VERSION = 4            # 소리를 바꾸면 올림 → 캐시의 예전 파일 대신 새로 만듦


def sound_file(name: str):
    path = cache_dir() / "sounds" / f"{name}-v{VERSION}.wav"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        sig = SPECS[name]()
        # 아주 짧은 소리는 오디오 장치가 켜지는 사이에 앞부분이 잘려 안 들릴 수 있음
        # → 앞에 15ms, 전체 0.35초가 되도록 뒤에 무음을 붙인다
        lead = np.zeros(int(RATE * 0.015))
        tail = np.zeros(max(0, int(RATE * 0.35) - len(sig) - len(lead)))
        data = (np.clip(np.concatenate([lead, sig, tail]), -1, 1) * 32767).astype("<i2")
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
