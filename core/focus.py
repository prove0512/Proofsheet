"""초점 위치(AF 지점)와 선명도 점수.

- af_raw_box: 카메라가 기록한 AF 영역을 '회전 전' JPEG 픽셀 좌표로 (Nikon AFInfo2)
- oriented_point: 회전 전 좌표 → 화면에 보이는(회전된) 좌표
- sharpness: 회색 이미지 조각의 선명도(라플라시안 분산)와 흔들림 의심도(방향 치우침)

선명도 숫자 자체는 사진마다 의미가 없고, 같은 연사 안에서 비교할 때만 쓴다.
"""
from __future__ import annotations

import numpy as np

AF_TAGS = ["AFImageWidth", "AFImageHeight", "AFAreaXPosition", "AFAreaYPosition",
           "AFAreaWidth", "AFAreaHeight"]
CROP = 1024          # 선명도를 잴 조각의 최대 한 변 (원본 픽셀)


def af_raw_box(meta: dict, width: int, height: int) -> tuple[int, int, int, int] | None:
    """회전 전 width×height JPEG 위의 AF 영역 (x, y, w, h). 정보가 없으면 None."""
    try:
        aw, ah = float(meta["AFImageWidth"]), float(meta["AFImageHeight"])
        cx, cy = float(meta["AFAreaXPosition"]), float(meta["AFAreaYPosition"])
    except (KeyError, TypeError, ValueError):
        return None
    if aw <= 0 or ah <= 0 or not (0 < cx < aw and 0 < cy < ah):
        return None
    sx, sy = width / aw, height / ah
    w = float(meta.get("AFAreaWidth") or 0) * sx or width * 0.1
    h = float(meta.get("AFAreaHeight") or 0) * sy or height * 0.1
    return round(cx * sx - w / 2), round(cy * sy - h / 2), round(w), round(h)


def measure_box(meta: dict, width: int, height: int) -> tuple[int, int, int, int]:
    """선명도를 잴 조각: AF 영역 가운데 최대 CROP×CROP. AF 정보가 없으면 사진 가운데."""
    box = af_raw_box(meta, width, height)
    if box is None:
        cx, cy, w, h = width / 2, height / 2, width * 0.3, height * 0.3
    else:
        x, y, w, h = box
        cx, cy = x + w / 2, y + h / 2
    w, h = min(max(w, 256), CROP, width), min(max(h, 256), CROP, height)
    x = int(min(max(cx - w / 2, 0), width - w))
    y = int(min(max(cy - h / 2, 0), height - h))
    return x, y, int(w), int(h)


def oriented_point(x: float, y: float, width: int, height: int, orientation) -> tuple[float, float]:
    """회전 전 width×height 이미지의 점 → EXIF Orientation 대로 돌린 이미지에서의 점."""
    o = int(orientation or 1)
    if o == 3:
        return width - x, height - y
    if o == 6:                        # 시계방향 90°
        return height - y, x
    if o == 8:                        # 반시계방향 90°
        return y, width - x
    return x, y


def sharpness(gray: np.ndarray) -> tuple[float, float]:
    """(선명도, 흔들림 의심도). 흔들림 의심도 = 가로·세로 경계 세기의 비율 (1 = 고름, 클수록 한 방향으로 번짐)."""
    g = gray.astype(np.float32)
    if g.shape[0] < 3 or g.shape[1] < 3:
        return 0.0, 1.0
    lap = g[1:-1, :-2] + g[1:-1, 2:] + g[:-2, 1:-1] + g[2:, 1:-1] - 4 * g[1:-1, 1:-1]
    gx = np.mean(np.diff(g, axis=1) ** 2)
    gy = np.mean(np.diff(g, axis=0) ** 2)
    aniso = float(max(gx, gy) / max(min(gx, gy), 1e-6))
    return float(lap.var()), aniso


def verdict(score: float, best: float, aniso: float) -> tuple[float, str]:
    """연사 최고값 대비 비율과 판정: 'best' | 'good' | 'soft' | 'shake'."""
    rel = score / best if best > 0 else 0.0
    if rel >= 0.97:
        return rel, "best"
    if rel >= 0.75:
        return rel, "good"
    return rel, "shake" if aniso > 1.8 else "soft"
