"""프록시 캐시 — 느린 외장하드/카드 대신 SSD에서 셀렉하기 위한 JPEG 사본.

  ~/Library/Caches/Proofsheet/proxies/
      small/ab/abcdef….jpg   NEF 내장 작은 미리보기 (Z6: 640px, ~100KB) — 썸네일·첫 화면용
      full/ab/abcdef….jpg    NEF 내장 원본 크기 JPEG (Z6: 6048px, ~1.2MB) — 100% 확대까지

- 파일 이름은 '기종#셔터카운트'의 해시. 카메라가 찍는 순간 정해지는 값이라
  카드→하드로 복사하거나 폴더 이름이 바뀌어도 같은 캐시를 다시 쓴다.
- ExifTool을 매번 부르지 않고, 스캔 때 알아둔 위치에서 그 구간만 직접 읽는다
  (30MB NEF 중 1.2MB만 읽으니 하드에서도 빠름).
- 내장 JPEG엔 회전 정보가 없어서, 작은 EXIF 조각(회전 태그 하나)을 끼워 넣는다.
- 용량 한도를 넘으면 가장 오래 안 본 것부터 지운다. 전부 다시 만들 수 있는 파일뿐.
"""
from __future__ import annotations

import hashlib
import os
import struct
from pathlib import Path

from core.models import Photo
from core.paths import cache_dir

SMALL, FULL = "small", "full"
# 종류별로 시도할 내장 미리보기 (앞에 있을수록 우선)
SOURCES = {FULL: ["JpgFromRaw", "OtherImage"], SMALL: ["PreviewImage", "OtherImage"]}
GB = 1024 ** 3


def uid_from(meta: dict, stem: str, taken_at_iso: str | None) -> str:
    """카메라 기준 고유 이름. 셔터 카운트가 없으면 파일 이름+촬영 시각으로 대신."""
    model, count = meta.get("Model"), meta.get("ShutterCount")
    if model and count:
        return f"{model}#{count}"
    return f"{stem}|{taken_at_iso or ''}"


def photo_uid(p: Photo) -> str:
    return uid_from(p.meta, p.stem, p.taken_at.isoformat() if p.taken_at else None)


def uid_path(root: Path, uid: str, kind: str) -> Path:
    h = hashlib.sha1(uid.encode()).hexdigest()
    return root / kind / h[:2] / f"{h}.jpg"


def with_orientation(jpeg: bytes, orientation: int | None) -> bytes:
    """JPEG 맨 앞(SOI 바로 뒤)에 회전 태그 하나짜리 EXIF를 끼워 넣는다."""
    if not orientation or orientation == 1:
        return jpeg
    # TIFF 헤더(리틀엔디언) + IFD 1개 항목: Orientation(0x0112), SHORT, 1개, 값
    tiff = (b"II*\x00" + struct.pack("<I", 8) + struct.pack("<H", 1)
            + struct.pack("<HHIHH", 0x0112, 3, 1, orientation, 0) + struct.pack("<I", 0))
    payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    return jpeg[:2] + app1 + jpeg[2:]


def read_embedded(p: Photo, kind: str) -> bytes | None:
    """NEF에서 내장 JPEG 구간을 직접 읽는다. 위치 정보가 없거나 깨졌으면 None."""
    if p.nef is None:
        return None
    with open(p.nef, "rb") as f:
        for tag in SOURCES[kind]:
            start, length = p.meta.get(f"{tag}Start"), p.meta.get(f"{tag}Length")
            if not isinstance(start, int) or not isinstance(length, int) or length < 100:
                continue
            f.seek(start)
            data = f.read(length)
            if data[:2] == b"\xff\xd8" and data[-2:] == b"\xff\xd9":   # 온전한 JPEG인지
                return data
    return None


# 위치 정보를 못 주는 형식(Fuji RAF, Panasonic RW2, Canon CR3 등)은 exiftool로 직접 꺼낸다 (조금 느림)
FALLBACK_TAGS = {FULL: ["JpgFromRaw", "PreviewImage", "OtherImage"],
                 SMALL: ["PreviewImage", "ThumbnailImage", "OtherImage"]}


def read_with_exiftool(p: Photo, kind: str) -> bytes | None:
    """원본 크기용은 나오는 것 중 가장 큰 JPEG, 작은 용은 첫 번째로 나오는 JPEG."""
    import subprocess
    from core.exif import NO_WINDOW, find_exiftool
    if p.nef is None:
        return None
    best = None
    for tag in FALLBACK_TAGS[kind]:
        try:
            out = subprocess.run([find_exiftool(), "-b", f"-{tag}", str(p.nef)],
                                 capture_output=True, timeout=30, **NO_WINDOW).stdout
        except (OSError, subprocess.SubprocessError, RuntimeError):
            return best
        if out[:2] == b"\xff\xd8" and len(out) > 1000:
            if kind == SMALL:
                return out
            if best is None or len(out) > len(best):
                best = out
    return best


class ProxyStore:
    def __init__(self, root: Path | None = None, limit_gb: float = 10.0):
        self.root = root or cache_dir() / "proxies"
        self.limit = int(limit_gb * GB)

    def path(self, p: Photo, kind: str) -> Path:
        return uid_path(self.root, photo_uid(p), kind)

    def get(self, p: Photo, kind: str, touch: bool = False) -> Path | None:
        """있으면 경로. touch=True 면 '최근에 봄'으로 표시 (오래된 것부터 지울 때 기준)."""
        path = self.path(p, kind)
        if not path.exists():
            return None
        if touch:
            try:
                os.utime(path)
            except OSError:
                pass
        return path

    def build(self, p: Photo, kind: str) -> Path | None:
        """프록시를 만든다(이미 있으면 그대로). 만들 수 없으면 None."""
        dst = self.path(p, kind)
        if dst.exists():
            return dst
        data = read_embedded(p, kind)
        if data is None and p.nef is not None and not any(
                isinstance(p.meta.get(f"{t}Start"), int) for t in SOURCES[kind]):
            data = read_with_exiftool(p, kind)            # Nikon이 아닌 RAW 등
        if data is not None:
            data = with_orientation(data, p.meta.get("Orientation"))
        elif kind == FULL and p.jpeg is not None and p.jpeg.exists():
            data = p.jpeg.read_bytes()       # NEF가 없거나 내장 JPEG가 없으면 JPEG 파일 자체를 복사
        else:
            return None
        dst.parent.mkdir(parents=True, exist_ok=True)
        tmp = dst.with_suffix(".tmp")
        tmp.write_bytes(data)
        os.replace(tmp, dst)                 # 다 쓴 뒤에 한 번에 → 반쯤 쓴 파일이 남지 않음
        return dst

    # ---------- 용량 관리 ----------

    def _files(self) -> list[os.DirEntry]:
        out = []
        for kind in (SMALL, FULL):
            base = self.root / kind
            if not base.is_dir():
                continue
            for sub in os.scandir(base):
                if sub.is_dir():
                    out += [e for e in os.scandir(sub.path) if e.name.endswith(".jpg")]
        return out

    def usage(self) -> tuple[int, int]:
        """(파일 수, 바이트)"""
        files = self._files()
        return len(files), sum(e.stat().st_size for e in files)

    def evict(self, keep: set[Path] | None = None) -> int:
        """한도를 넘으면 가장 오래 안 본 것부터 지운다. keep 은 지우지 않음. 지운 바이트 수."""
        files = self._files()
        total = sum(e.stat().st_size for e in files)
        if total <= self.limit:
            return 0
        keep = {str(k) for k in (keep or set())}
        freed = 0
        for e in sorted(files, key=lambda e: e.stat().st_mtime):
            if total - freed <= self.limit * 0.9:      # 한 번에 10% 여유를 만들어 자주 안 돌게
                break
            if e.path in keep:
                continue
            size = e.stat().st_size
            try:
                os.remove(e.path)
                freed += size
            except OSError:
                pass
        return freed

    def clear(self) -> int:
        freed = 0
        for e in self._files():
            freed += e.stat().st_size
            os.remove(e.path)
        return freed
