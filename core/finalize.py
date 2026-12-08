"""셀렉 마무리 — 용량 정리.

    ✓ Pass : RAW 보관 (JPEG도 보관, 옵션으로 JPEG 삭제)
    ✗ Fail : RAW·JPEG 삭제
    · 미정 : JPEG만 보관, RAW 삭제
             JPEG가 없으면 NEF 안의 JPEG를 먼저 꺼내 저장하고, 저장된 걸 확인한 뒤에만 RAW 삭제

- 삭제 = 휴지통으로 이동 (macOS 휴지통 → 비우기 전까지 되살릴 수 있음)
- 끝나면 남은 파일을 RAW/Pass, JPEG/Pass, JPEG/ 로 정리하고 DB도 맞춰 둔다
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from core.extract import extract_jpegs
from core.library import Library
from core.models import PICK, REJECT, UNDECIDED, Photo
from core.organize import apply_moves, plan_moves


def move_to_trash(path: Path) -> None:
    try:
        from send2trash import send2trash
    except ImportError as e:
        raise RuntimeError("Send2Trash 가 설치돼 있지 않아요. ./install.sh 를 다시 실행해 주세요.") from e
    send2trash(str(path))


@dataclass
class FinalizePlan:
    trash: list[Path] = field(default_factory=list)          # 휴지통으로 보낼 파일
    extract_first: list[Photo] = field(default_factory=list)  # RAW 지우기 전에 JPEG를 꺼낼 사진
    rejected: list[Photo] = field(default_factory=list)       # DB에서도 지울 사진 (Fail)
    keep_raw: int = 0
    keep_jpeg_only: int = 0
    trash_bytes: int = 0

    def summary(self) -> dict[str, int]:
        return {"pass": self.keep_raw, "fail": len(self.rejected), "undecided": self.keep_jpeg_only,
                "extract": len(self.extract_first), "files": len(self.trash), "bytes": self.trash_bytes}


def _size(path: Path | None) -> int:
    try:
        return path.stat().st_size if path else 0
    except OSError:
        return 0


def plan_finalize(lib: Library, delete_pass_jpeg: bool = False) -> FinalizePlan:
    plan = FinalizePlan()
    for p in lib.photos():
        if p.state == PICK:
            plan.keep_raw += 1
            if delete_pass_jpeg and p.nef and p.jpeg:
                plan.trash.append(p.jpeg)
        elif p.state == REJECT:
            plan.rejected.append(p)
            plan.trash += [f for f in (p.nef, p.jpeg) if f]
        elif p.state == UNDECIDED and p.nef:
            plan.keep_jpeg_only += 1
            if p.jpeg is None:
                plan.extract_first.append(p)
            plan.trash.append(p.nef)
    plan.trash = [f for f in plan.trash if f.exists()]
    plan.trash_bytes = sum(_size(f) for f in plan.trash)
    return plan


def apply_finalize(lib: Library, plan: FinalizePlan, trash=move_to_trash,
                   progress=None, cancelled=lambda: False) -> tuple[int, list[str]]:
    """실행. (휴지통으로 보낸 파일 수, 문제 목록)."""
    problems: list[str] = []

    # 1) 미정인데 JPEG가 없는 사진: JPEG부터 만들고, 못 만든 사진의 RAW는 지우지 않는다
    if plan.extract_first:
        made, failed = extract_jpegs(lib, plan.extract_first)
        made_set = {str(m) for m in made}
        for p in plan.extract_first:
            if p.nef and not any(Path(m).stem == p.nef.stem for m in made_set):
                problems.append(f"{p.stem}: JPEG를 꺼내지 못해서 RAW를 남겨 둠")
                if p.nef in plan.trash:
                    plan.trash.remove(p.nef)

    # 2) 휴지통으로
    moved = 0
    for i, f in enumerate(plan.trash, 1):
        if cancelled():
            problems.append("사용자가 취소함")
            break
        try:
            trash(f)
            moved += 1
        except (OSError, RuntimeError) as e:
            problems.append(f"{f.name}: {e}")
            if isinstance(e, RuntimeError):
                break
        if progress:
            progress(i, len(plan.trash))

    # 3) DB 정리: Fail 중 파일이 모두 사라진 사진은 기록에서도 지움, 나머지는 다시 스캔해서 경로 갱신
    gone = [p.base for p in plan.rejected if not any(f and f.exists() for f in (p.nef, p.jpeg))]
    lib.db.delete_photos(gone)
    lib.db.commit()
    lib.scan()

    # 4) 남은 파일을 RAW/Pass, JPEG/Pass, JPEG/ 로
    apply_moves(lib, plan_moves(lib))
    lib.sync()
    return moved, problems
