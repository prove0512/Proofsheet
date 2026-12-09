"""메인 창. 화면 구성과 '키 → Session 메서드' 연결만 한다. 셀렉 로직은 core/session.py 에.

    ┌──────────────────────────────────────────┐
    │ 빠른 태그 바 (B)                           │
    ├──────────────────────────────────────────┤
    │                                          │
    │   큰 사진 (ImageView)  ↔  그룹 그리드 (Tab) │
    │                                          │
    ├──────────────────────────────────────────┤
    │ 필름스트립                                 │
    ├──────────────────────────────────────────┤
    │ 상태줄: 그룹·사진 정보 | 진행률             │
    └──────────────────────────────────────────┘
"""
from __future__ import annotations

from ui import i18n
from ui.i18n import tr

import numpy as np
from PySide6.QtCore import QByteArray, QEvent, QObject, QPoint, QPointF, Qt, QTimer, Signal
from PySide6.QtGui import (QAction, QColor, QImage, QImageReader, QKeySequence, QLinearGradient,
                           QPainter)
from PySide6.QtWidgets import (QApplication, QDockWidget, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow,
                               QPushButton, QStackedWidget, QVBoxLayout, QWidget)

from core.config import Config
from core.exif import describe
from core.models import PICK, REJECT, UNDECIDED
from core.proxy import FULL, SMALL, ProxyStore
from core.session import Session
from ui.caching import ProxyWorker
from ui import theme
from ui.images import ImageCache
from ui.keymap import Keymap
from ui.scopes import GAIN_STEPS, SCOPES, qimage_to_rgb
from ui.strip import PhotoStrip
from ui.tags import GROUP, QuickTagBar, TagInputDialog
from ui.viewer import ImageView
from ui.focus import FocusWorker
from ui.sounds import Sounds
from ui.metawriter import MetaWriter
from ui.overview import OverviewBar
from core.focus import af_raw_box, oriented_point

# 꾹 누르고 있어도 반복되면 안 되는 동작 (실수로 여러 장 셀렉 방지)
NO_REPEAT = {"pass", "fail", "fail_rest", "clear", "undo", "toggle_zoom", "toggle_grid", "compare", "zoom_af",
             "copy", "toggle_clip", "toggle_sound",
             "toggle_tagbar", "tag_input", "help", "toggle_guide", "toggle_advance",
             "toggle_info"} | set(SCOPES) | {f"rate_{n}" for n in range(6)} \
            | {f"quick_tag_{n}" for n in range(1, 10)}


HELP = """<b>왼손</b><br>
A / D  사진 (연사 그룹 안에서는 끝에서 처음으로 돎) &nbsp;·&nbsp; ⇧A / ⇧D  이전·다음 그룹<br>
F  Pass &nbsp;·&nbsp; R  Fail &nbsp;·&nbsp; C  미정 &nbsp;·&nbsp; G  그룹의 나머지 미정 → 전부 Fail, 다음 그룹<br>
W  A/B 비교 (왼쪽에 마지막 Pass 사진, 확대·이동 같이) &nbsp;·&nbsp; S  AF 지점 100% 확대<br>
1–5  별점 (같은 숫자 다시 누르면 해제) &nbsp;·&nbsp; 0  별점 지우기<br>
Space  화면 맞춤 ↔ 100% (마우스 위치) &nbsp;·&nbsp; Q / E  축소·확대<br>
Tab  그룹 그리드 &nbsp;·&nbsp; B  빠른 태그 바 &nbsp;·&nbsp; Enter  태그 입력 (⇧Enter 그룹 전체) &nbsp;·&nbsp; ⇧1–9  빠른 태그 &nbsp;·&nbsp; ⌥1–9  그룹 전체에 빠른 태그<br>
` (숫자 1 왼쪽)  Pass/Fail 후 자동으로 다음 사진 (그룹 끝에서는 멈춤)<br>
X  히스토그램 &nbsp;·&nbsp; ⇧X  클리핑 표시 &nbsp;·&nbsp; V  벡터스코프 &nbsp;·&nbsp; T  웨이브폼<br>
Y  메타데이터 패널 &nbsp;·&nbsp; Z  되돌리기 &nbsp;·&nbsp; ⌘C  JPEG 복사 &nbsp;·&nbsp; I  키·설정 &nbsp;·&nbsp; H  이 도움말<br><br>
<b>오른손</b><br>
휠  전체 사진 넘기기 &nbsp;·&nbsp; 가로 휠 / ⌥+휠  확대·축소 &nbsp;·&nbsp; 드래그  이동 &nbsp;·&nbsp; 스트립 클릭  이동"""



HELP_EN = """<b>Left hand</b><br>
A / D  photo (cycles inside a burst) &nbsp;·&nbsp; ⇧A / ⇧D  previous·next burst<br>
F  Pass &nbsp;·&nbsp; R  Fail &nbsp;·&nbsp; C  Undecided &nbsp;·&nbsp; G  undecided rest of burst → Fail, next burst<br>
W  A/B compare (last Pass on the left, zoom and pan linked) &nbsp;·&nbsp; S  zoom 100% at AF point<br>
1–5  rating (same number again clears) &nbsp;·&nbsp; 0  clear rating<br>
Space  fit ↔ 100% (at mouse) &nbsp;·&nbsp; Q / E  zoom out·in<br>
Tab  burst grid &nbsp;·&nbsp; B  quick tag bar &nbsp;·&nbsp; Enter  add tag (⇧Enter whole burst) &nbsp;·&nbsp; ⇧1–9  quick tags &nbsp;·&nbsp; Alt+1–9  quick tag on whole burst<br>
` (left of 1)  auto-advance after Pass/Fail (stops at the end of a burst)<br>
X  histogram &nbsp;·&nbsp; ⇧X  clipping &nbsp;·&nbsp; V  vectorscope &nbsp;·&nbsp; T  waveform<br>
Y  metadata panel &nbsp;·&nbsp; Z  undo &nbsp;·&nbsp; Ctrl/⌘C  copy JPEG &nbsp;·&nbsp; I  keys·settings &nbsp;·&nbsp; H  this help<br><br>
<b>Right hand</b><br>
Wheel  browse all photos &nbsp;·&nbsp; horizontal wheel / Alt+wheel  zoom &nbsp;·&nbsp; drag  pan &nbsp;·&nbsp; click strip  jump"""


def _red_to_green(t: float) -> str:
    """0 → 빨강, 0.5 → 앰버, 1 → 초록 (테마 색 사이를 부드럽게)."""
    stops = [(0.0, (0xe2, 0x60, 0x5c)), (0.6, (0xe3, 0xa3, 0x40)), (1.0, (0x57, 0xc2, 0x7f))]
    t = max(0.0, min(1.0, t))
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            k = (t - t0) / (t1 - t0)
            return "#" + "".join(f"{round(a + (b - a) * k):02x}" for a, b in zip(c0, c1))
    return "#57c27f"


class _EdgeHint(QWidget):
    """그룹의 마지막 사진일 때 사진 화면 오른쪽 끝에 옅은 회색 그라데이션 (= 여기가 끝)."""
    WIDTH = 90

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.hide()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        g = QLinearGradient(0, 0, self.width(), 0)
        g.setColorAt(0.0, QColor(255, 255, 255, 0))
        g.setColorAt(1.0, QColor(255, 255, 255, 38))
        p.fillRect(self.rect(), g)
        p.fillRect(self.width() - 2, 0, 2, self.height(), QColor(255, 255, 255, 60))   # 끝선
        p.end()


def LANG() -> str:
    return i18n.LANG


class MainWindow(QMainWindow):
    close_requested = Signal()                  # ⌘W → 셀렉 탭을 닫아 달라
    closed = Signal()

    def __init__(self, session: Session, config: Config):
        super().__init__()
        self._shut = False
        close_action = QAction(tr("닫기"), self, shortcut=QKeySequence("Ctrl+W"),
                               triggered=lambda: self.close_requested.emit())
        self.addAction(close_action)            # ⌘W 로 셀렉 탭을 닫고 폴더 탭으로
        self.session = session
        self.config = config
        self.keymap = Keymap()
        self.cache = ImageCache(self)
        self.store = ProxyStore(limit_gb=config.cache_limit_gb)
        self._index = {id(p): i for i, p in enumerate(session.photos)}
        self._shown_group = -1
        self._shown_path = None
        self._shown_photo = None

        self.setWindowTitle(f"Proofsheet — {session.lib.root.name}")
        self.setAttribute(Qt.WA_InputMethodEnabled, False)   # 한글 입력기가 단축키를 가로채지 않게
        self.resize(1500, 1000)

        # --- 위젯 ---
        self.tagbar = QuickTagBar()
        self.viewer = ImageView()
        self.grid = PhotoStrip(self.cache, self.source, grid=True)
        self.strip = PhotoStrip(self.cache, self.source)
        self.grid_title = QLabel()                    # 그리드 위: Burst 03 · 5장 · ✓1 ✗2
        self.grid_title.setStyleSheet(f"background: {theme.BASE}; color: {theme.TEXT}; font-size: 15px;"
                                      "padding: 10px 14px;")
        self.grid_page = QWidget()
        gl = QVBoxLayout(self.grid_page)
        gl.setContentsMargins(0, 0, 0, 0)
        gl.setSpacing(0)
        gl.addWidget(self.grid_title)
        self.grid_focus = ImageView()                 # 그리드 왼쪽: 지금 사진 크게 (3장 이상일 때)
        self.grid_focus.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.grid_focus.hide()
        self.grid_focus.setFrameShape(QFrame.NoFrame)
        grow = QHBoxLayout()
        grow.setContentsMargins(0, 0, 0, 0)
        grow.setSpacing(0)
        grow.addWidget(self.grid_focus, 3)
        grow.addWidget(self.grid, 2)
        gl.addLayout(grow, 1)
        self.ref_viewer = ImageView()                 # A/B 비교 왼쪽 (W)
        self.ref_viewer.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.ref_viewer.hide()
        self.ref_label = QLabel(self.ref_viewer)
        self.ref_label.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px;"
                                     "padding: 6px 11px; font-size: 15px;")
        self.ref_label.move(12, 12)
        self.view_page = QWidget()
        vl = QHBoxLayout(self.view_page)
        vl.setContentsMargins(0, 0, 0, 0)
        vl.setSpacing(2)
        self.view_page.setObjectName("viewpage")          # 비교 화면 가운데 틈을 어둡게
        self.view_page.setAttribute(Qt.WA_StyledBackground)
        self.view_page.setStyleSheet(f"QWidget#viewpage {{ background: {theme.BASE}; }}")
        vl.addWidget(self.ref_viewer, 1)
        vl.addWidget(self.viewer, 1)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.view_page)
        self.stack.addWidget(self.grid_page)
        self.state_bar = QFrame()                     # 툴바 아래 얇은 줄: 지금 사진의 Pass/Fail 색
        self.state_bar.setFixedHeight(3)
        self.edge_hint = _EdgeHint(self.viewer)       # 그룹 마지막 사진: 오른쪽 끝 옅은 그라데이션
        self.mark_flash = QFrame(self.viewer)         # 누르는 순간만 테두리가 번쩍
        self.mark_flash.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.mark_flash.hide()
        self._mark_flash_timer = QTimer(self, singleShot=True, interval=280, timeout=self.mark_flash.hide)
        self.clip_label = QLabel(self.viewer)         # 클리핑 표시 중 안내
        self.clip_label.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px; padding: 4px 9px;")
        self.clip_label.hide()
        self._compare = False
        self.sharp: dict[int, tuple[float, float]] = {}   # 사진 번호 → (선명도, 흔들림 의심도)
        self._sizes: dict[int, tuple[int, int]] | None = None
        self.sounds = Sounds(self)

        self.overlay = QLabel(self.stack)             # 왼쪽 위: 상태·별점·선명도 (사진·그리드 둘 다에서 보임)
        self.overlay.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px; padding: 6px 11px; font-size: 15px;")
        self.zoom_label = QLabel(self.viewer)         # 오른쪽 위: 배율
        self.zoom_label.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px; padding: 4px 9px;")
        self.info_panel = QLabel()                    # 메타데이터 (Y) — 스코프처럼 붙이거나 띄우는 패널
        self.info_panel.setStyleSheet(f"background: {theme.PANEL}; color: {theme.TEXT}; padding: 10px 14px; font-size: 12px;")
        self.info_panel.setTextFormat(Qt.RichText)
        self.info_panel.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.info_panel.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.guide = QLabel(self.stack)               # 왼쪽 위: 키 가이드 + 켜짐/꺼짐 상태 (누르면 바뀜)
        self.guide.setTextFormat(Qt.RichText)
        self.guide.linkActivated.connect(self._guide_clicked)
        self.guide.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px; padding: 8px 12px; font-size: 12px;")
        self.help = QLabel(HELP if LANG() == "ko" else HELP_EN, self.stack)
        self.help.setStyleSheet(f"background: rgba(24,24,24,240); color: {theme.TEXT}; padding: 18px 22px;"
                                "border-radius: 8px; font-size: 14px;")
        self.help.hide()
        self.flash = QLabel(self.stack)               # 잠깐 뜨는 알림
        self.flash.setStyleSheet(f"background: rgba(30,30,30,235); color: {theme.TEXT}; padding: 9px 16px;"
                                 f"border: 1px solid {theme.ACCENT}; border-radius: 6px; font-size: 15px;")
        self.flash.hide()
        self._flash_timer = QTimer(self, singleShot=True, interval=1400, timeout=self.flash.hide)

        self.info = QLabel()
        self.progress = QLabel()
        self.advance_btn = QPushButton()           # 자동 넘김 켜고 끄기 (` 키와 같음)
        self.advance_btn.setFlat(True)
        self.advance_btn.setFocusPolicy(Qt.NoFocus)
        self.advance_btn.setStyleSheet(f"QPushButton {{ color: {theme.DIM}; padding: 0 10px; border: none;"
                                       "background: transparent; } QPushButton:hover { color: white; }")
        self.advance_btn.clicked.connect(lambda: self.do("toggle_advance"))
        self.statusBar().addWidget(self.info, 1)
        self.statusBar().addPermanentWidget(self.advance_btn)
        self.statusBar().addPermanentWidget(self.progress)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(self.tagbar)
        lay.addWidget(self.state_bar)
        lay.addWidget(self.stack, 1)
        lay.addWidget(self.strip)
        self.overview = OverviewBar()                 # 전체 지도: Pass/Fail 분포 + 보이는 범위 + 지금 위치
        lay.addWidget(self.overview)
        self.setCentralWidget(central)

        # 스코프 패널: 창 가장자리 아무 데나 붙이거나, 제목을 끌어서 떼어 띄울 수 있음
        self.setDockOptions(QMainWindow.AnimatedDocks | QMainWindow.AllowNestedDocks
                            | QMainWindow.AllowTabbedDocks)
        self.docks: dict[str, QDockWidget] = {}
        self._scope_key = None
        self._scope_img = None
        for action, (title, cls) in SCOPES.items():
            dock = QDockWidget(tr(title), self)
            dock.setObjectName(action)                 # 위치 저장/복원용 이름
            scope = cls()
            scope.color = config.scope_color
            scope.set_gain(config.scope_gain)
            scope.set_color(config.scope_color)
            scope.color_toggled.connect(self._toggle_scope_color)
            scope.gain_changed.connect(self._change_scope_gain)
            dock.setWidget(scope)
            dock.setAllowedAreas(Qt.AllDockWidgetAreas)
            dock.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
                             | QDockWidget.DockWidgetClosable)
            dock.setFocusPolicy(Qt.NoFocus)
            self.addDockWidget(Qt.RightDockWidgetArea, dock)
            dock.hide()
            dock.visibilityChanged.connect(lambda visible: visible and self._update_scopes(force=True))
            self.docks[action] = dock
        info = QDockWidget(tr("정보  Y"), self)
        info.setObjectName("info_panel")
        info.setWidget(self.info_panel)
        info.setAllowedAreas(Qt.AllDockWidgetAreas)
        info.setFeatures(QDockWidget.DockWidgetMovable | QDockWidget.DockWidgetFloatable
                         | QDockWidget.DockWidgetClosable)
        info.setFocusPolicy(Qt.NoFocus)
        self.addDockWidget(Qt.RightDockWidgetArea, info)
        info.setVisible(config.show_info)
        info.visibilityChanged.connect(lambda visible: visible and self._update_info())
        self.info_dock = info
        if config.window_state:
            self.restoreState(QByteArray.fromBase64(config.window_state.encode()))
        else:
            docks = list(self.docks.values())
            self.resizeDocks(docks, [360] * len(docks), Qt.Horizontal)   # 처음엔 넉넉한 폭으로
        for w in (central, self.stack, self.view_page, self.viewer, self.ref_viewer, self.grid, self.strip, self.tagbar):
            w.setFocusPolicy(Qt.NoFocus)

        # --- 연결 ---
        self.viewer.step.connect(self._wheel_step)
        self.viewer.zoom_changed.connect(self._update_zoom_label)
        self.viewer.zoom_changed.connect(self._sync_ref)
        self.viewer.horizontalScrollBar().valueChanged.connect(self._sync_ref)
        self.viewer.verticalScrollBar().valueChanged.connect(self._sync_ref)
        self.docks["scope_histogram"].widget().clicked.connect(lambda: self.do("toggle_clip"))
        for d in self.docks.values():
            d.visibilityChanged.connect(lambda _v: self._update_guide())
        self.meta_writer = MetaWriter(session.lib, self)
        self.meta_writer.enabled = config.write_meta
        self.meta_writer.failed.connect(lambda e: self._flash(tr("사진 파일에 별점을 쓰지 못했어요 (읽기 전용?)")))
        session.lib.on_meta_change = self.meta_writer.changed
        # 예전에 셀렉해 둔 폴더: 별점·태그가 아직 파일에 없으면 한 번 한꺼번에 써 둔다
        if config.write_meta and session.lib.db.get_setting("xmp_synced") != "1":
            marked = [p for p in session.photos if p.rating or p.tags]
            if marked:
                self.meta_writer.write_all(marked)
                QTimer.singleShot(800, lambda n=len(marked): self._flash(
                    tr("예전 별점·태그 {n}장을 사진 파일에 쓰는 중…", n=n)))
                self.meta_writer.written.connect(self._xmp_synced)
            else:
                self._xmp_synced(0)
        self.grid.delegate.sharp = self._rel_sharp
        self.strip.delegate.sharp = self._rel_sharp
        self.focus = FocusWorker(self)
        self.focus.done.connect(self._sharp_done)
        self.focus.start()
        QTimer.singleShot(1500, self._queue_folder_sharpness)
        self.strip.clicked_photo.connect(self._jump_to)
        self.grid.clicked_photo.connect(self._jump_to)
        self.tagbar.toggled.connect(self._toggle_tag)
        self.tagbar.remove_requested.connect(self._remove_quick_tag)
        self.cache.loaded.connect(self._image_loaded)
        QApplication.instance().installEventFilter(self)

        # 백그라운드 프록시 캐싱 + DB 사본 동기화
        self.worker = ProxyWorker(self.store, session.photos, self)
        self.worker.ready.connect(self._proxy_ready)
        self.worker.progress.connect(lambda *_: self._update_status())
        self.worker.start()
        self._sync_timer = QTimer(self, interval=3000, timeout=self.session.lib.sync)
        self._sync_timer.start()

        self._update_guide()
        self.info_dock.visibilityChanged.connect(lambda _v: self._update_guide())
        self.tagbar.set_tags(self.config.quick_tags)
        self.tagbar.setVisible(self.config.show_tagbar)
        self._update_advance_btn()
        last = session.lib.db.get_setting("last_photo")
        if last and session.photos:
            for i, ph in enumerate(session.photos):
                if ph.base == last:
                    session.go(i)
                    if i:
                        QTimer.singleShot(600, lambda st=ph.stem: self._flash(tr("이어서 셀렉 · {name}", name=st)))
                    break
        self._save_pos_timer = QTimer(self, singleShot=True, interval=2000, timeout=self._save_position)
        self.strip.set_photos(session.photos, [session._group_of[i] for i in range(len(session.photos))])
        self.overview.set_photos(session.photos, [session._group_of[i] for i in range(len(session.photos))])
        self.overview.jump.connect(self._overview_jump)
        self.overview.wheel.connect(self._overview_wheel)
        self.strip.horizontalScrollBar().valueChanged.connect(lambda _v: self._update_overview())
        self.refresh()

    # ---------- 키 입력: 앱 전체에서 가로채서 동작으로 ----------

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self.stack and event.type() == QEvent.Resize:
            QTimer.singleShot(0, self._place_overlays)
        if event.type() not in (QEvent.KeyPress, QEvent.ShortcutOverride):
            return False
        if QApplication.activeModalWidget() is not None or not self.isVisible():
            return False                         # 폴더 탭을 보는 중이면 셀렉 단축키 끔
        active = QApplication.activeWindow()
        # 떼어 낸 스코프 패널이 활성 창이어도 단축키는 받는다
        if active is not self.window() and not (isinstance(active, QDockWidget)
                                                and active in self.docks.values()):
            return False
        if isinstance(QApplication.focusWidget(), QLineEdit):
            return False
        action = self.keymap.action_for(event)
        if action is None:
            return False
        if event.type() == QEvent.ShortcutOverride:
            event.accept()               # Tab 등 Qt 기본 처리보다 먼저 받기
            return True
        if event.isAutoRepeat() and action in NO_REPEAT:
            return True
        self.do(action)
        return True

    def do(self, action: str) -> None:
        s = self.session
        v = self.viewer
        if action in ("next_photo", "prev_photo"):
            r = s.step(1 if action == "next_photo" else -1)
            if r == "wrapped":
                self._flash(tr("↺ 그룹 처음으로") if action == "next_photo" else tr("↻ 그룹 끝으로"))
        elif action == "next_group":
            s.move_group(1)
        elif action == "prev_group":
            s.move_group(-1)
        elif action in ("pass", "fail"):
            p = s.current
            want = PICK if action == "pass" else REJECT
            s.toggle_mark(want)
            if p is not None and p.state == want:
                self._mark_feedback(want)
            if s.stopped_at_end:
                self._flash(tr("그룹 끝 — G로 마무리"))
        elif action == "clear":
            s.mark(UNDECIDED)
        elif action == "fail_rest":
            n = s.fail_rest()
            if self.config.sound:
                self.sounds.play("group")
            self._flash(tr("나머지 {n}장 Fail → 다음 그룹", n=n) if n else tr("다음 그룹"))
        elif action.startswith("rate_"):
            s.rate(int(action[-1]))
        elif action.startswith("group_tag_"):
            n = int(action.rsplit("_", 1)[1])
            if n <= len(self.config.quick_tags):
                name = self.config.quick_tags[n - 1]
                added, k = self.session.toggle_group_tag(name)
                self._flash(tr("#{name} → 그룹 {n}장", name=name, n=k) if added
                            else tr("#{name} 그룹에서 뗌 ({n}장)", name=name, n=k))
                self.refresh()
            return
        elif action.startswith("quick_tag_"):
            n = int(action[-1])
            if n <= len(self.config.quick_tags):
                self._toggle_tag(self.config.quick_tags[n - 1])
                return
        elif action == "toggle_zoom":
            if self.stack.currentWidget() is self.view_page:
                v.toggle_one_to_one(v.cursor_anchor())
                self._request_full_if_zoomed()
        elif action == "zoom_in":
            v.zoom_by(1.25, v.cursor_anchor())
            self._request_full_if_zoomed()
        elif action == "zoom_out":
            v.zoom_by(0.8, v.cursor_anchor())
        elif action == "compare":
            self._set_compare(not self._compare)
        elif action == "zoom_af":
            if self.stack.currentWidget() is self.view_page:
                self._zoom_to_af()
            return
        elif action == "copy":
            self._copy_current()
            return
        elif action == "toggle_clip":
            self.config.show_clipping = not self.config.show_clipping
            self.config.save()
            self._update_clip()
            self._update_guide()
            return
        elif action == "toggle_write_meta":
            self.config.write_meta = not self.config.write_meta
            self.meta_writer.enabled = self.config.write_meta
            self.config.save()
            self._flash(tr("별점·태그를 사진 파일에도 써요 (라이트룸에서 보임)") if self.config.write_meta
                        else tr("별점·태그를 Proofsheet에만 저장해요"))
            self._update_guide()
            return
        elif action == "toggle_sound":
            self.config.sound = not self.config.sound
            self.config.save()
            if self.config.sound:
                self.sounds.play("pass")
            self._update_guide()
            return
        elif action == "toggle_grid":
            if self.stack.currentWidget() is self.view_page:
                self._set_compare(False)
            self.stack.setCurrentWidget(self.view_page if self.stack.currentWidget() is self.grid_page
                                        else self.grid_page)
            self._update_grid_focus()
            QTimer.singleShot(0, self._place_overlays)
            self._shown_group = -1
        elif action == "toggle_tagbar":
            self.config.show_tagbar = not self.config.show_tagbar
            self.tagbar.setVisible(self.config.show_tagbar)
            self.config.save()
            self._update_guide()
        elif action == "tag_input":
            self._ask_tag()
            return
        elif action == "undo":
            if s.undo():
                self._flash(tr("되돌림"))
            else:
                self._flash(tr("되돌릴 게 없어요"))
        elif action == "toggle_guide":
            self.config.show_guide = not self.config.show_guide
            self.config.save()
            self._update_guide()
            self._place_overlays()
            return
        elif action == "toggle_info":
            self.config.show_info = not self.info_dock.isVisible()
            self.info_dock.setVisible(self.config.show_info)
            self.config.save()
            self._update_info()
            self._update_guide()
            return
        elif action == "toggle_advance":
            self.config.advance_after_mark = not self.config.advance_after_mark
            s.auto_advance = self.config.advance_after_mark
            self.config.save()
            self._flash(tr("Pass/Fail 후 다음 사진으로 넘어감") if s.auto_advance else tr("Pass/Fail 후 이 사진에 머묾"))
            self._update_advance_btn()
            self._update_guide()
            return
        elif action in self.docks:
            dock = self.docks[action]
            dock.setVisible(not dock.isVisible())
            return
        elif action == "help":
            self.help.setVisible(not self.help.isVisible())
            self._place_overlays()
            return
        self.refresh()

    # ---------- 화면 갱신 ----------

    # ---------- 어떤 파일을 읽을지 ----------

    def source(self, p, kind: str):
        """사진 p 를 kind(display/full/grid/thumb) 용도로 읽을 파일. SSD 프록시를 먼저 쓴다."""
        i = self._index.get(id(p))
        full = self.store.path(p, FULL) if i in self.worker.done[FULL] else None
        small = self.store.path(p, SMALL) if i in self.worker.done[SMALL] else None
        if kind == "thumb":
            return small or full or p.jpeg
        return full or p.jpeg or small

    def _proxy_ready(self, i: int, kind: str) -> None:
        if kind == FULL and i not in self.sharp:
            if i in self.session.group_range():
                self._queue_sharpness()
            else:
                self._queue_sharpness(only=i)               # 단독 사진 기준값을 위해 폴더 전체도 천천히
        self.strip.viewport().update()
        self.grid.viewport().update()
        if i == self.session.pos:
            self.refresh()

    # ---------- 화면 갱신 ----------

    def refresh(self) -> None:
        s = self.session
        p = s.current
        if p is None:
            self.viewer.set_image(None, message=tr("사진이 없어요"))
            return
        group_changed = s.group_index != self._shown_group
        self.worker.set_focus(s.pos)

        # 큰 사진
        path = self.source(p, "display")
        if path is None:
            self.viewer.set_image(None, message=tr("{name}: 미리보기 만드는 중…", name=p.stem))
            self._shown_path = None
        elif str(path) != self._shown_path:
            same_photo = p is self._shown_photo           # 작은 미리보기 → 원본 프록시로 바뀐 경우
            keep = same_photo or (self.config.keep_zoom_in_group and not group_changed)
            if not keep:
                self.viewer.fit_mode = True
            self._show_current(keep)
        self._shown_photo = p

        # 필름스트립 / 그리드
        if group_changed:
            b = s.burst
            self.grid.set_photos(b.photos, [s.group_index] * len(b))
            self._shown_group = s.group_index
            self._queue_sharpness()
        self.strip.set_current(p, s.group_index)
        self.grid.set_current(p, s.group_index)
        when = s.burst.start.strftime("%H:%M:%S") if s.burst.start else ""
        label = self.strip.model_.group_label(s.group_index) or tr("단독 사진")
        self.grid_title.setText(f"<b>{label}</b><span style='color:{theme.FAINT}'> &nbsp; {when}</span>")

        self.tagbar.set_current(p.tags)
        self._update_state_bar()
        self.edge_hint.setVisible(s.at_group_end())
        self._place_overlays()
        if self._compare:
            self._show_ref()
        self._update_overlay()
        self._update_status()
        self._prefetch()

    def _show_current(self, keep_view: bool) -> None:
        p = self.session.current
        path = self.source(p, "display")
        img = None
        if not self.viewer.fit_mode:
            img = self.cache.get("full", path)
        img = img or self.cache.get("display", path)
        if img is None:
            # 아직 안 읽혔으면 작은 것이라도 먼저 (흐리게) 보여주고 기다림
            img = self.cache.get("grid", self.source(p, "grid")) or self.cache.get("thumb", self.source(p, "thumb"))
            self.cache.request("display", path, priority=10)
        self.viewer.set_image(img, keep_view=keep_view)
        self._shown_path = str(path)
        self._update_clip()
        self._sync_ref()
        self._scope_img = img
        self._update_scopes()
        self._request_full_if_zoomed()
        self._update_grid_focus(img)

    def _update_grid_focus(self, img=None) -> None:
        """그리드에서 지금 사진을 왼쪽에 크게. 2장 이하 그룹은 그리드만으로 충분히 커서 생략."""
        s = self.session
        show = self.stack.currentWidget() is self.grid_page and s.burst is not None and len(s.burst) >= 3
        if show != self.grid_focus.isVisible():
            self.grid_focus.setVisible(show)
            QTimer.singleShot(0, self._place_overlays)
        if show:
            if img is None:
                path = self.source(s.current, "display")
                img = self.cache.get("display", path) or self.cache.get("grid", self.source(s.current, "grid"))
            self.grid_focus.set_image(img)

    def _update_scopes(self, force: bool = False) -> None:
        """스코프 갱신 예약: 휠로 빠르게 넘길 땐 멈춘 사진에서만 계산 (80ms 동안 입력이 없으면)."""
        self._scope_force = getattr(self, "_scope_force", False) or force
        if not hasattr(self, "_scope_timer"):
            self._scope_timer = QTimer(self, singleShot=True, interval=80, timeout=self._compute_scopes)
        self._scope_timer.start()

    def _compute_scopes(self) -> None:
        """보이는 스코프만, 화면에 보이는 이미지로 다시 계산."""
        force, self._scope_force = self._scope_force, False
        visible = [d for d in self.docks.values() if d.isVisible()]
        img = self._scope_img
        if not visible or img is None or img.isNull():
            return
        key = img.cacheKey()
        if key == self._scope_key and not force:
            return
        self._scope_key = key
        rgb = qimage_to_rgb(img)
        for d in visible:
            d.widget().set_rgb(rgb)

    def _toggle_scope_color(self) -> None:
        self.config.scope_color = not self.config.scope_color
        self.config.save()
        for d in self.docks.values():
            d.widget().set_color(self.config.scope_color)

    def _change_scope_gain(self, step: int) -> None:
        g = self.config.scope_gain
        i = min(range(len(GAIN_STEPS)), key=lambda k: abs(GAIN_STEPS[k] - g))
        i = max(0, min(len(GAIN_STEPS) - 1, i + step))
        self.config.scope_gain = GAIN_STEPS[i]
        self.config.save()
        for d in self.docks.values():
            d.widget().set_gain(self.config.scope_gain)
        self._flash(tr("스코프 밝기 {i}/{n}", i=i + 1, n=len(GAIN_STEPS)))

    def _update_advance_btn(self) -> None:
        on = self.config.advance_after_mark
        self.advance_btn.setText(tr("자동 넘김 켬 →   (`)") if on else tr("자동 넘김 끔   (`)"))

    def _image_loaded(self, kind: str, path: str) -> None:
        ref = self.session.reference() if self._compare else None
        if ref is not None and str(self.source(ref, "display")) == path:
            self._show_ref()
        p = self.session.current
        if p is None or str(self.source(p, "display")) != path:
            return
        if kind == "display" or (kind == "full" and not self.viewer.fit_mode):
            self._show_current(keep_view=True)

    def _request_full_if_zoomed(self) -> None:
        p = self.session.current
        if p is not None and not self.viewer.fit_mode:
            self.cache.request("full", self.source(p, "full"), priority=20)

    def _prefetch(self) -> None:
        """앞뒤 사진과 현재 그룹을 미리 읽어 둔다."""
        s = self.session
        for d in (1, -1, 2, 3):
            i = s.pos + d
            if 0 <= i < len(s.photos):
                self.cache.request("display", self.source(s.photos[i], "display"), priority=5 - abs(d))
        for p in s.burst.photos:
            self.cache.request("grid", self.source(p, "grid"), priority=1)
        if not self.viewer.fit_mode and s.pos + 1 < len(s.photos):
            # 확대해서 보는 중이면 다음 사진 원본도 미리 (같은 위치 비교용)
            self.cache.request("full", self.source(s.photos[s.pos + 1], "full"), priority=2)

    def _update_overlay(self) -> None:
        s = self.session
        p = s.current
        m = self.strip.model_
        if m.is_burst(s.group_index):
            burst = (f"<span style='color:{theme.ACCENT}'>Burst {m.burst_no[s.group_index]:02d}</span>"
                     f"<span style='color:{theme.DIM}'> &nbsp;{s.index_in_group + 1}/{len(s.burst)}</span> &nbsp; ")
        else:
            burst = f"<span style='color:{theme.DIM}'>{tr('단독')}</span> &nbsp; "
        state = {PICK: f"<span style='color:{theme.PASS};font-size:22px'><b>✓</b></span>"
                       f"<span style='color:{theme.PASS}'> Pass</span>",
                 REJECT: f"<span style='color:{theme.FAIL};font-size:22px'><b>✗</b></span>"
                         f"<span style='color:{theme.FAIL}'> Fail</span>"}.get(
                     p.state, f"<span style='color:{theme.DIM}'>{tr('미정')}</span>")
        stars = f" &nbsp;<span style='color:{theme.ACCENT}'>{'★' * p.rating}</span>" if p.rating else ""
        tags = f" &nbsp;<span style='color:{theme.DIM}'>#{' #'.join(sorted(p.tags))}</span>" if p.tags else ""
        self.overlay.setText(burst + state + stars + self._sharp_text() + tags)
        self.overlay.adjustSize()
        self._update_info()
        self._update_zoom_label()
        self._place_overlays()

    def _update_info(self) -> None:
        """오른쪽 위 메타데이터 패널 내용."""
        if not self.info_dock.isVisible():
            return
        p = self.session.current
        d = describe(p.meta)
        when = p.taken_at.strftime("%Y-%m-%d %H:%M:%S.%f")[:-4] if p.taken_at else "-"
        tz = d["시간대"] if d["시간대"] != "-" else ""
        sections = [
            (None, [("", f"<b style='color:white;font-size:13px'>{d['셔터']} &nbsp; {d['조리개']} &nbsp; "
                         f"{d['ISO']}</b>")]),
            ("촬영", [("시각", f"{when} {tz}"), ("모드", d["노출 모드"]), ("보정", d["노출 보정"]),
                     ("측광", d["측광"])]),
            ("렌즈", [("", d["렌즈"]), ("초점거리", d["초점거리"]), ("AF", d["AF"]),
                     ("거리", d["초점 거리"]), ("VR", d["VR"])]),
            ("색", [("색공간", d["색공간"]), ("WB", d["화이트밸런스"]), ("픽처 컨트롤", d["픽처 컨트롤"]),
                   ("D-라이팅", d["D-라이팅"])]),
            ("파일", [("", f"{p.stem} · {p.kind}"), ("크기", d["크기"]), ("NEF", d["NEF 압축"]),
                     ("카메라", f"{d['기종']} #{d['셔터카운트']}"), ("플래시", d["플래시"])]),
        ]
        rows = []
        for title, items in sections:
            if title:
                rows.append(f"<tr><td colspan=2 style='color:{theme.FAINT};padding-top:8px'>{tr(title)}</td></tr>")
            for k, v in items:
                if v in ("-", "", None) and k:
                    continue
                rows.append(f"<tr><td style='color:{theme.FAINT};padding-right:12px'>{tr(k) if k else k}</td><td>{v}</td></tr>")
        self.info_panel.setText("<table cellspacing=0 cellpadding=1>" + "".join(rows) + "</table>")
        self.info_panel.adjustSize()
        self._place_overlays()

    def _update_zoom_label(self) -> None:
        self.zoom_label.setText(tr("맞춤") if self.viewer.fit_mode else f"{self.viewer.zoom_percent()}%")
        self.zoom_label.adjustSize()
        self._place_overlays()

    def _place_overlays(self) -> None:
        # 사진 화면이면 (비교 중이면 오른쪽) 사진 위에, 그리드면 그리드 위에
        if self.stack.currentWidget() is self.view_page:
            area = self.viewer
        else:
            area = self.grid_focus if self.grid_focus.isVisible() else self.grid
        o = area.mapTo(self.stack, QPoint(0, 0))
        w, h = area.width(), area.height()
        self.overlay.adjustSize()
        self.overlay.move(o.x() + 12, o.y() + 12)
        self.guide.adjustSize()
        self.guide.move(o.x() + 12, o.y() + 12 + self.overlay.height() + 8)
        for lab in (self.overlay, self.guide, self.help, self.flash):
            lab.raise_()
        self.zoom_label.move(self.viewer.width() - self.zoom_label.width() - 12, 12)
        self.edge_hint.setGeometry(self.viewer.width() - _EdgeHint.WIDTH, 0, _EdgeHint.WIDTH, self.viewer.height())
        if self.help.isVisible():
            self.help.adjustSize()
            self.help.move((self.stack.width() - self.help.width()) // 2,
                           (self.stack.height() - self.help.height()) // 2)
        if self.flash.isVisible():
            self.flash.move(o.x() + (w - self.flash.width()) // 2, o.y() + h - 70)
        if self.clip_label.isVisible():
            self.clip_label.move(self.viewer.width() - self.clip_label.width() - 12, self.viewer.height() - 44)
        if self.mark_flash.isVisible():
            self.mark_flash.setGeometry(self.viewer.rect())

    def _save_position(self) -> None:
        """보고 있던 사진을 DB에 (다음에 열면 여기서 이어서)."""
        p = self.session.current
        db = self.session.lib.db
        if p is not None and db.get_setting("last_photo") != p.base:
            db.set_setting("last_photo", p.base)
            db.commit()

    def _overview_jump(self, i: int) -> None:
        if i != self.session.pos:
            self.session.go(i)
            self.refresh()

    def _overview_wheel(self, step: int) -> None:
        bar = self.strip.horizontalScrollBar()
        bar.setValue(bar.value() + step * max(60, self.strip.viewport().width() // 3))

    def _update_overview(self) -> None:
        vp = self.strip.viewport()
        first = self.strip.indexAt(QPoint(2, vp.height() // 2))
        last = self.strip.indexAt(QPoint(vp.width() - 3, vp.height() // 2))
        a = first.row() if first.isValid() else 0
        b = last.row() if last.isValid() else len(self.session.photos) - 1
        self.overview.set_position(self.session.pos, a, b)

    def _update_status(self) -> None:
        self._update_overview()
        if hasattr(self, "_save_pos_timer"):
            self._save_pos_timer.start()
        s = self.session
        p = s.current
        d = describe(p.meta)
        when = p.taken_at.strftime("%m-%d %H:%M:%S.%f")[:-4] if p.taken_at else tr("시각 없음")
        self.info.setText(
            tr("  그룹 {g}/{gs}  ·  {i}/{n}장", g=s.group_index + 1, gs=len(s.bursts), i=s.index_in_group + 1, n=len(s.burst))
            + f"   │   {p.stem}  {p.kind}   │   {d['셔터']}  {d['조리개']}  {d['ISO']}   │   {when}")
        c = s.counts()
        n = len(s.photos)
        cached = self.worker.full_done if hasattr(self, "worker") else 0
        cache_txt = "" if cached >= n else tr("   │   캐시 {c}/{n}", c=cached, n=n)
        surv = ""
        if c[PICK] + c[REJECT]:
            surv = tr("생존 {p:.0f}%", p=c[PICK] / (c[PICK] + c[REJECT]) * 100) + self._freed_text() + "   │   "
        self.progress.setText(f"✓ {c[PICK]}   ✗ {c[REJECT]}   · {c[UNDECIDED]}   │   " + surv
                              + tr("끝난 그룹 {d}/{n}", d=s.groups_done(), n=len(s.bursts)) + f"{cache_txt}  ")

    def _freed_text(self) -> str:
        """지금 상태로 마무리하면 확보될 용량 (Fail 전부 + 미정의 RAW). 파일 크기는 처음 한 번만 잰다."""
        if self._sizes is None:
            def size(path):
                try:
                    return path.stat().st_size if path else 0
                except OSError:
                    return 0
            self._sizes = {id(p): (size(p.nef), size(p.jpeg)) for p in self.session.photos}
        freed = 0
        for p in self.session.photos:
            nef, jpg = self._sizes.get(id(p), (0, 0))
            freed += nef + jpg if p.state == REJECT else nef if p.state == UNDECIDED else 0
        return tr(" · 마무리하면 {gb:.1f}GB 확보", gb=freed / 1e9)

    def _flash(self, text: str) -> None:
        self.flash.setText(text)
        self.flash.adjustSize()
        self.flash.show()
        self._place_overlays()
        self._flash_timer.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_overlays()

    def _xmp_synced(self, n: int) -> None:
        lib = self.session.lib
        if lib.db.get_setting("xmp_synced") != "1":
            lib.db.set_setting("xmp_synced", "1")
            lib.db.commit()
            if n:
                self._flash(tr("별점·태그 {n}장을 사진 파일에 썼어요 — 라이트룸에서 보여요", n=n))

    # ---------- A/B 비교 (W) ----------

    def _set_compare(self, on: bool, refresh: bool = True) -> None:
        if on and self.session.reference() is None:
            self._flash(tr("비교할 Pass 사진이 아직 없어요"))
            on = False
        self._compare = on
        self.ref_viewer.setVisible(on)
        if on:
            self.ref_viewer.fit_mode = self.viewer.fit_mode
            self._show_ref()
        self._update_guide()
        if refresh:
            QTimer.singleShot(0, self._sync_ref)          # 화면이 반으로 나뉜 뒤 맞추기

    def _show_ref(self) -> None:
        ref = self.session.reference()
        if ref is None:
            self._set_compare(False, refresh=False)
            return
        path = self.source(ref, "display")
        img = None
        if not self.viewer.fit_mode:
            img = self.cache.get("full", self.source(ref, "full"))
            if img is None:
                self.cache.request("full", self.source(ref, "full"), priority=15)
        img = img or self.cache.get("display", path)
        if img is None:
            img = self.cache.get("grid", self.source(ref, "grid"))
            self.cache.request("display", path, priority=9)
        self.ref_viewer.set_image(img)
        state = {PICK: f"<span style='color:{theme.PASS}'>✓</span>",
                 REJECT: f"<span style='color:{theme.FAIL}'>✗</span>"}.get(ref.state, "")
        stars = f" &nbsp;<span style='color:{theme.ACCENT}'>{'★' * ref.rating}</span>" if ref.rating else ""
        r = self._rel_sharp_i(self._photo_index(ref))
        sharp = self._sharp_html(*r) if r else ""
        self.ref_label.setText(f"<span style='color:{theme.DIM}'>{tr('기준')}</span> &nbsp;{ref.stem} {state}{stars}{sharp}")
        self.ref_label.adjustSize()
        self._sync_ref()

    def _sync_ref(self, *_) -> None:
        """왼쪽(기준) 사진을 오른쪽과 같은 배율·같은 자리로."""
        if not self._compare:
            return
        v, r = self.viewer, self.ref_viewer
        if v.fit_mode:
            r.fit()
            return
        r.fit_mode = False
        r.setTransform(v.transform())
        r.centerOn(v.mapToScene(v.viewport().rect().center()))

    # ---------- AF 지점 확대 (S) ----------

    def _zoom_to_af(self) -> None:
        v = self.viewer
        if not v.fit_mode:
            v.fit()
            return
        p = self.session.current
        rect = v.scene().sceneRect()
        if p is None or rect.isEmpty():
            return
        o = int(p.meta.get("Orientation") or 1)
        w, h = (rect.height(), rect.width()) if o in (5, 6, 7, 8) else (rect.width(), rect.height())
        box = af_raw_box(p.meta, w, h)
        if box is None:
            x, y = rect.width() / 2, rect.height() / 2
            self._flash(tr("AF 위치 정보가 없어 가운데를 확대해요"))
        else:
            x, y = oriented_point(box[0] + box[2] / 2, box[1] + box[3] / 2, w, h, o)
        v.set_zoom(v.one_to_one())
        v.centerOn(QPointF(rect.left() + x, rect.top() + y))
        self._request_full_if_zoomed()
        self._sync_ref()
        if self._compare:
            self._show_ref()

    # ---------- 복사 (⌘C) ----------

    def _copy_current(self) -> None:
        p = self.session.current
        path = self.source(p, "full") if p is not None else None
        if path is None:
            return
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        img = reader.read()
        if img.isNull():
            self._flash(tr("복사하지 못했어요"))
            return
        QApplication.clipboard().setImage(img)
        self._flash(tr("클립보드에 복사 ({w}×{h})", w=img.width(), h=img.height()))

    # ---------- 클리핑 표시 ----------

    def _update_clip(self) -> None:
        img = self._scope_img if self.config.show_clipping else None
        if img is None or img.isNull():
            self.viewer.set_overlay(None)
            self.clip_label.hide()
            return
        rgb = qimage_to_rgb(img)
        hi = (rgb >= 254).any(axis=2)                     # 한 채널이라도 날아감 → 빨강
        lo = (rgb <= 2).all(axis=2)                       # 세 채널 다 0 근처 → 파랑
        over = np.zeros(rgb.shape[:2] + (4,), np.uint8)
        over[hi] = (255, 40, 40, 200)
        over[lo] = (40, 110, 255, 200)
        h, w = hi.shape
        qimg = QImage(over.data, w, h, w * 4, QImage.Format_RGBA8888).copy()
        self.viewer.set_overlay(qimg)
        self.clip_label.setText(tr("클리핑 표시 (JPEG 기준) · 빨강 {a:.1f}% · 파랑 {b:.1f}%",
                                   a=hi.mean() * 100, b=lo.mean() * 100))
        self.clip_label.adjustSize()
        self.clip_label.show()
        self._place_overlays()

    # ---------- Pass/Fail 표시 ----------

    def _mark_feedback(self, state: str) -> None:
        color = theme.PASS if state == PICK else theme.FAIL
        self.mark_flash.setStyleSheet(f"border: 5px solid {color}; background: transparent;")
        self.mark_flash.setGeometry(self.viewer.rect())
        self.mark_flash.raise_()
        self.mark_flash.show()
        self._mark_flash_timer.start()
        if self.config.sound:
            self.sounds.play("pass" if state == PICK else "fail")

    def _update_state_bar(self) -> None:
        p = self.session.current
        color = {PICK: theme.PASS, REJECT: theme.FAIL}.get(p.state if p else None, theme.BASE)
        self.state_bar.setStyleSheet(f"background: {color};")

    # ---------- 선명도 ----------

    def _queue_sharpness(self, only: int | None = None) -> None:
        """지금 그룹(단독 사진 포함)은 먼저, only 가 주어지면 그 한 장만 나중 순서로 (폴더 기준값용)."""
        s = self.session
        if not hasattr(self, "_sharp_queued"):
            self._sharp_queued: set[int] = set()
        targets = [only] if only is not None else list(s.group_range())
        for i in targets:
            p = s.photos[i]
            if i in self.sharp or i in self._sharp_queued:
                continue
            if i in self.worker.done[FULL] or p.jpeg:       # 원본 크기 JPEG가 있어야 비교가 공정
                self._sharp_queued.add(i)
                self.focus.add(i, str(self.source(p, "full")), p.meta, urgent=only is None)

    def _queue_folder_sharpness(self) -> None:
        for i in range(len(self.session.photos)):
            self._queue_sharpness(only=i)

    def _sharp_done(self, i: int, score: float, aniso: float) -> None:
        self.sharp[i] = (score, aniso)
        s = self.session
        if len(s.group_range()) < 2:                       # 단독 사진: 폴더 기준값이 바뀌었을 수 있음
            self._update_overlay()
        if self._compare:
            self._show_ref()
        self.grid.viewport().update()
        self.strip.viewport().update()
        if i in self.session.group_range():
            self._update_overlay()

    def _photo_index(self, photo) -> int | None:
        s = self.session
        if not hasattr(self, "_index_of") or len(self._index_of) != len(s.photos):
            self._index_of = {id(p): i for i, p in enumerate(s.photos)}
        return self._index_of.get(id(photo))

    def _folder_baseline(self, i: int) -> float | None:
        """단독 사진용 기준: 이 폴더에서 같은 방식(AF 점/전체)으로 잰 사진들의 상위 10% 값."""
        from core.focus import uses_af_point
        mode = uses_af_point(self.session.photos[i].meta)
        vals = sorted(v[0] for j, v in self.sharp.items() if uses_af_point(self.session.photos[j].meta) == mode)
        if len(vals) < 4:                         # 너무 적으면 기준으로 못 씀
            return None
        return vals[min(len(vals) - 1, int(len(vals) * 0.9))]

    def _rel_sharp_i(self, i: int) -> tuple[float, bool] | None:
        """(상대 선명도 0~1, 폴더 기준인지). 연사면 그룹에서 가장 선명한 컷 대비, 단독이면 폴더 기준."""
        s = self.session
        if i not in self.sharp:
            return None
        rng = s.group_range(s._group_of[i])
        if len(rng) >= 2:
            done = [self.sharp[j][0] for j in rng if j in self.sharp]
            if len(done) < 2:
                return None
            return min(1.0, self.sharp[i][0] / max(max(done), 1e-9)), False
        base = self._folder_baseline(i)
        if base is None:
            return None
        return min(1.0, self.sharp[i][0] / max(base, 1e-9)), True

    def _rel_sharp(self, photo) -> float | None:
        """그리드·스트립 막대용."""
        i = self._photo_index(photo)
        r = self._rel_sharp_i(i) if i is not None else None
        return r[0] if r else None

    def _sharp_html(self, rel: float, folder: bool) -> str:
        color = theme.red_to_green(rel)
        filled = round(rel * 10)
        bar = (f"<span style='color:{color}'>{'▮' * filled}</span>"
               f"<span style='color:{theme.FAINT}'>{'▯' * (10 - filled)}</span>")
        best = " ◆" if rel >= 0.995 and not folder else ""
        note = f"<span style='color:{theme.FAINT};font-size:11px'> {tr('폴더 기준')}</span>" if folder else ""
        return (f" &nbsp;<span style='color:{theme.DIM};font-size:13px'>{tr('선명도')}</span> "
                f"<span style='font-size:12px'>{bar}</span>"
                f"<span style='color:{color};font-size:13px'> {rel * 100:.0f}%{best}</span>{note}")

    def _sharp_text(self) -> str:
        """연사: 그룹에서 가장 선명한 컷 대비 / 단독: 폴더의 선명한 사진들 대비."""
        r = self._rel_sharp_i(self.session.pos)
        return self._sharp_html(*r) if r else ""

    # ---------- 키 가이드 + 상태 (I) ----------

    def _guide_rows(self) -> list[tuple[str, str, str | None, bool | None]]:
        """(키, 설명, 누르면 할 동작, 켜짐 여부: None이면 상태 없음)"""
        c = self.config
        dock = lambda a: self.docks[a].isVisible()
        return [
            ("A D", tr("사진 (그룹 안에서 돎)"), None, None),
            ("⇧A ⇧D", tr("그룹"), None, None),
            ("F / R", tr("Pass / Fail"), None, None),
            ("G", tr("나머지 → Fail, 다음 그룹"), None, None),
            ("1–5", tr("별점"), None, None),
            ("Space", tr("100% (마우스 위치)"), None, None),
            ("S", tr("AF 지점 100%"), None, None),
            ("Q E", tr("축소·확대"), None, None),
            ("Tab", tr("그리드"), None, None),
            ("Enter", tr("태그"), None, None),
            ("Z", tr("되돌리기"), None, None),
            (tr("{cmd}C"), tr("JPEG 복사"), None, None),
            ("W", tr("A/B 비교"), "compare", self._compare),
            ("`", tr("자동 넘김"), "toggle_advance", c.advance_after_mark),
            ("X", tr("히스토그램"), "scope_histogram", dock("scope_histogram")),
            ("⇧X", tr("클리핑 표시"), "toggle_clip", c.show_clipping),
            ("V", tr("벡터스코프"), "scope_vectorscope", dock("scope_vectorscope")),
            ("T", tr("웨이브폼"), "scope_waveform", dock("scope_waveform")),
            ("Y", tr("정보 패널"), "toggle_info", self.info_dock.isVisible()),
            ("B", tr("태그 바"), "toggle_tagbar", c.show_tagbar),
            ("♪", tr("효과음"), "toggle_sound", c.sound),
            ("XMP", tr("파일에 별점·태그"), "toggle_write_meta", c.write_meta),
            ("H", tr("도움말"), "help", None),
        ]

    def _update_guide(self) -> None:
        if not hasattr(self, "guide"):
            return
        if not self.config.show_guide:
            self.guide.setText(f"<a href='toggle_guide' style='color:{theme.DIM};text-decoration:none'>"
                               + tr("I  키·설정 ▸") + "</a>")
        else:
            def cell(row):
                if row is None:
                    return "<td></td><td></td>"
                key, text, action, on = row
                lamp = "" if on is None else (f"<span style='color:{theme.ACCENT}'>●</span> " if on
                                              else f"<span style='color:{theme.FAINT}'>○</span> ")
                label = text if action is None else (
                    f"<a href='{action}' style='color:{theme.TEXT if on is not False else theme.DIM};"
                    f"text-decoration:none'>{lamp}{text}</a>")
                return f"<td align=right><b>{key}</b></td><td style='padding-right:14px'>&nbsp;{label}</td>"
            rows = self._guide_rows()
            keys = [r for r in rows if r[3] is None and r[2] is None]       # 왼쪽: 키
            states = [r for r in rows if r not in keys]                      # 오른쪽: 켜고 끄는 것 (누르면 바뀜)
            n = max(len(keys), len(states))
            keys += [None] * (n - len(keys))
            states += [None] * (n - len(states))
            body = "".join(f"<tr>{cell(a)}{cell(b)}</tr>" for a, b in zip(keys, states))
            hide = (f"<tr><td></td><td colspan=3><a href='toggle_guide' style='color:{theme.FAINT};"
                    "text-decoration:none'>" + tr("I 접기 ◂") + "</a></td></tr>")
            self.guide.setText("<table cellspacing=0 cellpadding=1>" + body + hide + "</table>")
        self.guide.adjustSize()
        self._place_overlays()

    def _guide_clicked(self, action: str) -> None:
        self.do(action)
        self._update_guide()

    # ---------- 마우스 ----------

    def _wheel_step(self, delta: int) -> None:
        """휠은 그룹에 묶이지 않고 전체를 쭉 넘긴다 (필름스트립 훑어보기)."""
        self.session.move(1 if delta > 0 else -1)
        self.refresh()

    def _jump_to(self, photo) -> None:
        self.session.go_photo(photo)
        self.refresh()

    # ---------- 태그 ----------

    def _toggle_tag(self, name: str) -> None:
        added = self.session.toggle_tag(name)
        self._flash(f"#{name} " + (tr("붙임") if added else tr("뗌")))
        self.refresh()

    def _ask_tag(self) -> None:
        s = self.session
        known = sorted(set(s.known_tags()) | set(self.config.quick_tags))
        result = TagInputDialog.ask(known, tr("{name} (그룹 {n}장)", name=s.current.stem, n=len(s.burst)), self)
        if result is None:
            return
        name, mode = result
        if mode == GROUP:
            n = s.add_tag(name, photos=s.burst.photos)
            self._flash(tr("#{name} → 그룹 {n}장", name=name, n=n))
        else:
            s.add_tag(name)
            msg = f"#{name} " + tr("붙임")
            if mode == "quick":
                if self.config.add_quick_tag(name):
                    self.config.save()
                    self.tagbar.set_tags(self.config.quick_tags)
                    msg += tr(" · 빠른 태그 {n}번에 등록", n=self.config.quick_tags.index(name) + 1)
                else:
                    msg += tr(" · 빠른 태그는 이미 있거나 9개가 꽉 찼어요")
            self._flash(msg)
        self.refresh()

    def _remove_quick_tag(self, name: str) -> None:
        self.config.remove_quick_tag(name)
        self.config.save()
        self.tagbar.set_tags(self.config.quick_tags)
        self.refresh()

    def shutdown(self) -> None:
        """작업 정리: 캐싱 멈춤, 스코프 위치 기억, DB 저장(사진 폴더 사본 포함). 여러 번 불러도 안전."""
        if self._shut:
            return
        self._shut = True
        QApplication.instance().removeEventFilter(self)
        self._sync_timer.stop()
        self._save_pos_timer.stop()
        self._save_position()
        self.worker.stop()
        self.focus.stop()
        self.meta_writer.close()
        self.session.lib.on_meta_change = None
        self.cache.wait()
        self.config.window_state = bytes(self.saveState().toBase64()).decode()
        self.config.save()
        self.session.lib.close()
        self.closed.emit()

    def closeEvent(self, event) -> None:
        self.shutdown()
        super().closeEvent(event)
