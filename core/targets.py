"""'어떤 사진들?'을 사람이 쓰기 편한 문자열로 지정하는 규칙.

    all            폴더의 모든 사진
    b3             3번 그룹 전체
    b3-b7 / b3-7   3~7번 그룹
    12             파일 번호 12 (DSC_0012)
    12-19          파일 번호 12~19
    DSC_0012-DSC_0019   위와 같음
    DSC_0012       파일 이름 그대로
"""
from __future__ import annotations

import re

from core.models import Burst, Photo

_BURST = re.compile(r"^b(\d+)(?:-b?(\d+))?$", re.I)
_RANGE = re.compile(r"^\D*?(\d+)-\D*?(\d+)$")
_NUMBER = re.compile(r"^\d+$")


def file_number(stem: str) -> int | None:
    """'DSC_0012' → 12. 이름 끝의 숫자."""
    m = re.search(r"(\d+)$", stem)
    return int(m.group(1)) if m else None


def resolve_targets(bursts: list[Burst], tokens: list[str]) -> list[Photo]:
    """토큰 목록을 사진 목록으로 바꾼다. 순서는 그룹 순서, 중복은 제거.

    아무 사진도 못 찾은 토큰이 있으면 ValueError (오타로 엉뚱한 사진을 건드리지 않게).
    """
    photos = [p for b in bursts for p in b.photos]
    chosen: set[int] = set()

    for tok in tokens:
        tok = tok.strip()
        if tok.lower() == "all":
            hit = photos
        elif m := _BURST.match(tok):
            lo = int(m.group(1))
            hi = int(m.group(2) or lo)
            lo, hi = min(lo, hi), max(lo, hi)
            hit = [p for b in bursts if lo <= b.index <= hi for p in b.photos]
        elif m := _RANGE.match(tok):
            lo, hi = sorted((int(m.group(1)), int(m.group(2))))
            hit = [p for p in photos if (n := file_number(p.stem)) is not None and lo <= n <= hi]
        elif _NUMBER.match(tok):
            hit = [p for p in photos if file_number(p.stem) == int(tok)]
        else:
            hit = [p for p in photos if p.stem.lower() == tok.lower()]

        if not hit:
            raise ValueError(f"'{tok}'에 해당하는 사진이 없어요")
        chosen.update(id(p) for p in hit)

    return [p for p in photos if id(p) in chosen]
