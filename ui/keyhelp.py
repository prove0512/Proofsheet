"""H 도움말: 키보드 모양으로 — 어느 키가 무슨 일을 하는지 자리 그대로 보여 준다.

왼손 자리(숫자 줄 ~ Shift 줄)를 실제 키보드처럼 그리고, 각 키에 하는 일을 적는다.
색은 종류별: 이동(파랑) · 고르기(초록/빨강) · 보기(앰버) · 도구(회색). 안 쓰는 키는 흐리게.
오른쪽에는 수식키 조합과 마우스(오른손) 설명.
"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget

from ui import theme
from ui.i18n import ALT, CMD, tr

NAV, MARK_OK, MARK_NO, VIEW, TOOL = "nav", "ok", "no", "view", "tool"
COLORS = {NAV: "#5b8fd6", MARK_OK: theme.PASS, MARK_NO: theme.FAIL, VIEW: theme.ACCENT, TOOL: "#9a9a9a"}

# (키 글자, 너비 배수)
ROWS = [
    [("`", 1), ("1", 1), ("2", 1), ("3", 1), ("4", 1), ("5", 1), ("6", 1), ("7", 1), ("8", 1), ("9", 1), ("0", 1)],
    [("Tab", 1.5), ("Q", 1), ("W", 1), ("E", 1), ("R", 1), ("T", 1), ("Y", 1), ("U", 1), ("I", 1), ("O", 1)],
    [("Caps", 1.8), ("A", 1), ("S", 1), ("D", 1), ("F", 1), ("G", 1), ("H", 1), ("J", 1), ("K", 1), ("L", 1)],
    [("⇧", 2.3), ("Z", 1), ("X", 1), ("C", 1), ("V", 1), ("B", 1), ("N", 1), ("M", 1), (",", 1)],
    [("", 3.6), ("Space", 5.4)],
]


def _labels() -> dict[str, tuple[str, str]]:
    """키 → (하는 일, 종류)."""
    return {
        "`": (tr("자동 넘김"), TOOL),
        "1": (tr("★1"), MARK_OK), "2": (tr("★2"), MARK_OK), "3": (tr("★3"), MARK_OK),
        "4": (tr("★4"), MARK_OK), "5": (tr("★5"), MARK_OK), "0": (tr("별점 지움"), TOOL),
        "Tab": (tr("그리드"), VIEW), "Q": (tr("축소"), VIEW), "W": (tr("A/B 비교"), VIEW),
        "E": (tr("확대"), VIEW), "R": ("Fail", MARK_NO), "T": (tr("웨이브폼"), VIEW),
        "Y": (tr("정보"), VIEW), "I": (tr("키·설정"), TOOL),
        "A": (tr("◀ 사진"), NAV), "S": (tr("AF 100%"), VIEW), "D": (tr("사진 ▶"), NAV),
        "F": ("Pass", MARK_OK), "G": (tr("나머지 Fail"), MARK_NO), "H": (tr("도움말"), TOOL),
        "Z": (tr("되돌리기"), TOOL), "X": (tr("히스토그램"), VIEW), "C": (tr("미정"), TOOL),
        "V": (tr("벡터스코프"), VIEW), "B": (tr("태그 바"), TOOL),
        "Space": (tr("맞춤 ↔ 100%"), VIEW),
    }


def _combos() -> list[tuple[str, str]]:
    return [
        ("⇧A  ⇧D", tr("이전·다음 그룹")),
        ("⇧1–9", tr("빠른 태그 (이 사진)")),
        (f"{ALT}1–9", tr("빠른 태그 (그룹 전체)")),
        ("Enter", tr("새 태그  ·  ⇧Enter 그룹 전체")),
        ("⇧X", tr("클리핑 표시")),
        (f"{CMD}C", tr("JPEG 복사")),
        (f"{CMD}W", tr("저장하고 닫기")),
        ("", ""),
        (tr("휠"), tr("사진 넘기기")),
        (tr("가로 휠 / {alt}휠"), tr("확대·축소")),
        (tr("드래그"), tr("움직이기")),
        (tr("스트립·막대 클릭"), tr("그 사진으로")),
    ]


class KeyboardHelp(QWidget):
    U = 64          # 키 한 칸
    GAP = 6

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        kb_w = max(sum(w for _k, w in row) for row in ROWS) * (self.U + self.GAP)
        self.base_w, self.base_h = int(kb_w + 380 + 60), int(len(ROWS) * (self.U + self.GAP) + 90)
        self._scale = 1.0
        self.resize(self.base_w, self.base_h)

    def adjustSize(self) -> None:        # 크기는 fit_to 로
        pass

    def fit_to(self, w: int, h: int) -> None:
        """창이 작으면 통째로 줄여서 다 보이게."""
        self._scale = min(1.0, (w - 24) / self.base_w, (h - 24) / self.base_h)
        self.resize(int(self.base_w * self._scale), int(self.base_h * self._scale))

    def paintEvent(self, _e) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self._scale, self._scale)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(22, 22, 22, 242))
        p.drawRoundedRect(QRectF(0, 0, self.base_w, self.base_h), 14, 14)

        title = QFont(p.font())
        title.setPointSizeF(title.pointSizeF() * 1.25)
        title.setBold(True)
        p.setFont(title)
        p.setPen(theme.qcolor(theme.TEXT))
        p.drawText(QRectF(28, 16, 600, 30), Qt.AlignLeft | Qt.AlignVCenter, tr("왼손 키   ·   H 닫기"))

        labels = _labels()
        small = QFont(p.font()); small.setBold(False); small.setPointSizeF(max(8.0, small.pointSizeF() * 0.62))
        keyf = QFont(p.font()); keyf.setBold(True); keyf.setPointSizeF(max(8.0, keyf.pointSizeF() * 0.72))
        U, G = self.U, self.GAP
        y = 60
        for row in ROWS:
            x = 28
            for key, w in row:
                r = QRectF(x, y, w * U + (w - 1) * G, U)
                x += w * (U + G)
                if not key:
                    continue
                text, kind = labels.get(key, ("", None))
                col = QColor(COLORS[kind]) if kind else None
                fill = QColor(col) if col else QColor(255, 255, 255, 14)
                if col:
                    fill.setAlpha(46)
                p.setPen(QPen(col if col else QColor(255, 255, 255, 30), 1.4 if col else 1))
                p.setBrush(fill)
                p.drawRoundedRect(r.adjusted(0.5, 0.5, -0.5, -0.5), 8, 8)
                p.setFont(keyf)
                p.setPen(QColor(255, 255, 255, 235) if col else QColor(255, 255, 255, 70))
                p.drawText(r.adjusted(8, 5, -6, -6), Qt.AlignLeft | Qt.AlignTop, key)
                if text:
                    p.setFont(small)
                    p.setPen(col.lighter(135))
                    p.drawText(r.adjusted(4, 0, -4, -6), Qt.AlignHCenter | Qt.AlignBottom | Qt.TextWordWrap, text)
            y += U + G

        # 오른쪽: 조합키와 마우스
        x0 = 28 + max(sum(w for _k, w in row) for row in ROWS) * (U + G) + 30
        yy = 64
        body = QFont(p.font()); body.setBold(False); body.setPointSizeF(max(9.0, body.pointSizeF() * 0.85))
        bold = QFont(body); bold.setBold(True)
        for k, text in _combos():
            if not k:
                p.setPen(QPen(QColor(255, 255, 255, 30), 1))
                p.drawLine(int(x0), int(yy + 6), int(x0 + 340), int(yy + 6))
                yy += 16
                continue
            p.setFont(bold)
            p.setPen(theme.qcolor(theme.TEXT))
            p.drawText(QRectF(x0, yy, 130, 22), Qt.AlignLeft | Qt.AlignVCenter, k)
            p.setFont(body)
            p.setPen(theme.qcolor(theme.DIM))
            p.drawText(QRectF(x0 + 132, yy, 230, 22), Qt.AlignLeft | Qt.AlignVCenter, text)
            yy += 25
        p.end()
