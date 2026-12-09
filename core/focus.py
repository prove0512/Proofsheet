"""초점 위치(AF 지점)와 선명도 점수.

- af_raw_box: 카메라가 기록한 AF 영역을 '회전 전' JPEG 픽셀 좌표로 (Nikon AFInfo2)
- oriented_point: 회전 전 좌표 → 화면에 보이는(회전된) 좌표
- sharpness: 회색 이미지 조각의 선명도(라플라시안 분산)와 흔들림 의심도(방향 치우침)

선명도 숫자 자체는 사진마다 의미가 없고, 같은 연사 안에서 비교할 때만 쓴다.

피사체만 보기 (subject_sharpness):
- 사진을 작은 칸으로 나눠 칸마다 경계 세기를 재고, 가장 선명한 몇 %의 칸만 평균 낸다.
  초점 맞은 피사체는 가장 선명한 곳이고 흐린 배경·하늘은 자동으로 빠진다 (패닝샷에 특히 잘 맞음).
- 밝기로 나눠서 재므로 연사 중 노출이 조금 달라도 점수가 흔들리지 않는다.
- 아주 작은 노이즈는 먼저 2×2로 뭉개서 '노이즈 많은 사진 = 선명' 이 되지 않게 한다.
- AF 점을 하나 찍고 찍었으면(싱글·다이내믹) 그 주변만, 넓은 영역·자동이면 사진 전체에서 찾는다.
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


# 넓은 영역(와이드·오토·3D 트래킹 등)으로 찍었으면 AF 칸이 피사체를 정확히 말해 주지 않는다
POINT_MODES = ("single", "dynamic", "pinpoint", "spot", "point")


def uses_af_point(meta: dict) -> bool:
    mode = str(meta.get("AFAreaMode") or "").lower()
    return any(k in mode for k in POINT_MODES)


def point_box(meta: dict, width: int, height: int) -> tuple[int, int, int, int] | None:
    """AF 점 주변 (AF 칸의 2배, 최소 사진 짧은 변의 1/6). 정보가 없거나 넓은 영역 모드면 None."""
    if not uses_af_point(meta):
        return None
    box = af_raw_box(meta, width, height)
    if box is None:
        return None
    x, y, w, h = box
    side = max(w * 2, h * 2, min(width, height) // 6)
    cx, cy = x + w / 2, y + h / 2
    x0 = int(min(max(cx - side / 2, 0), max(width - side, 0)))
    y0 = int(min(max(cy - side / 2, 0), max(height - side, 0)))
    return x0, y0, int(min(side, width)), int(min(side, height))


def subject_sharpness(gray: np.ndarray, tile: int = 32, top: float = 0.05) -> float:
    """가장 선명한 칸들(상위 top 비율)의 평균 경계 세기 ÷ 밝기²."""
    g = gray.astype(np.float32)
    h, w = g.shape
    h2, w2 = h // 2 * 2, w // 2 * 2
    if h2 < tile * 2 or w2 < tile * 2:
        return 0.0
    g = g[:h2, :w2].reshape(h2 // 2, 2, w2 // 2, 2).mean(axis=(1, 3))        # 2×2 뭉개기 (노이즈 줄이기)
    gx = np.abs(np.diff(g, axis=1))[:-1, :]
    gy = np.abs(np.diff(g, axis=0))[:, :-1]
    e = gx * gx + gy * gy
    th, tw = e.shape[0] // tile, e.shape[1] // tile
    if th == 0 or tw == 0:
        return 0.0
    tiles = e[: th * tile, : tw * tile].reshape(th, tile, tw, tile).mean(axis=(1, 3)).ravel()
    k = max(3, int(round(len(tiles) * top)))
    best = np.sort(tiles)[-k:].mean()
    bright = max(float(g.mean()), 8.0)
    return float(best / (bright * bright) * 1e4)
