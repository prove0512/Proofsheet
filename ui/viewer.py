"""큰 사진 보기: 화면 맞춤 ↔ 100%, 마우스 위치 기준 확대, 드래그 이동.

장면(scene) 좌표는 항상 '원본 사진의 픽셀' 단위다.
화면용으로 줄여 읽은 이미지도 원본 크기만큼 늘려 놓기 때문에,
나중에 원본 이미지로 바꿔 끼워도 확대 배율·위치가 그대로 유지된다.

마우스 휠:
  세로 휠          → 이전/다음 사진 (step 시그널)
  가로 휠, ⌥+휠    → 확대/축소
"""
from __future__ import annotations

from ui.i18n import tr

from PySide6.QtCore import QPointF, Qt, Signal
from PySide6.QtGui import QColor, QCursor, QImage, QPainter, QPixmap, QTransform
from PySide6.QtWidgets import QFrame, QGraphicsPixmapItem, QGraphicsScene, QGraphicsView, QLabel

MAX_ZOOM = 4.0          # 원본 픽셀 1개 = 화면 픽셀 4개까지
WHEEL_STEP = 120        # 일반 마우스 휠 한 칸


class ImageView(QGraphicsView):
    step = Signal(int)            # +1 다음 사진, -1 이전 사진
    zoom_changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)
        self._item = QGraphicsPixmapItem()
        self._item.setTransformationMode(Qt.SmoothTransformation)
        self._scene.addItem(self._item)
        self._overlay = QGraphicsPixmapItem(self._item)      # 클리핑 표시 (사진과 같이 움직임)
        self._overlay.setTransformationMode(Qt.FastTransformation)

        self.setBackgroundBrush(QColor(38, 38, 38))     # 중간 회색: 사진 밝기 판단 방해 안 되게
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setRenderHint(QPainter.SmoothPixmapTransform)
        self.setTransformationAnchor(QGraphicsView.NoAnchor)
        self.setResizeAnchor(QGraphicsView.NoAnchor)
        self.setFocusPolicy(Qt.NoFocus)

        self.fit_mode = True
        self._wheel_accum = 0
        self._message = QLabel(self)
        self._message.setStyleSheet("color:#a3a3a3; font-size:15px; background: transparent;")
        self._message.hide()

    # ---------- 이미지 ----------

    def set_image(self, img: QImage | None, keep_view: bool = False, message: str = "") -> None:
        if img is None or img.isNull():
            self._item.setPixmap(QPixmap())
            self._show_message(message or tr("이미지를 불러오는 중…"))
            return
        self._message.hide()

        center = self.mapToScene(self.viewport().rect().center())
        pix = QPixmap.fromImage(img)
        self._item.setPixmap(pix)
        scale = float(img.text("scale") or 1.0)          # 줄여 읽은 비율
        self._item.setScale(1.0 / scale)
        self._scene.setSceneRect(self._item.sceneBoundingRect())

        if self.fit_mode or not keep_view:
            self.fit()
        else:
            self.centerOn(center)

    def set_overlay(self, img: QImage | None) -> None:
        """사진 위에 덮을 반투명 그림 (크기가 달라도 사진 크기에 맞춰 늘림)."""
        pix = self._item.pixmap()
        if img is None or img.isNull() or pix.isNull():
            self._overlay.setPixmap(QPixmap())
            return
        self._overlay.setPixmap(QPixmap.fromImage(img))
        self._overlay.setScale(pix.width() / img.width())

    def has_image(self) -> bool:
        return not self._item.pixmap().isNull()

    def _show_message(self, text: str) -> None:
        self._message.setText(text)
        self._message.adjustSize()
        self._message.move((self.width() - self._message.width()) // 2,
                           (self.height() - self._message.height()) // 2)
        self._message.show()

    # ---------- 확대 ----------

    @property
    def zoom(self) -> float:
        return self.transform().m11()

    def fit_zoom(self) -> float:
        r = self._scene.sceneRect()
        if r.isEmpty():
            return 1.0
        v = self.viewport().rect()
        return min(v.width() / r.width(), v.height() / r.height())

    def one_to_one(self) -> float:
        """원본 1픽셀 = 화면(레티나) 1픽셀."""
        return 1.0 / self.devicePixelRatioF()

    def fit(self) -> None:
        self.fit_mode = True
        z = self.fit_zoom()
        self.setTransform(QTransform.fromScale(z, z))
        self.centerOn(self._scene.sceneRect().center())
        self.zoom_changed.emit()

    def set_zoom(self, z: float, anchor: QPointF | None = None) -> None:
        """배율 z로. anchor(뷰 좌표)에 있던 지점이 그 자리에 그대로 남도록."""
        fit = self.fit_zoom()
        if z <= fit * 1.001:
            self.fit()
            return
        z = min(z, MAX_ZOOM)
        if anchor is None:
            anchor = QPointF(self.viewport().rect().center())
        target = self.mapToScene(anchor.toPoint())          # 커서 아래 사진 지점
        self.fit_mode = False
        self.setTransform(QTransform.fromScale(z, z))
        # target 이 다시 anchor 위치에 오도록 이동
        now = self.mapToScene(anchor.toPoint())
        delta = target - now
        center = self.mapToScene(self.viewport().rect().center()) + delta
        self.centerOn(center)
        self.zoom_changed.emit()

    def zoom_by(self, factor: float, anchor: QPointF | None = None) -> None:
        self.set_zoom(self.zoom * factor, anchor)

    def toggle_one_to_one(self, anchor: QPointF | None = None) -> None:
        if self.fit_mode:
            self.set_zoom(self.one_to_one(), anchor)
        else:
            self.fit()

    def cursor_anchor(self) -> QPointF | None:
        """마우스가 사진 위에 있으면 그 위치, 아니면 None(가운데)."""
        pos = self.viewport().mapFromGlobal(QCursor.pos())
        return QPointF(pos) if self.viewport().rect().contains(pos) else None

    def zoom_percent(self) -> int:
        return round(self.zoom / self.one_to_one() * 100)

    # ---------- 이벤트 ----------

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.fit_mode:
            self.fit()
        if self._message.isVisible():
            self._show_message(self._message.text())

    def wheelEvent(self, event) -> None:
        dx, dy = event.angleDelta().x(), event.angleDelta().y()
        if event.inverted():                 # macOS '자연스러운 스크롤' → 실제 손가락 방향으로
            dx, dy = -dx, -dy
        pos = event.position()

        if event.modifiers() & Qt.AltModifier:
            d = dy or dx                       # 일부 OS는 ⌥+휠을 가로 휠로 바꿔 보냄
            self.zoom_by(1.0015 ** d, pos)
        elif abs(dx) > abs(dy):
            self.zoom_by(1.0015 ** dx, pos)
        else:
            self._wheel_accum += dy
            while self._wheel_accum >= WHEEL_STEP:
                self._wheel_accum -= WHEEL_STEP
                self.step.emit(-1)
            while self._wheel_accum <= -WHEEL_STEP:
                self._wheel_accum += WHEEL_STEP
                self.step.emit(+1)
        event.accept()
