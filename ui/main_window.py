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

from PySide6.QtCore import QByteArray, QEvent, QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QApplication, QDockWidget, QLabel, QLineEdit, QMainWindow,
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

# 꾹 누르고 있어도 반복되면 안 되는 동작 (실수로 여러 장 셀렉 방지)
NO_REPEAT = {"pass", "fail", "fail_rest", "clear", "undo", "toggle_zoom", "toggle_grid",
             "toggle_tagbar", "tag_input", "help", "toggle_guide", "toggle_advance",
             "toggle_info"} | set(SCOPES) | {f"rate_{n}" for n in range(6)} \
            | {f"quick_tag_{n}" for n in range(1, 10)}

# 왼쪽 위에 고정해 두는 짧은 키 가이드 (I)
GUIDE = """<table cellspacing=0 cellpadding=2>
<tr><td align=right><b>A D</b></td><td style='padding-right:14px'>&nbsp;사진</td><td align=right><b>W S</b></td><td>&nbsp;그룹</td></tr>
<tr><td align=right><b>F</b></td><td style='padding-right:14px'>&nbsp;<span style='color:#57c27f'>Pass</span></td><td align=right><b>R</b></td><td>&nbsp;<span style='color:#e2605c'>Fail</span></td></tr>
<tr><td align=right><b>G</b></td><td style='padding-right:14px'>&nbsp;나머지 → Fail</td><td align=right><b>C</b></td><td>&nbsp;미정</td></tr>
<tr><td align=right><b>1–5</b></td><td style='padding-right:14px'>&nbsp;별점</td><td align=right><b>Space</b></td><td>&nbsp;100%</td></tr>
<tr><td align=right><b>Q E</b></td><td style='padding-right:14px'>&nbsp;축소·확대</td><td align=right><b>Tab</b></td><td>&nbsp;그리드</td></tr>
<tr><td align=right><b>Enter</b></td><td style='padding-right:14px'>&nbsp;태그</td><td align=right><b>⇧1–9</b></td><td>&nbsp;빠른 태그</td></tr>
<tr><td align=right><b>B</b></td><td style='padding-right:14px'>&nbsp;태그 바</td><td align=right><b>Z</b></td><td>&nbsp;되돌리기</td></tr>
<tr><td align=right><b>I</b></td><td style='padding-right:14px'>&nbsp;가이드</td><td align=right><b>H</b></td><td>&nbsp;도움말</td></tr>
<tr><td align=right><b>`</b></td><td style='padding-right:14px'>&nbsp;자동 넘김</td><td align=right><b>X V T</b></td><td>&nbsp;스코프</td></tr>
<tr><td align=right><b>Y</b></td><td style='padding-right:14px'>&nbsp;정보</td><td></td><td></td></tr>
</table>"""

HELP = """<b>왼손</b><br>
A / D  이전·다음 사진 &nbsp;·&nbsp; W / S  이전·다음 그룹<br>
F  Pass &nbsp;·&nbsp; R  Fail &nbsp;·&nbsp; C  미정 &nbsp;·&nbsp; G  그룹의 나머지 미정 → 전부 Fail, 다음 그룹<br>
1–5  별점 (같은 숫자 다시 누르면 해제) &nbsp;·&nbsp; 0  별점 지우기<br>
Space  화면 맞춤 ↔ 100% (마우스 위치) &nbsp;·&nbsp; Q / E  축소·확대<br>
Tab  그룹 그리드 &nbsp;·&nbsp; B  빠른 태그 바 &nbsp;·&nbsp; Enter  태그 입력 &nbsp;·&nbsp; Shift+1–9  빠른 태그<br>
` (숫자 1 왼쪽)  Pass/Fail 후 자동으로 다음 사진 켜기·끄기<br>
X  히스토그램 &nbsp;·&nbsp; V  벡터스코프 &nbsp;·&nbsp; T  웨이브폼 &nbsp;(패널 제목을 끌어서 원하는 곳에 붙이거나 띄우기)<br>
Y  메타데이터 패널 &nbsp;·&nbsp; Z  되돌리기 &nbsp;·&nbsp; I  키 가이드 고정 &nbsp;·&nbsp; H  이 도움말<br><br>
<b>오른손</b><br>
휠  이전·다음 사진 &nbsp;·&nbsp; 가로 휠 / ⌥+휠  확대·축소 &nbsp;·&nbsp; 드래그  이동 &nbsp;·&nbsp; 스트립 클릭  이동"""


GUIDE_EN = """<table cellspacing=0 cellpadding=2>
<tr><td align=right><b>A D</b></td><td style='padding-right:14px'>&nbsp;Photo</td><td align=right><b>W S</b></td><td>&nbsp;Burst</td></tr>
<tr><td align=right><b>F</b></td><td style='padding-right:14px'>&nbsp;<span style='color:#57c27f'>Pass</span></td><td align=right><b>R</b></td><td>&nbsp;<span style='color:#e2605c'>Fail</span></td></tr>
<tr><td align=right><b>G</b></td><td style='padding-right:14px'>&nbsp;Rest → Fail</td><td align=right><b>C</b></td><td>&nbsp;Undecided</td></tr>
<tr><td align=right><b>1–5</b></td><td style='padding-right:14px'>&nbsp;Rating</td><td align=right><b>Space</b></td><td>&nbsp;100%</td></tr>
<tr><td align=right><b>Q E</b></td><td style='padding-right:14px'>&nbsp;Zoom out·in</td><td align=right><b>Tab</b></td><td>&nbsp;Grid</td></tr>
<tr><td align=right><b>Enter</b></td><td style='padding-right:14px'>&nbsp;Tag</td><td align=right><b>⇧1–9</b></td><td>&nbsp;Quick tag</td></tr>
<tr><td align=right><b>B</b></td><td style='padding-right:14px'>&nbsp;Tag bar</td><td align=right><b>Z</b></td><td>&nbsp;Undo</td></tr>
<tr><td align=right><b>I</b></td><td style='padding-right:14px'>&nbsp;Guide</td><td align=right><b>H</b></td><td>&nbsp;Help</td></tr>
<tr><td align=right><b>`</b></td><td style='padding-right:14px'>&nbsp;Auto-advance</td><td align=right><b>X V T</b></td><td>&nbsp;Scopes</td></tr>
<tr><td align=right><b>Y</b></td><td style='padding-right:14px'>&nbsp;Info</td><td></td><td></td></tr>
</table>"""

HELP_EN = """<b>Left hand</b><br>
A / D  previous·next photo &nbsp;·&nbsp; W / S  previous·next burst<br>
F  Pass &nbsp;·&nbsp; R  Fail &nbsp;·&nbsp; C  Undecided &nbsp;·&nbsp; G  undecided rest of burst → Fail, next burst<br>
1–5  rating (same number again clears) &nbsp;·&nbsp; 0  clear rating<br>
Space  fit ↔ 100% (at mouse) &nbsp;·&nbsp; Q / E  zoom out·in<br>
Tab  burst grid &nbsp;·&nbsp; B  quick tag bar &nbsp;·&nbsp; Enter  add tag &nbsp;·&nbsp; Shift+1–9  quick tags<br>
` (left of 1)  auto-advance after Pass/Fail on·off<br>
X  histogram &nbsp;·&nbsp; V  vectorscope &nbsp;·&nbsp; T  waveform &nbsp;(drag a panel title to dock or float it)<br>
Y  metadata panel &nbsp;·&nbsp; Z  undo &nbsp;·&nbsp; I  pin key guide &nbsp;·&nbsp; H  this help<br><br>
<b>Right hand</b><br>
Wheel  previous·next photo &nbsp;·&nbsp; horizontal wheel / Alt+wheel  zoom &nbsp;·&nbsp; drag  pan &nbsp;·&nbsp; click strip  jump"""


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
        gl.addWidget(self.grid, 1)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.viewer)
        self.stack.addWidget(self.grid_page)

        self.overlay = QLabel(self.viewer)            # 사진 왼쪽 위: 상태·별점·태그
        self.overlay.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px; padding: 6px 11px; font-size: 15px;")
        self.zoom_label = QLabel(self.viewer)         # 오른쪽 위: 배율
        self.zoom_label.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px; padding: 4px 9px;")
        self.info_panel = QLabel(self.viewer)         # 오른쪽 위: 메타데이터 (Y)
        self.info_panel.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px; padding: 10px 14px; font-size: 12px;")
        self.info_panel.setTextFormat(Qt.RichText)
        self.info_panel.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.guide = QLabel(GUIDE if LANG() == "ko" else GUIDE_EN, self.viewer)       # 왼쪽 위 고정 키 가이드
        self.guide.setStyleSheet(f"background: rgba(24,24,24,215); color: {theme.TEXT}; border-radius: 6px; padding: 8px 12px; font-size: 12px;")
        self.guide.setAttribute(Qt.WA_TransparentForMouseEvents)   # 드래그 방해 안 하게
        self.help = QLabel(HELP if LANG() == "ko" else HELP_EN, self.viewer)
        self.help.setStyleSheet(f"background: rgba(24,24,24,240); color: {theme.TEXT}; padding: 18px 22px;"
                                "border-radius: 8px; font-size: 14px;")
        self.help.hide()
        self.flash = QLabel(self.viewer)              # 잠깐 뜨는 알림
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
        lay.addWidget(self.stack, 1)
        lay.addWidget(self.strip)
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
        if config.window_state:
            self.restoreState(QByteArray.fromBase64(config.window_state.encode()))
        else:
            docks = list(self.docks.values())
            self.resizeDocks(docks, [360] * len(docks), Qt.Horizontal)   # 처음엔 넉넉한 폭으로
        for w in (central, self.stack, self.viewer, self.grid, self.strip, self.tagbar):
            w.setFocusPolicy(Qt.NoFocus)

        # --- 연결 ---
        self.viewer.step.connect(self._wheel_step)
        self.viewer.zoom_changed.connect(self._update_zoom_label)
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

        self.guide.setVisible(self.config.show_guide)
        self.info_panel.setVisible(self.config.show_info)
        self.tagbar.set_tags(self.config.quick_tags)
        self.tagbar.setVisible(self.config.show_tagbar)
        self._update_advance_btn()
        self.strip.set_photos(session.photos, [session._group_of[i] for i in range(len(session.photos))])
        self.refresh()

    # ---------- 키 입력: 앱 전체에서 가로채서 동작으로 ----------

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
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
        if action == "next_photo":
            s.move(1)
        elif action == "prev_photo":
            s.move(-1)
        elif action == "next_group":
            s.move_group(1)
        elif action == "prev_group":
            s.move_group(-1)
        elif action == "pass":
            s.toggle_mark(PICK)
        elif action == "fail":
            s.toggle_mark(REJECT)
        elif action == "clear":
            s.mark(UNDECIDED)
        elif action == "fail_rest":
            n = s.fail_rest()
            self._flash(tr("나머지 {n}장 Fail → 다음 그룹", n=n) if n else tr("다음 그룹"))
        elif action.startswith("rate_"):
            s.rate(int(action[-1]))
        elif action.startswith("quick_tag_"):
            n = int(action[-1])
            if n <= len(self.config.quick_tags):
                self._toggle_tag(self.config.quick_tags[n - 1])
                return
        elif action == "toggle_zoom":
            if self.stack.currentWidget() is v:
                v.toggle_one_to_one(v.cursor_anchor())
                self._request_full_if_zoomed()
        elif action == "zoom_in":
            v.zoom_by(1.25, v.cursor_anchor())
            self._request_full_if_zoomed()
        elif action == "zoom_out":
            v.zoom_by(0.8, v.cursor_anchor())
        elif action == "toggle_grid":
            self.stack.setCurrentWidget(self.viewer if self.stack.currentWidget() is self.grid_page
                                        else self.grid_page)
            self._shown_group = -1
        elif action == "toggle_tagbar":
            self.config.show_tagbar = not self.config.show_tagbar
            self.tagbar.setVisible(self.config.show_tagbar)
            self.config.save()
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
            self.guide.setVisible(self.config.show_guide)
            self.config.save()
            self._place_overlays()
            return
        elif action == "toggle_info":
            self.config.show_info = not self.config.show_info
            self.info_panel.setVisible(self.config.show_info)
            self.config.save()
            self._update_info()
            return
        elif action == "toggle_advance":
            self.config.advance_after_mark = not self.config.advance_after_mark
            s.auto_advance = self.config.advance_after_mark
            self.config.save()
            self._flash(tr("Pass/Fail 후 다음 사진으로 넘어감") if s.auto_advance else tr("Pass/Fail 후 이 사진에 머묾"))
            self._update_advance_btn()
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
        self.strip.set_current(p, s.group_index)
        self.grid.set_current(p, s.group_index)
        when = s.burst.start.strftime("%H:%M:%S") if s.burst.start else ""
        label = self.strip.model_.group_label(s.group_index) or tr("단독 사진")
        self.grid_title.setText(f"<b>{label}</b><span style='color:{theme.FAINT}'> &nbsp; {when}</span>")

        self.tagbar.set_current(p.tags)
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
        self._scope_img = img
        self._update_scopes()
        self._request_full_if_zoomed()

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
        state = {PICK: f"<span style='color:{theme.PASS}'>✓ Pass</span>",
                 REJECT: f"<span style='color:{theme.FAIL}'>✗ Fail</span>"}.get(
                     p.state, f"<span style='color:{theme.DIM}'>{tr('미정')}</span>")
        stars = f" &nbsp;<span style='color:{theme.ACCENT}'>{'★' * p.rating}</span>" if p.rating else ""
        tags = f" &nbsp;<span style='color:{theme.DIM}'>#{' #'.join(sorted(p.tags))}</span>" if p.tags else ""
        self.overlay.setText(burst + state + stars + tags)
        self.overlay.adjustSize()
        self._update_info()
        self._update_zoom_label()
        self._place_overlays()

    def _update_info(self) -> None:
        """오른쪽 위 메타데이터 패널 내용."""
        if not self.info_panel.isVisible():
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
        self.overlay.move(12, 12)
        self.guide.adjustSize()
        self.guide.move(12, 12 + self.overlay.height() + 8)
        self.zoom_label.move(self.viewer.width() - self.zoom_label.width() - 12, 12)
        if self.info_panel.isVisible():
            self.info_panel.move(self.viewer.width() - self.info_panel.width() - 12,
                                 12 + self.zoom_label.height() + 8)
        if self.help.isVisible():
            self.help.adjustSize()
            self.help.move((self.viewer.width() - self.help.width()) // 2,
                           (self.viewer.height() - self.help.height()) // 2)
        if self.flash.isVisible():
            self.flash.move((self.viewer.width() - self.flash.width()) // 2, self.viewer.height() - 70)

    def _update_status(self) -> None:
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
        self.progress.setText(f"✓ {c[PICK]}   ✗ {c[REJECT]}   · {c[UNDECIDED]}   │   "
                              + tr("끝난 그룹 {d}/{n}", d=s.groups_done(), n=len(s.bursts)) + f"{cache_txt}  ")

    def _flash(self, text: str) -> None:
        self.flash.setText(text)
        self.flash.adjustSize()
        self.flash.show()
        self._place_overlays()
        self._flash_timer.start()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._place_overlays()

    # ---------- 마우스 ----------

    def _wheel_step(self, delta: int) -> None:
        self.do("next_photo" if delta > 0 else "prev_photo")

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
        self.worker.stop()
        self.cache.wait()
        self.config.window_state = bytes(self.saveState().toBase64()).decode()
        self.config.save()
        self.session.lib.close()
        self.closed.emit()

    def closeEvent(self, event) -> None:
        self.shutdown()
        super().closeEvent(event)
