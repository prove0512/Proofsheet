"""필름스트립 아래 한 줄짜리 진행 막대 + 스크롤바.

- 막대: 왼쪽부터 Pass(초록) · Fail(빨강) · 미정(회색)이 장수 비율대로 쌓인다. 넓으면 장수도 적힘.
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

    HEIGHT = 18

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
        top, h = 3, self.height() - 6
        counts = [sum(1 for ph in self.photos if ph.state == st) for st in (PICK, REJECT)]
        counts.append(n - sum(counts))
        colors = [self._colors[PICK], self._colors[REJECT], self._undecided]
        marks = ["✓", "✗", "·"]
        f = p.font()
        f.setPointSizeF(max(7.0, f.pointSizeF() * 0.8))
        p.setFont(f)
        x = self._x(0)
        for c, color, mark in zip(counts, colors, marks):
            if not c:
                continue
            w = self._x(c) - self._x(0)
            r = QRectF(x, top, w, h)
            p.fillRect(r, color)
            label = f"{mark} {c}"
            if p.fontMetrics().horizontalAdvance(label) + 10 < w:
                p.setPen(QColor(20, 20, 20) if color is not self._undecided else theme.qcolor(theme.DIM))
                p.drawText(r, Qt.AlignCenter, label)
            x += w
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
