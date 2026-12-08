"""SQLite 저장소 — 사진 폴더마다 하나씩 (폴더/proofsheet.db).

SQL은 전부 이 파일 안에만 둔다. 다른 코드는 Photo 객체만 주고받는다.

파일 경로는 폴더 기준 '상대경로'로 저장한다 (예: 'RAW/Pass/DSC_0012.NEF').
그래서 폴더를 외장하드나 원드라이브로 통째로 옮겨도 그대로 동작한다.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Iterable

from core.models import STATES, Photo

DB_NAME = "proofsheet.db"
OLD_DB_NAMES = ("burstcull.db",)          # 예전 이름 (BurstCull 시절)


def folder_db(root: Path) -> Path:
    """사진 폴더의 DB 사본 경로. 예전 이름의 파일이 있으면 새 이름으로 바꿔 쓴다."""
    new = root / DB_NAME
    if not new.exists():
        for old_name in OLD_DB_NAMES:
            old = root / old_name
            if old.exists():
                try:
                    old.rename(new)
                except OSError:          # 읽기 전용 카드 등: 예전 파일 그대로 읽기
                    return old
                break
    return new
SCHEMA_VERSION = 2

SCHEMA = """
CREATE TABLE settings (
    key    TEXT PRIMARY KEY,
    value  TEXT
);

CREATE TABLE photos (
    id            INTEGER PRIMARY KEY,
    key           TEXT NOT NULL UNIQUE,  -- 소문자 파일 이름: NEF·JPEG 쌍의 고유 키
    stem          TEXT NOT NULL,
    nef_rel       TEXT,                  -- 폴더 기준 상대경로
    jpeg_rel      TEXT,
    file_size     INTEGER,               -- 대표 파일 크기/수정시각: 바뀌었는지 감지용
    file_mtime    REAL,
    taken_at      TEXT,                  -- ISO 형식, 정렬 가능
    shutter_count INTEGER,
    meta_json     TEXT,
    burst_no      INTEGER,
    state         TEXT NOT NULL DEFAULT 'undecided'
                  CHECK (state IN ('undecided', 'pick', 'reject')),
    updated_at    TEXT
);

CREATE TABLE tags (
    id    INTEGER PRIMARY KEY,
    name  TEXT NOT NULL UNIQUE
);

CREATE TABLE photo_tags (
    photo_id  INTEGER NOT NULL REFERENCES photos(id) ON DELETE CASCADE,
    tag_id    INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (photo_id, tag_id)
);
"""

ORDER = "ORDER BY burst_no IS NULL, burst_no, taken_at IS NULL, taken_at, shutter_count, stem"


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Database:
    """path: DB 파일 위치,  root: 사진 폴더 (상대경로 계산 기준)."""

    def __init__(self, path: Path, root: Path):
        self.root = root
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row          # 결과를 row["컬럼명"] 으로 접근
        self.conn.execute("PRAGMA foreign_keys = ON")
        self._migrate()
        self.dirty = False                           # 사진 폴더 쪽 사본에 아직 반영 안 된 변경
        self._seen_changes = self.conn.total_changes

    def _migrate(self) -> None:
        version = self.conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 1:
            self.conn.executescript(SCHEMA)
        if version < 2:     # v2: 별점 추가
            self.conn.execute("ALTER TABLE photos ADD COLUMN rating INTEGER NOT NULL DEFAULT 0")
        if version < SCHEMA_VERSION:
            self.conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            self.conn.commit()
        # 나중에 스키마가 바뀌면 여기에 'if version < 3: ALTER TABLE ...' 을 추가

    def commit(self) -> None:
        """저장. 실제로 바뀐 게 있으면 수정 번호(revision)를 1 올린다."""
        if self.conn.total_changes != self._seen_changes:
            rev = int(self.get_setting("revision", 0)) + 1
            self.set_setting("revision", rev)
            self.dirty = True
        self.conn.commit()
        self._seen_changes = self.conn.total_changes

    @property
    def revision(self) -> int:
        return int(self.get_setting("revision", 0))

    def close(self) -> None:
        self.conn.close()

    # ---------- 경로 변환 ----------

    def rel(self, path: Path | None) -> str | None:
        return path.relative_to(self.root).as_posix() if path else None

    def abs(self, rel: str | None) -> Path | None:
        return self.root / rel if rel else None

    # ---------- settings ----------

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else default

    def set_setting(self, key: str, value) -> None:
        self.conn.execute("INSERT INTO settings(key, value) VALUES (?, ?) "
                          "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                          (key, str(value)))

    # ---------- photos ----------

    def signatures(self) -> dict[str, tuple]:
        """key → (nef_rel, jpeg_rel, size, mtime). 파일이 바뀌었는지 비교할 때 사용."""
        rows = self.conn.execute("SELECT key, nef_rel, jpeg_rel, file_size, file_mtime FROM photos")
        return {r["key"]: (r["nef_rel"], r["jpeg_rel"], r["file_size"], r["file_mtime"])
                for r in rows}

    def upsert_photo(self, p: Photo, size: int, mtime: float) -> None:
        """새 사진은 추가, 이미 있으면 파일 정보·EXIF만 갱신 (셀렉 상태와 태그는 유지)."""
        self.conn.execute(
            """INSERT INTO photos(key, stem, nef_rel, jpeg_rel, file_size, file_mtime,
                                  taken_at, shutter_count, meta_json, updated_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET
                   stem = excluded.stem, nef_rel = excluded.nef_rel,
                   jpeg_rel = excluded.jpeg_rel, file_size = excluded.file_size,
                   file_mtime = excluded.file_mtime, taken_at = excluded.taken_at,
                   shutter_count = excluded.shutter_count, meta_json = excluded.meta_json,
                   updated_at = excluded.updated_at""",
            (p.base, p.stem, self.rel(p.nef), self.rel(p.jpeg), size, mtime,
             p.taken_at.isoformat(timespec="microseconds") if p.taken_at else None,
             p.shutter_count, json.dumps(p.meta, ensure_ascii=False), _now()))

    def update_file_info(self, p: Photo, size: int, mtime: float) -> None:
        """우리가 파일에 메타데이터를 쓴 뒤: 바뀐 크기·시각과 미리보기 위치를 반영 (다시 스캔할 필요 없게)."""
        self.conn.execute("UPDATE photos SET file_size = ?, file_mtime = ?, meta_json = ? WHERE id = ?",
                          (size, mtime, json.dumps(p.meta, ensure_ascii=False), p.id))

    def update_paths(self, p: Photo) -> None:
        """파일을 옮긴 뒤 경로만 갱신."""
        self.conn.execute("UPDATE photos SET nef_rel = ?, jpeg_rel = ? WHERE id = ?",
                          (self.rel(p.nef), self.rel(p.jpeg), p.id))

    def delete_photos(self, keys: Iterable[str]) -> None:
        self.conn.executemany("DELETE FROM photos WHERE key = ?", [(k,) for k in keys])

    def all_photos(self) -> list[Photo]:
        return self._to_photos(self.conn.execute(f"SELECT * FROM photos {ORDER}").fetchall())

    def photos_with_tag(self, tag: str) -> list[Photo]:
        rows = self.conn.execute(
            f"""SELECT p.* FROM photos p
                JOIN photo_tags pt ON pt.photo_id = p.id
                JOIN tags t ON t.id = pt.tag_id
                WHERE t.name = ? {ORDER}""",
            (tag,)).fetchall()
        return self._to_photos(rows)

    def set_burst_numbers(self, pairs: Iterable[tuple[int, int]]) -> None:
        """(photo_id, burst_no) 목록을 한 번에 저장."""
        self.conn.executemany("UPDATE photos SET burst_no = ? WHERE id = ?",
                              [(no, pid) for pid, no in pairs])

    def set_state(self, ids: Iterable[int], state: str) -> None:
        if state not in STATES:
            raise ValueError(f"알 수 없는 상태: {state}")
        self.conn.executemany("UPDATE photos SET state = ?, updated_at = ? WHERE id = ?",
                              [(state, _now(), i) for i in ids])

    def set_rating(self, ids: Iterable[int], rating: int) -> None:
        if not 0 <= rating <= 5:
            raise ValueError(f"별점은 0~5: {rating}")
        self.conn.executemany("UPDATE photos SET rating = ?, updated_at = ? WHERE id = ?",
                              [(rating, _now(), i) for i in ids])

    def all_tag_names(self) -> list[str]:
        return [r[0] for r in self.conn.execute("SELECT name FROM tags ORDER BY name")]

    # ---------- tags ----------

    def _tag_id(self, name: str) -> int:
        self.conn.execute("INSERT OR IGNORE INTO tags(name) VALUES (?)", (name,))
        return self.conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()[0]

    def add_tag(self, ids: Iterable[int], name: str) -> None:
        tid = self._tag_id(name)
        self.conn.executemany("INSERT OR IGNORE INTO photo_tags(photo_id, tag_id) VALUES (?, ?)",
                              [(i, tid) for i in ids])

    def remove_tag(self, ids: Iterable[int], name: str) -> None:
        row = self.conn.execute("SELECT id FROM tags WHERE name = ?", (name,)).fetchone()
        if row:
            self.conn.executemany("DELETE FROM photo_tags WHERE photo_id = ? AND tag_id = ?",
                                  [(i, row[0]) for i in ids])

    def tag_counts(self) -> list[tuple[str, int]]:
        rows = self.conn.execute(
            """SELECT t.name, COUNT(pt.photo_id) AS n FROM tags t
               JOIN photo_tags pt ON pt.tag_id = t.id
               GROUP BY t.id ORDER BY n DESC, t.name""")
        return [(r["name"], r["n"]) for r in rows]

    # ---------- 변환 ----------

    def _to_photos(self, rows: list[sqlite3.Row]) -> list[Photo]:
        photos = [Photo(
            stem=r["stem"],
            nef=self.abs(r["nef_rel"]),
            jpeg=self.abs(r["jpeg_rel"]),
            taken_at=datetime.fromisoformat(r["taken_at"]) if r["taken_at"] else None,
            shutter_count=r["shutter_count"],
            meta=json.loads(r["meta_json"]) if r["meta_json"] else {},
            id=r["id"], burst_no=r["burst_no"], state=r["state"], rating=r["rating"],
        ) for r in rows]

        # 태그는 한 번의 쿼리로 모아서 붙인다 (사진마다 쿼리하면 느림)
        by_id = {p.id: p for p in photos}
        if by_id:
            for r in self.conn.execute("""SELECT pt.photo_id, t.name FROM photo_tags pt
                                          JOIN tags t ON t.id = pt.tag_id"""):
                if r[0] in by_id:
                    by_id[r[0]].tags.add(r[1])
        return photos
