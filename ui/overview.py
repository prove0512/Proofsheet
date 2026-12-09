"""필름스트립 아래 한 줄짜리 전체 지도 (= 스크롤바 + 진행 막대).

- 사진 한 장 = 한 칸. Pass 초록, Fail 빨강, 미정 회색. 연사 그룹 경계엔 아주 옅은 틈.
- 지금 필름스트립에 보이는 범위는 밝은 테두리 상자 (스크롤바 손잡이 역할).
- 지금 사진은 흰 세로선.
- 누르거나 끌면 그 사진으로 이동, 휠은 필름스트립을 굴린다.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QToolTip, QWidget

from core.models import PICK, REJECT
from ui import theme
from ui.i18n import tr


class OverviewBar(QWidget):
    jump = Signal(int)                 # 이 번호의 사진으로
    wheel = Signal(int)                # 필름스트립 굴리기 (+1 오른쪽 / -1 왼쪽)

    HEIGHT = 16

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self.HEIGHT)
        self.setMouseTracking(True)
        self.setCursor(Qt.PointingHandCursor)
        self.photos: list = []
        self.groups: list[int] = []
        self.current = 0
        self.visible = (0, 0)
        self._colors = {PICK: theme.qcolor(theme.PASS), REJECT: theme.qcolor(theme.FAIL)}
        self._undecided = QColor(255, 255, 255, 38)

    def set_photos(self, photos, groups) -> None:
        self.photos, self.groups = list(photos), list(groups)
        self.update()

    def set_position(self, current: int, first_visible: int, last_visible: int) -> None:
        self.current, self.visible = current, (first_visible, last_visible)
        self.update()

    # ---------- 그리기 ----------

    def _x(self, i: float) -> float:
        n = max(1, len(self.photos))
        return 6 + (self.width() - 12) * i / n

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), theme.qcolor(theme.BASE))
        n = len(self.photos)
        if not n:
            return
        top, h = 4, self.height() - 8
        prev_g = None
        for i, ph in enumerate(self.photos):
            x0, x1 = self._x(i), self._x(i + 1)
            gap = 0.6 if (self.groups and self.groups[i] != prev_g and x1 - x0 > 2) else 0.0
            prev_g = self.groups[i] if self.groups else None
            p.fillRect(QRectF(x0 + gap, top, max(x1 - x0 - gap, 0.7), h),
                       self._colors.get(ph.state, self._undecided))
        # 필름스트립에 보이는 범위 (스크롤바 손잡이)
        a, b = self.visible
        if b >= a:
            p.setPen(QPen(QColor(255, 255, 255, 150), 1))
            p.setBrush(QColor(255, 255, 255, 22))
            p.drawRoundedRect(QRectF(self._x(a) - 1, 1.5, self._x(b + 1) - self._x(a) + 2, self.height() - 3), 3, 3)
        # 지금 사진
        x = (self._x(self.current) + self._x(self.current + 1)) / 2
        p.setPen(QPen(QColor(255, 255, 255), 2))
        p.drawLine(int(x), 1, int(x), self.height() - 1)
        p.end()

    # ---------- 마우스 ----------

    def _index_at(self, x: float) -> int:
        n = len(self.photos)
        i = int((x - 6) / max(1, self.width() - 12) * n)
        return max(0, min(n - 1, i))

    def mousePressEvent(self, e) -> None:
        if self.photos:
            self.jump.emit(self._index_at(e.position().x()))

    def mouseMoveEvent(self, e) -> None:
        if not self.photos:
            return
        i = self._index_at(e.position().x())
        if e.buttons() & Qt.LeftButton:
            self.jump.emit(i)
        ph = self.photos[i]
        state = {PICK: "✓ Pass", REJECT: "✗ Fail"}.get(ph.state, tr("미정"))
        QToolTip.showText(e.globalPosition().toPoint(), f"{ph.stem}  ·  {state}", self)

    def wheelEvent(self, e) -> None:
        d = e.angleDelta()
        v = d.x() if abs(d.x()) > abs(d.y()) else d.y()
        if v:
            self.wheel.emit(-1 if v > 0 else 1)
