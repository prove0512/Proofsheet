"""촬영 시각 간격으로 사진들을 연사 그룹(Burst)으로 묶는다.

규칙: 시간순으로 정렬한 뒤, 바로 앞 사진과의 간격이 max_gap초 이하면 같은 그룹.
촬영 시각이 없는 사진은 맨 뒤에 한 장짜리 그룹으로 둔다.
"""
from __future__ import annotations

import math

from core.models import Burst, Photo

DEFAULT_GAP = 1.0   # 초
AUTO_MIN, AUTO_MAX = 0.7, 3.0      # 자동으로 정할 때 이 범위 안에서 (0.7초 안쪽은 저속 연사도 연사로)


def _sort_key(p: Photo):
    # 같은 시각이면 셔터 카운트, 그것도 없으면 파일 이름 순
    return (p.taken_at, p.shutter_count or 0, p.stem.lower())


def group_bursts(photos: list[Photo], max_gap: float = DEFAULT_GAP) -> list[Burst]:
    timed = sorted((p for p in photos if p.taken_at), key=_sort_key)
    untimed = sorted((p for p in photos if not p.taken_at), key=lambda p: p.stem.lower())

    bursts: list[Burst] = []
    for photo in timed:
        if bursts:
            prev = bursts[-1].photos[-1]
            gap = (photo.taken_at - prev.taken_at).total_seconds()
            if gap <= max_gap:
                bursts[-1].photos.append(photo)
                continue
        bursts.append(Burst(index=len(bursts) + 1, photos=[photo]))

    for photo in untimed:
        bursts.append(Burst(index=len(bursts) + 1, photos=[photo]))
    return bursts


def auto_gap(photos: list[Photo], default: float = DEFAULT_GAP) -> float:
    """폴더의 촬영 간격 분포를 보고 연사 간격 기준을 자동으로 정한다.

    연사 안의 간격(카메라 연사 속도, 0.1~0.5초)과 장면 사이 간격(수 초~수 분)은
    로그 눈금에서 두 덩어리로 갈라진다. 두 덩어리를 가장 잘 가르는 경계(Otsu 방법)를 찾는다.
    사진이 너무 적거나 연사가 거의 없으면 default.
    """
    times = sorted(p.taken_at for p in photos if p.taken_at)
    intervals = [(b - a).total_seconds() for a, b in zip(times, times[1:])]
    logs = sorted(math.log10(x) for x in intervals if 0.02 <= x <= 10)   # 10초 넘는 건 어차피 장면 사이
    n = len(logs)
    if n < 8:
        return default
    total = sum(logs)
    best, threshold, left = -1.0, None, 0.0
    for i in range(1, n):
        left += logs[i - 1]
        w0, w1 = i / n, (n - i) / n
        m0, m1 = left / i, (total - left) / (n - i)
        between = w0 * w1 * (m0 - m1) ** 2          # 두 덩어리가 얼마나 잘 갈리는지
        if between > best and logs[i] > logs[i - 1]:
            best, threshold = between, (logs[i - 1] + logs[i]) / 2
    if threshold is None:
        return default
    gap = min(max(10 ** threshold, AUTO_MIN), AUTO_MAX)
    return round(gap * 20) / 20                      # 0.05초 단위
