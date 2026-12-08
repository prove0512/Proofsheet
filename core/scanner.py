"""사진 폴더를 훑어서 NEF와 JPEG를 같은 이름끼리 짝지어 Photo 목록으로 만든다.

폴더 바로 아래 + 정리용 하위 폴더(JPEG/, RAW/, 그 안의 Pass/, Fail/)를 본다.
그래서 organize 로 파일을 옮긴 뒤에도 같은 사진으로 인식된다.
그 밖의 하위 폴더(내보내기 결과 등)는 섞이지 않게 무시한다.
"""
from __future__ import annotations

from pathlib import Path

from core.models import Photo, nfc

# 카메라 RAW (내장 JPEG 미리보기가 있는 형식들). 코드 안에서는 편의상 'nef' 칸에 담는다.
RAW_EXTS = {".nef", ".nrw", ".cr2", ".cr3", ".arw", ".raf", ".orf", ".rw2", ".dng", ".pef", ".srw"}
NEF_EXTS = RAW_EXTS                     # 예전 이름 호환
JPEG_EXTS = {".jpg", ".jpeg"}
MANAGED_DIRS = ["JPEG", "RAW", "JPEG/Pass", "JPEG/Fail", "RAW/Pass", "RAW/Fail"]


def _candidate_files(root: Path):
    yield from root.iterdir()
    for sub in MANAGED_DIRS:
        d = root / sub
        if d.is_dir():
            yield from d.iterdir()


def scan_folder(folder: str | Path, duplicates: list[Path] | None = None) -> list[Photo]:
    """folder 안의 NEF/JPEG를 짝지은 Photo 리스트를 이름순으로 돌려준다.

    - 대소문자 무시: DSC_0001.NEF 와 dsc_0001.jpg 도 한 쌍
    - '.' 으로 시작하는 숨김 파일(macOS '._' 찌꺼기 등)은 무시
    - 같은 이름·같은 종류 파일이 두 군데 있으면 처음 것만 쓰고 duplicates 에 기록
    """
    root = Path(folder).expanduser()
    if not root.is_dir():
        raise NotADirectoryError(f"폴더가 아니에요: {root}")

    photos: dict[str, Photo] = {}
    for path in sorted(_candidate_files(root)):
        if not path.is_file() or path.name.startswith("."):
            continue
        ext = path.suffix.lower()
        if ext not in NEF_EXTS | JPEG_EXTS:
            continue

        key = nfc(path.stem.lower())
        photo = photos.setdefault(key, Photo(stem=nfc(path.stem)))
        slot = "nef" if ext in NEF_EXTS else "jpeg"
        if getattr(photo, slot) is not None:
            if duplicates is not None:
                duplicates.append(path)
            continue
        setattr(photo, slot, path)

    return sorted(photos.values(), key=lambda p: p.base)


def count_files(folder: str | Path) -> tuple[int, int]:
    """EXIF를 읽지 않고 (NEF 개수, JPEG 개수)만 빠르게 센다. 폴더 브라우저 미리보기용."""
    root = Path(folder)
    nef = jpg = 0
    try:
        for path in _candidate_files(root):
            if path.name.startswith("."):
                continue
            ext = path.suffix.lower()
            if ext in NEF_EXTS:
                nef += 1
            elif ext in JPEG_EXTS:
                jpg += 1
    except OSError:
        pass
    return nef, jpg
