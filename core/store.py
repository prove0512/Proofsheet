"""셀렉 DB를 SSD와 사진 폴더 두 군데에 두는 규칙.

  작업용 : SSD  ~/Library/Application Support/Proofsheet/libraries/<폴더ID>.db
  사본   : 사진 폴더/proofsheet.db   (결과물과 같이 남고, PC를 리셋해도 여기서 복구)

- 폴더마다 고유 ID(library_id)를 DB 안에 저장 → 폴더를 옮기거나 이름을 바꿔도 같은 짝을 찾는다.
- 저장할 때마다 수정 번호(revision)가 올라가고, 열 때는 번호가 큰 쪽을 쓴다.
- 사진 폴더 쪽 사본은 SQLite backup 으로 임시 파일에 쓴 뒤 한 번에 바꿔치기 → 중간에 끊겨도 깨지지 않음.
"""
from __future__ import annotations

import json
from datetime import datetime
import os
import sqlite3
import uuid
from dataclasses import dataclass
from pathlib import Path

from core.db import DB_NAME
from core.db import folder_db as folder_db_path
from core.models import nfc
from core.paths import libraries_dir

TMP_NAME = ".proofsheet.db.tmp"


@dataclass
class Identity:
    library_id: str | None
    revision: int


def read_identity(db_path: Path) -> Identity | None:
    """DB 파일을 읽기 전용으로 열어 ID와 수정 번호만 본다. 못 읽으면 None."""
    try:
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        try:
            rows = dict(con.execute("SELECT key, value FROM settings "
                                    "WHERE key IN ('library_id', 'revision')").fetchall())
        finally:
            con.close()
    except sqlite3.Error:
        return None
    return Identity(rows.get("library_id"), int(rows.get("revision", 0)))


def copy_db(src: Path, dst: Path) -> None:
    """src DB를 dst 로 안전하게 복사 (임시 파일 → 바꿔치기)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    s = sqlite3.connect(f"file:{src}?mode=ro", uri=True)
    d = sqlite3.connect(tmp)
    try:
        s.backup(d)
    finally:
        d.close()
        s.close()
    os.replace(tmp, dst)


def mirror_to(conn: sqlite3.Connection, folder: Path) -> None:
    """열려 있는 작업 DB를 사진 폴더의 proofsheet.db 로 복사. 실패하면 OSError/sqlite3.Error."""
    tmp = folder / TMP_NAME
    d = sqlite3.connect(tmp)
    try:
        conn.backup(d)
    finally:
        d.close()
    os.replace(tmp, folder / DB_NAME)


class _Index:
    """폴더 경로 → 폴더 ID. 사진 폴더에 DB 사본이 없을 때(읽기 전용 카드 등) 짝을 찾는 용도."""

    def __init__(self):
        self.path = libraries_dir() / "index.json"
        try:
            self.data: dict[str, str] = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.data = {}

    def get(self, folder: Path) -> str | None:
        return self.data.get(nfc(str(folder)))

    def set(self, folder: Path, library_id: str) -> None:
        key = nfc(str(folder))
        if self.data.get(key) != library_id:
            self.data[key] = library_id
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")


def resolve_working_db(root: Path, create: bool) -> tuple[Path, str]:
    """사진 폴더 root 에 대한 SSD 작업 DB 경로와 폴더 ID를 정한다 (필요하면 사본에서 복원)."""
    index = _Index()
    folder_db = folder_db_path(root)
    folder_ident = read_identity(folder_db) if folder_db.exists() else None

    library_id = (folder_ident and folder_ident.library_id) or index.get(root)
    work = libraries_dir() / f"{library_id}.db" if library_id else None
    work_ident = read_identity(work) if work and work.exists() else None

    if folder_ident is not None:
        # 사진 폴더에 DB가 있음 → SSD 쪽이 없거나 더 오래됐으면 폴더 쪽으로 덮어씀
        if library_id is None:
            library_id = uuid.uuid4().hex     # 예전 버전에서 만든 DB: ID 새로 부여
            work = libraries_dir() / f"{library_id}.db"
        if work_ident is None or work_ident.revision < folder_ident.revision:
            copy_db(folder_db, work)
    elif work_ident is not None:
        pass                                   # 폴더엔 없지만 SSD에 있음 (카드, 사본 삭제 등)
    elif create:
        library_id = library_id or uuid.uuid4().hex
        work = libraries_dir() / f"{library_id}.db"
    else:
        raise LookupError(f"아직 scan 하지 않은 폴더예요: {root}")

    index.set(root, library_id)
    return work, library_id


# ---------- 시작 화면용: 아무것도 만들거나 바꾸지 않고 상태만 읽기 ----------

@dataclass
class FolderSummary:
    has_db: bool = False
    total: int = 0                 # DB에 등록된 사진 수
    pick: int = 0
    reject: int = 0
    undecided: int = 0
    rated: int = 0
    tags: int = 0                  # 태그 종류 수
    groups: int = 0
    gap: float | None = None
    gap_auto: bool = True          # 연사 간격을 자동으로 정하는지
    cached: int = 0                # 원본 크기 프록시가 있는 사진 수
    organized: bool = False        # JPEG/RAW 하위 폴더로 정리됐는지
    bytes_total: int = 0           # 사진 파일 전체 크기
    bytes_freed: int = 0           # 지금 상태로 마무리하면 지워질 크기 (Fail 전부 + 미정의 RAW)

    @property
    def survival(self) -> float | None:
        """생존률: 고른 사진 중 Pass 비율 (아직 아무것도 안 골랐으면 None)."""
        done = self.pick + self.reject
        return self.pick / done if done else None


def _newest_db(root: Path) -> Path | None:
    """폴더 사본과 SSD 사본 중 더 최신인 DB 파일 (읽기 전용으로 보기만)."""
    folder_db = folder_db_path(root)
    folder_ident = read_identity(folder_db) if folder_db.exists() else None
    library_id = (folder_ident and folder_ident.library_id) or _Index().get(root)
    work = libraries_dir() / f"{library_id}.db" if library_id else None
    work_ident = read_identity(work) if work and work.exists() else None
    if folder_ident and (work_ident is None or folder_ident.revision >= work_ident.revision):
        return folder_db
    return work if work_ident else None


def folder_summary(root: Path, proxy_root: Path | None = None) -> FolderSummary:
    from core.proxy import FULL, uid_from, uid_path   # 순환 import 피하기
    s = FolderSummary(organized=(root / "RAW").is_dir() or (root / "JPEG").is_dir())
    db = _newest_db(root)
    if db is None:
        return s
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT stem, taken_at, meta_json, state, rating, burst_no, nef_rel, jpeg_rel "
                               "FROM photos").fetchall()
            s.tags = con.execute("SELECT COUNT(DISTINCT tag_id) FROM photo_tags").fetchone()[0]
            gap = con.execute("SELECT value FROM settings WHERE key = 'gap'").fetchone()
            mode = con.execute("SELECT value FROM settings WHERE key = 'gap_mode'").fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return s
    s.has_db = True
    s.total = len(rows)
    s.gap = float(gap[0]) if gap else None
    s.gap_auto = (mode[0] if mode else "auto") == "auto"
    s.groups = len({r[5] for r in rows})
    def size(rel):
        try:
            return (root / rel).stat().st_size if rel else 0
        except OSError:
            return 0

    for stem, taken, meta_json, state, rating, _, nef_rel, jpeg_rel in rows:
        nef, jpg = size(nef_rel), size(jpeg_rel)
        s.bytes_total += nef + jpg
        s.bytes_freed += nef + jpg if state == "reject" else nef if state == "undecided" else 0
        s.pick += state == "pick"
        s.reject += state == "reject"
        s.undecided += state == "undecided"
        s.rated += bool(rating)
        if proxy_root is not None:
            meta = json.loads(meta_json) if meta_json else {}
            if uid_path(proxy_root, uid_from(meta, stem, taken), FULL).exists():
                s.cached += 1
    return s


def folder_cover(root: Path, store) -> Path | None:
    """폴더 대표 사진(작은 미리보기 JPEG 경로). 아무것도 만들거나 바꾸지 않는 DB 읽기 + 캐시 사용.

    고르는 순서: 별점 높은 Pass → 먼저 찍은 Pass → (Pass가 없으면) 첫 장.
    SSD 캐시에 없으면 NEF에서 바로 만든다 (하드가 빠져 있으면 None).
    """
    from core.models import Photo                     # 순환 import 피하기
    from core.proxy import FULL, SMALL
    db = _newest_db(root)
    if db is None:
        return None
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            row = con.execute(
                """SELECT stem, nef_rel, jpeg_rel, taken_at, meta_json FROM photos
                   ORDER BY state = 'pick' DESC, rating DESC, taken_at IS NULL, taken_at, stem
                   LIMIT 1""").fetchone()
        finally:
            con.close()
    except sqlite3.Error:
        return None
    if row is None:
        return None
    stem, nef_rel, jpeg_rel, taken, meta_json = row
    p = Photo(stem=stem, nef=root / nef_rel if nef_rel else None, jpeg=root / jpeg_rel if jpeg_rel else None,
              meta=json.loads(meta_json) if meta_json else {},
              taken_at=datetime.fromisoformat(taken) if taken else None)
    for kind in (SMALL, FULL):
        path = store.get(p, kind)
        if path:
            return path
    try:
        made = store.build(p, SMALL)
    except OSError:
        made = None
    if made:
        return made
    return p.jpeg if p.jpeg and p.jpeg.exists() else None
