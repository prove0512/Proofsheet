"""앱의 중심(코어). CLI든 나중의 UI든 전부 이 Library를 통해서만 일한다.

Library 하나 = 사진 폴더 하나.
DB는 SSD에서 작업하고 사진 폴더/proofsheet.db 에 사본을 둔다 (core/store.py).

    폴더 스캔 → EXIF 읽기 → DB 저장 → 연사 그룹 번호 매기기
    셀렉 상태(pick/reject) 변경, 태그 붙이기/찾기, 결과 폴더로 정리

Library는 '무엇을 할지'를 알고, 실제 저장 방법(SQL)은 Database에 맡긴다.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import sqlite3

from core.db import DB_NAME, OLD_DB_NAMES, Database
from core.exif import EXIF_VERSION, fill_exif, run_exiftool
from core.grouping import DEFAULT_GAP, auto_gap, group_bursts
from core.models import Burst, Photo
from core.scanner import scan_folder
from core.store import mirror_to, resolve_working_db
from core.targets import resolve_targets


@dataclass
class ScanReport:
    total: int          # 폴더에서 찾은 사진(쌍) 수
    new: int            # 처음 등록된 사진
    updated: int        # 파일이 바뀌어서 EXIF를 다시 읽은 사진
    missing: list[str]  # DB에는 있는데 폴더에서 사라진 사진 이름
    duplicates: list[Path] = field(default_factory=list)  # 같은 이름이 두 군데 있는 파일
    gap: float = DEFAULT_GAP


class Library:
    def __init__(self, folder: str | Path, create: bool = False):
        self.root = Path(folder).expanduser().resolve()
        if not self.root.is_dir():
            raise NotADirectoryError(f"폴더가 아니에요: {self.root}")
        work_db, self.library_id = resolve_working_db(self.root, create)
        self.db = Database(work_db, self.root)
        if self.db.get_setting("library_id") != self.library_id:
            self.db.set_setting("library_id", self.library_id)
            self.db.commit()

    def sync(self) -> bool:
        """SSD 작업 DB의 변경을 사진 폴더 사본에 반영. 폴더에 못 쓰면(하드 빠짐 등) False."""
        if not self.db.dirty:
            return True
        try:
            mirror_to(self.db.conn, self.root)
        except (OSError, sqlite3.Error):
            return False
        self.db.dirty = False
        return True

    def close(self) -> None:
        self.sync()
        self.db.close()

    # with Library(폴더) as lib: ... 로 쓰면 자동으로 닫힘
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def gap_auto(self) -> bool:
        """연사 간격을 자동으로 정하는지 (기본: 자동. 사람이 값을 정하면 수동)."""
        return self.db.get_setting("gap_mode", "auto") == "auto"

    @property
    def gap(self) -> float:
        return float(self.db.get_setting("gap", DEFAULT_GAP))

    # ---------- 스캔 ----------

    def scan(self, gap: float | None = None, prune: bool = False,
             runner=run_exiftool, progress=None) -> ScanReport:
        """폴더를 DB에 등록/갱신한다. 새로 생기거나 바뀐 파일만 EXIF를 읽는다."""
        if gap is not None:
            self.db.set_setting("gap_mode", "manual")    # 직접 정한 값
        dupes: list[Path] = []
        found = scan_folder(self.root, duplicates=dupes)
        known = self.db.signatures()
        if self.db.get_setting("exif_version") != str(EXIF_VERSION):
            # 읽는 태그가 늘어났으면 전부 다시 읽는다 (셀렉 상태·태그는 그대로)
            known_for_compare: dict = {}
        else:
            known_for_compare = known

        todo: list[tuple[Photo, int, float]] = []
        for p in found:
            st = p.main_file.stat()
            sig = (self.db.rel(p.nef), self.db.rel(p.jpeg), st.st_size, st.st_mtime)
            if known_for_compare.get(p.base) != sig:
                todo.append((p, st.st_size, st.st_mtime))

        if todo:
            fill_exif([p for p, _, _ in todo], runner=runner, progress=progress)
        for p, size, mtime in todo:
            self.db.upsert_photo(p, size, mtime)

        found_keys = {p.base for p in found}
        missing = sorted(k for k in known if k not in found_keys)
        if prune and missing:
            self.db.delete_photos(missing)

        new = sum(p.base not in known for p, _, _ in todo)
        if gap is None:
            gap = auto_gap(self.db.all_photos()) if self.gap_auto else self.gap
        self.db.set_setting("gap", gap)
        self.db.set_setting("exif_version", EXIF_VERSION)
        self._regroup(gap)
        self.db.commit()
        self.sync()
        return ScanReport(total=len(found), new=new, updated=len(todo) - new,
                          missing=missing, duplicates=dupes, gap=gap)

    # ---------- 조회 ----------

    def photos(self) -> list[Photo]:
        return self.db.all_photos()

    def bursts(self) -> list[Burst]:
        """DB에 저장된 그룹 번호대로 Burst 목록을 만든다."""
        bursts: dict[int, Burst] = {}
        for p in self.photos():
            no = p.burst_no or 0
            bursts.setdefault(no, Burst(index=no)).photos.append(p)
        return list(bursts.values())

    def select(self, tokens: list[str]) -> list[Photo]:
        """'b3', '12-19', 'DSC_0012' 같은 지정을 사진 목록으로 (core/targets.py 참고)."""
        return resolve_targets(self.bursts(), tokens)

    def find_tag(self, tag: str) -> list[Photo]:
        return self.db.photos_with_tag(tag)

    def tag_counts(self) -> list[tuple[str, int]]:
        return self.db.tag_counts()

    # ---------- 변경 ----------

    def regroup(self, gap: float | None) -> float:
        """간격 기준을 바꿔 다시 묶는다. gap=None 이면 자동. 실제로 쓴 간격을 돌려준다."""
        if gap is None:
            self.db.set_setting("gap_mode", "auto")
            gap = auto_gap(self.db.all_photos())
        else:
            self.db.set_setting("gap_mode", "manual")
        self.db.set_setting("gap", gap)
        self._regroup(gap)
        self.db.commit()
        return gap

    def set_state(self, photos: list[Photo], state: str) -> None:
        self.db.set_state([p.id for p in photos], state)
        self.db.commit()
        for p in photos:
            p.state = state

    def set_rating(self, photos: list[Photo], rating: int) -> None:
        self.db.set_rating([p.id for p in photos], rating)
        self.db.commit()
        for p in photos:
            p.rating = rating
        self._meta_changed(photos)

    def all_tag_names(self) -> list[str]:
        return self.db.all_tag_names()

    def add_tag(self, photos: list[Photo], tag: str) -> None:
        self.db.add_tag([p.id for p in photos], tag)
        self.db.commit()
        for p in photos:
            p.tags.add(tag)
        self._meta_changed(photos)

    def remove_tag(self, photos: list[Photo], tag: str) -> None:
        self.db.remove_tag([p.id for p in photos], tag)
        self.db.commit()
        for p in photos:
            p.tags.discard(tag)
        self._meta_changed(photos)

    # ---------- 파일 메타데이터(XMP) ----------

    on_meta_change = None        # 별점·태그가 바뀌면 불림 (화면 쪽이 파일 쓰기를 예약)

    def _meta_changed(self, photos: list[Photo]) -> None:
        if self.on_meta_change is not None:
            self.on_meta_change(photos)

    def meta_written(self, p: Photo, size: int, mtime: float, preview: dict) -> None:
        """파일에 별점·태그를 쓴 뒤 DB 반영."""
        p.meta.update(preview)
        self.db.update_file_info(p, size, mtime)
        self.db.commit()

    def write_meta_now(self, photos: list[Photo]) -> int:
        """화면 없이(CLI·테스트) 바로 쓰기. 성공한 장수."""
        from core.metawrite import write_meta
        ok = 0
        for p in photos:
            r = write_meta(p.rating, sorted(p.tags), p.nef, p.jpeg)
            if r.ok:
                self.meta_written(p, r.size, r.mtime, r.preview)
                ok += 1
        return ok

    # ---------- 내부 ----------

    def _regroup(self, gap: float) -> None:
        photos = self.db.all_photos()
        pairs = [(p.id, b.index) for b in group_bursts(photos, max_gap=gap) for p in b.photos]
        self.db.set_burst_numbers(pairs)


def find_libraries(root: str | Path) -> list[Path]:
    """root 아래에서 Proofsheet DB가 있는 사진 폴더들을 찾는다 (여러 날짜 폴더 검색용)."""
    root = Path(root).expanduser().resolve()
    found = {db.parent for name in (DB_NAME, *OLD_DB_NAMES) for db in root.rglob(name)
             if not any(part.startswith(".") for part in db.relative_to(root).parts)}
    return sorted(found)
