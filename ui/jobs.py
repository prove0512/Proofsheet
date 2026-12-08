"""시간이 걸리는 작업(스캔, 프록시 만들기 등)을 뒤에서 돌리고 진행률을 알려주는 틀.

작업 함수는 fn(progress, cancelled) 모양:
  progress(완료, 전체, 설명)  — 진행률 알리기
  cancelled()                 — 사용자가 취소했으면 True
SQLite 연결은 만든 스레드에서만 써야 하므로, 작업 함수 안에서 Library를 새로 열고 닫는다.
"""
from __future__ import annotations

import traceback

from PySide6.QtCore import QThread, Signal


class Job(QThread):
    progress = Signal(int, int, str)
    succeeded = Signal(object)          # 작업 함수의 반환값
    failed = Signal(str)

    def __init__(self, title: str, fn, parent=None):
        super().__init__(parent)
        self.title = title
        self.fn = fn
        self._cancel = False

    def cancel(self) -> None:
        self._cancel = True

    def run(self) -> None:
        try:
            result = self.fn(lambda done, total, text="": self.progress.emit(done, total, text),
                             lambda: self._cancel)
        except Exception as e:                      # 화면에 보여주고 앱은 계속 동작
            traceback.print_exc()
            self.failed.emit(f"{type(e).__name__}: {e}")
            return
        self.succeeded.emit(result)
