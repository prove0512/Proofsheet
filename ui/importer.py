"""가져오기 확인 창 — 날짜별로 어디에 몇 장이 들어갈지 보여주고, 폴더 이름을 고칠 수 있다.

    가져올 곳: /Volumes/Photo                        [바꾸기]
    ┌──────────┬────────────────────┬──────┬────────┬────────┐
    │ 날짜     │ 폴더 이름 (고칠 수 있음) │ 사진 │ 복사   │ 이미 있음 │
    │ 06-14 토 │ 25-06-14 르망       │ 412  │ 824    │ 0      │
    │ 06-15 일 │ 25-06-15           │ 229  │ 458    │ 0      │
    └──────────┴────────────────────┴──────┴────────┴────────┘
    복사할 파일 1282개 · 41.2GB             [취소] [가져오기]
"""
from __future__ import annotations

from ui.i18n import tr

from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QHeaderView,
                               QLabel, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from core.importer import ImportPlan, plan_import

COLS = ["날짜", "폴더 이름 (더블클릭해서 고치기)", "사진", "복사할 파일", "이미 있음", "이름 바뀜"]


def _weekday(d) -> str:
    names = tr("월화수목금토일")
    return names[d.weekday()] if len(names) == 7 else names[d.weekday() * 3:d.weekday() * 3 + 3]


class ImportDialog(QDialog):
    def __init__(self, source: Path, dest_root: Path, photos: list, fmt: str, day_start: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("카드에서 가져오기"))
        self.resize(820, 480)
        self.source, self.dest_root, self.photos = source, dest_root, photos
        self.fmt, self.day_start = fmt, day_start
        self.names: dict[date, str] = {}
        self.plan: ImportPlan | None = None

        self.src_label = QLabel(tr("가져올 사진: <b>{src}</b> &nbsp; ({n}장)", src=source, n=len(photos)))
        self.dst_label = QLabel()
        change = QPushButton(tr("바꾸기"))
        change.clicked.connect(self._change_dest)
        dst_row = QHBoxLayout()
        dst_row.addWidget(self.dst_label, 1)
        dst_row.addWidget(change)

        self.table = QTableWidget(0, len(COLS))
        self.table.setHorizontalHeaderLabels([tr(c) for c in COLS])
        self.table.verticalHeader().hide()
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.itemChanged.connect(self._name_edited)

        self.summary = QLabel()
        note = QLabel(tr("새벽 {h}시 전에 찍은 사진은 전날 폴더로 들어가요 · 카드의 원본은 지우지 않아요 · "
                         "이미 가져온 사진은 건너뛰어요", h=day_start))
        note.setStyleSheet("color: #a3a3a3;")
        note.setWordWrap(True)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.ok = buttons.button(QDialogButtonBox.Ok)
        self.ok.setText(tr("가져오기"))
        buttons.button(QDialogButtonBox.Cancel).setText(tr("취소"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)

        lay = QVBoxLayout(self)
        lay.addWidget(self.src_label)
        lay.addLayout(dst_row)
        lay.addWidget(self.table, 1)
        lay.addWidget(self.summary)
        lay.addWidget(note)
        lay.addWidget(buttons)
        self._replan()

    def _replan(self) -> None:
        self.plan = plan_import(self.source, self.dest_root, self.photos, self.names,
                                fmt=self.fmt, day_start_hour=self.day_start)
        self.dst_label.setText(tr("가져갈 곳: <b>{dest}</b>", dest=self.dest_root))
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.plan.days))
        for r, d in enumerate(self.plan.days):
            cells = [f"{d.day:%Y-%m-%d} {_weekday(d.day)}", d.folder_name,
                     str(d.photos) + (tr(" + 영상 {n}", n=d.videos) if d.videos else ""),
                     str(len(d.tasks)), str(d.skipped) if d.skipped else "", str(d.renamed) if d.renamed else ""]
            for c, text in enumerate(cells):
                item = QTableWidgetItem(text)
                if c != 1:
                    item.setFlags(item.flags() & ~Qt.ItemIsEditable)
                if c >= 2:
                    item.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                item.setData(Qt.UserRole, d.day)
                self.table.setItem(r, c, item)
        self.table.blockSignals(False)
        n, size = self.plan.total_files, self.plan.total_bytes
        self.summary.setText(tr("<b>복사할 파일 {n}개 · {gb:.1f}GB</b>", n=n, gb=size / 1e9)
                             + ("" if n else tr(" — 전부 이미 가져온 사진이에요")))
        self.ok.setEnabled(n > 0)

    def _name_edited(self, item: QTableWidgetItem) -> None:
        if item.column() != 1:
            return
        name = item.text().strip().replace("/", "-")
        day = item.data(Qt.UserRole)
        if name:
            self.names[day] = name
        else:
            self.names.pop(day, None)
        self._replan()                 # 폴더가 바뀌면 '이미 있음' 계산도 다시

    def _change_dest(self) -> None:
        path = QFileDialog.getExistingDirectory(self, tr("가져갈 곳 (하드디스크의 사진 폴더)"), str(self.dest_root))
        if path:
            self.dest_root = Path(path)
            self._replan()
