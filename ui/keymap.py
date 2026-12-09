"""단축키 배치. 키 → 동작 이름. 여기만 고치면 배치가 바뀐다.

한/영 상태와 상관없이 동작하도록 '글자'가 아니라 '키보드의 물리적 위치'로 키를 읽는다.
(한글 입력 상태에서 F를 누르면 글자는 'ㄹ'이지만 위치는 여전히 F 자리)
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeyEvent

DEBUG = bool(os.environ.get("BURSTCULL_DEBUG_KEYS"))

# 동작 이름 → (키 조합들). 'Shift+1' 처럼 수식키+키 이름.
DEFAULT_BINDINGS: dict[str, list[str]] = {
    "prev_photo":   ["A", "Left"],
    "next_photo":   ["D", "Right"],
    "prev_group":   ["Shift+A", "Up"],
    "next_group":   ["Shift+D", "Down"],
    "compare":      ["W"],                # A/B 비교: 왼쪽에 마지막 Pass 사진
    "zoom_af":      ["S"],                # AF 지점 100% 확대
    "copy":         ["Ctrl+C"],           # 지금 사진(JPEG)을 클립보드로 (Mac ⌘C)
    "toggle_clip":  ["Shift+X"],          # 명부·암부 클리핑 표시
    "pass":         ["F"],
    "fail":         ["R"],
    "fail_rest":    ["G"],
    "clear":        ["C"],
    "toggle_zoom":  ["Space"],
    "zoom_out":     ["Q"],
    "zoom_in":      ["E"],
    "toggle_grid":  ["Tab"],
    "toggle_tagbar": ["B"],
    "tag_input":    ["Return"],
    "undo":         ["Z", "Ctrl+Z"],      # macOS에서 Qt의 Ctrl = ⌘
    "help":         ["H"],
    "toggle_guide": ["I"],
    "toggle_info": ["Y"],                 # 메타데이터 패널
    "toggle_advance": ["`"],              # 숫자 1 왼쪽 키: Pass/Fail 후 자동 넘김 켜고 끄기
    "scope_histogram": ["X"],
    "scope_vectorscope": ["V"],
    "scope_waveform": ["T"],
    **{f"rate_{n}": [str(n)] for n in range(0, 6)},
    **{f"quick_tag_{n}": [f"Shift+{n}"] for n in range(1, 10)},
    **{f"group_tag_{n}": [f"Alt+{n}"] for n in range(1, 10)},     # ⌥숫자: 그룹 전체에
}

# macOS 가상 키코드 (물리 위치, ANSI 배열) → 키 이름
_MAC_KEYCODES = {
    0x00: "A", 0x01: "S", 0x02: "D", 0x03: "F", 0x04: "H", 0x05: "G", 0x06: "Z", 0x07: "X",
    0x08: "C", 0x09: "V", 0x0B: "B", 0x0C: "Q", 0x0D: "W", 0x0E: "E", 0x0F: "R", 0x10: "Y",
    0x11: "T", 0x12: "1", 0x13: "2", 0x14: "3", 0x15: "4", 0x16: "6", 0x17: "5", 0x19: "9",
    0x1A: "7", 0x1C: "8", 0x1D: "0", 0x24: "Return", 0x4C: "Return", 0x30: "Tab",
    0x22: "I", 0x31: "Space", 0x32: "`", 0x33: "Backspace", 0x35: "Escape",
    0x7B: "Left", 0x7C: "Right", 0x7D: "Down", 0x7E: "Up",
}

# Windows 스캔코드 (물리 위치, set 1) → 키 이름. 한글 입력 상태에서도 위치로 읽기 위해
_WIN_SCANCODES = {
    0x1E: "A", 0x1F: "S", 0x20: "D", 0x21: "F", 0x22: "G", 0x23: "H", 0x2C: "Z", 0x2D: "X",
    0x2E: "C", 0x2F: "V", 0x30: "B", 0x10: "Q", 0x11: "W", 0x12: "E", 0x13: "R", 0x14: "T",
    0x15: "Y", 0x17: "I", 0x02: "1", 0x03: "2", 0x04: "3", 0x05: "4", 0x06: "5", 0x07: "6",
    0x08: "7", 0x09: "8", 0x0A: "9", 0x0B: "0", 0x29: "`",
}

# 다른 OS용: Qt 키 → 키 이름 (Shift+숫자는 기호로 들어오므로 숫자로 되돌림)
_QT_KEYS = {
    Qt.Key_Return: "Return", Qt.Key_Enter: "Return", Qt.Key_Tab: "Tab", Qt.Key_Backtab: "Tab",
    Qt.Key_Space: "Space", Qt.Key_QuoteLeft: "`", Qt.Key_Backspace: "Backspace", Qt.Key_Escape: "Escape",
    Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
    Qt.Key_Exclam: "1", Qt.Key_At: "2", Qt.Key_NumberSign: "3", Qt.Key_Dollar: "4",
    Qt.Key_Percent: "5", Qt.Key_AsciiCircum: "6", Qt.Key_Ampersand: "7",
    Qt.Key_Asterisk: "8", Qt.Key_ParenLeft: "9", Qt.Key_ParenRight: "0",
}


# 자판·입력기와 상관없는 특수 키는 Qt 키 코드로 읽는다
_SPECIAL = {
    Qt.Key_Return: "Return", Qt.Key_Enter: "Return", Qt.Key_Tab: "Tab", Qt.Key_Backtab: "Tab",
    Qt.Key_Space: "Space", Qt.Key_Backspace: "Backspace", Qt.Key_Escape: "Escape",
    Qt.Key_Left: "Left", Qt.Key_Right: "Right", Qt.Key_Up: "Up", Qt.Key_Down: "Down",
}
_SPECIAL_NAMES = set(_SPECIAL.values())


def key_name(event: QKeyEvent) -> str | None:
    """이벤트 → 'Shift+F' 같은 이름. 모르는 키면 None.

    1) Tab·Enter·Space·화살표 같은 특수 키 → Qt 키 코드
    2) 글자·숫자 (macOS) → 물리 키 위치 (한글 입력 상태여도 F 자리는 F)
       단, macOS 키코드 0은 'A'이면서 '정보 없음'이기도 해서, 진짜 A인지 한 번 더 확인
    3) 그 밖 → Qt 키 코드
    """
    k = event.key()
    name = _SPECIAL.get(k)
    if name is None and sys.platform == "darwin":
        nvk = event.nativeVirtualKey()
        cand = _MAC_KEYCODES.get(nvk)
        if nvk == 0 and not (k == Qt.Key_A or event.text().lower() in ("a", "ㅁ")):
            cand = None
        if cand not in _SPECIAL_NAMES:
            name = cand
    elif name is None and sys.platform == "win32":
        name = _WIN_SCANCODES.get(event.nativeScanCode())
    if name is None:
        if k in _QT_KEYS:
            name = _QT_KEYS[k]
        elif Qt.Key_A <= k <= Qt.Key_Z or Qt.Key_0 <= k <= Qt.Key_9:
            name = chr(k)
    if name is None:
        return None

    mods = event.modifiers()
    prefix = ""
    if mods & Qt.ControlModifier:
        prefix += "Ctrl+"
    if mods & Qt.AltModifier:
        prefix += "Alt+"
    if mods & Qt.ShiftModifier and name != "Tab":
        prefix += "Shift+"
    return prefix + name


class Keymap:
    def __init__(self, bindings: dict[str, list[str]] | None = None):
        self.bindings = bindings or DEFAULT_BINDINGS
        self._lookup = {key: action for action, keys in self.bindings.items() for key in keys}

    def action_for(self, event: QKeyEvent) -> str | None:
        name = key_name(event)
        action = self._lookup.get(name) if name else None
        if DEBUG:   # BURSTCULL_DEBUG_KEYS=1 ./run.sh  → 터미널에 키 입력 기록
            print(f"[key] type={int(event.type())} qt={event.key():#x} mac={event.nativeVirtualKey():#x} "
                  f"text={event.text()!r} mods={int(event.modifiers().value):#x} → {name} → {action}")
        return action

    def keys_for(self, action: str) -> str:
        """도움말 표시용: 'F' / 'A, Left'"""
        return ", ".join(self.bindings.get(action, []))
