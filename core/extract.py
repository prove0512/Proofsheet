"""JPEG 없이 NEF만 찍은 사진에서, NEF 안에 들어 있는 JPEG를 꺼내 짝 파일로 만든다.

Nikon NEF 안에는 카메라가 만든 JPEG 미리보기가 들어 있다 (Z6: 6048x4024 원본 크기).
그걸 'DSC_0012.JPG' 로 꺼내고 NEF의 EXIF(촬영 시각·노출·회전 정보)를 복사하면
처음부터 NEF+JPEG로 찍은 것과 똑같이 다룰 수 있다.

- 이미 JPEG가 있는 사진은 건드리지 않는다.
- 같은 이름 파일이 있으면 덮어쓰지 않는다.
- 꺼낸 JPEG에는 XMP CreatorTool 에 표시를 남겨 나중에 구분할 수 있게 한다.
"""
from __future__ import annotations

import subprocess
import tempfile
from pathlib import Path

from core.exif import NO_WINDOW, find_exiftool
from core.library import Library
from core.models import Photo
from core.organize import LAYOUT

# 큰 것부터 시도. 기종마다 들어 있는 미리보기가 다르다.
PREVIEW_TAGS = ["JpgFromRaw", "OtherImage", "PreviewImage"]
MARK = "Proofsheet: NEF 내장 JPEG"
CHUNK = 200


def jpeg_destination(lib: Library, p: Photo) -> Path:
    """NEF가 폴더 바로 아래면 그 옆에, 이미 RAW/... 로 정리됐으면 맞는 JPEG/... 폴더에."""
    assert p.nef is not None
    if p.nef.parent == lib.root:
        folder = lib.root
    else:
        folder = lib.root / LAYOUT[("jpeg", p.state)]
    return folder / f"{p.nef.stem}.JPG"


def needs_jpeg(photos: list[Photo]) -> list[Photo]:
    return [p for p in photos if p.nef is not None and p.jpeg is None]


def _run(args: list[str]) -> None:
    # exiftool은 미리보기가 없는 파일이 섞여 있으면 종료코드 1을 내므로 결과 파일로 판단한다
    subprocess.run([find_exiftool(), *args], capture_output=True, text=True, encoding="utf-8", **NO_WINDOW)


def extract_jpegs(lib: Library, photos: list[Photo], progress=None) -> tuple[list[Path], list[Photo]]:
    """photos 중 JPEG가 없는 것들의 내장 JPEG를 꺼낸다. (만든 파일, 실패한 사진)을 돌려준다."""
    todo = [(p, jpeg_destination(lib, p)) for p in needs_jpeg(photos)]
    todo = [(p, d) for p, d in todo if not d.exists()]
    made: list[tuple[Photo, Path]] = []

    # 1) 꺼내기: 미리보기 종류별로, 저장 폴더별로 묶어서 exiftool 한 번에 여러 장
    remaining = todo
    for tag in PREVIEW_TAGS:
        by_dir: dict[Path, list[Photo]] = {}
        for p, dest in remaining:
            dest.parent.mkdir(parents=True, exist_ok=True)
            by_dir.setdefault(dest.parent, []).append(p)
        done = 0
        for folder, ps in by_dir.items():
            pattern = str(folder).replace("%", "%%") + "/%f.JPG"
            for i in range(0, len(ps), CHUNK):
                chunk = ps[i:i + CHUNK]
                _run(["-q", "-b", f"-{tag}", "-w", pattern, *[str(p.nef) for p in chunk]])
                done += len(chunk)
                if progress:
                    progress(tag, done, len(remaining))
        made += [(p, d) for p, d in remaining if d.exists() and d.stat().st_size > 0]
        remaining = [(p, d) for p, d in remaining if not d.exists()]
        if not remaining:
            break

    # 2) NEF의 메타데이터를 꺼낸 JPEG에 복사 (촬영 시각, 노출, 회전 등)
    if made:
        with tempfile.NamedTemporaryFile("w", suffix=".args", delete=False, encoding="utf-8") as f:
            for p, dest in made:
                f.write(f"-tagsfromfile\n{p.nef}\n-all:all\n-XMP-xmp:CreatorTool={MARK}\n"
                        f"-overwrite_original\n{dest}\n-execute\n")
            argfile = f.name
        try:
            _run(["-charset", "filename=utf8", "-q", "-q", "-@", argfile])
        finally:
            Path(argfile).unlink(missing_ok=True)

    return [d for _, d in made], [p for p, _ in remaining]
