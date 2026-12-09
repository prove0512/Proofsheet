"""메모리카드(또는 아무 폴더) → 하드디스크 날짜 폴더로 가져오기.

    /Volumes/NIKON Z 6/DCIM/100NIKON/DSC_5952.NEF
                     ↓  촬영 날짜 기준 (새벽 4시 전은 전날)
    /Volumes/Photo/25-06-14 르망/DSC_5952.NEF

규칙
- 원본(카드)은 절대 지우거나 바꾸지 않는다. 복사만.
- '.part' 임시 이름으로 복사 → 크기가 같은지 확인 → 진짜 이름으로 바꿈.
  중간에 끊겨도 반쯤 복사된 파일이 진짜 이름으로 남지 않는다.
- 같은 이름·같은 크기 파일이 날짜 폴더에 이미 있으면(이미 가져온 사진) 건너뛴다.
  RAW/Pass 처럼 이미 정리된 하위 폴더 안에 있어도 알아본다.
- 영상(MOV·MP4 …)도 같은 날짜 폴더로 통째로 복사한다. 셀렉·마무리에서는 건드리지 않는다.
  (TODO: 영상 셀렉 — TODO.md)
- 같은 이름인데 다른 사진이면(카메라 번호가 9999 넘어 한 바퀴 돈 경우 등)
  NEF·JPEG 짝을 같이 DSC_0001_2 처럼 이름을 바꿔서 복사한다 (덮어쓰지 않음).
"""
from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path

from core.exif import fill_exif, run_exiftool
from core.models import Photo
from core.scanner import JPEG_EXTS, MANAGED_DIRS, RAW_EXTS, scan_folder

VIDEO_EXTS = {".mov", ".mp4", ".m4v", ".avi", ".mts", ".m2ts", ".mkv", ".nev", ".r3d", ".crm", ".braw"}

DEFAULT_FORMAT = "%y-%m-%d"        # 26-12-01
DEFAULT_DAY_START = 4              # 새벽 4시 전에 찍은 건 전날로


def shoot_day(when: datetime, day_start_hour: int = DEFAULT_DAY_START) -> date:
    return (when - timedelta(hours=day_start_hour)).date()


@dataclass
class CopyTask:
    src: Path
    dst: Path
    size: int


@dataclass
class DayPlan:
    day: date
    folder_name: str                 # 화면에서 고칠 수 있음 (이벤트 이름 붙이기)
    photos: int = 0                  # 사진(쌍) 수
    videos: int = 0                  # 영상 수
    tasks: list[CopyTask] = field(default_factory=list)
    skipped: int = 0                 # 이미 있는 파일 수
    renamed: int = 0                 # 이름이 겹쳐서 바꾼 사진 수


@dataclass
class ImportPlan:
    source: Path
    dest_root: Path
    days: list[DayPlan]

    @property
    def total_files(self) -> int:
        return sum(len(d.tasks) for d in self.days)

    @property
    def total_bytes(self) -> int:
        return sum(t.size for d in self.days for t in d.tasks)


def _image_dirs(source: Path) -> list[Path]:
    """source 와 그 아래에서 NEF/JPEG가 들어 있는 폴더들 (숨김 폴더 제외)."""
    dirs = []
    for d, subdirs, files in os.walk(source):
        subdirs[:] = sorted(s for s in subdirs if not s.startswith("."))
        if any(Path(f).suffix.lower() in RAW_EXTS | JPEG_EXTS | VIDEO_EXTS for f in files if not f.startswith(".")):
            dirs.append(Path(d))
    return dirs


def read_source(source: Path, runner=run_exiftool, progress=None) -> list[Photo]:
    """카드의 모든 사진(NEF·JPEG 짝)을 촬영 시각과 함께 읽는다."""
    dirs = _image_dirs(source)
    photos = [p for d in dirs for p in scan_folder(d)]
    fill_exif(photos, runner=runner, progress=progress)
    for p in photos:
        if p.taken_at is None:      # EXIF 시각이 없으면 파일 수정 시각으로 대신
            p.taken_at = datetime.fromtimestamp(p.main_file.stat().st_mtime)
    # 영상: 촬영이 끝난 시각(파일 수정 시각)으로 날짜를 정해 같이 가져간다
    for d in dirs:
        for f in sorted(d.iterdir()):
            if f.suffix.lower() in VIDEO_EXTS and not f.name.startswith(".") and f.is_file():
                v = Photo(stem=f.stem, taken_at=datetime.fromtimestamp(f.stat().st_mtime))
                v.video = f
                photos.append(v)
    return photos


def _existing_files(folder: Path) -> dict[str, int]:
    """날짜 폴더(와 정리용 하위 폴더)에 이미 있는 파일: 소문자 이름 → 크기."""
    found: dict[str, int] = {}
    for d in [folder] + [folder / m for m in MANAGED_DIRS]:
        if d.is_dir():
            for e in os.scandir(d):
                if e.is_file() and not e.name.startswith("."):
                    found.setdefault(e.name.lower(), e.stat().st_size)
    return found


def existing_day_folder(dest_root: Path, base: str) -> str:
    """'25-06-14' 폴더가 없어도 '25-06-14 르망' 처럼 이벤트 이름이 붙은 폴더가 있으면 그 이름.
    (이름을 붙여 둔 뒤 같은 카드를 다시 가져와도 같은 폴더로 인식되도록)"""
    if (dest_root / base).is_dir() or not dest_root.is_dir():
        return base
    named = sorted(d.name for d in dest_root.iterdir() if d.is_dir() and d.name.startswith(base + " "))
    return named[0] if named else base


def plan_import(source: Path, dest_root: Path, photos: list[Photo],
                folder_names: dict[date, str] | None = None,
                fmt: str = DEFAULT_FORMAT, day_start_hour: int = DEFAULT_DAY_START) -> ImportPlan:
    """무엇을 어디로 복사할지 계산만 한다 (아무것도 쓰지 않음)."""
    by_day: dict[date, list[Photo]] = {}
    for p in sorted(photos, key=lambda p: (p.taken_at, p.stem)):
        by_day.setdefault(shoot_day(p.taken_at, day_start_hour), []).append(p)

    days = []
    for day, items in sorted(by_day.items()):
        name = (folder_names or {}).get(day) or existing_day_folder(dest_root, day.strftime(fmt))
        n_video = sum(1 for p in items if getattr(p, "video", None) is not None)
        plan = DayPlan(day=day, folder_name=name, photos=len(items) - n_video, videos=n_video)
        target = dest_root / name
        existing = _existing_files(target)
        planned: set[str] = set()

        for p in items:
            files = [f for f in (p.nef, p.jpeg, getattr(p, "video", None)) if f is not None]
            sizes = {f: f.stat().st_size for f in files}
            # 이 사진의 파일이 전부 같은 크기로 이미 있으면 → 이미 가져온 사진
            if all(existing.get(f.name.lower()) == sizes[f] for f in files):
                plan.skipped += len(files)
                continue
            # 이름이 다른 사진과 겹치는지 (이미 있는 다른 파일 / 이번에 가져올 다른 파일)
            stem = p.stem
            def clash(s: str) -> bool:
                for f in files:
                    n = (s + f.suffix).lower()
                    if n in planned or (n in existing and existing[n] != sizes[f]):
                        return True
                return False
            k = 1
            while clash(stem):
                k += 1
                stem = f"{p.stem}_{k}"
            if stem != p.stem:
                plan.renamed += 1
            for f in files:
                n = (stem + f.suffix).lower()
                planned.add(n)
                if existing.get(n) == sizes[f]:
                    plan.skipped += 1          # 짝 중 이 파일만 이미 있음
                    continue
                plan.tasks.append(CopyTask(f, target / (stem + f.suffix), sizes[f]))
        days.append(plan)
    return ImportPlan(source, dest_root, days)


def run_import(plan: ImportPlan, progress=None, cancelled=lambda: False) -> tuple[int, list[str]]:
    """복사 실행. (복사한 파일 수, 문제 목록)을 돌려준다."""
    copied, problems = 0, []
    total = plan.total_bytes or 1
    done_bytes = 0
    for day in plan.days:
        for t in day.tasks:
            if cancelled():
                problems.append("사용자가 취소함")
                return copied, problems
            if t.dst.exists():                 # 계획 이후 누군가 만든 파일: 덮어쓰지 않음
                problems.append(f"이미 있어서 건너뜀: {t.dst.name}")
                continue
            t.dst.parent.mkdir(parents=True, exist_ok=True)
            part = t.dst.with_name("." + t.dst.name + ".part")
            try:
                shutil.copy2(t.src, part)      # copy2: 수정 시각 등도 같이
                if part.stat().st_size != t.size:
                    raise OSError("크기가 달라요")
                os.replace(part, t.dst)
                copied += 1
            except OSError as e:
                problems.append(f"{t.src.name}: {e}")
                part.unlink(missing_ok=True)
            done_bytes += t.size
            if progress:
                progress(done_bytes, total)
    return copied, problems


def find_cards() -> list[Path]:
    """연결된 메모리카드 후보: DCIM 폴더가 있는 볼륨 (Mac: /Volumes/*, Windows: D:\\ E:\\ …)."""
    import os
    import string
    if os.name == "nt":
        roots = [Path(f"{d}:/") for d in string.ascii_uppercase[3:]]     # A·B·C 제외
        return [r for r in roots if (r / "DCIM").is_dir()]
    vols = Path("/Volumes")
    if not vols.is_dir():
        return []
    return [v for v in sorted(vols.iterdir()) if not v.is_symlink() and (v / "DCIM").is_dir()]
