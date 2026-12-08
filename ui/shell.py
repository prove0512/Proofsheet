"""앱 창 하나에 탭 두 개: 📁 폴더(시작 화면) · 🖼 셀렉.

  - 탭을 누르거나 ⌘1 / ⌘2 로 오간다. 셀렉 중에 폴더 탭을 봐도 셀렉 상태는 그대로.
  - ⌘W 또는 탭의 ✕ 로 셀렉 탭을 닫으면 저장하고 폴더 탭으로.
  - 다른 폴더로 셀렉을 시작하면 지금 셀렉 탭을 저장하고 바꿔 연다.
"""
from __future__ import annotations

from ui.i18n import tr

from pathlib import Path

from PySide6.QtCore import QByteArray, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QMainWindow, QMessageBox, QTabBar, QTabWidget, QToolButton

from core.config import Config
from core.library import Library
from core.session import Session
from ui import theme
from ui.home import HomeWindow
from ui.main_window import MainWindow


class Shell(QMainWindow):
    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.setWindowTitle("Proofsheet")
        self.resize(1500, 950)
        if config.window_geometry:
            self.restoreGeometry(QByteArray.fromBase64(config.window_geometry.encode()))

        self.tabs = QTabWidget()
        self.tabs.setDocumentMode(True)
        self.tabs.setTabsClosable(False)            # 닫기 버튼은 셀렉 탭에만 직접 붙임
        self.tabs.setFocusPolicy(Qt.NoFocus)
        self.tabs.tabBar().setFocusPolicy(Qt.NoFocus)
        self.setCentralWidget(self.tabs)

        self.home = HomeWindow(config)
        self.home.setWindowFlags(Qt.Widget)          # 독립 창이 아니라 탭 안의 화면으로
        self.tabs.addTab(self.home, tr("폴더"))
        self.culling: MainWindow | None = None

        self.home.open_requested.connect(self.open_culling)
        self.home.before_change = self._close_if_open
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._tab_changed)
        for n in (1, 2):
            act = QAction(self, shortcut=QKeySequence(f"Ctrl+{n}"),
                          triggered=lambda _=False, i=n - 1: self._go_tab(i))
            self.addAction(act)

    # ---------- 탭 ----------

    def _go_tab(self, i: int) -> None:
        if i < self.tabs.count():
            self.tabs.setCurrentIndex(i)

    def _tab_changed(self, i: int) -> None:
        if self.tabs.widget(i) is self.home:
            self.home.refresh_panel()                # 셀렉 진행률 갱신

    def _close_tab(self, i: int) -> None:
        if self.tabs.widget(i) is self.culling:
            self.close_culling()

    # ---------- 셀렉 ----------

    def open_culling(self, folder: str) -> None:
        root = Path(folder).expanduser().resolve()
        if self.culling is not None:
            if self.culling.session.lib.root == root:
                self.tabs.setCurrentWidget(self.culling)
                return
            self.close_culling()
        try:
            lib = Library(root, create=True)         # 폴더 탭에서 이미 스캔함
        except (NotADirectoryError, LookupError, RuntimeError) as e:
            QMessageBox.critical(self, "Proofsheet", str(e))
            return
        win = MainWindow(Session(lib, auto_advance=self.config.advance_after_mark), self.config)
        win.setWindowFlags(Qt.Widget)
        win.close_requested.connect(self.close_culling)
        self.culling = win
        i = self.tabs.addTab(win, tr("셀렉 — {name}", name=root.name))
        self.tabs.setTabToolTip(i, str(root))
        close = QToolButton()
        close.setText("×")
        close.setToolTip(tr("저장하고 닫기 ({cmd}W)"))
        close.setFocusPolicy(Qt.NoFocus)
        close.setStyleSheet(f"QToolButton {{ color: {theme.FAINT}; border: none; background: transparent;"
                            "font-size: 15px; padding: 0 2px 2px 6px; }"
                            f"QToolButton:hover {{ color: {theme.TEXT}; }}")
        close.clicked.connect(self.close_culling)
        self.tabs.tabBar().setTabButton(i, QTabBar.RightSide, close)
        self.tabs.setCurrentIndex(i)
        self.raise_()
        self.activateWindow()

    def _close_if_open(self, folder) -> None:
        """폴더 탭에서 그 폴더의 파일을 바꾸기 전에, 같은 폴더의 셀렉 탭을 저장하고 닫는다."""
        if self.culling is not None and self.culling.session.lib.root == Path(folder).resolve():
            self.close_culling()

    def close_culling(self) -> None:
        win, self.culling = self.culling, None
        if win is None:
            return
        win.shutdown()                               # 저장 (사진 폴더 사본 포함)
        self.tabs.removeTab(self.tabs.indexOf(win))
        win.deleteLater()
        self.tabs.setCurrentWidget(self.home)
        self.home.refresh_panel()

    def closeEvent(self, event) -> None:
        self.close_culling()
        self.home.shutdown()
        self.config.window_geometry = bytes(self.saveGeometry().toBase64()).decode()
        self.config.save()
        super().closeEvent(event)
