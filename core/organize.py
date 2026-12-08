"""셀렉 결과대로 파일을 폴더 안에서 정리한다.

    사진폴더/
    ├── proofsheet.db
    ├── JPEG/          ← 미정
    │   ├── Pass/      ← 픽
    │   └── Fail/      ← 제외
    └── RAW/
        ├── Pass/
        └── Fail/

- 같은 폴더 안에서 '이동'만 한다 (복사 없음, 같은 디스크라 순식간).
- 상태를 바꾸고 다시 organize 하면 그에 맞게 다시 옮긴다.
- flatten=True 면 전부 폴더 바로 아래로 되돌린다 (원래 상태로 복구).
- 옮길 자리에 이미 같은 이름 파일이 있으면 덮어쓰지 않고 건너뛴다.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from core.library import Library
from core.models import PICK, REJECT, UNDECIDED, Photo

# (파일 종류, 셀렉 상태) → 들어갈 하위 폴더.  구조를 바꾸려면 여기만 고치면 된다.
LAYOUT = {
    ("nef", PICK): "RAW/Pass",   ("nef", REJECT): "RAW/Fail",   ("nef", UNDECIDED): "RAW",
    ("jpeg", PICK): "JPEG/Pass", ("jpeg", REJECT): "JPEG/Fail", ("jpeg", UNDECIDED): "JPEG",
}


@dataclass
class Move:
    photo: Photo
    slot: str           # 'nef' 또는 'jpeg'
    src: Path
    dst: Path


def plan_moves(lib: Library, flatten: bool = False) -> list[Move]:
    moves = []
    for p in lib.photos():
        for slot in ("nef", "jpeg"):
            src: Path | None = getattr(p, slot)
            if src is None:
                continue
            folder = lib.root if flatten else lib.root / LAYOUT[(slot, p.state)]
            dst = folder / src.name
            if src != dst:
                moves.append(Move(p, slot, src, dst))
    return moves


def apply_moves(lib: Library, moves: list[Move]) -> tuple[list[Move], list[Move]]:
    """실제로 옮긴다. (옮긴 것, 건너뛴 것)을 돌려준다."""
    done, skipped = [], []
    try:
        for m in moves:
            if not m.src.exists() or m.dst.exists():
                skipped.append(m)
                continue
            m.dst.parent.mkdir(parents=True, exist_ok=True)
            m.src.rename(m.dst)
            setattr(m.photo, m.slot, m.dst)
            lib.db.update_paths(m.photo)
            done.append(m)
    finally:
        lib.db.commit()          # 도중에 멈춰도 옮긴 데까지는 DB에 반영
        _remove_empty_dirs(lib.root)
    return done, skipped


def _remove_empty_dirs(root: Path) -> None:
    for sub in ("RAW/Pass", "RAW/Fail", "JPEG/Pass", "JPEG/Fail", "RAW", "JPEG"):
        d = root / sub
        if not d.is_dir():
            continue
        try:
            # macOS가 만드는 .DS_Store 하나만 남아 있으면 빈 폴더로 본다
            if [x.name for x in d.iterdir()] == [".DS_Store"]:
                (d / ".DS_Store").unlink()
            d.rmdir()
        except OSError:
            pass                 # 비어 있지 않으면 그대로 둔다
