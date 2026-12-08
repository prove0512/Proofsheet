"""별점·태그를 사진 파일에 쓰는 일꾼 (백그라운드).

바뀐 사진은 1.5초 동안 더 바뀌지 않으면 쓴다 (별점을 여러 번 바꿔도 파일은 한 번만 고쳐 씀).
쓰기 결과는 메인 스레드에서 DB에 반영한다 (SQLite 연결은 메인 스레드 것이라서).
"""
from __future__ import annotations

import queue
import threading

from PySide6.QtCore import QObject, QThread, QTimer, Signal

from core.metawrite import write_meta_batch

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
            batch = self.q.get()
            if batch is None:
                return
            results = write_meta_batch([job[1:] for job in batch])
            with self.lock:
                self.results += [(job[0], r) for job, r in zip(batch, results)]
            self.notify.emit()


class MetaWriter(QObject):
    result_ready = Signal()
    failed = Signal(str)
    written = Signal(int)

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
        if self._pending:                     # 지금 값을 찍어서 넘김 (스레드에서 객체를 읽지 않게)
            self._thread.q.put([(p, p.rating, sorted(p.tags), p.nef, p.jpeg) for p in self._pending.values()])
        self._pending.clear()

    def write_all(self, photos) -> None:
        """예전에 셀렉한 폴더: 별점·태그가 있는 사진을 한꺼번에 파일에 쓰기."""
        for p in photos:
            self._pending[id(p)] = p
        self._flush()

    def _apply(self) -> None:
        with self._thread.lock:
            results, self._thread.results = self._thread.results, []
        done = 0
        for p, r in results:
            if r.ok:
                done += 1
                self.lib.meta_written(p, r.size, r.mtime, r.preview)
            elif not self._warned:
                self._warned = True
                self.failed.emit(r.error)
        if done:
            self.written.emit(done)

    def close(self) -> None:
        """남은 것을 다 쓰고 끝낸다 (창 닫을 때)."""
        self._timer.stop()
        self._flush()
        self._thread.q.put(None)
        self._thread.wait()
        self._apply()
