"""백그라운드 프록시 캐싱 — 셀렉하는 동안 뒤에서 SSD 캐시를 채운다.

하드디스크는 여러 곳을 동시에 읽으면 오히려 느려지므로 한 번에 한 장씩, 순서를 정해서:
  1) 지금 보는 사진과 바로 다음 몇 장의 원본 크기 프록시
  2) 모든 사진의 작은 미리보기 (필름스트립이 빨리 채워지도록)
  3) 나머지 원본 크기 프록시 — 지금 위치부터 앞으로
사용자가 이동하면 set_focus()로 우선순위가 바뀐다.
"""
from __future__ import annotations

import threading

from PySide6.QtCore import QThread, Signal

from core.proxy import FULL, SMALL, ProxyStore

LOOKAHEAD = 4          # 지금 위치에서 먼저 만들 장수
EVICT_EVERY = 100      # 이만큼 만들 때마다 용량 확인


class ProxyWorker(QThread):
    ready = Signal(int, str)        # (사진 번호, 종류) 하나 완성
    progress = Signal(int, int)     # (원본 크기 프록시 완료 수, 전체)

    def __init__(self, store: ProxyStore, photos: list, parent=None):
        super().__init__(parent)
        self.store = store
        self.photos = list(photos)
        self._focus = 0
        self._stop = False
        self._wake = threading.Event()
        self.done = {SMALL: set(), FULL: set()}
        self.failed = {SMALL: set(), FULL: set()}

    def set_focus(self, pos: int) -> None:
        self._focus = pos
        self._wake.set()

    def stop(self) -> None:
        self._stop = True
        self._wake.set()
        self.wait()

    @property
    def full_done(self) -> int:
        return len(self.done[FULL])

    def _todo(self, i: int, kind: str) -> bool:
        return i not in self.done[kind] and i not in self.failed[kind]

    def _next(self) -> tuple[int, str] | None:
        n = len(self.photos)
        f = self._focus
        for i in range(f, min(f + LOOKAHEAD, n)):
            if self._todo(i, FULL):
                return i, FULL
        for i in range(n):
            if self._todo(i, SMALL):
                return i, SMALL
        for k in range(n):                       # 지금 위치부터 앞으로, 끝나면 처음부터
            i = (f + k) % n
            if self._todo(i, FULL):
                return i, FULL
        return None

    def run(self) -> None:
        # 이미 캐시에 있는 것 표시
        for i, p in enumerate(self.photos):
            for kind in (SMALL, FULL):
                if self.store.get(p, kind) is not None:
                    self.done[kind].add(i)
        self.progress.emit(self.full_done, len(self.photos))

        built = 0
        while not self._stop:
            job = self._next()
            if job is None:
                break
            i, kind = job
            try:
                ok = self.store.build(self.photos[i], kind) is not None
            except OSError:
                ok = False                       # 하드가 빠졌거나 읽기 오류 → 이번엔 건너뜀
            (self.done if ok else self.failed)[kind].add(i)
            if ok:
                self.ready.emit(i, kind)
                built += 1
            if kind == FULL:
                self.progress.emit(self.full_done, len(self.photos))
            if built and built % EVICT_EVERY == 0:
                self._evict()
        self._evict()

    def _evict(self) -> None:
        keep = {self.store.path(p, k) for p in self.photos for k in (SMALL, FULL)}
        try:
            self.store.evict(keep=keep)
        except OSError:
            pass
