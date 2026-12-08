"""별점·태그를 사진 파일에 쓰는 일꾼 (백그라운드).

바뀐 사진은 1.5초 동안 더 바뀌지 않으면 쓴다 (별점을 여러 번 바꿔도 파일은 한 번만 고쳐 씀).
쓰기 결과는 메인 스레드에서 DB에 반영한다 (SQLite 연결은 메인 스레드 것이라서).
"""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from core.metawrite import write_meta

DELAY_MS = 1500


class _Thread(QThread):
    def __init__(self, owner):
        super().__init__(owner)
        self.q: queue.Queue = queue.Queue()
        self.results: list = []
        self.lock = threading.Lock()
        self.notify = owner.result_ready

    def run(self) -> None:
        while True:
            job = self.q.get()
            if job is None:
                return
            p, rating, tags, nef, jpeg = job
            r = write_meta(rating, tags, nef, jpeg)
            with self.lock:
                self.results.append((p, r))
            self.notify.emit()


class MetaWriter(QObject):
    result_ready = Signal()
    failed = Signal(str)

    def __init__(self, lib, parent=None):
        super().__init__(parent)
        self.lib = lib
        self.enabled = True
        self._pending: dict[int, object] = {}
        self._timer = QTimer(self, singleShot=True, interval=DELAY_MS, timeout=self._flush)
        self._thread = _Thread(self)
        self.result_ready.connect(self._apply)
        self._thread.start()
        self._warned = False

    def changed(self, photos) -> None:
        if not self.enabled:
            return
        for p in photos:
            self._pending[id(p)] = p
        self._timer.start()

    def _flush(self) -> None:
        for p in self._pending.values():      # 지금 값을 찍어서 넘김 (스레드에서 객체를 읽지 않게)
            self._thread.q.put((p, p.rating, sorted(p.tags), p.nef, p.jpeg))
        self._pending.clear()

    def _apply(self) -> None:
        with self._thread.lock:
            results, self._thread.results = self._thread.results, []
        for p, r in results:
            if r.ok:
                self.lib.meta_written(p, r.size, r.mtime, r.preview)
            elif not self._warned:
                self._warned = True
                self.failed.emit(r.error)

    def close(self) -> None:
        """남은 것을 다 쓰고 끝낸다 (창 닫을 때)."""
        self._timer.stop()
        self._flush()
        self._thread.q.put(None)
        self._thread.wait()
        self._apply()
