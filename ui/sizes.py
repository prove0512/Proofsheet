"""폴더 용량 (하위 폴더 포함) — 백그라운드에서 재고 기억해 둔다.

외장 하드의 큰 폴더는 재는 데 시간이 걸리므로 화면은 먼저 그리고, 다 재면 ready 신호로 다시 그린다.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal


def folder_size(path: str) -> int:
    total = 0
    stack = [path]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(d) as it:
                for e in it:
                    if e.name.startswith("."):
                        continue
                    try:
                        if e.is_dir(follow_symlinks=False):
                            stack.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            total += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    return total


def human(n: int) -> str:
    for unit, div in (("TB", 1e12), ("GB", 1e9), ("MB", 1e6), ("KB", 1e3)):
        if n >= div:
            v = n / div
            return f"{v:.1f} {unit}" if v < 100 else f"{v:.0f} {unit}"
    return f"{n} B"


class _Job(QRunnable):
    def __init__(self, path: str, done):
        super().__init__()
        self.path, self.done = path, done

    def run(self) -> None:
        self.done.emit(self.path, folder_size(self.path))


class SizeCache(QObject):
    ready = Signal(str, object)          # 경로, 바이트 (int는 32비트로 잘릴 수 있어 object)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._sizes: dict[str, int] = {}
        self._pending: set[str] = set()
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(2)             # 하드디스크를 너무 두드리지 않게
        self.ready.connect(self._store)

    def get(self, path: str) -> int | None:
        """알면 크기, 모르면 None (그리고 재기 시작)."""
        if path in self._sizes:
            return self._sizes[path]
        if path not in self._pending:
            self._pending.add(path)
            self._pool.start(_Job(path, self.ready))
        return None

    def forget(self, path: str) -> None:
        """이 폴더와 위쪽 폴더들의 크기를 다시 재게 (파일을 지우거나 옮긴 뒤)."""
        if not path:                                  # 어디가 바뀌었는지 모르면 전부
            self._sizes.clear()
            return
        for p in list(self._sizes):
            if path == p or path.startswith(p.rstrip("/\\") + os.sep) or p.startswith(path + os.sep):
                self._sizes.pop(p, None)

    def _store(self, path: str, size) -> None:
        self._pending.discard(path)
        self._sizes[path] = int(size)

    def shutdown(self) -> None:
        self._pool.clear()
        self._pool.waitForDone(2000)
