"""앱 전체에서 쓰는 데이터 모양(클래스) 정의.

dataclass = '데이터를 담는 상자'를 간단히 만드는 파이썬 기능.
메서드 없이 필드만 적어도 __init__, 출력(__repr__) 등이 자동으로 생긴다.
"""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

# 셀렉 상태
UNDECIDED, PICK, REJECT = "undecided", "pick", "reject"
STATES = (UNDECIDED, PICK, REJECT)
STATE_MARK = {UNDECIDED: "·", PICK: "✓", REJECT: "✗"}


def nfc(text: str) -> str:
    """macOS 한글 경로의 NFC/NFD 차이를 없앤 문자열."""
    return unicodedata.normalize("NFC", text)


@dataclass
class Photo:
    """사진 한 장 = 같은 이름(stem)의 NEF와 JPEG 한 쌍."""

    stem: str                           # 확장자 뺀 파일 이름, 예: "DSC_0012"
    nef: Path | None = None             # RAW 파일 경로 (없을 수도 있음)
    jpeg: Path | None = None            # JPEG 파일 경로 (없을 수도 있음)
    taken_at: datetime | None = None    # 촬영 시각 (1/100초까지)
    shutter_count: int | None = None    # 셔터 카운트 (같은 시각일 때 순서 정하기용)
    meta: dict = field(default_factory=dict)  # exiftool이 돌려준 원본 값 (로그·디버깅용)

    # ↓ DB에 저장된 뒤에 채워지는 값
    id: int | None = None               # DB 행 번호
    burst_no: int | None = None         # 소속 연사 그룹 번호
    state: str = UNDECIDED              # 셀렉 상태: undecided / pick / reject
    rating: int = 0                     # 별점 0~5 (0 = 없음)
    tags: set[str] = field(default_factory=set)

    @property
    def main_file(self) -> Path:
        """EXIF를 읽을 대표 파일. NEF가 있으면 NEF, 없으면 JPEG."""
        path = self.nef or self.jpeg
        assert path is not None, f"{self.stem}: 파일이 하나도 없음"
        return path

    @property
    def base(self) -> str:
        """폴더 안에서 NEF·JPEG 쌍을 구분하는 고유 키: 소문자 파일 이름.
        (파일이 JPEG/Pass 등으로 옮겨져도 같은 사진으로 인식되도록 경로는 안 넣음)"""
        return nfc(self.stem.lower())

    @property
    def kind(self) -> str:
        """화면 표시용: 'NEF+JPG', 'CR3', 'JPG' … (RAW는 실제 확장자)"""
        raw = self.nef.suffix[1:].upper() if self.nef else ""
        if self.nef and self.jpeg:
            return f"{raw}+JPG"
        return raw or "JPG"


@dataclass
class Burst:
    """연사 그룹 = 짧은 간격으로 연달아 찍힌 사진 묶음."""

    index: int                                      # 그룹 번호 (1부터)
    photos: list[Photo] = field(default_factory=list)

    @property
    def start(self) -> datetime | None:
        return self.photos[0].taken_at if self.photos else None

    @property
    def end(self) -> datetime | None:
        return self.photos[-1].taken_at if self.photos else None

    def count(self, state: str) -> int:
        return sum(p.state == state for p in self.photos)

    def __len__(self) -> int:
        return len(self.photos)
