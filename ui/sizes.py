"""폴더 용량 (하위 폴더 포함) — 백그라운드에서 재고 기억해 둔다.

컴퓨터 전체를 뒤지지 않도록:
- 시스템·앱 폴더(Library, Applications, AppData …)와 앱 묶음(.app, .photoslibrary …)은 들어가지 않는다.
- 한 폴더에 쓰는 시간·파일 수에 한도가 있다. 넘으면 '그 이상'(≥)으로 표시하고 멈춘다.
- '셀렉 완료'로 표시한 폴더는 따로 센다 → 남은(셀렉할) 용량만 색으로 보여 주기 위해.
"""
from __future__ import annotations

import os
import time
from dataclasses import dataclass

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

SKIP_NAMES = {"Library", "Applications", "System", "Volumes", "private", "AppData", "Program Files",
              "Program Files (x86)", "Windows", "$RECYCLE.BIN", "System Volume Information", "node_modules",
              ".Trash", "Caches"}
SKIP_SUFFIXES = (".app", ".photoslibrary", ".bundle", ".framework", ".lrdata", ".cocatalog")
MAX_ENTRIES = 150_000
MAX_SECONDS = 4.0


@dataclass
class Size:
    total: int          # 전체
    pending: int        # 셀렉 완료 표시가 안 된 부분
    complete: bool      # 한도에 안 걸리고 끝까지 셌는지


_STOP = False           # 앱을 닫을 때 True → 재던 폴더를 바로 멈춤


def folder_size(path: str, done: frozenset[str] = frozenset()) -> Size:
    total = pending = 0
    entries = 0
    deadline = time.monotonic() + MAX_SECONDS
    stack = [(path, path in done)]
    while stack:
        d, is_done = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    entries += 1
                    if _STOP:
                        return Size(total, pending, False)
                    if entries > MAX_ENTRIES or (entries % 2000 == 0 and time.monotonic() > deadline):
                        return Size(total, pending, False)
                    name = e.name
                    if name.startswith(".") or name in SKIP_NAMES or name.endswith(SKIP_SUFFIXES):
                        continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append((e.path, is_done or e.path in done))
                        elif e.is_file(follow_symlinks=False):
                            n = e.stat(follow_symlinks=False).st_size
                            total += n
                            if not is_done:
                                pending += n
                    except OSError:
                        pass
        except OSError:
            pass
    return Size(total, pending, True)


def human(n: int) -> str:
    for unit, div in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if n >= div:
            v = n / div
            return f"{v:.1f} {unit}" if v < 100 else f"{v:.0f} {unit}"
    return f"{n} B"


def human_size(s: Size) -> str:
    return ("" if s.complete else "≥ ") + human(s.total)


class _Job(QRunnable):
    def __init__(self, path: str, done: frozenset[str], signal):
        super().__init__()
        self.path, self.done, self.signal = path, done, signal

    def run(self) -> None:
        self.signal.emit(self.path, folder_size(self.path, self.done))


class SizeCache(QObject):
    ready = Signal(str, object)          # 경로, Size

    def __init__(self, done_paths, parent=None):
        super().__init__(parent)
        self._done = done_paths            # 함수: 지금 '셀렉 완료' 폴더 목록
        self._sizes: dict[str, Size] = {}
        self._pending: set[str] = set()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)             # 하드디스크를 너무 두드리지 않게
        self.ready.connect(self._store)

    @staticmethod
    def skipped(path: str) -> bool:
        """시스템·앱 폴더라 재지 않는 곳."""
        name = os.path.basename(path.rstrip("/\\"))
        return name in SKIP_NAMES or name.endswith(SKIP_SUFFIXES)

    def get(self, path: str) -> Size | None:
        """알면 크기, 모르면 None (그리고 재기 시작)."""
        if path in self._sizes:
            return self._sizes[path]
        if self.skipped(path):
            return None                             # 시스템 폴더는 재지 않음
        if path not in self._pending:
            self._pending.add(path)
            self._pool.start(_Job(path, frozenset(self._done()), self.ready))
        return None

    def forget(self, path: str) -> None:
        """이 폴더와 위·아래 폴더들의 크기를 다시 재게 (파일을 지우거나 옮기거나, 완료 표시를 바꾼 뒤)."""
        if not path:                                  # 어디가 바뀌었는지 모르면 전부
            self._sizes.clear()
            return
        for p in list(self._sizes):
            if path == p or path.startswith(p.rstrip("/\\") + os.sep) or p.startswith(path + os.sep):
                self._sizes.pop(p, None)

    def _store(self, path: str, size) -> None:
        self._pending.discard(path)
        self._sizes[path] = size

    def shutdown(self) -> None:
        global _STOP
        _STOP = True                                # 재던 것도 즉시 멈추게
        self._pool.clear()
        self._pool.waitForDone(2000)
