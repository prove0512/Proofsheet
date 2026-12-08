"""스코프 화면: 히스토그램 · 벡터스코프 · 웨이브폼.

각각 QDockWidget 안에 들어가서, 창 가장자리 아무 데나 붙이거나 떼어서 띄울 수 있다.
계산은 core/scopes.py, 여기는 그리기만.
"""
from __future__ import annotations

from ui.i18n import tr

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QToolButton, QWidget

from core import scopes

ANALYZE_EDGE = 1024       # 이 크기로 줄여서 계산 (표본이 많아야 선이 끊기지 않음)
BG = QColor(14, 14, 14)
GRID = QColor(255, 255, 255, 85)          # 눈금선 (너무 옅으면 어두운 화면에서 안 보임)
GRID_STRONG = QColor(255, 255, 255, 130)
LABEL = QColor(210, 210, 210)
GAIN_STEPS = (0.6, 1.0, 1.5, 2.2, 3.2, 4.5)  # 밝기 단계 (−/+ 버튼)


def qimage_to_rgb(img: QImage) -> np.ndarray:
    """QImage → (높이, 너비, 3) uint8 배열 (작게 줄여서)."""
    if max(img.width(), img.height()) > ANALYZE_EDGE:
        img = img.scaled(ANALYZE_EDGE, ANALYZE_EDGE, Qt.KeepAspectRatio, Qt.FastTransformation)
    img = img.convertToFormat(QImage.Format_RGB888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    buf = np.frombuffer(img.constBits(), dtype=np.uint8, count=bpl * h).reshape(h, bpl)
    return buf[:, : w * 3].reshape(h, w, 3).copy()


def _box(a: np.ndarray, r: int, axis: int) -> np.ndarray:
    """한 방향 상자 흐림 (반경 r). 누적합으로 빠르게."""
    if r <= 0:
        return a
    pad = [(0, 0)] * a.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis)
    n = a.shape[axis]
    hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
    lo = np.take(c, np.arange(0, n), axis=axis)
    return (hi - lo) / (2 * r + 1)


def _blur(a: np.ndarray, r: int = 1) -> np.ndarray:
    """상자 흐림 두 번 ≈ 가우시안. 점으로 흩어진 분포를 이어진 면으로."""
    a = a.astype(np.float32)
    for axis in range(a.ndim):
        a = _box(_box(a, r, axis), r, axis)
    return a


def _density(counts: np.ndarray, gain: float, blur: int = 1) -> np.ndarray:
    """개수 → 0~1 밝기.
    가장 진한 곳(상위 0.5%) 기준으로 맞추고 감마로 약한 부분을 살림 — 로그보다 잡음이 덜 튐."""
    d = _blur(counts, blur)
    nz = d[d > 0]
    if nz.size == 0:
        return np.zeros(counts.shape, dtype=np.float32)
    ref = float(np.percentile(nz, 97)) or 1.0
    v = np.clip(d / ref, 0, 1) ** 0.4
    v = np.where(d > 0, np.maximum(v, 0.06), 0)     # 아주 적은 픽셀도 옅게는 보이게
    return np.clip(v * gain / 1.5, 0, 1).astype(np.float32)


def _smooth1d(v: np.ndarray) -> np.ndarray:
    """히스토그램 빗살(JPEG 톤 곡선 때문에 생기는 들쭉날쭉) 살짝 다듬기."""
    k = np.array([1, 2, 3, 2, 1], dtype=np.float32) / 9
    return np.convolve(np.pad(v.astype(np.float32), 2, mode="edge"), k, mode="valid")


def _rgba_image(rgba: np.ndarray) -> QImage:
    h, w, _ = rgba.shape
    data = np.ascontiguousarray(rgba, dtype=np.uint8)
    img = QImage(data.data, w, h, w * 4, QImage.Format_RGBA8888)
    return img.copy()            # numpy 메모리와 분리


class ScopeBase(QWidget):
    color_toggled = Signal()            # 구석 버튼을 누름 → 세 스코프 모두 컬러/흑백 전환
    gain_changed = Signal(int)          # −1 / +1 : 세 스코프 모두 밝기 한 단계

    BTN_STYLE = ("QToolButton { background: rgba(70,70,70,220); color: #ddd; border: none;"
                 "border-radius: 3px; padding: 1px 6px; font-size: 11px; }"
                 "QToolButton:hover { color: white; background: rgba(95,95,95,230); }")

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(180, 120)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.color = True
        self.gain = 1.5
        self.rgb: np.ndarray | None = None
        self.mode_btn = self._button("", self.color_toggled.emit, tr("모든 스코프를 컬러/흑백으로"))
        self.minus_btn = self._button("−", lambda: self.gain_changed.emit(-1), tr("스코프를 어둡게"))
        self.plus_btn = self._button("+", lambda: self.gain_changed.emit(+1), tr("스코프를 밝게"))
        self._update_btn()

    def _button(self, text, slot, tip) -> QToolButton:
        b = QToolButton(self)
        b.setText(text)
        b.setToolTip(tip)
        b.setFocusPolicy(Qt.NoFocus)
        b.setStyleSheet(self.BTN_STYLE)
        b.clicked.connect(slot)
        return b

    def set_color(self, color: bool) -> None:
        self.color = color
        self._update_btn()
        self.set_rgb(self.rgb)

    def set_gain(self, gain: float) -> None:
        self.gain = gain
        self.set_rgb(self.rgb)

    def _update_btn(self) -> None:
        self.mode_btn.setText(tr("컬러") if self.color else tr("흑백"))
        x = self.width() - 4
        for b in (self.mode_btn, self.plus_btn, self.minus_btn):   # 오른쪽 위에 나란히
            b.adjustSize()
            x -= b.width()
            b.move(x, 4)
            x -= 3

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_btn()

    def set_rgb(self, rgb: np.ndarray | None) -> None:
        raise NotImplementedError

    def _small_font(self, p: QPainter) -> None:
        f = QFont(p.font())
        f.setPointSizeF(10)
        p.setFont(f)


class HistogramScope(ScopeBase):
    clicked = Signal()                 # 히스토그램을 누르면 사진에 클리핑 표시 켜고 끄기

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data: scopes.Histogram | None = None
        self.setToolTip(tr("누르면 사진 위에 날아간 곳(빨강)·뭉개진 곳(파랑) 표시  ⇧X"))
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, event) -> None:
        self.clicked.emit()

    def set_rgb(self, rgb) -> None:
        self.rgb = rgb
        self.data = scopes.histogram(rgb) if rgb is not None else None
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), BG)
        area = QRectF(self.rect()).adjusted(8, 8, -8, -22)
        p.setPen(QPen(GRID, 1))
        for i in range(1, 4):                                   # 25/50/75% 세로 눈금
            x = area.left() + area.width() * i / 4
            p.drawLine(QPointF(x, area.top()), QPointF(x, area.bottom()))
        d = self.data
        if d is not None:
            # 양 끝(0, 255) 막대가 크면 나머지가 납작해지므로 1~254 기준으로 높이를 맞춤
            peak = max(float(_smooth1d(c)[1:255].max()) for c in (d.r, d.g, d.b, d.luma)) or 1
            if self.color:
                p.setCompositionMode(QPainter.CompositionMode_Plus)  # 빨강+초록=노랑 처럼 겹쳐 보이게
                for counts, color in ((d.r, QColor(255, 70, 70, 200)), (d.g, QColor(70, 235, 70, 200)),
                                      (d.b, QColor(80, 120, 255, 220))):
                    p.fillPath(self._curve(counts, peak, area), color)
                p.setCompositionMode(QPainter.CompositionMode_SourceOver)
            else:
                p.fillPath(self._curve(d.luma, peak, area), QColor(210, 210, 210, 170))
            p.setPen(QPen(QColor(255, 255, 255, 230), 1.4))
            path = self._curve(d.luma, peak, area)
            p.drawPath(path)
            # 클리핑 경고
            self._small_font(p)
            for frac, x, align, label in ((d.shadows_clipped, area.left(), Qt.AlignLeft, tr("암부")),
                                          (d.highlights_clipped, area.right(), Qt.AlignRight, tr("명부"))):
                hot = frac >= 0.001
                p.setPen(QColor(255, 90, 90) if hot else LABEL)
                text = f"{label} {frac * 100:.1f}%" if hot else f"{label} 0%"
                rect = QRectF(area.left(), area.bottom() + 4, area.width(), 14)
                p.drawText(rect, align | Qt.AlignVCenter, text)
        p.end()

    @staticmethod
    def _curve(counts: np.ndarray, peak: int, area: QRectF) -> QPainterPath:
        h = np.minimum(_smooth1d(counts) / peak, 1.0)
        path = QPainterPath(QPointF(area.left(), area.bottom()))
        for i, v in enumerate(h):
            path.lineTo(area.left() + area.width() * i / 255, area.bottom() - v * area.height())
        path.lineTo(area.right(), area.bottom())
        path.closeSubpath()
        return path


class VectorScope(ScopeBase):
    SIZE = 256
    TARGETS = [("R", (0.75, 0, 0)), ("Mg", (0.75, 0, 0.75)), ("B", (0, 0, 0.75)),
               ("Cy", (0, 0.75, 0.75)), ("G", (0, 0.75, 0)), ("Yl", (0.75, 0.75, 0))]

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(160, 160)
        self.image: QImage | None = None
        # 위치마다 그 자리의 색(밝기 고정)을 미리 계산 → 점을 그 색으로 칠함
        n = self.SIZE
        cb = (np.arange(n) + 0.5) / n - 0.5
        cr = 0.5 - (np.arange(n) + 0.5) / n
        CB, CR = np.meshgrid(cb, cr)
        y = 0.6
        r = y + 2 * (1 - scopes.KR) * CR
        b = y + 2 * (1 - scopes.KB) * CB
        g = (y - scopes.KR * r - scopes.KB * b) / scopes.KG
        rgb = np.stack([r, g, b], axis=-1)
        rgb = np.clip(rgb / np.maximum(rgb.max(axis=-1, keepdims=True), 1), 0, 1)
        self._hue = (0.45 + 0.55 * rgb) * 255                  # 어두운 배경에서도 보이게 밝게

    def set_rgb(self, rgb) -> None:
        self.rgb = rgb
        if rgb is None:
            self.image = None
        else:
            a = _density(scopes.vectorscope(rgb, self.SIZE), self.gain, blur=1)
            rgba = np.zeros((self.SIZE, self.SIZE, 4), dtype=np.uint8)
            rgba[..., :3] = self._hue if self.color else 230
            rgba[..., 3] = (a * 255).astype(np.uint8)
            self.image = _rgba_image(rgba)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), BG)
        side = min(self.width(), self.height()) - 16
        sq = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        k = side / self.SIZE
        c = sq.center()

        p.setPen(QPen(GRID_STRONG, 1.2))
        p.drawEllipse(sq)
        p.setPen(QPen(GRID, 1))
        p.drawEllipse(c, side * 0.25, side * 0.25)
        p.drawLine(QPointF(sq.left(), c.y()), QPointF(sq.right(), c.y()))
        p.drawLine(QPointF(c.x(), sq.top()), QPointF(c.x(), sq.bottom()))
        # 피부톤 선
        ex, ey = scopes.skin_tone_end(self.SIZE)
        p.setPen(QPen(QColor(240, 190, 150, 170), 1.2, Qt.DashLine))
        p.drawLine(c, QPointF(sq.left() + ex * k, sq.top() + ey * k))

        if self.image is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(sq, self.image)

        # 75% 색 목표점
        self._small_font(p)
        for name, rgb in self.TARGETS:
            x, y = scopes.vectorscope_position(rgb, self.SIZE)
            pt = QPointF(sq.left() + x * k, sq.top() + y * k)
            p.setPen(QPen(QColor(min(255, int(rgb[0] * 340) + 60), min(255, int(rgb[1] * 340) + 60),
                              min(255, int(rgb[2] * 340) + 60), 230), 1.5))
            p.drawRect(QRectF(pt.x() - 5, pt.y() - 5, 10, 10))
            p.setPen(LABEL)
            p.drawText(QRectF(pt.x() + 7, pt.y() - 16, 30, 14), Qt.AlignLeft, name)
        p.end()


class WaveformScope(ScopeBase):
    W, H = 400, 256

    def __init__(self, parent=None):
        super().__init__(parent)
        self.image: QImage | None = None

    def set_rgb(self, rgb) -> None:
        self.rgb = rgb
        if rgb is None:
            self.image = None
        elif self.color:
            # R·G·B 채널을 각자 색으로 겹쳐 그림: 세 채널이 같은 곳이면 흰색
            chans = [_density(scopes.waveform(rgb, self.W, self.H, c), self.gain) for c in range(3)]
            rgba = np.zeros((self.H, self.W, 4), dtype=np.uint8)
            for c in range(3):
                rgba[..., c] = (chans[c] * 255).astype(np.uint8)
            rgba[..., 3] = (np.maximum.reduce(chans) * 255).astype(np.uint8)
            self.image = _rgba_image(rgba)
        else:
            a = _density(scopes.waveform(rgb, self.W, self.H), self.gain)
            rgba = np.zeros((self.H, self.W, 4), dtype=np.uint8)
            rgba[..., :3] = 245
            rgba[..., 3] = (a * 255).astype(np.uint8)
            self.image = _rgba_image(rgba)
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), BG)
        area = QRectF(self.rect()).adjusted(34, 8, -8, -8)
        self._small_font(p)
        for pct in (0, 25, 50, 75, 100):
            y = area.bottom() - area.height() * pct / 100
            p.setPen(QPen(GRID_STRONG if pct in (0, 100) else GRID, 1))
            p.drawLine(QPointF(area.left(), y), QPointF(area.right(), y))
            p.setPen(LABEL)
            p.drawText(QRectF(0, y - 7, 30, 14), Qt.AlignRight | Qt.AlignVCenter, str(pct))
        if self.image is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(area, self.image)
        p.end()


SCOPES = {  # 동작 이름 → (패널 제목, 위젯 클래스)
    "scope_histogram": ("히스토그램  X", HistogramScope),   # 제목은 tr() 로
    "scope_vectorscope": ("벡터스코프  V", VectorScope),
    "scope_waveform": ("웨이브폼  T", WaveformScope),
}
