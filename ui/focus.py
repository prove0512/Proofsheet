"""선명도 계산 일꾼 (백그라운드 스레드).

연사 그룹을 보기 시작하면 그 그룹 사진들의 AF 영역 조각만 원본 크기 JPEG에서 잘라 읽어
선명도를 잰다. 결과는 사진 번호와 함께 done 신호로 보낸다.
"""
from __future__ import annotations

import queue

import numpy as np
from PySide6.QtCore import QRect, QSize, QThread, Signal
from PySide6.QtGui import QImage, QImageReader

from core.focus import point_box, sharpness, subject_sharpness


def _gray(img: QImage) -> np.ndarray:
    img = img.convertToFormat(QImage.Format_Grayscale8)
    bpl = img.bytesPerLine()
    a = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * img.height()).reshape(img.height(), bpl)
    return a[:, : img.width()].copy()


def measure(path: str, meta: dict) -> tuple[float, float] | None:
    """(피사체 선명도, 흔들림 의심도)."""
    reader = QImageReader(path)
    reader.setAutoTransform(False)                 # AF 좌표는 회전 전 기준
    size = reader.size()
    if not size.isValid():
        return None
    W, H = size.width(), size.height()
    box = point_box(meta, W, H)
    if box is not None:                            # AF 점 주변만, 원본 해상도로
        reader.setClipRect(QRect(*box))
        tile, top = 24, 0.10
    else:                                          # 사진 전체에서 가장 선명한 곳 찾기 (절반 해상도)
        reader.setScaledSize(QSize(W // 2, H // 2))
        tile, top = 32, 0.03
    img = reader.read()
    if img.isNull():
        return None
    g = _gray(img)
    return subject_sharpness(g, tile=tile, top=top), sharpness(g)[1]


class FocusWorker(QThread):
    done = Signal(int, float, float)        # 사진 번호, 선명도, 흔들림 의심도

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q: queue.PriorityQueue = queue.PriorityQueue()
        self._seq = 0
        self._stop = False

    def add(self, index: int, path: str, meta: dict, urgent: bool = True) -> None:
        """urgent: 지금 보는 그룹 (먼저). 아니면 폴더 기준값용으로 남는 시간에."""
        self._seq += 1
        self._q.put((0 if urgent else 1, self._seq, index, path, meta))

    def run(self) -> None:
        while not self._stop:
            try:
                _prio, _seq, index, path, meta = self._q.get(timeout=0.2)
            except queue.Empty:
                continue
            try:
                r = measure(path, meta)
            except Exception:                # 깨진 파일 등은 그냥 건너뜀
                r = None
            if r is not None and not self._stop:
                self.done.emit(index, *r)

    def stop(self) -> None:
        self._stop = True
        self.wait(2000)
