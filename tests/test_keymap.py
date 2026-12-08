"""단축키 해석 테스트 — macOS 키 이벤트를 흉내 낸다."""
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

import ui.keymap as km


def ev(key, nvk=0, text="", mods=Qt.NoModifier):
    return QKeyEvent(QEvent.KeyPress, key, mods, 0, nvk, 0, text)


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setattr(km.sys, "platform", "darwin")


def test_tab_with_empty_mac_keycode_is_tab_not_a(mac):
    assert km.key_name(ev(Qt.Key_Tab, nvk=0)) == "Tab"          # 이전 버그: 'A'(이전 사진)로 읽힘
    assert km.key_name(ev(Qt.Key_Tab, nvk=0x30)) == "Tab"
    assert km.key_name(ev(Qt.Key_Return, nvk=0, text="\r")) == "Return"
    assert km.key_name(ev(Qt.Key_Space, nvk=0, text=" ")) == "Space"


def test_real_a_still_works(mac):
    assert km.key_name(ev(Qt.Key_A, nvk=0, text="a")) == "A"
    assert km.key_name(ev(0, nvk=0, text="ㅁ")) == "A"            # 한글 입력 상태의 A 자리


def test_hangul_mode_uses_physical_key(mac):
    assert km.key_name(ev(0, nvk=0x03, text="ㄹ")) == "F"
    assert km.key_name(ev(Qt.Key_Exclam, nvk=0x12, text="!", mods=Qt.ShiftModifier)) == "Shift+1"
    assert km.key_name(ev(Qt.Key_QuoteLeft, nvk=0x32, text="`")) == "`"


def test_unknown_zero_keycode_is_ignored(mac):
    assert km.key_name(ev(Qt.Key_F13, nvk=0)) is None


def test_other_os_uses_qt_keys(monkeypatch):
    monkeypatch.setattr(km.sys, "platform", "linux")
    assert km.key_name(ev(Qt.Key_Tab)) == "Tab"
    assert km.key_name(ev(Qt.Key_F)) == "F"
    assert km.Keymap().action_for(ev(Qt.Key_Tab)) == "toggle_grid"


def test_windows_scancodes(monkeypatch):
    monkeypatch.setattr(km.sys, "platform", "win32")
    e = QKeyEvent(QEvent.KeyPress, 0, Qt.NoModifier, 0x21, 0, 0, "ㄹ")      # 한글 상태의 F 자리
    assert km.key_name(e) == "F"
    e = QKeyEvent(QEvent.KeyPress, Qt.Key_Tab, Qt.NoModifier, 0x0F, 0, 0, "")
    assert km.key_name(e) == "Tab"
    e = QKeyEvent(QEvent.KeyPress, Qt.Key_Exclam, Qt.ShiftModifier, 0x02, 0, 0, "!")
    assert km.key_name(e) == "Shift+1"


def test_i18n_english():
    from ui import i18n
    i18n.LANG = "en"
    try:
        assert i18n.tr("사진 {t}장, 새로 {n} · 변경 {u}", t=3, n=1, u=0) == "3 photos, 1 new · 0 changed"
        assert i18n.tr("없는 문장") == "없는 문장"
    finally:
        i18n.LANG = "ko"
