"""선명도 계산 일꾼 (백그라운드 스레드).

연사 그룹을 보기 시작하면 그 그룹 사진들의 AF 영역 조각만 원본 크기 JPEG에서 잘라 읽어
선명도를 잰다. 결과는 사진 번호와 함께 done 신호로 보낸다.
"""
from __future__ import annotations

import queue

import numpy as np
from PySide6.QtCore import QRect, QThread, Signal
from PySide6.QtGui import QImage, QImageReader

from core.focus import measure_box, sharpness


def measure(path: str, meta: dict) -> tuple[float, float] | None:
    reader = QImageReader(path)
    reader.setAutoTransform(False)                 # AF 좌표는 회전 전 기준
    size = reader.size()
    if not size.isValid():
        return None
    x, y, w, h = measure_box(meta, size.width(), size.height())
    reader.setClipRect(QRect(x, y, w, h))
    img = reader.read()
    if img.isNull():
        return None
    img = img.convertToFormat(QImage.Format_Grayscale8)
    bpl = img.bytesPerLine()
    a = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * img.height()).reshape(img.height(), bpl)
    return sharpness(a[:, : img.width()])


class FocusWorker(QThread):
    done = Signal(int, float, float)        # 사진 번호, 선명도, 흔들림 의심도

    def __init__(self, parent=None):
        super().__init__(parent)
        self._q: queue.Queue = queue.Queue()
        self._stop = False

    def add(self, index: int, path: str, meta: dict) -> None:
        self._q.put((index, path, meta))

    def run(self) -> None:
        while not self._stop:
            try:
                index, path, meta = self._q.get(timeout=0.2)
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
