"""사진 불러오기 — 백그라운드 스레드에서 디코딩하고, 최근 것은 메모리에 보관.

6048x4024 JPEG를 원본 그대로 메모리에 올리면 한 장에 약 100MB라서
- 화면용(display): 긴 변 2560px 정도로 줄여서 디코딩 (libjpeg 축소 디코딩이라 빠름)
- 확대용(full)   : 100% 볼 때만 원본 크기로
- 썸네일(thumb)  : 필름스트립용 작은 크기
세 가지로 나눠 캐시한다. EXIF 회전 정보는 자동 적용.
"""
from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from PySide6.QtCore import QObject, QRunnable, QSize, QThreadPool, Signal
from PySide6.QtGui import QImage, QImageReader

EDGES = {"display": 2560, "grid": 960, "thumb": 220, "full": None}    # 긴 변 최대 픽셀
LIMITS = {"display": 10, "grid": 60, "thumb": 5000, "full": 2}        # 메모리에 둘 장수


def load_image(path: Path, max_edge: int | None) -> QImage:
    """사진을 읽는다. 줄여 읽었으면 그 비율을 img.text('scale') 에 기록."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)          # EXIF 회전 적용
    f = 1.0
    if max_edge:
        size = reader.size()               # 회전 전 원본 크기
        longest = max(size.width(), size.height())
        if longest > max_edge:
            f = max_edge / longest
            reader.setScaledSize(QSize(round(size.width() * f), round(size.height() * f)))
    img = reader.read()
    img.setText("scale", f"{f:.6f}")
    return img


class _Signals(QObject):
    done = Signal(str, str, QImage)      # (종류, 경로, 이미지)


class _Job(QRunnable):
    def __init__(self, kind: str, path: Path, signals: _Signals):
        super().__init__()
        self.kind, self.path, self.signals = kind, path, signals

    def run(self) -> None:
        img = load_image(self.path, EDGES[self.kind])
        self.signals.done.emit(self.kind, str(self.path), img)


class ImageCache(QObject):
    """get()으로 있으면 바로 받고, 없으면 request()로 요청 → loaded 시그널로 도착."""

    loaded = Signal(str, str)            # (종류, 경로)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cache: dict[str, OrderedDict[str, QImage]] = {k: OrderedDict() for k in LIMITS}
        self._pending: set[tuple[str, str]] = set()
        self._signals = _Signals()
        self._signals.done.connect(self._on_done)
        self.pool = QThreadPool()
        self.pool.setMaxThreadCount(4)
        # 썸네일은 따로: 화면용 디코딩이 썸네일 수백 장 뒤에 줄 서지 않도록
        self.thumb_pool = QThreadPool()
        self.thumb_pool.setMaxThreadCount(2)

    def get(self, kind: str, path: Path | None) -> QImage | None:
        if path is None:
            return None
        cache = self._cache[kind]
        img = cache.get(str(path))
        if img is not None:
            cache.move_to_end(str(path))     # 최근에 쓴 것으로 표시
        return img

    def request(self, kind: str, path: Path | None, priority: int = 0) -> None:
        if path is None or str(path) in self._cache[kind] or (kind, str(path)) in self._pending:
            return
        self._pending.add((kind, str(path)))
        pool = self.thumb_pool if kind == "thumb" else self.pool
        pool.start(_Job(kind, path, self._signals), priority)

    def _on_done(self, kind: str, path: str, img: QImage) -> None:
        self._pending.discard((kind, path))
        if img.isNull():
            return                           # 못 읽음(하드 빠짐 등) → 캐시하지 않고 다음에 재시도
        cache = self._cache[kind]
        cache[path] = img
        while len(cache) > LIMITS[kind]:
            cache.popitem(last=False)        # 가장 오래 안 쓴 것부터 버림
        self.loaded.emit(kind, path)

    def wait(self) -> None:
        """테스트용: 진행 중인 디코딩이 끝날 때까지 대기."""
        self.pool.waitForDone()
        self.thumb_pool.waitForDone()
