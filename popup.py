# -*- coding: utf-8 -*-
"""대답을 요점만 정리해 보여 주는 팝업. 자비스 구체가 사라져도 읽을 때까지 남고, 하던 일의 입력 위치를 빼앗지 않는다."""
import collections
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

import summary

WIDTH = 440
STYLE = """
* { font-family: 'Malgun Gothic', 'Noto Sans CJK KR'; color: #E6ECF2; }
#box { background: #10151B; border: 1px solid #465462; border-radius: 10px; }
#asked { color: #A9B6C3; font-size: 12px; }
#head { color: #FFFFFF; font-size: 18px; font-weight: 600; }
#dot { color: #FFBE5A; font-size: 15px; }
#item { font-size: 14px; }
QPushButton { background: transparent; border: 1px solid #36424E; border-radius: 4px; padding: 5px 11px; font-size: 12px; color: #C6D0DA; }
QPushButton:hover, QPushButton:focus { background: #2A3540; color: #FFFFFF; }
QPushButton:checked { background: #FFBE5A; color: #1A1002; border-color: #FFBE5A; }
QPushButton:disabled { color: #55616D; border-color: #232C35; }
"""


class Popup(QWidget):
    """show_answer(글) 로 띄운다. more: '자세히'를 눌렀을 때 할 일"""

    def __init__(self, owner, seconds=60):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowDoesNotAcceptFocus)
        self.owner, self.seconds = owner, seconds
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("자비스 답변")
        self.setStyleSheet(STYLE)
        self.past, self.at, self.left, self.drag = collections.deque(maxlen=12), 0, 0.0, None      # 지난 답은 메모리에만 둔다
        self.seen = time.monotonic()
        out = QVBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        box = QFrame(objectName="box")
        out.addWidget(box)
        col = QVBoxLayout(box)
        col.setContentsMargins(20, 16, 20, 14)
        col.setSpacing(9)
        self.asked, self.head = QLabel(objectName="asked"), QLabel(objectName="head")
        for x in (self.asked, self.head):
            x.setWordWrap(True)
            x.setTextFormat(Qt.PlainText)
            col.addWidget(x)
        self.items = QVBoxLayout()
        self.items.setSpacing(7)
        col.addLayout(self.items)
        row = QHBoxLayout()
        row.setSpacing(6)
        row.setContentsMargins(0, 6, 0, 0)
        make = lambda text, act: QPushButton(text, clicked=lambda: act())
        self.back = make("이전 답", self.older)
        self.more = make("자세히", self.detail)
        self.pin = QPushButton("고정", checkable=True)
        for b in (self.back, self.more, make("복사", self.copy)):
            row.addWidget(b)
        row.addStretch(1)
        row.addWidget(self.pin)
        row.addWidget(make("닫기", self.close_now))
        for i in range(row.count()):
            if b := row.itemAt(i).widget():
                b.setCursor(Qt.PointingHandCursor)
        col.addLayout(row)
        self.setFixedWidth(WIDTH)
        self.timer = QTimer(self, timeout=self.count, interval=500)

    # ── 내용 ──
    def show_answer(self, text, asked="", title="", report=""):
        self.past.appendleft({"text": text, "asked": asked, "title": title, "report": report})
        self.pin.setChecked(False)
        self.draw(0)

    def draw(self, i):
        self.at, a = i, self.past[i]
        head, items, cut = summary.shape(a["text"], a["report"])
        self.asked.setText(summary.cut(a["asked"], 70))
        self.asked.setVisible(bool(a["asked"]))
        self.head.setText(head)
        while self.items.count():
            w = self.items.takeAt(0).widget()
            w.hide()
            w.setParent(None)
            w.deleteLater()
        for s in items:
            line = QWidget()
            r = QHBoxLayout(line)
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(9)
            r.addWidget(QLabel("•", objectName="dot"), 0, Qt.AlignTop)
            t = QLabel(s, objectName="item")
            t.setTextFormat(Qt.PlainText)
            t.setWordWrap(True)
            t.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum)
            r.addWidget(t, 1)
            self.items.addWidget(line)
        self.more.setVisible(bool(a["report"] or cut))
        self.back.setEnabled(i + 1 < len(self.past))
        self.left, self.seen = float(self.seconds), time.monotonic()
        self.fit()
        self.show()
        self.fit()
        self.timer.start()

    def fit(self):
        """높이를 내용에 맞추고 자비스 구체를 가리지 않는 왼쪽에 둔다"""
        self.layout().activate()
        h = self.layout().totalHeightForWidth(WIDTH) if self.layout().hasHeightForWidth() else self.sizeHint().height()
        self.setFixedHeight(max(110, h))
        if self.drag == "moved":                       # 사용자가 옮겨 둔 자리를 지킨다
            return
        area, o = QGuiApplication.primaryScreen().availableGeometry(), self.owner.geometry()
        x, y = o.x() + round(o.width() * .2) - WIDTH, o.center().y() - self.height() // 2
        self.move(max(area.left() + 12, min(area.right() - WIDTH - 12, x)), max(area.top() + 12, min(area.bottom() - self.height() - 12, y)))

    # ── 단추 ──
    def older(self):
        if self.at + 1 < len(self.past):
            self.draw(self.at + 1)

    def detail(self):
        a = self.past[self.at]
        self.owner.show_detail(a["title"] or summary.cut(a["asked"] or "자비스의 답", 40), a["report"] or a["text"])
        self.close_now()

    def copy(self):
        a = self.past[self.at]
        QApplication.clipboard().setText(a["text"] + ("\n\n" + a["report"] if a["report"] else ""))

    def close_now(self):
        self.timer.stop()
        self.hide()

    # ── 스스로 닫기 ──
    def count(self):
        """말하는 중, 마우스를 올려 둔 동안, 고정했을 때는 시간을 세지 않는다. seconds 가 0 이면 닫을 때까지 둔다"""
        now = time.monotonic()
        passed, self.seen = now - self.seen, now
        if not self.seconds or self.pin.isChecked() or self.underMouse() or self.owner.talking():
            return
        self.left -= passed
        if self.left <= 0:
            self.close_now()

    def mousePressEvent(self, e):
        self.grab_at = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self.drag = "moved"
            self.move(e.globalPosition().toPoint() - self.grab_at)
