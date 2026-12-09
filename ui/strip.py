"""필름스트립(아래 한 줄)과 그룹 그리드(Tab) — 둘 다 사진 목록을 썸네일로 보여준다.

필름스트립:
  ┌ Burst 03 · 5장  ✓1 ✗2 ───────┐┌ Burst 04 · 3장 ─┐
  │ [크게][크게][크게][크게][크게] ││ [대표] [작게][작게] │
  지금 보는 그룹은 전부 크게, 다른 그룹은 대표 사진(첫 Pass, 없으면 첫 장)만 크게.
- Pass = 초록 테두리·✓, Fail = 어둡게 + 빨간 테두리, 별점, 현재 사진은 흰 테두리
"""
from __future__ import annotations

from ui.i18n import tr

from PySide6.QtCore import QAbstractListModel, QModelIndex, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QAbstractItemView, QListView, QStyledItemDelegate

from core.models import PICK, REJECT
from ui import theme
from ui.images import ImageCache

PASS_COLOR = theme.qcolor(theme.PASS)
FAIL_COLOR = theme.qcolor(theme.FAIL)
SINGLE_BG = theme.qcolor(theme.PANEL)          # 1장짜리(연사 아님)
BURST_BG = QColor(48, 48, 48)
CURRENT_GROUP_BG = QColor(56, 56, 56)
BURST_BORDER = QColor(98, 98, 98)
CURRENT_BORDER = theme.qcolor(theme.ACCENT)    # 지금 보는 Burst = 세이프라이트 호박색


class PhotoListModel(QAbstractListModel):
    """session 의 사진 목록(또는 일부)을 Qt 목록으로."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.photos = []
        self.groups = []        # 각 사진의 그룹 번호(색 띠용)

    def set_photos(self, photos, groups) -> None:
        self.beginResetModel()
        self.photos, self.groups = list(photos), list(groups)
        self.spans: dict[int, tuple[int, int]] = {}      # 그룹 → (시작 행, 끝 행)
        for i, g in enumerate(self.groups):
            start, _ = self.spans.get(g, (i, i))
            self.spans[g] = (start, i)
        # 2장 이상인 그룹만 Burst. 번호도 Burst끼리만 차례로
        self.burst_no: dict[int, int] = {}
        for g in sorted(self.spans):
            start, end = self.spans[g]
            if end > start:
                self.burst_no[g] = len(self.burst_no) + 1
        self.endResetModel()

    def is_burst(self, g: int) -> bool:
        return g in self.burst_no

    def group_photos(self, g: int) -> list:
        start, end = self.spans[g]
        return self.photos[start:end + 1]

    def representative(self, g: int):
        """그룹의 대표 사진: 첫 Pass, 없으면 첫 장."""
        ps = self.group_photos(g)
        return next((p for p in ps if p.state == PICK), ps[0])

    def group_label(self, g: int) -> str:
        """'Burst 03 · 5장   ✓1  ✗2'. 1장짜리는 빈 문자열."""
        if not self.is_burst(g):
            return ""
        ps = self.group_photos(g)
        picks = sum(p.state == PICK for p in ps)
        fails = sum(p.state == REJECT for p in ps)
        text = tr("Burst {n:02d} · {count}장", n=self.burst_no[g], count=len(ps))
        if picks:
            text += f"   ✓{picks}"
        if fails:
            text += f"  ✗{fails}"
        common = set.intersection(*(set(p.tags) for p in ps)) if ps else set()
        if common:
            text += "   " + " ".join(f"#{t}" for t in sorted(common))
        return text

    def rowCount(self, parent=QModelIndex()) -> int:
        return len(self.photos)

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        if role == Qt.UserRole:
            return self.photos[index.row()]
        if role == Qt.UserRole + 1:
            return self.groups[index.row()]
        if role == Qt.ToolTipRole:
            return self.photos[index.row()].stem
        return None

    def refresh(self) -> None:
        if self.photos:
            self.dataChanged.emit(self.index(0), self.index(len(self.photos) - 1))


HEADER = 20            # 필름스트립 그룹 머리줄 높이
SMALL_WIDTH = 84       # 다른 그룹의 대표가 아닌 사진 폭


class PhotoDelegate(QStyledItemDelegate):
    def __init__(self, cache: ImageCache, source, kind: str, size: QSize, strip: bool, parent=None):
        super().__init__(parent)
        self.cache, self.kind, self.size = cache, kind, size
        self.strip = strip           # True: 필름스트립 (머리줄 + 크기 차등)
        self.source = source         # (사진, 종류) → 읽을 파일 경로
        self.current = None          # 현재 사진 (흰 테두리)
        self.sharp = None            # 사진 → 그룹 안 상대 선명도(0~1) 또는 None (막대로 표시)
        self.current_group = -1

    def is_large(self, index) -> bool:
        if not self.strip:
            return True
        group = index.data(Qt.UserRole + 1)
        if group == self.current_group:
            return True
        return index.data(Qt.UserRole) is index.model().representative(group)

    def sizeHint(self, option, index) -> QSize:
        if self.is_large(index):
            return self.size
        return QSize(SMALL_WIDTH, self.size.height())

    def paint(self, p: QPainter, option, index) -> None:
        photo = index.data(Qt.UserRole)
        group = index.data(Qt.UserRole + 1)
        r = option.rect
        p.save()
        p.setRenderHint(QPainter.Antialiasing)

        model = index.model()
        current_group = group == self.current_group
        burst = self.strip and model.is_burst(group)
        if not self.strip:
            bg = CURRENT_GROUP_BG
        elif burst:
            bg = CURRENT_GROUP_BG if current_group else BURST_BG
        else:
            bg = SINGLE_BG
        p.fillRect(r, SINGLE_BG if self.strip else bg)

        body = r
        if self.strip:
            first_row, last_row = model.spans[group]
            body = r.adjusted(0, HEADER, 0, 0)
            if burst:
                # Burst: 머리줄 + 본문을 한 상자로 (좌우 끝 칸만 세로선, 모든 칸이 위·아래선)
                box = QRect(r.left() + (3 if index.row() == first_row else 0), r.top() + 2,
                            r.width() - (3 if index.row() == first_row else 0)
                            - (3 if index.row() == last_row else 0), r.height() - 4)
                p.fillRect(box, bg)
                band = QRect(box.left(), box.top(), box.width(), HEADER - 2)
                p.fillRect(band, bg.darker(130))
                # 머리줄 글자: 그룹의 모든 칸이 같은 위치에 같은 글자를 그리되 자기 칸 안만 → 이어진 한 줄
                first_left = option.widget.visualRect(model.index(first_row)).left()
                p.setClipRect(band)
                f = QFont(p.font().family(), 9)
                f.setBold(current_group)
                p.setFont(f)
                p.setPen(theme.qcolor(theme.TEXT) if current_group else theme.qcolor(theme.DIM))
                p.drawText(QRect(first_left + 10, band.top(), 4000, band.height()),
                           Qt.AlignLeft | Qt.AlignVCenter, model.group_label(group))
                p.setClipping(False)
                pen = QPen(CURRENT_BORDER if current_group else BURST_BORDER, 2 if current_group else 1.5)
                p.setPen(pen)
                p.drawLine(box.topLeft(), box.topRight())
                p.drawLine(box.bottomLeft(), box.bottomRight())
                if index.row() == first_row:
                    p.drawLine(box.topLeft(), box.bottomLeft())
                if index.row() == last_row:
                    p.drawLine(box.topRight(), box.bottomRight())

        # 썸네일
        inner = body.adjusted(8, 4, -8, -20)
        path = self.source(photo, self.kind)
        img = self.cache.get(self.kind, path)
        if img is None:
            self.cache.request(self.kind, path, priority=-1)
        else:
            s = img.size().scaled(inner.size(), Qt.KeepAspectRatio)
            target = QRect(0, 0, s.width(), s.height())
            target.moveCenter(inner.center())
            p.drawImage(target, img)
            if photo.state == REJECT:
                p.fillRect(target, QColor(0, 0, 0, 170))      # Fail은 어둡게
            inner = target

        # 상태 테두리: Pass 초록, Fail 빨강(얇게)
        if photo.state == PICK:
            p.setPen(QPen(PASS_COLOR, 3))
            p.drawRect(inner.adjusted(-2, -2, 1, 1))
        elif photo.state == REJECT:
            p.setPen(QPen(FAIL_COLOR, 2))
            p.drawRect(inner.adjusted(-1, -1, 0, 0))
        if photo is self.current:
            p.setPen(QPen(QColor(255, 255, 255), 2))
            p.drawRect(body.adjusted(5, 1, -6, -4))

        # 선명도 막대: 사진 아래쪽 안에 얇게 (그룹에서 가장 선명한 컷 = 꽉 참)
        rel = self.sharp(photo) if self.sharp is not None else None
        if rel is not None:
            h = 6 if not self.strip else 3
            back = QRect(inner.left() + 4, inner.bottom() - h - 4, inner.width() - 8, h)
            p.fillRect(back, QColor(0, 0, 0, 150))
            p.fillRect(QRect(back.left(), back.top(), max(2, round(back.width() * rel)), h),
                       QColor(theme.red_to_green(rel)))

        # 아래 글자: 상태 기호, 별점, (그리드) 선명도 %, 파일 번호
        big = not self.strip
        p.setFont(QFont(p.font().family(), 12 if big else 9))
        text_rect = QRect(r.left() + 8, r.bottom() - (24 if big else 19), r.width() - 16, 20 if big else 14)
        mark = {PICK: "✓", REJECT: "✗"}.get(photo.state, "")
        color = {PICK: PASS_COLOR, REJECT: FAIL_COLOR}.get(photo.state, theme.qcolor(theme.DIM))
        p.setPen(color)
        p.drawText(text_rect, Qt.AlignLeft | Qt.AlignVCenter, f"{mark} {'★' * photo.rating}")
        p.setPen(theme.qcolor(theme.FAINT))
        right = photo.stem[-4:]
        if big and rel is not None:
            right = f"{rel * 100:.0f}%{' ◆' if rel >= 0.995 else ''}   " + right
        p.drawText(text_rect, Qt.AlignRight | Qt.AlignVCenter, right)
        p.restore()


class PhotoStrip(QListView):
    """가로 한 줄 필름스트립 (grid=True 면 현재 그룹 격자)."""

    clicked_photo = Signal(object)

    def __init__(self, cache: ImageCache, source, grid: bool = False, parent=None):
        super().__init__(parent)
        self.model_ = PhotoListModel(self)
        self.setModel(self.model_)
        size = QSize(300, 230) if grid else QSize(132, 106 + HEADER)
        self.delegate = PhotoDelegate(cache, source, "grid" if grid else "thumb", size, not grid, self)
        self.setItemDelegate(self.delegate)
        self.setSelectionMode(QAbstractItemView.NoSelection)
        self.setFocusPolicy(Qt.NoFocus)
        self.setUniformItemSizes(grid)              # 필름스트립은 칸 크기가 사진마다 다름
        self.setMouseTracking(False)
        self.setStyleSheet(f"QListView {{ background: {theme.PANEL}; border: none; }}")
        if grid:
            self.setViewMode(QListView.IconMode)
            self.setResizeMode(QListView.Adjust)
            self.setMovement(QListView.Static)
            self.setSpacing(4)
        else:
            self.setFlow(QListView.LeftToRight)
            self.setWrapping(False)
            self.setHorizontalScrollMode(QAbstractItemView.ScrollPerPixel)
            self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)   # 휠·클릭·자동 가운데 정렬로 이동
            self.setFixedHeight(size.height() + 16)
        cache.loaded.connect(lambda kind, _path: kind == self.delegate.kind and self.viewport().update())

    def set_photos(self, photos, groups) -> None:
        self.model_.set_photos(photos, groups)
        self._fit_grid()

    def _fit_grid(self) -> None:
        """그리드: 사진 수에 맞춰 칸이 화면을 최대한 채우도록 크기 조절."""
        if self.viewMode() != QListView.IconMode:
            return
        n = max(1, self.model_.rowCount())
        area = self.viewport().size()
        W, H = area.width() - 24, area.height() - 24     # 스크롤바가 생기지 않게 여유
        # 세로 사진(회전 정보 6, 8)이 더 많으면 세로로 긴 칸
        portrait = sum(p.meta.get("Orientation") in (6, 8) for p in self.model_.photos)
        ratio = 2 / 3 if portrait * 2 > n else 1.5     # 칸의 가로/세로 비율
        best = QSize(150, int(150 / ratio))
        for cols in range(1, n + 1):
            rows = -(-n // cols)                       # 올림 나눗셈
            w = W // cols - 8
            h = H // rows - 8
            w = min(w, int(h * ratio))
            if w > best.width():
                best = QSize(w, int(w / ratio))
        self.delegate.size = best
        self.setGridSize(QSize(best.width() + 8, best.height() + 8))
        self.doItemsLayout()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_grid()

    def set_current(self, photo, group: int) -> None:
        self.delegate.current = photo
        self.delegate.current_group = group
        if self.delegate.strip:
            self.doItemsLayout()                    # 펼친 그룹·대표 사진이 바뀌면 칸 크기도 바뀜
        if photo in self.model_.photos:
            self.scrollTo(self.model_.index(self.model_.photos.index(photo)),
                          QAbstractItemView.PositionAtCenter)
        self.viewport().update()

    def mousePressEvent(self, event) -> None:
        index = self.indexAt(event.position().toPoint())
        if index.isValid():
            self.clicked_photo.emit(index.data(Qt.UserRole))

    def wheelEvent(self, event) -> None:
        # 스트립 위에서 세로 휠 → 가로 스크롤
        d = event.angleDelta().y() or event.angleDelta().x()
        bar = self.horizontalScrollBar() if self.flow() == QListView.LeftToRight else self.verticalScrollBar()
        bar.setValue(bar.value() - d)
        event.accept()
