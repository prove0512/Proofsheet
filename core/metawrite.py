"""별점·태그를 사진 파일 메타데이터(XMP)에 직접 쓴다 → 라이트룸 등에서 그대로 보임.

- xmp:Rating  ← 별점 (0이면 지움)
- dc:subject  ← 태그 (라이트룸 키워드)
- NEF 와 같이 있는 JPEG 둘 다 쓴다. 파일 수정 시각은 그대로 둔다(-P).
- ExifTool은 임시 파일에 쓴 뒤 바꿔치기하므로 도중에 끊겨도 원본이 깨지지 않는다.
- 쓰고 나면 NEF 안의 미리보기 위치가 바뀔 수 있어서, 그 자리에서 다시 읽어 돌려준다.
"""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from core.exif import NO_WINDOW, PREVIEW_TAGS, find_exiftool


@dataclass
class WriteResult:
    ok: bool
    size: int = 0                     # 대표 파일(NEF 우선)의 새 크기·수정시각 → DB 서명 갱신용
    mtime: float = 0.0
    preview: dict = field(default_factory=dict)   # 새 미리보기 위치 (NEF)
    error: str = ""


def build_args(rating: int, tags: list[str], files: list[Path]) -> list[str]:
    args = ["-charset", "filename=utf8", "-overwrite_original", "-P", "-m"]
    args.append(f"-XMP-xmp:Rating={rating}" if rating else "-XMP-xmp:Rating=")
    args.append("-XMP-dc:Subject=")                      # 먼저 비우고
    args += [f"-XMP-dc:Subject={t}" for t in sorted(tags)]
    args += [str(f) for f in files]
    return args


def write_meta(rating: int, tags: list[str], nef: Path | None, jpeg: Path | None) -> WriteResult:
    files = [f for f in (nef, jpeg) if f is not None and f.exists()]
    if not files:
        return WriteResult(False, error="파일 없음")
    main = files[0]
    args = build_args(rating, tags, files)
    if nef is not None:                                   # 쓰고 나서 미리보기 위치 다시 읽기
        args += ["-execute", "-j", *[f"-{t}#" for t in PREVIEW_TAGS], str(nef)]
    try:
        r = subprocess.run([find_exiftool(), "-@", "-"], input="\n".join(args), capture_output=True,
                           text=True, encoding="utf-8", timeout=60, **NO_WINDOW)
    except (OSError, subprocess.SubprocessError, RuntimeError) as e:
        return WriteResult(False, error=str(e))
    if "files updated" not in r.stdout and "image files updated" not in r.stdout:
        return WriteResult(False, error=(r.stderr or r.stdout).strip()[:200])
    preview = {}
    if nef is not None:
        start = r.stdout.find("[")
        try:
            data = json.loads(r.stdout[start:])[0] if start >= 0 else {}
            preview = {k: data[k] for k in PREVIEW_TAGS if k in data}
        except (ValueError, IndexError):
            preview = {}
    st = main.stat()
    return WriteResult(True, st.st_size, st.st_mtime, preview)
