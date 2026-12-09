"""빠른 태그 바(B로 보이기/숨기기)와 태그 입력창(Enter).

빠른 태그 바:  [1 탐조] [2 비행기] ...   현재 사진에 붙어 있으면 켜진 상태로 표시
  - 클릭: 현재 사진에 붙이기/떼기 (Shift+숫자 와 같음)
  - 우클릭: 빠른 태그에서 빼기

태그 입력창:
  Enter        현재 사진에 태그
  Shift+Enter  현재 그룹 전체에 태그
  ⌥+Enter      현재 사진에 태그 + 빠른 태그로 등록
  Esc          취소
"""
from __future__ import annotations

from ui.i18n import tr

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QCompleter, QDialog, QHBoxLayout, QLabel, QLineEdit, QMenu,
                               QPushButton, QVBoxLayout, QWidget)

PHOTO, GROUP = "photo", "group"


class QuickTagBar(QWidget):
    toggled = Signal(str)          # 태그 이름
    remove_requested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("""
            QWidget { background: #272727; }
            QPushButton { background: #323232; color: #e8e8e8; border: 1px solid #3f3f3f;
                          border-radius: 4px; padding: 3px 10px; }
            QPushButton:checked { background: #e3a340; color: #22190c; border-color: #e3a340; }
            QLabel { color: #6f6f6f; }
        """)
        self._layout = QHBoxLayout(self)
        self._layout.setContentsMargins(8, 4, 8, 4)
        self._buttons: dict[str, QPushButton] = {}

    def set_tags(self, names: list[str]) -> None:
        while self._layout.count():
            w = self._layout.takeAt(0).widget()
            if w:
                w.deleteLater()
        self._buttons.clear()
        self._layout.addWidget(QLabel(tr("빠른 태그")))
        for i, name in enumerate(names, start=1):
            b = QPushButton(f"{i}  {name}")
            b.setCheckable(True)
            b.setFocusPolicy(Qt.NoFocus)
            b.clicked.connect(lambda _=False, n=name: self.toggled.emit(n))
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.customContextMenuRequested.connect(lambda _pos, n=name, btn=b: self._menu(n, btn))
            self._layout.addWidget(b)
            self._buttons[name] = b
        hint = tr("⇧숫자 이 사진   {alt}숫자 그룹 전체   Enter 새 태그   {alt}Enter 빠른 태그로 등록")
        if not names:
            hint = tr("Enter로 태그를 입력하고 {alt}Enter로 등록하면 여기에 생겨요")
        self._layout.addStretch()
        self._layout.addWidget(QLabel(hint))

    def set_current(self, tags: set[str]) -> None:
        for name, b in self._buttons.items():
            b.setChecked(name in tags)

    def _menu(self, name: str, button: QPushButton) -> None:
        menu = QMenu(self)
        menu.addAction(tr("'{name}' 빠른 태그에서 빼기", name=name), lambda: self.remove_requested.emit(name))
        menu.exec(button.mapToGlobal(button.rect().bottomLeft()))


class _TagEdit(QLineEdit):
    submitted = Signal(str)        # 모드: photo / group / quick

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            # 자동완성 목록이 떠 있으면 먼저 그걸 고르게 둔다
            c = self.completer()
            if c and c.popup().isVisible():
                super().keyPressEvent(event)
                return
            if event.modifiers() & Qt.AltModifier:
                self.submitted.emit("quick")
            elif event.modifiers() & Qt.ShiftModifier:
                self.submitted.emit(GROUP)
            else:
                self.submitted.emit(PHOTO)
            return
        super().keyPressEvent(event)


class TagInputDialog(QDialog):
    """작은 입력창. 결과: (태그, 'photo' | 'group' | 'quick') 또는 None."""

    def __init__(self, known_tags: list[str], target_text: str, parent=None):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        self.result_value: tuple[str, str] | None = None
        self.setStyleSheet("""
            QDialog { background: #272727; border: 1px solid #3f3f3f; border-radius: 8px; }
            QLineEdit { background: #1f1f1f; color: #e8e8e8; font-size: 16px; padding: 7px;
                        border: 1px solid #e3a340; border-radius: 5px; }
            QLabel { color: #a3a3a3; }
        """)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel(tr("태그 — {target}", target=target_text)))
        self.edit = _TagEdit()
        self.edit.setPlaceholderText(tr("태그 이름"))
        comp = QCompleter(sorted(set(known_tags)), self)
        comp.setCaseSensitivity(Qt.CaseInsensitive)
        comp.setFilterMode(Qt.MatchContains)
        self.edit.setCompleter(comp)
        self.edit.submitted.connect(self._submit)
        lay.addWidget(self.edit)
        lay.addWidget(QLabel(tr("Enter: 이 사진 · Shift+Enter: 그룹 전체 · {alt}Enter: 빠른 태그로 등록 · Esc: 취소")))
        self.setMinimumWidth(460)

    def _submit(self, mode: str) -> None:
        text = self.edit.text().strip()
        if text:
            self.result_value = (text, mode)
            self.accept()

    @classmethod
    def ask(cls, known_tags: list[str], target_text: str, parent=None) -> tuple[str, str] | None:
        dlg = cls(known_tags, target_text, parent)
        if parent is not None:
            g = parent.geometry()
            dlg.adjustSize()
            dlg.move(g.center().x() - dlg.width() // 2, g.top() + g.height() // 3)
        dlg.edit.setFocus()
        dlg.exec()
        return dlg.result_value
