"""Proofsheet 화면 테마 — '암실의 라이트박스'.

- 배경은 색이 없는 완전 중립 회색 (사진 색 판단을 방해하지 않게, 푸르거나 누런 기 없음)
- 강조색은 암실 세이프라이트 같은 호박색 하나만: '지금 보는 것'과 가장 중요한 버튼에만
- Pass 초록 / Fail 빨강은 의미 색으로만
여기 값만 바꾸면 앱 전체 색이 바뀐다.
"""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

BASE = "#1f1f1f"        # 창 바탕, 사진 뒤
PANEL = "#272727"       # 사이드바 · 정보 패널 · 상태줄
RAISED = "#323232"      # 버튼 · 입력칸
HOVER = "#3b3b3b"
SELECT = "#454545"      # 목록에서 고른 항목 (중립)
LINE = "#363636"
TEXT = "#e8e8e8"
DIM = "#a3a3a3"
FAINT = "#6f6f6f"
ACCENT = "#e3a340"      # 세이프라이트 호박색
ACCENT_HOVER = "#ecb25c"
ACCENT_INK = "#22190c"  # 호박색 위 글자
PASS = "#57c27f"
FAIL = "#e2605c"


def qcolor(hex_: str, alpha: int = 255) -> QColor:
    c = QColor(hex_)
    c.setAlpha(alpha)
    return c


QSS = f"""
QToolTip {{ background: #2e2e2e; color: {TEXT}; border: 1px solid {LINE}; padding: 4px 7px; }}

QPushButton {{ background: {RAISED}; color: {TEXT}; border: 1px solid #3f3f3f; border-radius: 6px;
              padding: 6px 14px; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: #2b2b2b; }}
QPushButton:disabled {{ color: {FAINT}; background: #2a2a2a; border-color: #303030; }}

QPushButton#primary {{ background: {ACCENT}; color: {ACCENT_INK}; border: none; font-size: 15px;
                      font-weight: 600; padding: 11px 18px; }}
QPushButton#primary:hover {{ background: {ACCENT_HOVER}; }}
QPushButton#primary:disabled {{ background: #3d3527; color: #7c6e57; }}

QPushButton#row {{ text-align: left; background: transparent; border: none; border-radius: 5px;
                  padding: 6px 10px; color: {TEXT}; }}
QPushButton#row:hover {{ background: {RAISED}; }}
QPushButton#row:disabled {{ color: {FAINT}; background: transparent; }}
QPushButton#danger {{ text-align: left; background: transparent; border: none; border-radius: 5px;
                     padding: 6px 10px; color: {FAIL}; }}
QPushButton#danger:hover {{ background: #3a2727; }}
QPushButton#danger:disabled {{ color: #5e4141; background: transparent; }}

QLabel#h1 {{ font-size: 21px; font-weight: 600; color: {TEXT}; }}
QLabel#muted {{ color: {DIM}; }}
QLabel#faint {{ color: {FAINT}; font-size: 11px; }}
QLabel#section {{ color: {FAINT}; font-size: 11px; font-weight: 600; padding: 14px 10px 4px 10px; }}

QWidget#sidebar, QWidget#inspector {{ background: {PANEL}; }}
QListView, QTreeView, QColumnView {{ background: transparent; border: none; outline: 0; color: {TEXT}; }}
QListView::item {{ padding: 4px 8px; border-radius: 5px; }}
QListView::item:hover {{ background: #303030; }}
QListView::item:selected {{ background: {SELECT}; color: white; }}
QColumnView QListView::item {{ padding: 3px 6px; }}

QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 2px; }}
QScrollBar::handle {{ background: #4b4b4b; border-radius: 3px; min-height: 28px; min-width: 28px; }}
QScrollBar::handle:hover {{ background: #5a5a5a; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QTabWidget::pane {{ border: none; }}
QTabBar {{ background: {BASE}; }}
QTabBar::tab {{ background: transparent; color: {DIM}; padding: 8px 18px 7px 18px;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

QDockWidget {{ color: {DIM}; }}
QDockWidget::title {{ background: {PANEL}; padding: 5px 8px; text-align: left; }}

QStatusBar {{ background: {PANEL}; color: {DIM}; border-top: 1px solid {LINE}; }}
QStatusBar::item {{ border: none; }}

QProgressBar {{ background: #2c2c2c; border: none; border-radius: 3px; max-height: 6px; color: transparent; }}
QProgressBar::chunk {{ background: {ACCENT}; border-radius: 3px; }}

QLineEdit, QDoubleSpinBox {{ background: {RAISED}; border: 1px solid #444; border-radius: 5px;
                             padding: 4px 6px; color: {TEXT}; selection-background-color: {ACCENT};
                             selection-color: {ACCENT_INK}; }}
QLineEdit:focus, QDoubleSpinBox:focus {{ border-color: {ACCENT}; }}
QCheckBox {{ color: {TEXT}; spacing: 8px; }}

QMenu {{ background: #2e2e2e; border: 1px solid {LINE}; padding: 4px; }}
QMenu::item {{ padding: 5px 16px; border-radius: 4px; }}
QMenu::item:selected {{ background: {SELECT}; }}

QSplitter::handle {{ background: {LINE}; }}
QSplitter::handle:horizontal {{ width: 1px; }}
QTableWidget {{ background: {PANEL}; gridline-color: {LINE}; border: 1px solid {LINE}; }}
QHeaderView::section {{ background: {RAISED}; color: {DIM}; border: none; padding: 5px; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, color in {
        QPalette.Window: BASE, QPalette.WindowText: TEXT, QPalette.Base: PANEL,
        QPalette.AlternateBase: RAISED, QPalette.Text: TEXT, QPalette.Button: RAISED,
        QPalette.ButtonText: TEXT, QPalette.Highlight: SELECT, QPalette.HighlightedText: "#ffffff",
        QPalette.ToolTipBase: "#2e2e2e", QPalette.ToolTipText: TEXT, QPalette.PlaceholderText: FAINT,
        QPalette.Link: ACCENT,
    }.items():
        pal.setColor(role, QColor(color))
    app.setPalette(pal)
    app.setStyleSheet(QSS)


def red_to_green(t: float) -> str:
    """0 → 빨강, 0.6 → 앰버, 1 → 초록 (선명도 막대 색)."""
    stops = [(0.0, (0xe2, 0x60, 0x5c)), (0.6, (0xe3, 0xa3, 0x40)), (1.0, (0x57, 0xc2, 0x7f))]
    t = max(0.0, min(1.0, t))
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            k = (t - t0) / (t1 - t0)
            return "#" + "".join(f"{round(a + (b - a) * k):02x}" for a, b in zip(c0, c1))
    return "#57c27f"
