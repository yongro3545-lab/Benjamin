# -*- coding: utf-8 -*-
"""자비스 대시보드: 할 수 있는 일, 정리 결과, 마이크, 메일·EP, Copilot, 두 PC 맞추기를 한 창에서 한다."""
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PySide6.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox,
                               QPlainTextEdit, QProgressBar, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget)

import core as C
import features
import mic
from myvoice import FILE as VOICE_FILE, NEED, MyVoice
from wake import learn

BASE = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
STYLE = """
* { font-family: 'Malgun Gothic', 'Noto Sans CJK KR'; font-size: 13px; color: #E6ECF2; }
#root, QScrollArea, #page { background: #10151B; border: 0; }
#side { background: #0B0F14; }
#side QPushButton { text-align: left; border: 0; background: transparent; padding: 11px 16px; font-size: 14px; color: #A9B6C3; }
#side QPushButton:hover { color: #FFFFFF; }
#side QPushButton:checked { background: #1C242D; color: #FFD08A; font-weight: 600; }
#side QPushButton:focus { border: 1px solid #FFBE5A; }
#card { background: #19212A; border: 1px solid #2A3540; border-radius: 6px; }
QPushButton { background: #2A3540; border: 1px solid #465462; border-radius: 4px; padding: 7px 13px; }
QPushButton:hover, QPushButton:focus { background: #3A4856; border-color: #8FA0B0; }
QPushButton:disabled { color: #6E7B88; background: #1C242D; }
QPushButton#main { background: #FFBE5A; color: #1A1002; border-color: #FFBE5A; font-weight: 600; }
QPushButton#main:hover, QPushButton#main:focus { background: #FFD08A; }
QLineEdit, QComboBox, QPlainTextEdit, QListWidget { background: #0B0F14; border: 1px solid #36424E; border-radius: 4px; padding: 7px; selection-background-color: #56616F; }
QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus { border-color: #FFBE5A; }
QComboBox QAbstractItemView { background: #19212A; }
QProgressBar { background: #0B0F14; border: 1px solid #36424E; border-radius: 3px; height: 14px; }
QProgressBar::chunk { background: #FFBE5A; }
QScrollBar:vertical { background: transparent; width: 10px; } QScrollBar::handle:vertical { background: #36424E; border-radius: 5px; min-height: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; }
"""


def label(text="", size=13, color="", bold=False, wrap=True):
    x = QLabel(text)
    x.setWordWrap(wrap)
    x.setTextInteractionFlags(Qt.TextSelectableByMouse)
    x.setStyleSheet(f"font-size: {size}px;" + (f"color: {color};" if color else "") + ("font-weight: 600;" if bold else ""))
    return x


def button(text, act, main=False):
    b = QPushButton(text)
    b.clicked.connect(lambda: act())
    b.setCursor(Qt.PointingHandCursor)
    if main:
        b.setObjectName("main")
    return b


def row(*items, stretch=True):
    r = QHBoxLayout()
    r.setSpacing(8)
    for x in items:
        r.addWidget(x)
    if stretch:
        r.addStretch(1)
    return r


def permission():
    """Windows 마이크 권한: (허용 여부, 회사가 관리하는지). 모르면 None"""
    if not WINDOWS:
        return None, False
    import winreg

    def get(root, path, name):
        try:
            with winreg.OpenKey(root, path) as k:
                return winreg.QueryValueEx(k, name)[0]
        except OSError:
            return None
    store = r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\microphone"
    every = [get(winreg.HKEY_LOCAL_MACHINE, store, "Value"), get(winreg.HKEY_CURRENT_USER, store, "Value"), get(winreg.HKEY_CURRENT_USER, store + r"\NonPackaged", "Value")]
    managed = get(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Policies\Microsoft\Windows\AppPrivacy", "LetAppsAccessMicrophone") == 2
    return ("Deny" not in every and not managed), managed


class Panel(QWidget):
    PAGES = ("할 수 있는 일", "정리 결과", "마이크 · 내 목소리", "메일 · EP", "Copilot 연결", "집 · 회사 맞추기")

    def __init__(self, w):
        super().__init__(None)
        self.w, self.proc = w, None
        self.setObjectName("root")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setWindowTitle("자비스 대시보드")
        self.setStyleSheet(STYLE)
        area = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1060, area.width() - 40), min(780, area.height() - 60))
        out = QHBoxLayout(self)
        out.setContentsMargins(0, 0, 0, 0)
        out.setSpacing(0)
        side = QWidget(objectName="side")
        side.setAttribute(Qt.WA_StyledBackground)
        side.setFixedWidth(196)
        col = QVBoxLayout(side)
        col.setContentsMargins(0, 20, 0, 14)
        col.setSpacing(2)
        head = label("자비스", 20, "#FFFFFF", True)
        head.setContentsMargins(16, 0, 0, 12)
        col.addWidget(head)
        self.stack, self.tabs = QStackedWidget(), []
        for i, name in enumerate(self.PAGES):
            b = QPushButton(name, checkable=True)
            b.clicked.connect(lambda _, i=i: self.go(i))
            col.addWidget(b)
            self.tabs.append(b)
        col.addStretch(1)
        self.foot = label("", 12, "#8796A5")
        self.foot.setContentsMargins(16, 0, 10, 0)
        col.addWidget(self.foot)
        out.addWidget(side)
        out.addWidget(self.stack, 1)
        for make in (self.page_home, self.page_report, self.page_mic, self.page_mail, self.page_copilot, self.page_sync):
            page = QWidget(objectName="page")
            page.setAttribute(Qt.WA_StyledBackground)
            box = QVBoxLayout(page)
            box.setContentsMargins(26, 22, 26, 22)
            box.setSpacing(12)
            make(box)
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setWidget(page)
            self.stack.addWidget(scroll)
        self.timer = QTimer(self, timeout=self.live, interval=100)
        self.slow = QTimer(self, timeout=self.check, interval=4000)
        self.state = None
        self.go(0)

    # ── 공통 ──
    def go(self, i):
        self.stack.setCurrentIndex(i)
        for k, b in enumerate(self.tabs):
            b.setChecked(k == i)
        ear = self.w.ear
        if ear:
            if i == 2 and not ear.testing:
                self.again()
            elif i != 2:
                ear.testing = False
        self.check()

    def open(self, i=0):
        self.show()
        self.setWindowState(self.windowState() & ~Qt.WindowMinimized)
        self.raise_()
        self.activateWindow()
        self.timer.start()
        self.slow.start()
        self.go(i)

    def closeEvent(self, e):
        self.timer.stop()
        self.slow.stop()
        if self.w.ear:
            self.w.ear.testing = False
        super().closeEvent(e)

    def save(self, **change):
        self.w.s.update(change)
        C.save_settings(self.w.s)

    def title(self, box, text, sub):
        box.addWidget(label(text, 22, "#FFFFFF", True))
        box.addWidget(label(sub, 13, "#A9B6C3"))

    def card(self, box, title="", text=""):
        f = QFrame(objectName="card")
        c = QVBoxLayout(f)
        c.setContentsMargins(16, 13, 16, 14)
        c.setSpacing(8)
        if title:
            c.addWidget(label(title, 15, "#FFFFFF", True))
        if text:
            c.addWidget(label(text, 13, "#B6C2CE"))
        box.addWidget(f)
        return c

    def step(self, box, n, title, text, *buttons):
        c = self.card(box)
        state = label("", 13, "#8796A5", True, False)
        top = QHBoxLayout()
        top.addWidget(label(f"{n}. {title}", 15, "#FFFFFF", True), 1)
        top.addWidget(state)
        c.addLayout(top)
        c.addWidget(label(text, 13, "#B6C2CE"))
        if buttons:
            c.addLayout(row(*buttons))
        return state

    @staticmethod
    def mark(x, ok, text):
        x.setText(("● " if ok else "○ ") + text)
        x.setStyleSheet(f"font-weight: 600; color: {'#8FE3B4' if ok else '#FFD08A' if ok is None else '#FF9F92'};")

    def run(self, *args, done=None, box=None):
        """설치 프로그램에 일을 맡기고 진행 상황을 보여 준다"""
        if self.proc:
            box.appendPlainText("앞의 작업이 끝난 뒤 다시 눌러 주세요.")
            return
        exe = re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable, flags=re.I)
        self.proc = p = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONUNBUFFERED", "1")
        p.setProcessEnvironment(env)
        p.setWorkingDirectory(str(BASE))
        p.setProcessChannelMode(QProcess.MergedChannels)
        if WINDOWS:
            p.setCreateProcessArgumentsModifier(lambda a: setattr(a, "flags", a.flags | 0x08000000)) if hasattr(p, "setCreateProcessArgumentsModifier") else None
        lines = []

        def read():
            for t in bytes(p.readAll()).decode("utf-8", "replace").splitlines():
                if t.strip() and not t.startswith("PROGRESS"):
                    lines.append(t)
                    if box is not None:
                        box.appendPlainText(t)

        def end(code, *_):
            read()
            self.proc = None
            if done:
                done(code == 0, lines)
            self.check()
        p.readyRead.connect(read)
        p.finished.connect(end)
        p.errorOccurred.connect(lambda e: e == QProcess.FailedToStart and end(1))
        p.start(exe, [str(BASE / "setup.pyw"), "--do", *args])

    # ── 1 할 수 있는 일 ──
    def page_home(self, box):
        self.title(box, "할 수 있는 일", "'벤자민'을 부른 뒤 아래 말을 그대로 하거나, 여기서 바로 눌러 보세요. 마지막 묶음을 빼면 AI 없이 됩니다.")
        self.say = QLineEdit(placeholderText="말하듯 입력하고 Enter. 예: 내일 일정 알려 줘")
        self.say.returnPressed.connect(self.send)
        box.addLayout(row(self.say, button("실행", self.send, True), stretch=False))
        self.reply = label("", 14, "#FFD08A")
        self.reply.hide()
        box.addWidget(self.reply)
        self.needs = []
        for group, items in features.GROUPS:
            box.addWidget(label(group, 16, "#FFFFFF", True))
            grid = QGridLayout()
            grid.setSpacing(10)
            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)
            for i, (name, say, what, need, now) in enumerate(items):
                f = QFrame(objectName="card")
                c = QVBoxLayout(f)
                c.setContentsMargins(14, 11, 14, 12)
                c.setSpacing(5)
                top = QHBoxLayout()
                top.addWidget(label(name, 14, "#FFFFFF", True), 1)
                state = label("", 12, "#8796A5", wrap=False)
                top.addWidget(state)
                c.addLayout(top)
                c.addWidget(label(f"“벤자민, {say}”", 13, "#FFD08A"))
                c.addWidget(label(what, 12, "#A9B6C3"))
                c.addStretch(1)
                c.addLayout(row(button("해 보기" if now else "고쳐서 쓰기", lambda say=say, now=now: self.use(say, now))))
                self.needs.append((need, state))
                grid.addWidget(f, i // 2, i % 2)
            box.addLayout(grid)
        box.addStretch(1)

    def use(self, say, now):
        self.say.setText(say)
        if now:
            self.send()
        else:
            self.say.setFocus()
            self.stack.currentWidget().verticalScrollBar().setValue(0)

    def send(self):
        text = self.say.text().strip()
        if text:
            self.told("처리하고 있습니다…")
            self.w.appear()
            if not self.w.command(text):
                self.told("앞 작업이 끝난 뒤 다시 눌러 주세요.")

    def told(self, text):
        self.reply.setText(text)
        self.reply.show()

    # ── 2 정리 결과 ──
    def page_report(self, box):
        self.title(box, "정리 결과", "메일, EP 화면, 오늘 한 일을 정리한 내용이 여기에 나옵니다. 저장하지 않으며 자비스를 끄면 사라집니다.")
        self.rep_title = label("아직 정리한 것이 없습니다.", 16, "#FFD08A", True)
        self.rep = QPlainTextEdit(readOnly=True)
        self.rep.setMinimumHeight(430)
        self.wish = QLineEdit(placeholderText="AI에게 부탁할 것 (비우면 요점, 기한, 내가 할 일로 정리)  예: 답장 초안을 정중하게 써 줘")
        box.addWidget(self.rep_title)
        box.addWidget(self.rep, 1)
        box.addLayout(row(button("복사", lambda: QApplication.clipboard().setText(self.rep.toPlainText())), button("메일 다시 정리", lambda: self.use("메일 정리해 줘", True)),
                          button("맨 앞 화면 정리", lambda: self.use("화면 정리해 줘", True))))
        box.addLayout(row(self.wish, button("AI로 정리", self.organize, True), stretch=False))
        box.addWidget(label("'AI로 정리'를 누르면 위 내용이 연결된 AI 서비스로 전송됩니다. 보내기 전에 승인 버튼이 한 번 더 나옵니다. 회사 메일은 회사 규정이 허용하는 AI로만 보내세요.", 12, "#8796A5"))

    def report(self, title, text):
        self.rep_title.setText(title)
        self.rep.setPlainText(text)
        self.open(1)

    def organize(self):
        text = self.rep.toPlainText().strip()
        if text and self.w.core.submit(self.w.core.organize, self.rep_title.text(), text, self.wish.text().strip()):
            self.w.appear()

    # ── 3 마이크 ──
    def page_mic(self, box):
        self.title(box, "마이크 · 내 목소리", "위에서부터 차례로 확인하세요. 이 화면이 열려 있는 동안에는 이름을 불러도 자비스가 나타나지 않습니다.")
        c = self.card(box)
        self.m_head, self.m_todo = label("", 17, "#FFFFFF", True), label("", 13, "#FFD08A")
        c.addWidget(self.m_head)
        c.addWidget(self.m_todo)
        self.m_allow = self.step(box, 1, "Windows 마이크 권한", "아래 단추로 설정을 열어 '마이크 액세스', '앱에서 마이크에 액세스하도록 허용', '데스크톱 앱이 마이크에 액세스하도록 허용'을 모두 켭니다. "
                                 "'조직에서 관리'라고 나오면 회사 IT 부서만 바꿀 수 있습니다.", button("권한 설정 열기", lambda: self.settings("privacy-microphone")))
        self.m_volume = self.step(box, 2, "음소거와 음량", "음소거를 풀고 음량을 90%로 바꿉니다. 노트북의 마이크 끄기 키(F4 등)가 켜져 있으면 키도 눌러 주세요.",
                                  button("음소거 풀고 음량 올리기", self.louder), button("소리 설정 열기", lambda: self.settings("sound")))
        c = self.card(box, "3. 소리가 들어오는지 시험", "말할 때 막대가 움직여야 합니다. 움직이지 않으면 다른 마이크를 고르세요. 모니터나 헤드셋이 기본 마이크로 잡힌 경우가 많습니다.")
        self.pick = QComboBox()
        self.pick.activated.connect(self.choose)
        self.bar = QProgressBar(textVisible=False, maximum=100)
        self.m_info = label("", 12, "#A9B6C3")
        self.play = button("3초 녹음해서 들어 보기", self.echo)
        for x in (self.pick, self.bar, self.m_info):
            c.addWidget(x)
        c.addLayout(row(self.play, button("마이크 목록 새로 고침", self.fill)))
        c = self.card(box, "4. 이름을 알아듣는지 시험하고 내 목소리 등록", f"'벤자민'만 2~3초 간격으로 {NEED}번 넘게 부른 뒤 '내 목소리로 등록'을 누르세요. 글자로 잘못 들려도, 등록한 목소리의 소리 모양으로 알아듣습니다. "
                      "마이크마다 소리가 다르므로 집과 회사에서 각각 한 번씩 등록합니다. 녹음은 남기지 않고 특징값만 이 PC에 저장합니다.")
        self.heard = QListWidget()
        self.heard.setFixedHeight(168)
        self.m_voice = label("", 13)
        c.addWidget(self.heard)
        c.addWidget(self.m_voice)
        self.reg = button("내 목소리로 등록", self.register, True)
        c.addLayout(row(self.reg, button("처음부터 다시", self.again), button("등록 지우기", self.forget)))
        self.keep = QCheckBox("평소에도 이름을 듣기 (끄면 Ctrl+Alt+Space 를 눌렀을 때만 마이크를 켭니다)")
        self.keep.setChecked(bool(self.w.s["wake"]))
        self.keep.toggled.connect(lambda on: self.w.set_ear(on))
        box.addWidget(self.keep)
        box.addStretch(1)
        self.fill()

    @staticmethod
    def settings(name):
        if WINDOWS:
            os.startfile("ms-settings:" + name)

    def fill(self):
        try:
            names = mic.devices()
        except Exception:
            names = []
        self.pick.clear()
        self.pick.addItem("Windows 기본 마이크" + (f" ({names[0]})" if names else ""), "")
        for n in names:
            self.pick.addItem(n, n)
        self.pick.setCurrentIndex(max(0, self.pick.findData(self.w.s["mic"])))

    def choose(self):
        self.save(mic=self.pick.currentData())
        if self.w.ear:
            self.w.ear.device, self.w.ear.reopen = self.w.s["mic"], True
        self.again()

    def again(self):
        self.heard.clear()
        if self.w.ear:
            self.w.ear.start_test()

    def louder(self):
        self.state = mic.endpoint(True)
        self.again()

    def echo(self):
        """마이크가 정말 되는지 내 귀로 확인한다. 메모리에서만 재생하고 버린다"""
        ear = self.w.ear
        if not ear:
            return
        self.play.setEnabled(False)
        self.play.setText("말해 보세요…")
        ear.tape = []

        def back():
            tape, ear.tape = ear.tape or [], None
            self.play.setText("재생하는 중")

            def sound():
                try:
                    import sounddevice as sd
                    if tape:
                        x = np.concatenate(tape)
                        ear.mute_until = time.monotonic() + len(x) / 16000 + 1
                        sd.play(x * min(8, .5 / max(1e-4, float(np.abs(x).max()))), 16000, blocking=True)
                except Exception:
                    pass
            threading.Thread(target=sound, daemon=True).start()
            QTimer.singleShot(3600, lambda: (self.play.setEnabled(True), self.play.setText("3초 녹음해서 들어 보기")))
        QTimer.singleShot(3000, back)

    def register(self):
        ear = self.w.ear
        try:
            me = MyVoice.learn(ear.test_sounds if ear else [])
        except ValueError as e:
            QMessageBox.information(self, "내 목소리 등록", str(e))
            return
        me.save()
        ear.mine = me
        new, _ = learn([t for t, _ in ear.test_heard], self.w.s["wake_words"], self.w.s["wake_heard"])
        self.save(wake_heard=(self.w.s["wake_heard"] + new)[-12:])
        ear.heard = self.w.s["wake_heard"]
        self.again()
        QMessageBox.information(self, "내 목소리 등록", f"{len(me.names)}번 부른 소리로 등록했습니다.\n\n이제 '벤자민'을 몇 번 더 불러 '알아들음'으로 나오는지 확인해 주세요.")

    def forget(self):
        VOICE_FILE.unlink(missing_ok=True)
        self.save(wake_heard=[])
        if self.w.ear:
            self.w.ear.mine, self.w.ear.heard = MyVoice(), []
        self.again()

    # ── 4 메일 · EP ──
    def page_mail(self, box):
        self.title(box, "메일 · EP", "로그인된 화면이나 켜져 있는 아웃룩을 읽기만 합니다. 비밀번호를 받거나, 메일을 보내거나, 읽음 표시를 바꾸지 않습니다.")
        self.s_outlook = self.step(box, 1, "클래식 아웃룩 (가장 정확함)", "아웃룩을 켜 두면 바로 됩니다. 메일함을 직접 읽어 여러 통을 한 번에 정리합니다. 아웃룩이 '프로그램이 접근하려고 합니다'라고 물으면 허용을 눌러 주세요.",
                                   button("안 읽은 메일 정리", lambda: self.use("메일 정리해 줘", True), True), button("오늘 메일 정리", lambda: self.use("오늘 메일 정리해 줘", True)), button("아웃룩 열기", lambda: self.use("아웃룩 열어 줘", True)))
        c = self.card(box, "2. EP, 웹메일, 새 아웃룩", "주소를 등록하면 'EP 열어 줘'라고 말해 열 수 있습니다. 로그인은 평소처럼 직접 합니다. 읽고 싶은 메일이나 공지를 화면에 띄우고 '화면 정리해 줘'라고 하세요. "
                      "지금 보이는 탭의 글만 읽으므로, 메일은 한 통씩 열어야 본문까지 정리됩니다.")
        self.sites = {}
        for name in ("EP", "메일함"):
            e = QLineEdit(self.w.s["sites"].get(name, ""), placeholderText=f"{name} 주소 (https://…)")
            e.editingFinished.connect(self.keep_sites)
            self.sites[name] = e
            t = label(name, 13, wrap=False)
            t.setFixedWidth(52)
            c.addLayout(row(t, e, button("열기", lambda name=name: self.use(f"{name} 열어 줘", True)), stretch=False))
        self.s_site = label("", 12, "#FF9F92")
        c.addWidget(self.s_site)
        c.addLayout(row(button("5초 뒤 맨 앞 화면 정리", self.look_soon, True), button("메일함 화면 정리", lambda: self.use("메일함 화면 정리해 줘", True))))
        c = self.card(box, "3. 정한 시각에 아침 브리핑", "평일 이 시각에 나타나 오늘 일정, 안 읽은 메일, 남은 일을 말해 줍니다. PC와 자비스가 켜져 있어야 합니다.")
        self.when = QLineEdit(self.w.s["brief_at"], placeholderText="08:30 (비우면 끔)")
        self.when.setFixedWidth(170)
        self.when.editingFinished.connect(self.keep_brief)
        self.s_brief = label("", 12, "#A9B6C3")
        c.addLayout(row(self.when, button("지금 해 보기", lambda: self.use("아침 브리핑 해 줘", True)), self.s_brief))
        c = self.card(box, "4. AI로 더 잘 정리하기", "여기까지는 AI 없이 기한과 요청 문장을 골라 줍니다. 요약이나 답장 초안은 '정리 결과'에서 'AI로 정리'를 누르세요. 먼저 Copilot 연결이 필요합니다.")
        c.addLayout(row(button("정리 결과 보기", lambda: self.go(1)), button("Copilot 연결하기", lambda: self.go(4))))
        box.addStretch(1)

    def keep_sites(self):
        sites, bad = dict(self.w.s["sites"]), []
        for name, e in self.sites.items():
            url = e.text().strip()
            if url and not re.match(r"https?://[^\s]+$", url):
                bad.append(name)
            else:
                sites[name] = url
        self.s_site.setText(f"{', '.join(bad)} 주소는 https:// 로 시작해야 합니다." if bad else "")
        self.save(sites=sites)

    def keep_brief(self):
        t = self.when.text().strip().replace("시", ":").replace(" ", "")
        m = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)?", t)
        self.save(brief_at=f"{int(m[1]):02d}:{m[2] or '00'}" if m else "")
        self.when.setText(self.w.s["brief_at"])
        self.s_brief.setText(f"평일 {self.w.s['brief_at']}에 말해 드립니다." if m else "08:30처럼 적어 주세요." if t else "자동 브리핑을 껐습니다.")

    def look_soon(self):
        self.showMinimized()
        QTimer.singleShot(5000, lambda: self.w.command("화면 정리해 줘"))

    # ── 5 Copilot ──
    def page_copilot(self, box):
        self.title(box, "Copilot 연결", "회사 PC에서는 GitHub Copilot만 쓰도록 1번부터 차례로 누르세요. 됐는지는 오른쪽 표시로 알 수 있습니다.")
        self.p_company = self.step(box, 1, "회사 PC 설정", "Claude, Codex 와 카메라를 끕니다. 집 PC에서는 건너뜁니다.", button("회사 PC로 설정", lambda: self.run("company", box=self.log, done=self.reload)))
        self.p_cli = self.step(box, 2, "Copilot CLI 설치와 로그인", "설치되어 있지 않으면 설치하고, 실제로 한 번 물어 확인합니다(크레딧을 조금 씁니다). 로그인 창이 열리면 회사 계정으로 로그인한 뒤 한 번 더 누르세요.",
                               button("설치 · 연결 확인", lambda: self.run("copilot", box=self.log, done=self.reload), True))
        self.p_mode = self.step(box, 3, "막혀 있을 때", "회사에서 Copilot CLI 정책이 꺼져 있으면, 말한 내용을 VS Code 채팅이나 Copilot 앱으로 넘깁니다. 답은 그 창에 나옵니다. 관리자에게는 'Copilot CLI 정책을 켜 달라'고 요청하세요.",
                                button("Copilot 창으로 넘기기", lambda: (self.save(agent="handoff"), self.check())), button("CLI로 직접 쓰기", lambda: (self.save(agent="copilot"), self.check())))
        self.p_tools = self.step(box, 4, "Copilot이 자비스 기능을 쓰게 하기", "Copilot에게 '오늘 메일에서 급한 일 정리해 줘'라고 하면, Copilot이 자비스를 통해 메일·일정·화면을 읽습니다. 읽은 내용은 GitHub 로 전송되므로 직접 켤 때만 됩니다.",
                                 button("Copilot에 자비스 등록", lambda: self.run("mcp", box=self.log)))
        self.allow = QCheckBox("Copilot이 메일·일정·화면을 읽게 하기 (회사 규정을 확인한 뒤 켜세요)")
        self.allow.setChecked(self.w.s["ai_reads_pc"])
        self.allow.toggled.connect(lambda on: (self.save(ai_reads_pc=on), self.check()))
        box.addWidget(self.allow)
        c = self.card(box, "진행 상황")
        self.log = QPlainTextEdit(readOnly=True)
        self.log.setFixedHeight(130)
        c.addWidget(self.log)
        c.addLayout(row(button("Copilot 사용량 보기", lambda: self.use("코파일럿 사용량 알려 줘", True))))
        box.addStretch(1)

    def reload(self, *_):
        """설치 프로그램이 바꾼 설정을 실행 중인 자비스에도 바로 적용한다"""
        new = C.load_settings()
        self.w.s.update({k: new[k] for k in ("agent", "camera_allowed", "projects_root")})
        if not new["camera_allowed"] and self.w.scene.camera:
            self.w.set_camera(False)
        self.w.core.resting.clear()

    # ── 6 두 PC 맞추기 ──
    def page_sync(self, box):
        self.title(box, "집 · 회사 맞추기", "두 PC가 같은 GitHub 저장소의 프로그램을 씁니다. 어느 PC에서든 업데이트를 누르면 같은 기능이 됩니다.")
        self.y_version = self.step(box, 1, "프로그램 버전", "새 버전을 받고, 필요한 부품을 설치한 뒤 자비스를 다시 켭니다. 내 설정, 메모, 일정, 등록한 목소리, 직접 추가한 업무는 그대로 둡니다.",
                                   button("업데이트하고 다시 켜기", self.update_now, True), button("새 버전 확인", lambda: self.look_new(True)))
        self.auto = QCheckBox("새 버전이 나오면 쉬고 있을 때 스스로 업데이트하기")
        self.auto.setChecked(self.w.s["auto_update"])
        self.auto.toggled.connect(lambda on: self.save(auto_update=on))
        box.addWidget(self.auto)
        self.y_share = self.step(box, 2, "한 일과 남은 일 이어받기", "비공개 저장소로 집과 회사의 작업 기록을 주고받습니다. 회사 PC는 받기 전용으로 시작합니다.",
                                 button("설치 대시보드에서 연결 (11번)", lambda: subprocess.Popen([sys.executable, str(BASE / "setup.pyw")], cwd=BASE)), button("현황판 열기", lambda: self.w.core.share("open") if self.w.core.shared() else None))
        self.card(box, "PC마다 따로 해 두는 것", "마이크 선택과 내 목소리 등록, Copilot 로그인, EP 주소는 PC마다 다르므로 자동으로 맞추지 않습니다.")
        c = self.card(box, "진행 상황")
        self.sync = QPlainTextEdit(readOnly=True)
        self.sync.setFixedHeight(130)
        c.addWidget(self.sync)
        box.addStretch(1)
        self.newest = ""

    def version(self):
        try:
            return (BASE / "VERSION").read_text().strip()
        except OSError:
            return "?"

    def look_new(self, show=False, then=None):
        def done(ok, lines):
            self.newest = lines[-1].strip() if ok and lines else ""
            if show:
                self.sync.appendPlainText(f"GitHub 의 최신 버전은 {self.newest}입니다." if self.newest else "확인하지 못했습니다. 인터넷이나 회사 프록시를 확인해 주세요.")
            self.check()
            if then:
                then()
        if not self.proc:
            self.run("newest", done=done)

    def is_old(self):
        num = lambda v: tuple(int(x) for x in re.findall(r"\d+", v))
        return bool(self.newest) and num(self.newest) > num(self.version())

    def update_now(self):
        def done(ok, _):
            if ok:
                self.sync.appendPlainText("자비스를 다시 켭니다.")
                self.w.restart()
            else:
                self.sync.appendPlainText("업데이트하지 못했습니다. 위 내용을 확인해 주세요.")
        self.run("update", box=self.sync, done=done)

    # ── 살아 있는 표시 ──
    def live(self):
        ear, i = self.w.ear, self.stack.currentIndex()
        if i != 2:
            return
        said = ear.test_heard if ear else []
        a, b = mic.verdict(self.w.ear_note, self.state, bool(ear and ear.blocks), bool(ear and ear.blocks > 90 and ear.loudest == 0),
                           ear.loudest if ear and ear.blocks > 300 else 1, said)
        self.m_head.setText(a)
        self.m_todo.setText(b)
        self.bar.setValue(int(min(1, (ear.level if ear else 0) * 4) * 100))
        self.m_info.setText(f"지금까지 가장 큰 소리 {ear.loudest:.0%}" if ear else "이름을 듣는 모델이 없습니다. 설치 대시보드 4단계를 설치해 주세요.")
        while self.heard.count() < len(said):
            t, ok = said[self.heard.count()]
            self.heard.addItem(f"{'✓ 알아들음' if ok else '– 다르게 들음'}    글자로는 '{t}'")
            self.heard.scrollToBottom()
        n = len(ear.test_sounds) if ear else 0
        have = f"내 목소리가 등록되어 있습니다 ({len(ear.mine.names)}개 소리)." if ear and ear.mine.names else "아직 내 목소리를 등록하지 않았습니다."
        self.m_voice.setText(f"{have}  지금 {n}번 들었습니다." + ("" if n >= NEED else f" {NEED - n}번 더 불러 주세요."))
        self.reg.setEnabled(n >= NEED)

    def check(self):
        import brain
        import pcinfo
        i, s = self.stack.currentIndex(), self.w.s
        self.foot.setText(f"버전 {self.version()}" + (f"\n새 버전 {self.newest} 있음" if self.is_old() else ""))
        if i == 2:
            self.state = mic.endpoint()
            ok, managed = permission()
            self.mark(self.m_allow, ok, "회사가 관리" if managed else "허용됨" if ok else "확인 필요" if ok is None else "꺼져 있음")
            self.mark(self.m_volume, None if self.state is None else not self.state[0] and self.state[1] > .4,
                      "확인할 수 없음" if self.state is None else f"{'음소거' if self.state[0] else '켜짐'} · {self.state[1]:.0%}")
        elif i in (0, 3):
            on = pcinfo.outlook()[0] is not None
            if i == 3:
                self.mark(self.s_outlook, on or None, "켜져 있음" if on else "꺼져 있음")
            ready = {"outlook": (on, "아웃룩 켜짐", "아웃룩을 켜거나 화면에 띄우기"), "sites": (any(s["sites"].values()), "", "주소 등록 필요"),
                     "ai": (bool(s["agent"]), "", "AI 연결 필요"), "share": (self.w.core.shared(), "", "현황판 연결 필요")}
            for need, x in self.needs:
                ok, yes, no = ready.get(need, (True, "", ""))
                x.setText(yes if ok else no)
                x.setStyleSheet(f"font-size: 12px; color: {'#8FE3B4' if ok else '#FFD08A'};")
        elif i == 4:
            mine = s["agent"] in ("copilot", "handoff")
            self.mark(self.p_company, (mine and not s["camera_allowed"]) or None, "적용됨" if mine and not s["camera_allowed"] else "집 PC 설정")
            found = bool(brain.find("copilot"))
            self.mark(self.p_cli, found and s["agent"] == "copilot" or (None if found else False), "연결됨" if found and s["agent"] == "copilot" else "설치됨" if found else "설치 필요")
            self.mark(self.p_mode, s["agent"] == "handoff" or None, "창으로 넘기는 중" if s["agent"] == "handoff" else "사용 안 함")
            self.mark(self.p_tools, s["ai_reads_pc"] or None, "읽기 허용" if s["ai_reads_pc"] else "꺼짐")
        elif i == 5:
            old = self.is_old()
            self.mark(self.y_version, not old if self.newest else None, f"{self.version()} → {self.newest}" if old else f"{self.version()} · 최신" if self.newest else self.version())
            self.mark(self.y_share, self.w.core.shared() or None, "연결됨" if self.w.core.shared() else "연결 안 됨")
