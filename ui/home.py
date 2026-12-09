"""폴더 탭 — Finder 계층(컬럼) 보기로 폴더를 고르고, 상태를 보고, 준비·마무리 작업을 한다.

    ┌ 사이드바 ──────┬ 컬럼 보기 ─────────────────────────┬ 선택한 폴더 ─────┐
    │ 카드에서 가져오기 │ 사진 ▸ │ 2025 ▸ │ 25-06-14 르망 ●  │ [대표 사진]      │
    │ 위치            │ 홈   ▸ │        │ 25-06-15 ●       │ 25-06-14 르망    │
    │  사진 · 홈 …    │        │        │ 25-07-02         │ 셀렉 34% …      │
    │ 최근            │        │        │                  │ [  셀렉 시작  ]  │
    │  ▢ 25-06-14…   │        │        │                  │ 준비 · 마무리    │
    │ 캐시 1.1GB      │        │        │                  │ ▓▓▓░ 진행률      │
    └────────────────┴──────────────────────────────────┴─────────────────┘
    ● = 셀렉 DB가 있는(작업한 적 있는) 폴더

폴더를 고르기만 해서는 아무것도 만들거나 바꾸지 않는다 (core.store.folder_summary).
"""
from __future__ import annotations

from ui.i18n import tr
from ui.sizes import SizeCache, human, human_size

import shutil
import sys
import unicodedata
from pathlib import Path

from PySide6.QtCore import QUrl, QDir, QFileInfo, QModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImageReader, QPainter, QPixmap
from PySide6.QtWidgets import (QMenu, QComboBox, QAbstractItemView, QAbstractSpinBox, QCheckBox, QColumnView, QDialog, QDoubleSpinBox, QFileDialog,
                               QFileIconProvider, QFileSystemModel, QHBoxLayout, QLabel, QListWidget,
                               QListWidgetItem, QMainWindow, QMessageBox, QProgressBar, QPushButton,
                               QSizePolicy, QSplitter, QStyledItemDelegate, QVBoxLayout, QWidget)

from core.config import Config
from core.db import DB_NAME, OLD_DB_NAMES
from core.extract import extract_jpegs, needs_jpeg
from core.finalize import apply_finalize, plan_finalize
from core.grouping import DEFAULT_GAP
from core.importer import find_cards, read_source, run_import
from core.library import Library
from core.organize import apply_moves, plan_moves
from core.proxy import FULL, SMALL, ProxyStore
from core.scanner import count_files
from core.store import folder_cover, folder_summary
from ui import theme
from ui.importer import ImportDialog
from ui.jobs import Job


def _places() -> list[tuple[str, Path]]:
    import os
    import string
    home = Path.home()
    places = [(tr(tr("사진")), home / "Pictures"), (tr(tr("홈")), home), (tr(tr("데스크탑")), home / "Desktop")]
    if os.name == "nt":                                  # Windows: 드라이브 문자
        for d in string.ascii_uppercase[2:]:
            root = Path(f"{d}:/")
            if root.exists():
                places.append((f"{d}:", root))
        return [(name, p) for name, p in places if p.is_dir()]
    volumes = Path("/Volumes")
    if volumes.is_dir():
        for v in sorted(volumes.iterdir()):
            if v.is_symlink():          # 'Macintosh HD' → / 링크는 제외
                continue
            places.append((v.name, v))
    return [(name, p) for name, p in places if p.is_dir()]


class _DbMarkDelegate(QStyledItemDelegate):
    """컬럼 보기에서 셀렉 DB가 있는 폴더 이름 오른쪽에 호박색 점."""

    def __init__(self, fs: QFileSystemModel, sizes, is_done, parent=None):
        super().__init__(parent)
        self.fs = fs
        self.sizes = sizes                    # 폴더 용량: 같은 폴더 안에서 남은 용량이 클수록 빨강, 작을수록 초록
        self.is_done = is_done                # 함수: '셀렉 완료' 표시한 폴더인지 (⚑, 색 계산에서 빠짐)
        self._range: dict[str, tuple[int, int]] = {}    # 부모 폴더 → (가장 작은, 가장 큰 남은 용량)
        sizes.ready.connect(lambda *_: self._range.clear())
        self._known: dict[str, bool] = {}

    def forget(self, path: str) -> None:
        self._known.pop(path, None)
        self._range.clear()

    def has_db(self, path: str) -> bool:
        if path not in self._known:
            self._known[path] = any((Path(path) / n).exists() for n in (DB_NAME, *OLD_DB_NAMES))
        return self._known[path]

    def _size_text(self, index: QModelIndex) -> str:
        path = self.fs.filePath(index)
        if not self.fs.isDir(index):
            return human(self.fs.size(index))
        if self.sizes.skipped(path):
            return ""
        sz = self.sizes.get(path)
        text = "…" if sz is None else human_size(sz)
        return ("⚑ " if self.is_done(path) else "") + text

    def _size_color(self, index: QModelIndex):
        """남은(셀렉 안 한) 용량을 같은 폴더 안 최솟값~최댓값 사이에서: 큰 쪽 빨강 → 작은 쪽 초록."""
        path = self.fs.filePath(index)
        if not self.fs.isDir(index) or self.is_done(path):
            return theme.qcolor(theme.FAINT)
        sz = self.sizes.get(path)
        if sz is None or sz.pending <= 0:
            return theme.qcolor(theme.FAINT)
        parent = index.parent()
        key = self.fs.filePath(parent)
        rng = self._range.get(key)
        if rng is None:
            vals = []
            for r in range(self.fs.rowCount(parent)):
                child = self.fs.index(r, 0, parent)
                cp = self.fs.filePath(child)
                if self.fs.isDir(child) and not self.is_done(cp):
                    c = self.sizes.get(cp)
                    if c is not None and c.pending > 0:
                        vals.append(c.pending)
            rng = (min(vals), max(vals)) if len(vals) > 1 else (0, 0)
            self._range[key] = rng
        lo, hi = rng
        if hi <= lo:
            return theme.qcolor(theme.FAINT)
        t = 1 - (sz.pending - lo) / (hi - lo)          # 가장 큼 → 0(빨강), 가장 작음 → 1(초록)
        c = QColor(theme.red_to_green(t))
        c.setAlpha(215)
        return c

    def initStyleOption(self, option, index: QModelIndex) -> None:
        super().initStyleOption(option, index)
        # 이름이 길면 용량 글씨와 겹치지 않게 미리 줄임
        reserve = option.fontMetrics.horizontalAdvance(self._size_text(index)) + 48 + option.decorationSize.width()
        option.text = option.fontMetrics.elidedText(option.text, Qt.ElideRight, max(40, option.rect.width() - reserve))

    def paint(self, p: QPainter, option, index: QModelIndex) -> None:
        super().paint(p, option, index)
        text = self._size_text(index)
        p.save()
        f = option.font
        f.setPointSizeF(f.pointSizeF() * 0.85)
        p.setFont(f)
        r = option.rect.adjusted(0, 0, -34, 0)                         # ● 와 ▸ 자리 비우기
        if text.startswith("⚑ "):                                      # 완료 깃발은 초록, 용량은 회색
            size_txt = text[2:]
            p.setPen(theme.qcolor(theme.FAINT))
            p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, size_txt)
            w = p.fontMetrics().horizontalAdvance(size_txt + " ")
            p.setPen(theme.qcolor(theme.PASS))
            p.drawText(r.adjusted(0, 0, -w, 0), Qt.AlignRight | Qt.AlignVCenter, "⚑")
        else:
            p.setPen(self._size_color(index))
            p.drawText(r, Qt.AlignRight | Qt.AlignVCenter, text)
        p.restore()
        if self.has_db(self.fs.filePath(index)):
            p.save()
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(theme.qcolor(theme.ACCENT))
            r = option.rect
            p.drawEllipse(r.right() - 26, r.center().y() - 3, 7, 7)   # 오른쪽 ▸ 화살표 앞
            p.restore()


class _Columns(QColumnView):
    """Finder 컬럼 보기: 각 칸 오른쪽에 얇은 선, 스크롤바는 필요할 때만."""

    def createColumn(self, index):
        view = super().createColumn(index)
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        view.setStyleSheet(f"QListView {{ border: none; border-right: 1px solid {theme.LINE}; }}")
        view.setEditTriggers(QAbstractItemView.NoEditTriggers)
        return view


def _section(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("section")
    return label


def _row(text: str, name: str = "row") -> QPushButton:
    b = QPushButton(text)
    b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    return b


class HomeWindow(QMainWindow):
    open_requested = Signal(str)        # 셀렉 탭을 열어 달라 (폴더 경로)

    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.store = ProxyStore(limit_gb=config.cache_limit_gb)
        self.folder: Path | None = None
        self.job: Job | None = None
        self._after_job = None
        self.before_change = None       # 셸이 넣어 줌: 파일을 바꾸기 전에 그 폴더의 셀렉 탭 닫기
        self.icons = QFileIconProvider()

        self.setWindowTitle("Proofsheet")
        self.resize(1300, 800)
        self.setAcceptDrops(True)

        # ===== 사이드바 =====
        self.btn_import = QPushButton(tr("카드에서 가져오기"))
        self.btn_import.setCursor(Qt.PointingHandCursor)
        self.places = QListWidget()
        self.places.setIconSize(QSize(16, 16))
        self.places.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.recent = QListWidget()
        self.recent.setIconSize(QSize(40, 28))
        self.cache_label = QLabel()
        self.cache_label.setObjectName("faint")
        self.btn_clear_cache = _row(tr("캐시 비우기"))

        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sv = QVBoxLayout(sidebar)
        sv.setContentsMargins(10, 12, 10, 10)
        sv.setSpacing(2)
        sv.addWidget(self.btn_import)
        sv.addWidget(_section(tr("위치")))
        sv.addWidget(self.places)
        sv.addWidget(_section(tr("최근")))
        sv.addWidget(self.recent, 1)
        sv.addSpacing(6)
        cache_row = QHBoxLayout()
        cache_row.setContentsMargins(10, 0, 0, 0)
        cache_row.addWidget(self.cache_label, 1)
        cache_row.addWidget(self.btn_clear_cache)
        sv.addLayout(cache_row)
        lang_row = QHBoxLayout()
        lang_row.setContentsMargins(10, 4, 0, 0)
        lang_row.addWidget(QLabel(tr("언어")))
        self.lang = QComboBox()
        for code, name in (("auto", tr("자동 (시스템)")), ("ko", "한국어"), ("en", "English")):
            self.lang.addItem(name, code)
        self.lang.setCurrentIndex(max(0, self.lang.findData(self.config.language)))
        self.lang.currentIndexChanged.connect(self._language_changed)
        lang_row.addWidget(self.lang, 1)
        sv.addLayout(lang_row)

        # ===== 컬럼 보기 =====
        self.fs = QFileSystemModel(self)
        self.fs.setFilter(QDir.AllDirs | QDir.NoDotAndDotDot)
        self.columns = _Columns()
        self.columns.setContextMenuPolicy(Qt.CustomContextMenu)      # 우클릭: Finder에서 열기
        self.columns.customContextMenuRequested.connect(self._column_menu)
        self.columns.setModel(self.fs)
        self.columns.setColumnWidths([220] * 24)
        self.columns.setResizeGripsVisible(False)
        self.sizes = SizeCache(lambda: self.config.done_folders, self)
        self.mark = _DbMarkDelegate(self.fs, self.sizes, self.is_done, self.columns)
        self.sizes.ready.connect(lambda *_: self.columns.viewport().update())
        self.sizes.ready.connect(self._size_ready)
        self.columns.setItemDelegate(self.mark)

        # ===== 선택한 폴더 (정보 패널) =====
        self.cover = QLabel()
        self.cover.setFixedSize(300, 200)
        self.cover.setAlignment(Qt.AlignCenter)
        self.cover.setStyleSheet(f"background: {theme.BASE}; border-radius: 6px; color: {theme.FAINT};")
        self.title = QLabel(tr("폴더를 고르세요"))
        self.title.setObjectName("h1")
        self.title.setWordWrap(True)
        self.path = QLabel(tr("가운데에서 사진 폴더를 고르거나, 폴더를 이 창에 끌어다 놓으세요."))
        self.path.setObjectName("faint")
        self.path.setWordWrap(True)
        self.path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.stats = QLabel()
        self.stats.setTextFormat(Qt.RichText)
        self.stats.setWordWrap(True)

        self.btn_start = QPushButton(tr("셀렉 시작"))
        self.btn_start.setObjectName("primary")
        self.btn_start.setCursor(Qt.PointingHandCursor)
        self.btn_scan = _row(tr("스캔해서 DB 만들기"))
        self.btn_cache = _row(tr("프록시를 SSD에 미리 만들기"))
        self.btn_extract = _row(tr("RAW에서 JPEG 꺼내기"))
        self.gap = QDoubleSpinBox()
        self.gap.setRange(0.1, 10.0)
        self.gap.setSingleStep(0.1)
        self.gap.setSuffix(tr(" 초"))
        self.gap.setValue(DEFAULT_GAP)
        self.gap.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.gap.setFixedWidth(70)
        self.btn_regroup = QPushButton(tr("다시 묶기"))
        self.gap_auto = QCheckBox(tr("자동"))
        self.gap_auto.setToolTip(tr("촬영 간격 분포를 보고 연사 안의 간격과 장면 사이 간격의 경계를 자동으로 찾아요"))
        self.btn_organize = _row(tr("Pass/Fail 폴더로 정리"))
        self.btn_flatten = _row(tr("정리 되돌리기"))
        self.btn_finalize = _row(tr("셀렉 마무리 — Fail 삭제, 미정은 JPEG만"), "danger")

        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.hide()
        self.job_label = QLabel()
        self.job_label.setObjectName("muted")
        self.job_label.setWordWrap(True)
        self.btn_cancel = QPushButton(tr("취소"))
        self.btn_cancel.hide()

        inspector = QWidget()
        inspector.setObjectName("inspector")
        inspector.setMinimumWidth(340)
        iv = QVBoxLayout(inspector)
        iv.setContentsMargins(20, 20, 20, 16)
        iv.setSpacing(4)
        iv.addWidget(self.cover, 0, Qt.AlignHCenter)
        iv.addSpacing(12)
        iv.addWidget(self.title)
        iv.addWidget(self.path)
        self.btn_reveal = QPushButton(tr("탐색기에서 열기") if sys.platform == "win32" else tr("Finder에서 열기"))
        self.btn_reveal.setObjectName("row")
        self.btn_reveal.clicked.connect(lambda: self.folder and self.open_in_finder(self.folder))
        reveal_row = QHBoxLayout()
        reveal_row.setContentsMargins(0, 0, 0, 0)
        reveal_row.addWidget(self.btn_reveal)
        self.btn_done = QPushButton()
        self.btn_done.setObjectName("row")
        self.btn_done.clicked.connect(lambda: self.folder and self.toggle_done(self.folder))
        reveal_row.addWidget(self.btn_done)
        reveal_row.addStretch(1)
        iv.addLayout(reveal_row)
        iv.addSpacing(10)
        iv.addWidget(self.stats)
        iv.addSpacing(14)
        iv.addWidget(self.btn_start)
        iv.addWidget(_section(tr("준비")))
        for b in (self.btn_scan, self.btn_cache, self.btn_extract):
            iv.addWidget(b)
        gap_row = QHBoxLayout()
        gap_row.setContentsMargins(10, 2, 0, 2)
        gap_label = QLabel(tr("연사로 볼 간격"))
        gap_row.addWidget(gap_label)
        gap_row.addWidget(self.gap_auto)
        gap_row.addWidget(self.gap)
        gap_row.addWidget(self.btn_regroup)
        gap_row.addStretch()
        iv.addLayout(gap_row)
        iv.addWidget(_section(tr("마무리")))
        for b in (self.btn_organize, self.btn_flatten, self.btn_finalize):
            iv.addWidget(b)
        iv.addStretch()
        job_row = QHBoxLayout()
        job_row.addWidget(self.bar, 1)
        job_row.addWidget(self.btn_cancel)
        iv.addLayout(job_row)
        iv.addWidget(self.job_label)

        split = QSplitter()
        split.setHandleWidth(1)
        split.setChildrenCollapsible(False)
        split.addWidget(sidebar)
        split.addWidget(self.columns)
        split.addWidget(inspector)
        split.setStretchFactor(1, 1)
        split.setSizes([220, 700, 360])
        self.setCentralWidget(split)

        # ===== 연결 =====
        self.recent.itemClicked.connect(lambda it: self._open_recent(it.data(Qt.UserRole)))
        self.recent.itemDoubleClicked.connect(lambda it: self.start(it.data(Qt.UserRole)))
        self.places.itemClicked.connect(lambda it: self._show_place(it.data(Qt.UserRole)))
        self.columns.clicked.connect(lambda idx: self.select_folder(self.fs.filePath(idx)))
        self.columns.doubleClicked.connect(lambda idx: self.start(self.fs.filePath(idx)))
        self.columns.selectionModel().currentChanged.connect(
            lambda idx, _prev: idx.isValid() and self.select_folder(self.fs.filePath(idx)))
        self.btn_start.clicked.connect(lambda: self.start())
        self.btn_scan.clicked.connect(lambda: self.run_scan())
        self.btn_cache.clicked.connect(self.run_cache)
        self.btn_extract.clicked.connect(self.run_extract)
        self.btn_organize.clicked.connect(lambda: self.run_organize(flatten=False))
        self.btn_flatten.clicked.connect(lambda: self.run_organize(flatten=True))
        self.btn_regroup.clicked.connect(lambda: self.run_regroup(auto=False))
        self.gap_auto.clicked.connect(self._gap_auto_clicked)
        self.btn_finalize.clicked.connect(self.run_finalize)
        self.btn_cancel.clicked.connect(lambda: self.job and self.job.cancel())
        self.btn_clear_cache.clicked.connect(self.clear_cache)
        self.btn_import.clicked.connect(lambda: self.import_card())   # clicked가 넘기는 True/False를 경로로 받지 않게

        self._pending_reveal = None
        self.fs.directoryLoaded.connect(self._directory_loaded)
        self._fill_lists()
        self._update_cache_label()
        self.refresh_panel()
        self._restore_browser()

    # ---------- 사이드바 목록 ----------

    def _fill_lists(self) -> None:
        self.recent.clear()
        for f in self.config.recent_folders:
            p = Path(f)
            it = QListWidgetItem(p.name)
            it.setData(Qt.UserRole, f)
            it.setToolTip(str(p))
            pix = self._cover_pixmap(p, QSize(40, 28))
            if pix is not None:
                it.setIcon(QIcon(pix))
            if not p.is_dir():
                it.setForeground(theme.qcolor(theme.FAINT))
                it.setToolTip(f"{p}\n" + tr("지금은 찾을 수 없어요 — 외장하드가 빠졌을 수 있어요"))
            self.recent.addItem(it)
        self.places.clear()
        for name, p in _places():
            it = QListWidgetItem(self.icons.icon(QFileInfo(str(p))), name)
            it.setData(Qt.UserRole, str(p))
            self.places.addItem(it)
        self.places.setFixedHeight(self.places.count() * 28 + 6)   # 스크롤 없이 다 보이게
        current = self.fs.rootPath()
        for i in range(self.places.count()):                 # 지금 보는 위치 표시 유지
            item = self.places.item(i)
            item.setSelected(item.data(Qt.UserRole) == current)

    def _cover_pixmap(self, folder: Path, size: QSize) -> QPixmap | None:
        """폴더 대표 사진 (Pass 중 별점 높은 것). 외장하드가 빠져 있어도 SSD 캐시에 있으면 보여줌."""
        try:
            path = folder_cover(folder, self.store)
        except OSError:
            path = None
        if path is None:
            return None
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        img = reader.read()
        if img.isNull():
            return None
        return QPixmap.fromImage(img.scaled(size * 2, Qt.KeepAspectRatio, Qt.SmoothTransformation))

    def _open_recent(self, folder: str) -> None:
        """최근 폴더를 누르면 컬럼 보기도 그 폴더까지 펼쳐서 보여줌."""
        p = Path(folder)
        if not p.is_dir():
            self.select_folder_offline(p)
            return
        place = next((str(pl) for _n, pl in _places() if p.is_relative_to(pl) and pl != Path.home()),
                     str(p.parent))
        self._show_place(place)
        self.select_folder(p)
        self._pending_reveal = str(p)
        self._reveal(str(p))

    def select_folder_offline(self, p: Path) -> None:
        """하드가 빠진 최근 폴더: 이름만 보여주고 작업 버튼은 끔."""
        self.folder = None
        self.title.setText(p.name)
        self.path.setText(f"{p}\n" + tr("지금은 찾을 수 없어요. 외장하드를 연결하면 이어서 작업할 수 있어요."))
        pix = self._cover_pixmap(p, self.cover.size())
        self.cover.setPixmap(pix.scaled(self.cover.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                             if pix is not None else QPixmap())
        self.stats.setText("")
        for b in self._action_buttons():
            b.setEnabled(False)

    def _show_place(self, path: str) -> None:
        root = self.fs.setRootPath(path)
        self.columns.setRootIndex(root)
        if self.config.browser_root != path:
            self.config.browser_root = path
            self.config.save()
        for i in range(self.places.count()):       # 사이드바 '위치'에서도 표시
            item = self.places.item(i)
            item.setSelected(item.data(Qt.UserRole) == path)

    def _restore_browser(self) -> None:
        """지난번에 보던 위치와 고른 폴더로 돌아가기."""
        root = self.config.browser_root
        if root and Path(root).is_dir():
            self._show_place(root)
        elif self.places.count():
            self._show_place(self.places.item(0).data(Qt.UserRole))
        folder = self.config.browser_folder
        if folder and Path(folder).is_dir():
            root_now = self.config.browser_root or ""
            if not Path(folder).is_relative_to(root_now or "/"):     # 고른 폴더가 지금 위치 밖이면 위치부터 맞춤
                p = Path(folder)
                place = next((str(pl) for _n, pl in _places() if p.is_relative_to(pl) and pl != Path.home()),
                             str(Path.home()) if p.is_relative_to(Path.home()) else str(p.parent))
                self._show_place(place)
            self.select_folder(folder)
            self._pending_reveal = folder          # 컬럼이 다 읽히면 그 폴더까지 펼쳐서 보여줌
            self._reveal(folder)

    def _reveal(self, folder: str) -> None:
        """컬럼 보기에서 위치(루트)부터 folder 까지 한 단계씩 열어서 보여줌."""
        idx = self.fs.index(folder)
        if not idx.isValid():                       # Mac은 한글 이름을 자모로 나눠 저장(NFD)하기도 함
            for form in ("NFD", "NFC"):
                idx = self.fs.index(unicodedata.normalize(form, folder))
                if idx.isValid():
                    break
        if not idx.isValid():
            return
        chain = []
        root = self.columns.rootIndex()
        while idx.isValid() and idx != root:
            chain.append(idx)
            idx = idx.parent()
        for step in reversed(chain):                # 바깥 폴더부터 차례로 → 칸이 하나씩 열림
            self.columns.setCurrentIndex(step)

    def _directory_loaded(self, _path: str) -> None:
        if self._pending_reveal:
            self._reveal(self._pending_reveal)
            if self.columns.currentIndex() == self.fs.index(self._pending_reveal):
                self._pending_reveal = None

    def shutdown(self) -> None:
        """앱을 닫을 때: 돌고 있는 작업이 있으면 취소하고 끝날 때까지 기다림."""
        self.sizes.shutdown()                       # 폴더 용량 재기 멈춤 (안 그러면 창을 닫아도 안 꺼짐)
        if self.job is not None:
            self.job.cancel()
            self.job.wait()

    # ---------- 폴더 선택 / 상태 ----------

    def select_folder(self, path: str | Path) -> None:
        p = Path(path)
        if not p.is_dir():
            return
        self.folder = p
        if self.config.browser_folder != str(p):
            self.config.browser_folder = str(p)
            self.config.save()
        self.refresh_panel()

    def _size_ready(self, path: str, _size) -> None:
        if self.folder is not None and str(self.folder) == path:
            self.refresh_panel()

    def refresh_panel(self) -> None:
        f = self.folder
        busy = self.job is not None
        self.btn_import.setEnabled(not busy)
        self.btn_reveal.setEnabled(f is not None and f.is_dir())
        self.btn_done.setEnabled(f is not None)
        if f is not None:
            self.btn_done.setText(tr("셀렉 완료 표시 해제") if self.is_done(f) else tr("⚑ 셀렉 완료로 표시"))
        if f is None:
            for b in self._action_buttons():
                b.setEnabled(False)
            return
        self.title.setText(f.name)
        self.path.setText(str(f))
        self.mark.forget(str(f))
        self.columns.viewport().update()
        pix = self._cover_pixmap(f, self.cover.size())
        self._update_cache_label()
        for i in range(self.recent.count()):          # 최근 목록의 같은 폴더 썸네일도 갱신
            item = self.recent.item(i)
            if item.data(Qt.UserRole) == str(f) and pix is not None:
                item.setIcon(QIcon(pix))
        if pix is not None:
            self.cover.setPixmap(pix.scaled(self.cover.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        else:
            self.cover.setPixmap(QPixmap())
            self.cover.setText(tr("대표 사진은 셀렉을 시작하면 생겨요"))
        nef, jpg = count_files(f)
        s = folder_summary(f, self.store.root)

        def row(key: str, value: str) -> str:
            return (f"<tr><td style='color:{theme.FAINT}; padding:2px 14px 2px 0'>{key}</td>"
                    f"<td style='padding:2px 0'>{value}</td></tr>")
        files = (tr("RAW {n}장", n=nef) + (tr(", JPG {n}장", n=jpg) if jpg else "") if nef
                 else tr("JPG {n}장", n=jpg) if jpg else "—")
        rows = [row(tr("파일"), files)]
        size = self.sizes.get(str(f))
        try:
            free = human(shutil.disk_usage(f).free)
        except OSError:
            free = "?"
        if size is None:
            size_txt = "…"
        else:
            size_txt = human_size(size)
            if self.is_done(str(f)):
                size_txt = f"<span style='color:{theme.PASS}'>⚑ " + tr("셀렉 완료") + "</span> &nbsp;" + size_txt
            elif size.pending < size.total:
                size_txt += f"<span style='color:{theme.DIM}'> &nbsp;(" + tr("셀렉할 것 {s}", s=human(size.pending)) + ")</span>"
        rows.append(row(tr("용량"), size_txt + f"<span style='color:{theme.DIM}'> &nbsp;·&nbsp; "
                        + tr("디스크 여유 {free}", free=free) + "</span>"))
        if s.has_db:
            done = s.total - s.undecided
            pct = round(done / s.total * 100) if s.total else 0
            rows.append(row(tr("셀렉"), f"<span style='color:{theme.PASS}'>✓ {s.pick}</span>&nbsp;&nbsp; "
                                    f"<span style='color:{theme.FAIL}'>✗ {s.reject}</span>&nbsp;&nbsp; "
                                    f"<span style='color:{theme.DIM}'>{tr('미정')} {s.undecided}</span>"
                                    f"&nbsp;&nbsp; <b>{pct}%</b>"))
            rows.append(row(tr("연사"), tr("{n}개 그룹", n=s.groups)))
            if s.survival is not None:
                rows.append(row(tr("생존률"), f"<b>{s.survival * 100:.0f}%</b>"
                                + f"<span style='color:{theme.DIM}'> &nbsp;({s.pick}/{s.pick + s.reject})</span>"))
            try:
                free = shutil.disk_usage(f).free
            except OSError:
                free = None
            space = tr("{a:.1f}GB 중 {b:.1f}GB 확보", a=s.bytes_total / 1e9, b=s.bytes_freed / 1e9)
            if free is not None:
                space += f"<br><span style='color:{theme.DIM}'>" + tr("디스크 여유 {a:.0f} → {b:.0f}GB",
                                                                     a=free / 1e9, b=(free + s.bytes_freed) / 1e9) + "</span>"
            rows.append(row(tr("마무리하면"), space))
            extras = []
            if s.rated:
                extras.append(tr("별점 {n}장", n=s.rated))
            if s.tags:
                extras.append(tr("태그 {n}종", n=s.tags))
            if extras:
                rows.append(row(tr("표시"), ", ".join(extras)))
            rows.append(row(tr("SSD 캐시"), f"{s.cached}/{s.total}" + (" ✓" if s.cached == s.total and s.total else "")))
            if s.organized:
                rows.append(row(tr("정리"), tr("RAW / JPEG 폴더로 정리됨")))
            self.gap.setValue(s.gap if s.gap is not None else DEFAULT_GAP)
            self.gap_auto.setChecked(s.gap_auto)
            note = ""
        else:
            self.gap.setValue(DEFAULT_GAP)
            note = (tr("아직 스캔하지 않았어요. 셀렉 시작을 누르면 먼저 스캔해요.") if nef + jpg
                    else tr("이 폴더엔 사진이 없어요. 날짜 폴더를 골라 주세요."))
        self.stats.setText(f"<table cellspacing=0>{''.join(rows)}</table>"
                           + (f"<p style='color:{theme.DIM}'>{note}</p>" if note else ""))

        has_photos = nef + jpg > 0
        self.btn_start.setEnabled(has_photos and not busy)
        self.btn_scan.setEnabled(has_photos and not busy)
        for b in (self.btn_cache, self.btn_organize, self.btn_finalize):
            b.setEnabled(s.has_db and not busy)
        self.gap_auto.setEnabled(s.has_db and not busy)
        manual_ok = s.has_db and not busy and not self.gap_auto.isChecked()
        self.gap.setEnabled(manual_ok)
        self.btn_regroup.setEnabled(manual_ok)
        self.btn_extract.setEnabled(s.has_db and nef > jpg and not busy)
        self.btn_flatten.setEnabled(s.has_db and s.organized and not busy)

    def _action_buttons(self):
        return (self.btn_start, self.btn_scan, self.btn_cache, self.btn_extract,
                self.btn_organize, self.btn_flatten, self.btn_regroup, self.btn_finalize)

    def _update_cache_label(self) -> None:
        n, size = self.store.usage()
        self.cache_label.setText(tr("SSD 캐시 {a:.1f} / {b:.0f}GB", a=size / 1e9, b=self.config.cache_limit_gb))
        self.cache_label.setToolTip(tr("사진 약 {n}장 분량의 미리보기", n=n // 2))

    # ---------- 작업 실행 ----------

    def _run(self, title: str, fn, after=None) -> None:
        if self.job is not None:
            return
        self.job = Job(title, fn, self)
        self._after_job = after
        self.job.progress.connect(self._on_progress)
        self.job.succeeded.connect(self._on_done)
        self.job.failed.connect(self._on_failed)
        self.bar.setRange(0, 0)
        self.bar.show()
        self.btn_cancel.show()
        self.job_label.setText(f"{title}…")
        self.refresh_panel()
        self.job.start()

    def _on_progress(self, done: int, total: int, text: str) -> None:
        self.bar.setRange(0, max(total, 1))
        self.bar.setValue(done)
        self.job_label.setText(f"{self.job.title}: {text} {done}/{total}" if text
                               else f"{self.job.title}: {done}/{total}")

    def _finish(self) -> None:
        self.job.wait()
        self.job = None
        self.bar.hide()
        self.btn_cancel.hide()
        self._update_cache_label()
        self.sizes.forget(str(self.folder) if self.folder else "")   # 지우거나 옮겼으면 용량 다시 재기
        if self.folder is None:
            self.sizes.forget("")
        self.refresh_panel()

    def _on_done(self, result) -> None:
        title = self.job.title
        after = self._after_job
        self._finish()
        self.job_label.setText(tr("{t} 완료", t=title) + (f" — {result}" if isinstance(result, str) else ""))
        if after:
            after()

    def _on_failed(self, message: str) -> None:
        title = self.job.title
        self._finish()
        self.job_label.setText(f"<span style='color:{theme.FAIL}'>" + tr("{t} 실패: {m}", t=title, m=message) + "</span>")

    # --- 개별 작업 ---

    def run_scan(self, after=None) -> None:
        folder = self.folder

        def work(progress, cancelled):
            with Library(folder, create=True) as lib:
                r = lib.scan(progress=lambda d, t: progress(d, t, tr("EXIF 읽기")))
            return tr("사진 {t}장, 새로 {n} · 변경 {u}", t=r.total, n=r.new, u=r.updated)
        self._run(tr("스캔"), work, after)

    def run_cache(self) -> None:
        folder, store = self.folder, self.store

        def work(progress, cancelled):
            with Library(folder) as lib:
                photos = lib.photos()
            made = 0
            for kind, label in ((SMALL, tr("작은 미리보기")), (FULL, tr("원본 크기"))):
                for i, p in enumerate(photos, 1):
                    if cancelled():
                        return tr("취소함 (새로 {n}개)", n=made)
                    if store.get(p, kind) is None and store.build(p, kind) is not None:
                        made += 1
                    if i % 5 == 0 or i == len(photos):
                        progress(i, len(photos), label)
            store.evict(keep={store.path(p, k) for p in photos for k in (SMALL, FULL)})
            return tr("새로 만든 프록시 {n}개", n=made)
        self._run(tr("프록시 만들기"), work)

    def run_extract(self) -> None:
        folder = self.folder
        if self.before_change:
            self.before_change(folder)

        def work(progress, cancelled):
            with Library(folder) as lib:
                todo = needs_jpeg(lib.photos())
                made, failed = extract_jpegs(lib, todo, progress=lambda tag, d, t: progress(d, t, tag))
                lib.scan()
            return tr("JPEG {n}장", n=len(made)) + (tr(", 실패 {n}장", n=len(failed)) if failed else "")
        self._run(tr("JPEG 꺼내기"), work)

    def _gap_auto_clicked(self, checked: bool) -> None:
        if checked:
            self.run_regroup(auto=True)             # 자동으로 바꾸면 바로 다시 묶음
        else:
            self.gap.setEnabled(True)               # 수동: 값을 고친 뒤 '다시 묶기'
            self.btn_regroup.setEnabled(True)

    def run_regroup(self, auto: bool = False) -> None:
        folder, gap = self.folder, None if auto else self.gap.value()
        if self.before_change:
            self.before_change(folder)              # 열려 있는 셀렉 탭은 저장하고 닫기 (그룹이 바뀌므로)

        def work(progress, cancelled):
            with Library(folder) as lib:
                used = lib.regroup(gap)
                bursts = lib.bursts()
            n = sum(len(b) > 1 for b in bursts)
            return tr("{s}초", s=used) + (tr(" (자동)") if auto else "") + tr(" — 연사 {n}개", n=n)
        self._run(tr("다시 묶기"), work)

    def run_organize(self, flatten: bool) -> None:
        if self.before_change:
            self.before_change(self.folder)
        with Library(self.folder) as lib:
            moves = plan_moves(lib, flatten=flatten)
            if not moves:
                QMessageBox.information(self, "Proofsheet", tr("옮길 파일이 없어요. 이미 그 상태예요."))
                return
            summary: dict[str, int] = {}
            for m in moves:
                dest = m.dst.parent.relative_to(lib.root).as_posix()
                dest = tr("(폴더 바로 아래)") if dest == "." else dest
                summary[dest] = summary.get(dest, 0) + 1
        text = "\n".join(f"  {k:<14} {v}" for k, v in sorted(summary.items()))
        title = tr("정리 되돌리기") if flatten else tr("결과 정리")
        if QMessageBox.question(self, title, tr("파일 {n}개를 옮길까요?", n=len(moves)) + f"\n\n{text}\n\n"
                                + tr("같은 폴더 안에서 이동만 하고, 지우거나 덮어쓰지 않아요.")) != QMessageBox.Yes:
            return
        folder = self.folder

        def work(progress, cancelled):
            with Library(folder) as lib:
                done, skipped = apply_moves(lib, plan_moves(lib, flatten=flatten))
            return tr("옮김 {n}개", n=len(done)) + (tr(", 건너뜀 {n}개", n=len(skipped)) if skipped else "")
        self._run(title, work)

    def run_finalize(self) -> None:
        """Pass는 RAW 보관, Fail은 삭제, 미정은 JPEG만 보관 — 확인을 받고 휴지통으로."""
        folder = self.folder
        if self.before_change:
            self.before_change(folder)              # 이 폴더를 셀렉 중이면 저장하고 닫기

        def describe(delete_pass_jpeg: bool) -> tuple[str, object]:
            with Library(folder) as lib:
                plan = plan_finalize(lib, delete_pass_jpeg)
            m = plan.summary()
            lines = [f"<b style='color:{theme.PASS}'>" + tr("✓ Pass {n}장</b> — RAW 보관", n=m['pass'])
                     + (tr(" (JPEG는 삭제)") if delete_pass_jpeg else tr(" (JPEG도 보관)")),
                     f"<b style='color:{theme.FAIL}'>" + tr("✗ Fail {n}장</b> — RAW·JPEG 삭제", n=m['fail']),
                     f"<b style='color:{theme.DIM}'>" + tr("· 미정 {n}장</b> — JPEG만 남기고 RAW 삭제", n=m['undecided'])
                     + ("<br>&nbsp;&nbsp;&nbsp;" + tr("(JPEG가 없는 {n}장은 RAW 안의 JPEG를 먼저 꺼내 저장)", n=m['extract'])
                        if m["extract"] else ""),
                     "",
                     tr("휴지통으로 보낼 파일 <b>{n}개 · {gb:.1f}GB</b>", n=m['files'], gb=m['bytes'] / 1e9),
                     f"<span style='color:{theme.DIM}'>" + tr("휴지통을 비우기 전까지는 되살릴 수 있어요. "
                     "용량은 휴지통을 비울 때 확보돼요.") + "</span>"]
            if m["undecided"]:
                lines.insert(0, f"<span style='color:{theme.ACCENT}'>" + tr("⚠ 아직 미정인 사진이 {n}장 있어요. "
                                "미정도 RAW가 지워져요.", n=m['undecided']) + "</span><br>")
            return "<br>".join(lines), plan

        box = QMessageBox(self)
        box.setWindowTitle(tr("셀렉 마무리"))
        box.setTextFormat(Qt.RichText)
        check = QCheckBox(tr("Pass 사진의 JPEG도 지우기 (RAW만 남김)"))
        box.setCheckBox(check)
        state = {}
        def update():
            text, plan = describe(check.isChecked())
            box.setText(text)
            state["plan"] = plan
        check.toggled.connect(update)
        update()
        box.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        box.button(QMessageBox.Ok).setText(tr("휴지통으로 보내기"))
        box.button(QMessageBox.Cancel).setText(tr("취소"))
        if box.exec() != QMessageBox.Ok:
            return
        delete_pass_jpeg = check.isChecked()

        def work(progress, cancelled):
            with Library(folder) as lib:
                plan = plan_finalize(lib, delete_pass_jpeg)     # 확인 뒤 다시 계산 (그사이 바뀌었을 수 있음)
                moved, problems = apply_finalize(lib, plan, progress=lambda d, t: progress(d, t, tr("휴지통으로")),
                                                 cancelled=cancelled)
            return (tr("휴지통으로 {n}개 ({gb:.1f}GB)", n=moved, gb=plan.trash_bytes / 1e9)
                    + (tr(", 확인 필요 {n}건: {p}", n=len(problems), p=problems[0]) if problems else ""))
        self._run(tr("셀렉 마무리"), work, lambda: self.toggle_done(folder, True))

    def open_in_finder(self, folder) -> None:
        """Finder(Mac) / 탐색기(Windows)로 그 폴더 열기."""
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def _column_menu(self, pos) -> None:
        idx = self.columns.indexAt(pos)
        if not idx.isValid():
            return
        path = self.fs.filePath(idx)
        menu = QMenu(self)
        menu.addAction(tr("탐색기에서 열기") if sys.platform == "win32" else tr("Finder에서 열기"),
                       lambda: self.open_in_finder(path))
        menu.addAction(tr("셀렉 완료 표시 해제") if self.is_done(path) else tr("⚑ 셀렉 완료로 표시"),
                       lambda: self.toggle_done(path))
        menu.exec(self.columns.viewport().mapToGlobal(pos))

    # ---------- 셀렉 완료 표시 ----------

    def is_done(self, path) -> bool:
        return str(path) in self.config.done_folders

    def toggle_done(self, path, value: bool | None = None) -> None:
        """⚑ 셀렉 완료: 크기 옆에 깃발, 남은 용량 색 계산에서 빠짐. 마무리하면 자동으로 켜짐."""
        path = str(path)
        on = (not self.is_done(path)) if value is None else value
        if on and path not in self.config.done_folders:
            self.config.done_folders.append(path)
        elif not on and path in self.config.done_folders:
            self.config.done_folders.remove(path)
        else:
            return
        self.config.save()
        self.sizes.forget(path)
        self.mark.forget(path)
        self.columns.viewport().update()
        self.refresh_panel()

    def _language_changed(self) -> None:
        self.config.language = self.lang.currentData()
        self.config.save()
        QMessageBox.information(self, "Proofsheet", tr("언어는 다시 열면 바뀌어요.")
                                + "\nLanguage changes after restarting Proofsheet.")

    def clear_cache(self) -> None:
        if QMessageBox.question(self, tr("캐시 비우기"), tr("SSD 프록시 캐시를 전부 지울까요?\n"
                                "(사진 원본과 셀렉 결과는 그대로이고, 캐시는 다시 만들 수 있어요)")) == QMessageBox.Yes:
            self.store.clear()
            self._update_cache_label()
            self.refresh_panel()

    # ---------- 카드에서 가져오기 ----------

    def import_card(self, source: Path | None = None, dest_root: Path | None = None) -> None:
        """① 카드 고르기 → ② 가져갈 곳 → ③ 카드 읽기(뒤에서) → ④ 확인 창 → ⑤ 복사(뒤에서) → ⑥ 스캔."""
        if self.job is not None:
            return
        if source is None:
            cards = find_cards()
            if len(cards) == 1:
                source = cards[0] / "DCIM"
            else:
                start = "/Volumes" if Path("/Volumes").is_dir() else str(Path.home())
                picked = QFileDialog.getExistingDirectory(self, tr("가져올 카드(또는 폴더)"), start)
                if not picked:
                    return
                source = Path(picked)
        if dest_root is None:
            saved = Path(self.config.import_root) if self.config.import_root else None
            if saved and saved.is_dir():
                dest_root = saved
            else:
                picked = QFileDialog.getExistingDirectory(
                    self, tr("가져갈 곳 — 날짜 폴더들을 만들 하드디스크 폴더"), str(Path.home()))
                if not picked:
                    return
                dest_root = Path(picked)

        def read(progress, cancelled):
            return read_source(source, progress=lambda d, t: progress(d, t, tr("촬영 정보 읽기")))
        self._run(tr("카드 읽기"), read, after=None)
        self.job.succeeded.connect(lambda photos: self._review_import(source, dest_root, photos))

    def _review_import(self, source: Path, dest_root: Path, photos: list) -> None:
        if not photos:
            QMessageBox.information(self, "Proofsheet", tr("{src} 에서 사진을 찾지 못했어요.", src=source))
            return
        dlg = ImportDialog(source, dest_root, photos, self.config.folder_format,
                           self.config.day_start_hour, self)
        if dlg.exec() != QDialog.Accepted or dlg.plan is None:
            return
        plan = dlg.plan
        self.config.import_root = str(dlg.dest_root)     # 다음에도 같은 곳으로
        self.config.save()

        def copy(progress, cancelled):
            mb = max(plan.total_bytes // 1_000_000, 1)
            copied, problems = run_import(
                plan, progress=lambda d, t: progress(d // 1_000_000, mb, tr("MB 복사")), cancelled=cancelled)
            # 가져온 날짜 폴더마다 바로 스캔해 두기 (셀렉 시작이 빨라지게)
            for day in plan.days:
                folder = plan.dest_root / day.folder_name
                if day.tasks and folder.is_dir() and not cancelled():
                    with Library(folder, create=True) as lib:
                        lib.scan()
            self._imported = [str(plan.dest_root / d.folder_name) for d in plan.days if d.tasks]
            return tr("{n}개 복사", n=copied) + (tr(", 문제 {n}건: {p}", n=len(problems), p=problems[0]) if problems else "")

        self._imported = []
        self._run(tr("가져오기"), copy, after=self._after_import)

    def _after_import(self) -> None:
        for f in reversed(self._imported):
            self.config.add_recent(f)
        self.config.save()
        self._fill_lists()
        if self._imported:
            self.select_folder(self._imported[0])

    # ---------- 셀렉 시작 ----------

    def start(self, path: str | Path | None = None) -> None:
        if path is not None:
            self.select_folder(path)
        if self.folder is None or self.job is not None:
            return
        folder = str(self.folder)
        self.config.add_recent(folder)
        self.config.save()
        self._fill_lists()
        # 스캔은 항상 먼저 (바뀐 게 없으면 순식간), 끝나면 셀렉 창 열기
        self.run_scan(after=lambda: self.open_requested.emit(folder))

    # ---------- 끌어다 놓기 ----------

    def dragEnterEvent(self, event) -> None:
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for url in event.mimeData().urls():
            p = Path(url.toLocalFile())
            if p.is_dir():
                self.select_folder(p)
                return
