"""ExifTool로 촬영 시각과 셔터 카운트를 읽어 Photo에 채워 넣는다.

ExifTool을 사진마다 한 번씩 실행하면 매우 느리므로,
여러 파일을 한 번에 넘기고 결과를 JSON으로 받는다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import unicodedata
from datetime import datetime
from typing import Iterable

from core.models import Photo

# 읽어올 태그. 그룹핑에 필요한 것 + 로그로 확인할 노출/시간 정보
TIME_TAGS = [
    "DateTimeOriginal", "SubSecTimeOriginal",   # 셔터를 누른 시각
    "CreateDate", "SubSecTimeDigitized",        # 이미지가 기록(디지털화)된 시각
    "ModifyDate", "SubSecTime",                 # 파일이 마지막으로 수정된 시각(EXIF 기준)
    "OffsetTimeOriginal", "TimeZone", "DaylightSavings",  # 시간대 (EXIF / Nikon 월드타임)
    "FileModifyDate", "FileCreateDate",         # 파일 시스템 시각 (복사하면 바뀜)
]
EXPOSURE_TAGS = ["ExposureTime", "FNumber", "ISO"]
OTHER_TAGS = ["ShutterCount", "Model", "Orientation"]
# 정보 패널(Y)에 보여 줄 촬영 설정 — 사람이 읽는 글자 그대로 받음 ('Manual', 'AF-S', '300.0 mm')
INFO_TAGS = ["ColorSpace", "InteropIndex", "LensID", "LensModel", "FocalLength",
             "ExposureCompensation", "MeteringMode", "ExposureProgram", "WhiteBalance",
             "PictureControlName", "ActiveD-Lighting", "FocusMode", "AFAreaMode",
             "VibrationReduction", "Flash", "ImageSize", "NEFCompression", "FocusDistance"]
# NEF 안에 든 JPEG 미리보기들의 위치(파일 처음부터의 바이트 위치)와 길이 → 프록시 캐시가 직접 잘라냄
PREVIEW_TAGS = [f"{name}{part}" for name in ("JpgFromRaw", "OtherImage", "PreviewImage")
                for part in ("Start", "Length")]
# 계산에 쓰는 태그는 숫자로 받는다 (태그 이름 뒤 '#' = 변환하지 않은 숫자 값)
NUMERIC = set(EXPOSURE_TAGS + PREVIEW_TAGS) | {"ShutterCount", "Orientation", "DaylightSavings",
                                               "SubSecTimeOriginal", "SubSecTimeDigitized", "SubSecTime"}
# 초점 위치 (Nikon AFInfo2) → 선명도 측정 위치, S 키 확대 위치
from core.focus import AF_TAGS  # noqa: E402
NUMERIC |= set(AF_TAGS)
TAGS = [f"-{t}#" if t in NUMERIC else f"-{t}"
        for t in TIME_TAGS + EXPOSURE_TAGS + OTHER_TAGS + INFO_TAGS + PREVIEW_TAGS + AF_TAGS]
# 읽는 태그 목록이 바뀌면 올린다 → 예전에 스캔한 폴더도 한 번 다시 읽음
EXIF_VERSION = 4
CHUNK = 100   # 한 번에 넘길 파일 수 (명령줄 길이 제한 + 진행률 표시 단위)


# Finder/독에서 앱을 열면 터미널과 달리 PATH에 Homebrew 경로가 없어서 직접 찾아본다
EXIFTOOL_CANDIDATES = ["/opt/homebrew/bin/exiftool", "/usr/local/bin/exiftool"]


def _bundled_exiftool() -> str | None:
    """앱 안에 같이 넣어 배포한 exiftool (Windows 빌드: exiftool/exiftool.exe)."""
    import sys
    from pathlib import Path
    bases = [Path(getattr(sys, "_MEIPASS", "")), Path(sys.executable).parent,
             Path(__file__).resolve().parent.parent]
    names = ["exiftool.exe"] if sys.platform == "win32" else ["exiftool"]
    for base in bases:
        for name in names:
            cand = base / "exiftool" / name
            if cand.is_file():
                return str(cand)
    return None


def find_exiftool() -> str:
    path = _bundled_exiftool() or shutil.which("exiftool")
    if path is None:
        path = next((c for c in EXIFTOOL_CANDIDATES if os.access(c, os.X_OK)), None)
    if path is None:
        raise RuntimeError("ExifTool을 찾을 수 없어요. (Mac: ./install.sh, Windows: 앱 폴더의 exiftool 확인)")
    return path


# Windows에서 창 없는 앱이 exiftool을 부를 때 검은 콘솔 창이 번쩍이지 않게
NO_WINDOW = {"creationflags": 0x08000000} if os.name == "nt" else {}


def parse_taken_at(date_str: str | None, subsec: str | int | None) -> datetime | None:
    """'2026:10:19 14:03:22' + '45' → datetime(2026,10,19,14,3,22,450000)"""
    if not date_str:
        return None
    try:
        dt = datetime.strptime(str(date_str).strip()[:19], "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    if subsec not in (None, ""):
        digits = "".join(ch for ch in str(subsec) if ch.isdigit())
        if digits:
            # '45' 는 0.45초, '4' 는 0.4초 → 6자리 마이크로초로 맞춤
            dt = dt.replace(microsecond=int(digits[:6].ljust(6, "0")))
    return dt


def call_exiftool(args: list[str], binary: bool = False, timeout: float | None = None):
    """ExifTool 실행. 인자는 명령줄이 아니라 UTF-8 인자 파일(stdin)로 넘긴다.

    Windows 명령줄은 한글 경로('25-06-14 르망')를 시스템 코드페이지로 바꿔 버려서 ExifTool이 파일을
    못 찾는다. 인자 파일 + '-charset filename=utf8' 이면 어느 OS에서나 한글 경로가 그대로 간다.
    """
    data = "\n".join(["-charset", "filename=utf8", *args]).encode("utf-8")
    r = subprocess.run([find_exiftool(), "-@", "-"], input=data, capture_output=True, timeout=timeout, **NO_WINDOW)
    if binary:
        return r
    return subprocess.CompletedProcess(r.args, r.returncode, r.stdout.decode("utf-8", "replace"),
                                       r.stderr.decode("utf-8", "replace"))


def run_exiftool(paths: list[str]) -> list[dict]:
    """exiftool -json 실행 결과(파일별 dict 리스트)를 돌려준다."""
    result = call_exiftool(["-json", "-fast", *TAGS, *paths])
    # exiftool은 일부 파일만 실패해도 종료코드가 1일 수 있어서, 출력이 있으면 그대로 쓴다
    if not result.stdout.strip():
        raise RuntimeError(f"exiftool 실패: {result.stderr.strip()}")
    return json.loads(result.stdout)


def _key(path: str) -> str:
    """경로 비교용 키. macOS 한글 경로의 NFC/NFD 차이를 없앤다."""
    return unicodedata.normalize("NFC", str(path))


def fill_exif(photos: Iterable[Photo], runner=run_exiftool, progress=None) -> None:
    """photos 각각의 taken_at, shutter_count를 채운다 (제자리 수정).

    runner 인자는 테스트에서 가짜 exiftool을 끼워 넣으려고 둔 것.
    """
    photos = list(photos)
    paths = [str(p.main_file) for p in photos]
    by_path = {_key(path): p for path, p in zip(paths, photos)}
    # 경로가 다르게 돌아와도 찾을 수 있게 파일 이름으로도 색인 (이름이 겹치지 않을 때만)
    by_name: dict[str, Photo | None] = {}
    for path, p in zip(paths, photos):
        name = _key(path).rsplit("/", 1)[-1]
        by_name[name] = None if name in by_name else p

    for i in range(0, len(paths), CHUNK):
        for item in runner(paths[i:i + CHUNK]):
            src = _key(item.get("SourceFile", ""))
            photo = by_path.get(src) or by_name.get(src.rsplit("/", 1)[-1])
            if photo is None:
                continue
            photo.taken_at = parse_taken_at(item.get("DateTimeOriginal"),
                                            item.get("SubSecTimeOriginal"))
            photo.meta = item
            sc = item.get("ShutterCount")
            photo.shutter_count = int(sc) if isinstance(sc, (int, float)) else None
        if progress:
            progress(min(i + CHUNK, len(paths)), len(paths))


# ---------- 로그 표시용 포맷 ----------

def fmt_shutter(t) -> str:
    """0.004 → '1/250',  2.5 → '2.5s'"""
    if not isinstance(t, (int, float)) or t <= 0:
        return "-"
    return f"{t:g}s" if t >= 0.3 else f"1/{round(1 / t)}"


def fmt_aperture(f) -> str:
    return f"f/{f:g}" if isinstance(f, (int, float)) else "-"


def fmt_iso(iso) -> str:
    return f"ISO {iso:g}" if isinstance(iso, (int, float)) else "-"


def fmt_time(meta: dict, date_tag: str, subsec_tag: str | None = None) -> str:
    """날짜 태그와 초 이하 태그를 합쳐 '2026:10:19 14:03:22.45' 형태로."""
    date = meta.get(date_tag)
    if not date:
        return "-"
    sub = meta.get(subsec_tag) if subsec_tag else None
    return f"{date}.{sub}" if sub not in (None, "") else str(date)


def describe(meta: dict) -> dict[str, str]:
    """로그/CSV에 쓸 '이름 → 보기 좋은 값' 목록."""
    return {
        "셔터": fmt_shutter(meta.get("ExposureTime")),
        "조리개": fmt_aperture(meta.get("FNumber")),
        "ISO": fmt_iso(meta.get("ISO")),
        "촬영(Original)": fmt_time(meta, "DateTimeOriginal", "SubSecTimeOriginal"),
        "기록(Digitized)": fmt_time(meta, "CreateDate", "SubSecTimeDigitized"),
        "수정(EXIF)": fmt_time(meta, "ModifyDate", "SubSecTime"),
        "시간대": str(meta.get("OffsetTimeOriginal") or meta.get("TimeZone") or "-"),
        "서머타임": {0: "No", 1: "Yes"}.get(meta.get("DaylightSavings"), "-"),
        "파일수정": str(meta.get("FileModifyDate") or "-"),
        "파일생성": str(meta.get("FileCreateDate") or "-"),
        "셔터카운트": str(meta.get("ShutterCount") or "-"),
        "기종": str(meta.get("Model") or "-"),
        "색공간": color_space(meta),
        "렌즈": str(meta.get("LensID") or meta.get("LensModel") or "-"),
        "초점거리": str(meta.get("FocalLength") or "-").replace(".0 mm", "mm").replace(" mm", "mm"),
        "노출 모드": str(meta.get("ExposureProgram") or "-"),
        "노출 보정": _ev(meta.get("ExposureCompensation")),
        "측광": str(meta.get("MeteringMode") or "-"),
        "화이트밸런스": str(meta.get("WhiteBalance") or "-"),
        "픽처 컨트롤": str(meta.get("PictureControlName") or "-"),
        "D-라이팅": str(meta.get("ActiveD-Lighting") or "-"),
        "AF": " / ".join(str(meta[k]) for k in ("FocusMode", "AFAreaMode") if meta.get(k)) or "-",
        "초점 거리": _distance(meta.get("FocusDistance")),
        "VR": str(meta.get("VibrationReduction") or "-"),
        "플래시": str(meta.get("Flash") or "-"),
        "크기": str(meta.get("ImageSize") or "-").replace("x", " × "),
        "NEF 압축": str(meta.get("NEFCompression") or "-"),
    }


def color_space(meta: dict) -> str:
    """'sRGB' / 'Adobe RGB'. Nikon은 메이커노트에 바로 적혀 있고, 없으면 EXIF 규칙으로 추정."""
    cs = str(meta.get("ColorSpace") or "")
    if "adobe" in cs.lower():
        return "Adobe RGB"
    if cs.lower() == "srgb":
        return "sRGB"
    if "R03" in str(meta.get("InteropIndex") or ""):      # EXIF: Uncalibrated + R03 = Adobe RGB
        return "Adobe RGB"
    return cs or "-"


def _ev(v) -> str:
    if v in (None, ""):
        return "-"
    s = str(v)
    if s in ("0", "0.0"):
        return "0 EV"
    return f"{s} EV" if s[0] in "+-" else f"+{s} EV"


def _distance(v) -> str:
    if not v:
        return "-"
    try:
        meters = float(str(v).split()[0])
    except ValueError:
        return str(v)
    return "∞" if meters > 1000 else f"{meters:g}m"
