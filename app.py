"""Proofsheet 실행.

    python app.py                        # 시작 화면 (폴더 브라우저)
    python app.py ~/Pictures/2026-12-01  # 그 폴더로 바로 셀렉

Proofsheet.app 아이콘에 폴더를 끌어다 놓아도 바로 열린다.
사진은 SSD 프록시 캐시에서 보여주고, 캐시는 셀렉하는 동안 뒤에서 채워진다.
"""
from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from core.config import Config
from core.library import Library
from ui import theme
from ui.shell import Shell


def _asset(name: str) -> Path:
    """assets 폴더 파일 (개발 중이든 빌드된 앱이든)."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return base / "assets" / name


def dark_palette(app: QApplication) -> None:
    """앱 전체 테마 적용 (ui/theme.py)."""
    theme.apply(app)


def open_library(folder: str, parent=None) -> Library:
    """폴더를 열고 스캔한다 (바뀐 파일만 읽어서 보통 1초 안쪽). 시작 화면 없이 열 때용."""
    QApplication.setOverrideCursor(Qt.WaitCursor)
    try:
        lib = Library(folder, create=True)
        lib.scan()
    finally:
        QApplication.restoreOverrideCursor()
    return lib


class App(QApplication):
    """macOS에서 앱 아이콘에 폴더를 끌어다 놓으면 FileOpen 이벤트로 들어온다."""

    def __init__(self, argv):
        super().__init__(argv)
        self.setApplicationName("Proofsheet")
        self.setWindowIcon(QIcon(str(_asset("icon.png"))))
        dark_palette(self)
        self.config = Config.load()
        from ui import i18n
        i18n.setup(self.config.language)
        self.shell = Shell(self.config)
        self.home = self.shell.home

    def event(self, e) -> bool:
        if e.type() == QEvent.FileOpen:
            path = Path(e.file())
            if path.is_dir():
                self.shell.show()
                self.shell.tabs.setCurrentWidget(self.home)
                self.home.start(path)
            return True
        return super().event(e)


def main() -> int:
    app = App(sys.argv)
    folder = next((a for a in sys.argv[1:] if not a.startswith("-")), None)
    app.shell.show()
    if folder and Path(folder).is_dir():
        app.home.start(folder)                    # 스캔 → 셀렉 탭
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
