"""히스토그램 · 벡터스코프 · 웨이브폼 계산 (화면 그리기는 ui/scopes.py).

입력은 (높이, 너비, 3) uint8 RGB 배열 — 화면에 보이는 JPEG를 작게 줄인 것.
카메라 JPEG(sRGB, 픽처 컨트롤 적용) 기준이라 카메라 LCD의 히스토그램과 같은 성격이다.

색 변환은 BT.709 (sRGB와 같은 원색):
  Y  = 0.2126 R + 0.7152 G + 0.0722 B
  Cb = (B - Y) / 1.8556      → -0.5 ~ +0.5
  Cr = (R - Y) / 1.5748      → -0.5 ~ +0.5
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

KR, KB = 0.2126, 0.0722
KG = 1 - KR - KB
SKIN_TONE_DEG = 123.0        # 벡터스코프의 피부톤 선 (Cb축 기준 반시계 방향 각도)


def to_ycbcr(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """0~1 범위 Y, Cb, Cr (Cb·Cr 은 -0.5~0.5)."""
    f = rgb.astype(np.float32) / 255.0
    r, g, b = f[..., 0], f[..., 1], f[..., 2]
    y = KR * r + KG * g + KB * b
    return y, (b - y) / (2 * (1 - KB)), (r - y) / (2 * (1 - KR))


@dataclass
class Histogram:
    r: np.ndarray            # 각 256칸
    g: np.ndarray
    b: np.ndarray
    luma: np.ndarray
    shadows_clipped: float   # 거의 검정(어느 채널이든 0~1)인 픽셀 비율
    highlights_clipped: float  # 어느 채널이든 254~255 인 픽셀 비율


def histogram(rgb: np.ndarray) -> Histogram:
    flat = rgb.reshape(-1, 3)
    counts = [np.bincount(flat[:, c], minlength=256) for c in range(3)]
    y, _, _ = to_ycbcr(rgb)
    luma = np.bincount(np.clip(y.reshape(-1) * 255 + 0.5, 0, 255).astype(np.int64), minlength=256)
    n = max(len(flat), 1)
    return Histogram(counts[0], counts[1], counts[2], luma,
                     shadows_clipped=float(np.mean(flat.max(axis=1) <= 1)) if n else 0.0,
                     highlights_clipped=float(np.mean(flat.max(axis=1) >= 254)) if n else 0.0)


def vectorscope(rgb: np.ndarray, size: int = 256) -> np.ndarray:
    """(size, size) 개수 배열. 가운데 = 무채색, 위쪽 = +Cr(빨강 방향), 오른쪽 = +Cb(파랑 방향)."""
    _, cb, cr = to_ycbcr(rgb)
    x = np.clip(((cb.reshape(-1) + 0.5) * size).astype(np.int64), 0, size - 1)
    y = np.clip(((0.5 - cr.reshape(-1)) * size).astype(np.int64), 0, size - 1)
    return np.bincount(y * size + x, minlength=size * size).reshape(size, size)


def vectorscope_position(rgb: tuple[float, float, float], size: int = 256) -> tuple[float, float]:
    """RGB 색(0~1)이 벡터스코프 위 어디에 찍히는지 (x, y). 색 목표점 그릴 때 사용."""
    arr = np.array([[list(rgb)]], dtype=np.float32) * 255
    _, cb, cr = to_ycbcr(arr)
    return (float(cb[0, 0]) + 0.5) * size, (0.5 - float(cr[0, 0])) * size


def skin_tone_end(size: int = 256) -> tuple[float, float]:
    """피부톤 선의 바깥 끝점 (가운데에서 시작)."""
    a = math.radians(SKIN_TONE_DEG)
    c = size / 2
    return c + math.cos(a) * c, c - math.sin(a) * c


def waveform(rgb: np.ndarray, width: int = 256, height: int = 256, channel: int | None = None) -> np.ndarray:
    """(height, width) 개수 배열. 가로 = 사진의 가로 위치, 세로 = 밝기 (맨 위 = 100%).
    channel=None 이면 밝기(Y), 0/1/2 면 R/G/B 채널 하나."""
    if channel is None:
        y, _, _ = to_ycbcr(rgb)
    else:
        y = rgb[..., channel].astype(np.float32) / 255.0
    h, w = y.shape
    cols = (np.arange(w) * width // max(w, 1)).astype(np.int64)
    xs = np.broadcast_to(cols, (h, w)).reshape(-1)
    levels = np.clip(((1.0 - y.reshape(-1)) * (height - 1) + 0.5).astype(np.int64), 0, height - 1)
    return np.bincount(levels * width + xs, minlength=width * height).reshape(height, width)
