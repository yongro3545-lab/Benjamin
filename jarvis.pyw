# -*- coding: utf-8 -*-
"""자비스 홀로그램: 바탕화면 위에 떠 있는 반투명 비서 + 카메라 손동작

Ctrl+Alt+J  조작 모드 켜기/끄기 (끄면 마우스가 홀로그램을 통과한다)
Ctrl+Alt+H  숨기기/보이기          Ctrl+Alt+Space  말로 지시하기
평소에는 화면에 없다. "벤자민"이라고 부르면 나타나고, 할 일이 끝나면 스스로 사라진다.
"""
import sys

if __name__ == "__main__" and "--child" not in sys.argv:      # 지킴이: 자비스가 갑자기 죽으면 기록하고 다시 켠다 (무거운 부품을 읽기 전)
    import guard
    sys.exit(guard.watch(__file__))

import ctypes
import collections
import math
import os
import re
import queue
import threading
import time
import traceback
import types
import urllib.parse
from pathlib import Path

import numpy as np
from PySide6.QtCore import QAbstractNativeEventFilter, QFileInfo, QPoint, QPointF, QRect, QRectF, QStandardPaths, Qt, QTimer
from PySide6.QtGui import (QBrush, QColor, QConicalGradient, QCursor, QFont, QFontMetricsF, QIcon, QImage, QLinearGradient, QPainter,
                           QPen, QPixmap, QPolygonF, QRadialGradient, QTransform)
from PySide6.QtWidgets import QApplication, QFileIconProvider, QHBoxLayout, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QSystemTrayIcon, QWidget

import agenda
import board
import buttons
import claudeapp
import extra
import core as C
from gesture import HandCamera
import doctor
import guard
import holdkey
import panel
import pcdo
import phrases
import summary
import voice
import weather
import writing
from voice import VOICES, Voice
from popup import Pill, Popup
from learner import MAYBE, NO, SURE, YES, Learner, near, plain
from wake import TYPING_END, Ear, Precise, clean, done_word, match, roomy, unfinished

BASE = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
FONT = "Malgun Gothic" if WINDOWS else "Noto Sans CJK KR"
# 평소에는 은빛. 승인을 기다릴 때와 일을 마친 순간에만 황금빛, 오류만 붉은빛
SILVER, GOLD, RED = (204, 214, 226), (255, 196, 84), (255, 128, 112)
SILVER_DARK, GOLD_DARK = (92, 104, 120), (150, 92, 22)
SPIN = {"idle": 0.16, "listening": 0.22, "thinking": 0.55, "acting": 0.6, "speaking": 0.2, "confirm": 0.12, "done": 0.18, "error": 0.08}
GOLD_SEC = 2.6              # 일을 마친 뒤 황금빛이 머무는 시간
CHARS_PER_SEC = 6.5         # 음성 엔진이 위치를 알려주지 않을 때 쓰는 말하기 속도
DOCS = {".pdf": "PDF", ".doc": "DOC", ".docx": "DOC", ".xls": "XLS", ".xlsx": "XLS", ".xlsm": "XLS", ".csv": "CSV", ".ppt": "PPT",
        ".pptx": "PPT", ".txt": "TXT", ".md": "TXT", ".hwp": "HWP", ".hwpx": "HWP", ".png": "IMG", ".jpg": "IMG", ".jpeg": "IMG",
        ".mp4": "MOV", ".html": "WEB"}
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14),
         (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]
DWELL_SEC = 1.2            # 손가락으로 가리킨 채 머물면 열리는 시간
HALF = 400                 # 설계 좌표: 중심 (0,0), 반지름 400


def rgba(c, a):
    return QColor(c[0], c[1], c[2], max(0, min(255, int(a))))


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def pc_status():
    """실제 PC 상태만 표시한다. (메모리 %, 배터리 % 또는 None)"""
    if not WINDOWS:
        return None, None

    class Mem(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]

    class Power(ctypes.Structure):
        _fields_ = [("ac", ctypes.c_byte), ("flag", ctypes.c_byte), ("life", ctypes.c_ubyte), ("r", ctypes.c_byte), ("a", ctypes.c_ulong), ("b", ctypes.c_ulong)]
    m, p = Mem(), Power()
    m.n = ctypes.sizeof(Mem)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    ctypes.windll.kernel32.GetSystemPowerStatus(ctypes.byref(p))
    return m.load, None if p.life == 255 else p.life


def desktop_files(settings):
    """바탕화면의 폴더와 문서. 폴더 먼저, 그다음 최근 문서 순"""
    folder = Path(settings["file_folder"] or QStandardPaths.writableLocation(QStandardPaths.DesktopLocation))
    try:
        items = [f for f in folder.iterdir() if not f.name.startswith(("~$", ".")) and (f.is_dir() or f.suffix.lower() in DOCS)]
        return sorted(items, key=lambda f: (not f.is_dir(), -f.stat().st_mtime))
    except OSError:
        return []


def search_files(word, seconds=2.0):
    """바탕화면, 문서, 다운로드 폴더에서 이름으로 찾는다"""
    end, out, word = time.monotonic() + seconds, [], word.lower()
    for place in (QStandardPaths.DesktopLocation, QStandardPaths.DocumentsLocation, QStandardPaths.DownloadLocation):
        for base, dirs, names in os.walk(QStandardPaths.writableLocation(place)):
            dirs[:] = [d for d in dirs if not d.startswith((".", "$")) and d not in ("node_modules", "__pycache__")]
            if time.monotonic() > end:
                return out
            out += [Path(base) / n for n in names + dirs if word in n.replace(" ", "").lower() and not n.startswith("~$")
                    and (n in dirs or Path(n).suffix.lower() in DOCS)]
    return sorted(set(out), key=lambda f: -f.stat().st_mtime if f.exists() else 0)[:60]


ALIAS = {"엑셀": "excel", "워드": "word", "파워포인트": "powerpoint", "피피티": "powerpoint", "아웃룩": "outlook", "팀즈": "teams", "크롬": "chrome", "엣지": "edge",
         "웨일": "whale", "원노트": "onenote", "카카오톡": "카카오톡", "카톡": "카카오톡", "줌": "zoom", "코파일럿": "copilot", "비주얼스튜디오코드": "visualstudiocode"}
BUILTIN = {"메모장": "notepad.exe", "계산기": "calc.exe", "탐색기": "explorer.exe", "그림판": "mspaint.exe", "설정": "ms-settings:", "작업관리자": "taskmgr.exe"}


def find_app(name):
    """시작 메뉴에서 프로그램을 찾는다. 이름이 정확한 것을 먼저 고른다"""
    want = name.replace(" ", "").lower()
    if want in BUILTIN:
        return BUILTIN[want]
    want, best = ALIAS.get(want, want), []
    for base in (os.environ.get("APPDATA"), os.environ.get("PROGRAMDATA")):
        for p in Path(base or ".", "Microsoft/Windows/Start Menu/Programs").rglob("*.lnk") if base else ():
            stem = p.stem.replace(" ", "").lower()
            if want in stem and not re.search(r"uninstall|제거|help|도움말", stem):
                best.append((stem != want, len(stem), str(p)))
    return min(best)[2] if best else None


def geodesic(n):
    """정이십면체의 각 면을 n 등분한 구. 모든 점이 5~6개의 이웃과 이어져 빈틈이 없다"""
    g = (1 + 5 ** .5) / 2
    base = np.array([(-1, g, 0), (1, g, 0), (-1, -g, 0), (1, -g, 0), (0, -1, g), (0, 1, g), (0, -1, -g), (0, 1, -g),
                     (g, 0, -1), (g, 0, 1), (-g, 0, -1), (-g, 0, 1)])
    side = 2.0
    faces = [(a, b, c) for a in range(12) for b in range(a + 1, 12) for c in range(b + 1, 12)
             if all(abs(np.linalg.norm(base[i] - base[j]) - side) < 1e-6 for i, j in ((a, b), (b, c), (a, c)))]
    index, pts, edges = {}, [], set()

    def add(v):
        v = v / np.linalg.norm(v)
        key = tuple(np.round(v, 5) + 0.0)
        if key not in index:
            index[key] = len(pts)
            pts.append(v)
        return index[key]
    for a, b, c in faces:
        grid = {(i, j): add((base[a] * (n - i - j) + base[b] * i + base[c] * j) / n) for i in range(n + 1) for j in range(n + 1 - i)}
        for (i, j), p in grid.items():
            for q in ((i + 1, j), (i, j + 1), (i + 1, j - 1)):
                if q in grid:
                    edges.add(tuple(sorted((p, grid[q]))))
    return np.array(pts), np.array(sorted(edges))


def double_click_target():
    """제스처 클릭은 바탕화면과 파일 탐색기 위에서만 허용한다 (다른 앱의 삭제·발송 버튼 오작동 방지)"""
    if not WINDOWS:
        return False
    u = ctypes.windll.user32

    class Point(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
    u.WindowFromPoint.argtypes, u.WindowFromPoint.restype = [Point], ctypes.c_void_p
    u.GetAncestor.argtypes, u.GetAncestor.restype = [ctypes.c_void_p, ctypes.c_uint], ctypes.c_void_p
    u.GetClassNameW.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int]
    p, name = Point(), ctypes.create_unicode_buffer(80)
    u.GetCursorPos(ctypes.byref(p))
    u.GetClassNameW(u.GetAncestor(u.WindowFromPoint(p), 2), name, 80)
    return name.value in ("Progman", "WorkerW", "CabinetWClass")


def mouse_click(times):
    for _ in range(times):
        ctypes.windll.user32.mouse_event(2, 0, 0, 0, 0)
        ctypes.windll.user32.mouse_event(4, 0, 0, 0, 0)


class Scene:
    """홀로그램 그림. 창과 분리되어 있어 이미지로도 그릴 수 있다."""

    def __init__(self):
        self.pts, self.edges = geodesic(6)
        self.core_pts, self.core_edges = geodesic(3)
        # 핵의 모든 점은 같은 방향에 있는 바깥 점과 빛줄기로 이어진다
        self.spokes = np.argmax(self.core_pts @ self.pts.T, axis=1)
        n = len(self.pts)
        rng = np.random.default_rng(7)
        self.start = np.stack([rng.normal(0, .35, n), np.full(n, 2.2), rng.normal(0, .35, n)], 1)
        self.dust = np.stack([rng.uniform(0, 2 * math.pi, 70), rng.uniform(1.25, 2.5, 70), rng.uniform(-.55, .55, 70), rng.uniform(.2, 1, 70)], 1)
        self.t = self.spin = self.wave = 0.0
        self.speed = SPIN["idle"]
        self.gold = self.red = self.level = self.boot = 0.0
        self.gold_until = -1.0
        self.color = SILVER
        self.state = "idle"
        self.title, self.old_title, self.title_mix = "무엇을 도와드릴까요?", "", 1.0
        self.drawn_title = self.title
        self.lines, self.read, self.scroll, self.box = [], 1e9, 0.0, [300.0, 46.0]
        self.voice_level = None
        self.show_status, self.want_status = 0.0, False
        self.speaking, self.controls, self.lift = False, False, 0.0
        self.hands, self.camera, self.armed, self.arming = [], False, False, 0.0
        self.files, self.page, self.hot, self.show_files = [], 0, -1, 0.0
        self.want_files = False
        self.status = (None, None)
        self.hits, self.icons, self.dwell = [], {}, 0.0        # hits: [(영역, 동작, 대상)]

    def set_state(self, state, title):
        self.state, self.title = state, title

    def celebrate(self):
        """황금빛이 아래에서 위로 번졌다가 은빛으로 돌아온다"""
        self.gold_until = self.t + GOLD_SEC

    def show_lines(self, lines):
        self.lines, self.read, self.scroll, self.speaking = lines, 1e9, 0.0, False

    def speak(self, lines):
        self.lines, self.read, self.scroll, self.speaking = lines, 0.0, 0.0, True

    def step(self, dt):
        ease = lambda now, to, rate: now + (to - now) * (1 - math.exp(-rate * dt))
        self.t += dt
        self.boot = min(1.0, self.boot + dt / 2.2)
        # 속도와 세기를 '누적'해서 상태가 바뀌어도 위치가 건너뛰지 않는다
        self.speed = ease(self.speed, SPIN["speaking" if self.speaking else self.state], 1.6)
        self.spin += dt * self.speed
        self.wave += dt * (1.1 + 1.6 * self.level)
        gold = self.state == "confirm" or self.t < self.gold_until
        self.gold += max(-dt / 1.5, min(dt / 1.1, (1.0 if gold else 0.0) - self.gold))
        self.red = ease(self.red, 1.0 if self.state == "error" else 0.0, 4)
        self.color = mix(mix(SILVER, GOLD, smooth(self.gold)), RED, self.red)
        self.show_status = ease(self.show_status, 1.0 if self.want_status else 0.0, 5)
        self.show_files = ease(self.show_files, 1.0 if self.want_files else 0.0, 5)
        if self.speaking:                              # 음절과 어절의 높낮이를 겹친 부드러운 말소리 모양
            a = self.t
            voice = self.voice_level if self.voice_level is not None else .42 + .26 * math.sin(a * 11.3) * (.6 + .4 * math.sin(a * 2.3)) + .18 * math.sin(a * 5.1 + 1)
            if self.voice_level is None:
                self.read += dt * CHARS_PER_SEC
        else:
            voice = {"listening": .34 + .16 * math.sin(self.t * 2.4), "thinking": .26, "acting": .3}.get(self.state, .1 + .05 * math.sin(self.t * 1.1))
        self.level = ease(self.level, max(0.0, voice), 9 if self.speaking else 3)
        if self.title != self.drawn_title:
            self.old_title, self.drawn_title, self.title_mix = self.drawn_title, self.title, 0.0
        self.title_mix = min(1.0, self.title_mix + dt / .35)
        done, row = 0, 0
        for i, line in enumerate(self.lines):
            row = i
            done += len(line)
            if self.read < done:
                break
        self.scroll = ease(self.scroll, max(0, row - 2), 5)
        rows = min(3, row + 1) if self.lines else 0
        self.lift = ease(self.lift, 48.0 if self.controls else 0.0, 7)
        width = min(560, max(300, QFontMetricsF(self.font(25, QFont.DemiBold)).horizontalAdvance(self.title) + 90))
        self.box[0] = ease(self.box[0], 560 if rows else width, 8)
        self.box[1] = ease(self.box[1], 46 + rows * 26 + (8 if rows else 0), 8)

    def metal(self, light, y, a):
        """빛의 각도(light 0~1)와 높이(y)에 따른 금속색. 황금빛은 아래(y=1)에서 위(y=-1)로 번진다"""
        g = smooth(self.gold * 1.9 - (1 - y) * .45)
        lo, hi = mix(SILVER_DARK, GOLD_DARK, g), mix(SILVER, GOLD, g)
        col = mix(lo, hi, light / .6) if light < .6 else mix(hi, (255, 255, 255), (light - .6) / .4 * .95)
        return rgba(mix(col, RED, self.red * .8), a)

    # ── 그리기 ──
    def paint(self, p, size, opacity=1.0):
        # 발광: 작은 그림으로 줄였다가 부드럽게 키워 더한다
        k = size / (2 * HALF)
        layer = QImage(round(size), round(size), QImage.Format_ARGB32_Premultiplied)
        layer.fill(Qt.transparent)
        q = QPainter(layer)
        q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing | QPainter.SmoothPixmapTransform)
        q.scale(k, k)
        q.translate(HALF, HALF)
        self.light(q)
        q.end()
        p.save()
        p.setOpacity(opacity)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        shade = QRadialGradient(size / 2, size / 2, size / 2)
        for at, a in ((0, 200), (.5, 172), (.8, 78), (1, 0)):
            shade.setColorAt(at, QColor(9, 12, 18, a))
        p.setPen(Qt.NoPen)
        p.setBrush(shade)
        p.drawRect(QRectF(0, 0, size, size))
        p.setCompositionMode(QPainter.CompositionMode_Plus)
        for div, a in ((5, .38), (14, .34)):
            small = layer.scaled(max(1, layer.width() // div), max(1, layer.height() // div), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            p.setOpacity(opacity * a)
            p.drawImage(QRectF(0, 0, size, size), small)
        p.setOpacity(opacity)
        p.setCompositionMode(QPainter.CompositionMode_SourceOver)
        p.drawImage(0, 0, layer)
        p.restore()

    def core_place(self):
        """파일 창이 열리면 구체는 작아지며 위로 비켜난다: (세로 위치, 배율)"""
        return -262 * self.show_files, 1 - .56 * self.show_files

    def light(self, q):
        c, e = self.color, 1 - (1 - self.boot) ** 3
        cy, k = self.core_place()
        if self.show_files < .98:
            q.setOpacity(1 - self.show_files)
            self.projector(q, c, e)
            q.setOpacity(1)
        q.save()
        q.translate(0, cy)
        q.scale(k, k)
        self.dial(q, c, e)
        self.orbits(q, c, e, front=False)
        self.sphere(q, c, e)
        self.orbits(q, c, e, front=True)
        q.restore()
        a = max(0.0, (self.boot - .6) / .4)
        if a:
            side = a * (1 - self.show_files)
            if side > .02:
                if self.show_status > .02:
                    self.panel_left(q, c, side * self.show_status)
                if self.camera:
                    self.panel_right(q, c, side)
            if self.show_files > .02:
                self.file_window(q, c, a * self.show_files)
            if side > .02:
                self.caption(q, c, side)

    def projector(self, q, c, e):
        g = QLinearGradient(0, 345, 0, -60)
        g.setColorAt(0, rgba(c, 22 * e))
        g.setColorAt(.45, rgba(c, 6 * e))
        g.setColorAt(1, rgba(c, 0))
        q.setPen(Qt.NoPen)
        q.setBrush(g)
        for i in range(6):                             # 가운데로 갈수록 밝은 빛줄기
            f = 1 - i * .15
            q.drawPolygon(QPolygonF([QPointF(-46 * f, 345), QPointF(46 * f, 345), QPointF(190 * f, -60), QPointF(-190 * f, -60)]))
        q.setBrush(Qt.NoBrush)
        for r, a in ((46, 230), (66, 120), (92, 60)):
            q.setPen(QPen(rgba(c, a * e), 1.6))
            q.drawEllipse(QPointF(0, 345), r * e, r * .2 * e)
        y = 345 - (self.t * 45 % 440)                 # 위로 훑고 올라가는 주사선
        w = 46 + (345 - y) * .357
        q.setPen(QPen(rgba(c, 45 * e * math.sin(math.pi * (345 - y) / 440)), 1.2))
        q.drawEllipse(QPointF(0, y), w, w * .2)

    def dial(self, q, c, e):
        q.setBrush(Qt.NoBrush)
        q.save()
        q.rotate(self.spin * 9)
        for i in range(120):
            long = i % 10 == 0
            q.setPen(QPen(rgba(c, (190 if long else 85) * e), 1.8 if long else 1))
            q.drawLine(QPointF(0, -218), QPointF(0, -218 - (13 if long else 6) * e))
            q.rotate(3)
        q.restore()
        rings = ((202, 1.6, 26, ((0, 74), (90, 40), (150, 118), (290, 44)), 255), (240, 6.5, -17, ((10, 38), (130, 62), (250, 22)), 255),
                 (252, 1.0, 11, ((40, 150), (220, 96)), 120))
        for r, w, speed, arcs, a in rings:
            sheen = QConicalGradient(0, 0, 60 + 14 * math.sin(self.t * .25))
            for at, l in ((0, .95), (.12, .55), (.3, .15), (.5, .7), (.62, .4), (.8, .12), (1, .95)):
                sheen.setColorAt(at, self.metal(l, math.sin(-2 * math.pi * at), a * e))
            pen = QPen(QBrush(sheen), w)
            pen.setCapStyle(Qt.FlatCap)
            q.setPen(pen)
            for s, span in arcs:
                q.drawArc(QRectF(-r, -r, 2 * r, 2 * r), round((s + self.spin * speed) * 16), round(span * e * 16))

    def orbits(self, q, c, e, front):
        for r, tilt, roll, speed, w in ((178, 74, 18, .8, 1.5), (166, 68, -42, -1.1, 1.1), (190, 80, 78, .5, 1.0)):
            a = np.linspace(0, 2 * math.pi, 97)
            x, y, z = np.cos(a) * r * e, np.sin(a) * r * e * math.cos(math.radians(tilt)), np.sin(a)
            cr, sr = math.cos(math.radians(roll)), math.sin(math.radians(roll))
            px, py = x * cr - y * sr, x * sr + y * cr
            keep = z >= 0 if front else z <= 0
            q.setPen(QPen(rgba(c, (165 if front else 55) * e), w))
            run = [QPointF(px[i], py[i]) for i in range(97) if keep[i]] if front else [QPointF(px[i], py[i]) for i in range(48, 97)]
            q.drawPolyline(QPolygonF(run))
            b = (self.spin * speed + roll) % (2 * math.pi)
            if (math.sin(b) >= 0) == front:
                bx, by = math.cos(b) * r * e, math.sin(b) * r * e * math.cos(math.radians(tilt))
                q.setPen(Qt.NoPen)
                q.setBrush(rgba((255, 255, 255), 240 * e))
                q.drawEllipse(QPointF(bx * cr - by * sr, bx * sr + by * cr), 3.6, 3.6)
                q.setBrush(Qt.NoBrush)

    def rotate(self, pts):
        a, b = self.spin * .7, .35
        x, z = pts[:, 0] * math.cos(a) + pts[:, 2] * math.sin(a), -pts[:, 0] * math.sin(a) + pts[:, 2] * math.cos(a)
        return x, pts[:, 1] * math.cos(b) - z * math.sin(b), pts[:, 1] * math.sin(b) + z * math.cos(b)

    def project(self, e=1.0):
        """입자구의 화면 좌표와 깊이"""
        ripple = 1 + .045 * self.level * np.sin(self.pts[:, 1] * 3.2 + self.pts[:, 0] * 2.1 + self.wave * 2)
        x, y, z = self.rotate(self.start * (1 - e) + self.pts * ripple[:, None] * e)
        s = 128 / (1 - z * .22)
        return x, y, z, x * s, y * s

    def sphere(self, q, c, e):
        x, y, z, X, Y = self.project(e)
        g = QRadialGradient(0, 0, 130)
        g.setColorAt(0, rgba(c, (60 + 110 * self.level) * e))
        g.setColorAt(.35, rgba(c, (22 + 50 * self.level) * e))
        g.setColorAt(1, rgba(c, 0))
        q.setPen(Qt.NoPen)
        q.setBrush(g)
        q.drawEllipse(QPointF(0, 0), 130, 130)
        self.nucleus(q, c, e, X, Y)
        q.setBrush(Qt.NoBrush)
        # 왼쪽 위에서 비추는 조명: 금속 표면처럼 한쪽이 밝고 반대쪽은 어둡다
        light = np.clip(-.52 * x - .62 * y + .58 * z, 0, 1)
        light = np.clip(.27 + .42 * light + .65 * light ** 7, 0, 1)      # 그늘진 아래쪽도 선이 끊겨 보이지 않는 밝기
        A, B = self.edges[:, 0], self.edges[:, 1]
        el, ey, ez = (light[A] + light[B]) / 2, (y[A] + y[B]) / 2, (z[A] + z[B]) / 2
        bands = np.linspace(-1.2, 1.2, 6) if 0 < self.gold < 1 else np.array([-9, 9])
        for y0, y1 in zip(bands[:-1], bands[1:]):
            my = float(np.clip((y0 + y1) / 2, -1, 1))
            for l0, l1 in ((0, .33), (.33, .42), (.42, .52), (.52, .66), (.66, .82), (.82, 1.01)):
                for front in (False, True):
                    k = (ey >= y0) & (ey < y1) & (el >= l0) & (el < l1) & ((ez >= 0) == front)
                    if k.any():
                        q.setPen(QPen(self.metal((l0 + l1) / 2, my, (185 if front else 62) * e * e), 1.3 if front else .9))
                        q.drawLines([QPointF(X[i], Y[i]) for ab in self.edges[k] for i in ab])
                    k = (y >= y0) & (y < y1) & (light >= l0) & (light < l1) & ((z >= 0) == front)
                    if k.any():
                        pen = QPen(self.metal(min(1, (l0 + l1) / 2 + .15), my, 255 if front else 95), (2.0 + 1.8 * l0) if front else 1.4)
                        pen.setCapStyle(Qt.RoundCap)
                        q.setPen(pen)
                        q.drawPoints([QPointF(X[i], Y[i]) for i in np.nonzero(k)[0]])
        q.setPen(QPen(rgba(c, 120 * e), 1.6))
        ang = self.dust[:, 0] + self.t * .05 * self.dust[:, 3]
        q.drawPoints([QPointF(math.cos(a) * r * 118, (h * 1.5 + math.sin(a) * .25) * r * 118) for a, r, h in zip(ang, self.dust[:, 1], self.dust[:, 2])])

    def nucleus(self, q, c, e, X, Y):
        """안쪽 핵: 그물로 이어진 작은 구. 빛줄기가 바깥 구체의 점까지 닿는다"""
        x, y, z = self.rotate(self.core_pts)
        r = (42 + 8 * self.level) * e / (1 - z * .1)
        x, y = x * r, y * r
        warm = mix(c, (255, 255, 255), .6)
        for i, j in enumerate(self.spokes):
            g = QLinearGradient(x[i], y[i], X[j], Y[j])
            a = (120 if z[i] > 0 else 55) * e
            g.setColorAt(0, rgba(warm, a))
            g.setColorAt(.55, rgba(c, a * .3))
            g.setColorAt(1, rgba(c, a * .75))
            q.setPen(QPen(QBrush(g), .9))
            q.drawLine(QPointF(x[i], y[i]), QPointF(X[j], Y[j]))
        ez = z[self.core_edges].mean(1)
        for front in (False, True):
            q.setPen(QPen(rgba(warm, (190 if front else 80) * e), 1.1))
            q.drawLines([QPointF(x[i], y[i]) for ab in self.core_edges[(ez >= 0) == front] for i in ab])
            pen = QPen(rgba(mix(c, (255, 255, 255), .8), (250 if front else 120) * e), 2.6 if front else 1.8)
            pen.setCapStyle(Qt.RoundCap)
            q.setPen(pen)
            q.drawPoints([QPointF(x[i], y[i]) for i in np.nonzero((z >= 0) == front)[0]])
        g = QRadialGradient(0, 0, 30 + 9 * self.level)
        g.setColorAt(0, rgba((250, 254, 255), 255 * e))
        g.setColorAt(.3, rgba(mix(c, (255, 255, 255), .6), 200 * e))
        g.setColorAt(1, rgba(c, 0))
        q.setPen(Qt.NoPen)
        q.setBrush(g)
        q.drawEllipse(QPointF(0, 0), 39, 39)

    def font(self, size, weight=QFont.Normal, spacing=0.0):
        f = QFont(FONT)
        f.setPixelSize(size)
        f.setWeight(weight)
        f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
        return f

    def text(self, q, x, y, s, size, color, weight=QFont.Normal, align=0, spacing=0.0, width=9999):
        f = self.font(size, weight, spacing)
        m = QFontMetricsF(f)
        s = m.elidedText(s, Qt.ElideRight, width)
        q.setFont(f)
        q.setPen(color)
        q.drawText(QPointF(x - m.horizontalAdvance(s) * align, y), s)

    def tilt(self, q, x, angle):
        """패널을 안쪽으로 기울여 공중에 떠 있는 깊이를 만든다"""
        t = QTransform()
        t.translate(x, 0)
        t.rotate(angle, Qt.YAxis)
        q.setTransform(t, True)

    def frame(self, q, c, a, w, h, y):
        q.setPen(Qt.NoPen)
        g = QLinearGradient(0, y, 0, y + h)
        g.setColorAt(0, QColor(30, 36, 45, int(205 * a)))
        g.setColorAt(1, QColor(14, 18, 25, int(165 * a)))
        q.setBrush(g)
        cut = 14
        shape = QPolygonF([QPointF(-w / 2, y), QPointF(w / 2 - cut, y), QPointF(w / 2, y + cut), QPointF(w / 2, y + h),
                           QPointF(-w / 2 + cut, y + h), QPointF(-w / 2, y + h - cut)])
        q.drawPolygon(shape)
        q.setBrush(Qt.NoBrush)
        q.setPen(QPen(rgba(c, 110 * a), 1))
        q.drawPolygon(shape)
        q.setPen(QPen(rgba(c, 255 * a), 2.6))
        q.drawLine(QPointF(-w / 2, y), QPointF(-w / 2 + 34, y))
        q.drawLine(QPointF(w / 2, y + h), QPointF(w / 2 - 34, y + h))

    def panel_left(self, q, c, a):
        q.save()
        self.tilt(q, -304, 24)
        self.frame(q, c, a, 160, 176, -100)
        white = rgba((246, 249, 253), 255 * a)
        self.text(q, -64, -48, time.strftime("%H:%M"), 42, white, QFont.Light)
        self.text(q, -64, -22, time.strftime("%m월 %d일 ") + "월화수목금토일"[time.localtime().tm_wday] + "요일", 15, rgba(c, 230 * a))
        for i, (name, v) in enumerate((("메모리", self.status[0]), ("배터리", self.status[1]))):
            if v is None:
                continue
            y = 12 + i * 34
            self.text(q, -64, y, name, 14, rgba(c, 220 * a))
            self.text(q, 64, y, f"{v}%", 14, white, align=1)
            for j in range(16):
                q.fillRect(QRectF(-64 + j * 8.1, y + 7, 5.6, 5), rgba(c, (235 if j < v / 6.25 else 45) * a))
        q.restore()

    def panel_right(self, q, c, a):
        q.save()
        self.tilt(q, 304, -24)
        self.frame(q, c, a, 160, 176, -100)
        label = ("손동작 조작 중" if self.armed else "손바닥을 보여주세요") if self.camera else "카메라 꺼짐"
        self.text(q, -64, -74, label, 14, rgba((255, 200, 110) if self.camera and not self.armed else c, 245 * a))
        box = QRectF(-64, -60, 128, 116)
        if self.camera and self.hands:
            for hand in self.hands:
                pts = [QPointF(box.x() + x * box.width(), box.y() + y * box.height()) for x, y in hand]
                q.setPen(QPen(rgba(c, 170 * a), 1.4))
                q.drawLines([p for m, n in BONES for p in (pts[m], pts[n])])
                pen = QPen(rgba((248, 250, 253), 255 * a), 4)
                pen.setCapStyle(Qt.RoundCap)
                q.setPen(pen)
                q.drawPoints(pts)
        else:                                          # 손이 들어올 자리
            q.setPen(QPen(rgba(c, 90 * a), 1.2, Qt.DashLine))
            q.drawEllipse(QPointF(0, -4), 44, 44)
            if self.camera:
                q.setPen(QPen(rgba(c, 170 * a), 1.4))
                y = -4 + 40 * math.sin(self.t * 2)
                q.drawLine(QPointF(-40, y), QPointF(40, y))
        if self.arming and not self.armed:
            q.setPen(QPen(rgba((255, 200, 110), 255 * a), 4))
            q.drawArc(QRectF(-44, -48, 88, 88), 90 * 16, -round(360 * 16 * self.arming))
        q.restore()

    def icon(self, path):
        if path not in self.icons:
            self.icons[path] = QFileIconProvider().icon(QFileInfo(str(path))).pixmap(96, 96)
        return self.icons[path]

    def file_window(self, q, c, a):
        """정면을 보는 큰 파일 창. 기울이거나 움직이지 않는다"""
        self.hits = []
        ink, soft = rgba((248, 250, 253), 255 * a), rgba((190, 200, 212), 255 * a)
        box = QRectF(-372, -132, 744, 446)
        q.setPen(QPen(rgba(c, 210 * a), 1.4))
        q.setBrush(QColor(15, 19, 26, int(244 * a)))
        q.drawRoundedRect(box, 10, 10)
        self.text(q, -350, -94, self.title, 24, ink, QFont.DemiBold, width=380)
        pages = max(1, math.ceil(len(self.files) / 6))
        x = 354
        for name, action, on in (("닫기", "close", True), ("다음", "next", self.page + 1 < pages), ("이전", "prev", self.page > 0)):
            r = QRectF(x - 74, -122, 74, 42)
            hot = on and self.hot == len(self.hits)
            if on:
                self.hits.append((r, action, None))
            q.setPen(QPen(rgba(c, (255 if hot else 120) * a * (1 if on else .35)), 1.2))
            q.setBrush(QColor(70, 80, 94, int(255 * a)) if hot else QColor(34, 41, 51, int(255 * a)))
            q.drawRoundedRect(r, 6, 6)
            q.setOpacity(1 if on else .35)
            self.text(q, r.center().x(), r.center().y() + 6, name, 17, ink, align=.5)
            q.setOpacity(1)
            x -= 82
        self.text(q, x - 8, -94, f"{self.page + 1} / {pages}", 17, soft, align=1)
        for i, f in enumerate(self.files[self.page * 6:self.page * 6 + 6]):
            r = QRectF(-356 + (i % 3) * 240, -68 + (i // 3) * 186, 232, 178)
            hot = self.hot == len(self.hits)
            self.hits.append((r, "open", f))
            q.setPen(QPen(rgba(GOLD if hot else c, (255 if hot else 70) * a), 2.4 if hot else 1))
            q.setBrush(QColor(52, 60, 72, int(255 * a)) if hot else QColor(27, 33, 42, int(255 * a)))
            q.drawRoundedRect(r, 8, 8)
            q.setOpacity(a)
            q.drawPixmap(QRectF(r.x() + 16, r.y() + 16, 64, 64), self.icon(f), QRectF(self.icon(f).rect()))
            q.setOpacity(1)
            folder = f.is_dir()
            self.text(q, r.right() - 16, r.y() + 38, "폴더" if folder else DOCS.get(f.suffix.lower(), "파일"), 17, soft, QFont.DemiBold, align=1)
            try:
                self.text(q, r.right() - 16, r.y() + 64, time.strftime("%m.%d", time.localtime(f.stat().st_mtime)), 15, soft, align=1)
            except OSError:
                pass
            font = self.font(20, QFont.DemiBold)
            m, name, first = QFontMetricsF(font), f.name if folder else f.stem, ""
            while name and m.horizontalAdvance(first + name[0]) <= r.width() - 32:
                first, name = first + name[0], name[1:]
            self.text(q, r.x() + 16, r.y() + 116, first, 20, ink, QFont.DemiBold)
            if name:
                self.text(q, r.x() + 16, r.y() + 142, name.strip(), 20, ink, QFont.DemiBold, width=r.width() - 32)
            if hot and self.dwell > 0:
                q.fillRect(QRectF(r.x() + 16, r.bottom() - 14, (r.width() - 32) * self.dwell, 5), rgba(GOLD, 255 * a))
        if not self.files:
            self.text(q, 0, 90, "바탕화면에 표시할 폴더나 문서가 없습니다", 20, ink, align=.5)

    def caption(self, q, c, a):
        """글자는 어느 배경에서도 읽히도록 어두운 받침 위에 두고, 말하는 속도에 맞춰 떠오른다"""
        w, h = self.box
        q.save()
        q.translate(0, -self.lift)
        g = QLinearGradient(-w / 2, 0, w / 2, 0)
        for at, v in ((0, 0), (.18, 215), (.82, 215), (1, 0)):
            g.setColorAt(at, QColor(9, 12, 18, int(v * a)))
        q.fillRect(QRectF(-w / 2, 226, w, h), g)
        if self.title_mix < 1:
            self.text(q, 0, 258, self.old_title, 25, rgba((248, 250, 253), 255 * a * (1 - self.title_mix)), QFont.DemiBold, align=.5, width=520)
        self.text(q, 0, 258, self.drawn_title, 25, rgba((248, 250, 253), 255 * a * smooth(self.title_mix)), QFont.DemiBold, align=.5, width=520)
        f, before = self.font(17), 0
        m = QFontMetricsF(f)
        q.setFont(f)
        ink = mix(c, (255, 255, 255), .55)
        for i, line in enumerate(self.lines):
            pos = i - self.scroll
            alpha = 255 * a * smooth(1 + pos) * smooth(3 - pos) if pos < 3 else 0
            seen, before = self.read - before, before + len(line)
            if alpha < 2 or seen <= 0:
                continue
            width = m.horizontalAdvance(line)
            x = -width / 2                             # 줄 전체의 자리를 먼저 정해 글자가 밀리지 않는다
            if seen >= len(line) + 4:
                q.setPen(rgba(ink, alpha))
            else:
                edge = width * seen / max(1, len(line))
                fade = QLinearGradient(x + edge - 46, 0, x + edge + 10, 0)
                fade.setColorAt(0, rgba(ink, alpha))
                fade.setColorAt(1, rgba(ink, 0))
                q.setPen(QPen(QBrush(fade), 1))
            q.drawText(QPointF(x, 290 + pos * 26), line)
        q.restore()


class Reticle(QWidget):
    """손을 따라다니는 조준점. 마우스 입력을 받지 않는다."""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.resize(84, 84)
        self.pinch, self.flash, self.blocked, self.dwell = False, 0.0, 0.0, 0.0

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(42, 42)
        c = (255, 122, 100) if self.blocked > 0 else (255, 200, 110) if self.pinch else (232, 238, 246)
        r = 15 if self.pinch else 24
        for w, a in ((6, 70), (2.4, 255)):
            p.setPen(QPen(QColor(12, 15, 20, 150) if w == 6 else rgba(c, a), w))
            for i in range(3):
                p.drawArc(QRectF(-r, -r, 2 * r, 2 * r), (i * 120 + 30) * 16, 80 * 16)
        if self.dwell > 0:                             # 가리킨 채 머문 시간
            p.setPen(QPen(rgba(GOLD, 255), 5))
            p.drawArc(QRectF(-33, -33, 66, 66), 90 * 16, -round(360 * 16 * self.dwell))
        if self.flash > 0:
            p.setPen(QPen(rgba(c, 255 * self.flash), 3))
            p.drawEllipse(QPointF(0, 0), 40 * (1 - self.flash) + 8, 40 * (1 - self.flash) + 8)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255))
        p.drawEllipse(QPointF(0, 0), 2.6, 2.6)


class Marker(QWidget):
    """손가락이 가리키는 실제 바탕화면 아이콘을 감싸는 테두리. 마우스 입력을 받지 않는다."""

    def __init__(self):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool | Qt.WindowTransparentForInput)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.name, self.dwell = "", 0.0

    def point_to(self, name, rect):
        f = QFont(FONT)
        f.setPixelSize(16)
        f.setWeight(QFont.DemiBold)
        self.name, self.label_font = name, f
        w = max(rect.width() + 20, min(320, round(QFontMetricsF(f).horizontalAdvance(name)) + 36))
        self.icon_rect = QRectF((w - rect.width()) / 2 - 4, 6, rect.width() + 8, rect.height() + 8)
        geo = QRect(rect.center().x() - w // 2, rect.y() - 10, w, rect.height() + 56)
        if geo != self.geometry():
            self.setGeometry(geo)
        self.update()
        if not self.isVisible():
            self.show()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        c, r = mix(SILVER, GOLD, min(1, self.dwell * 2)), self.icon_rect
        p.setBrush(rgba(c, 38))
        for w, col in ((5, QColor(12, 15, 20, 130)), (2.4, rgba(c, 255))):
            p.setPen(QPen(col, w))
            p.drawRoundedRect(r, 8, 8)
        bar = QRectF(1, r.bottom() + 8, self.width() - 2, 32)
        p.setPen(QPen(rgba(c, 255), 1.2))
        p.setBrush(QColor(15, 19, 26, 240))
        p.drawRoundedRect(bar, 6, 6)
        if self.dwell > 0:
            p.setPen(Qt.NoPen)
            p.setBrush(rgba(GOLD, 110))
            p.drawRoundedRect(QRectF(bar.x(), bar.y(), bar.width() * self.dwell, bar.height()), 6, 6)
        p.setFont(self.label_font)
        p.setPen(QColor(248, 250, 253))
        p.drawText(bar, Qt.AlignCenter, QFontMetricsF(self.label_font).elidedText(self.name, Qt.ElideRight, bar.width() - 20))


class IconFinder(threading.Thread):
    """커서 아래의 실제 바탕화면·탐색기 아이콘을 Windows 접근성 기능으로 찾는다"""

    def __init__(self, scale):
        super().__init__(daemon=True)
        self.scale, self.running, self.found, self.error = scale, True, None, ""

    def run(self):
        try:
            import comtypes
            import comtypes.client
            from ctypes.wintypes import POINT
            comtypes.CoInitialize()
            comtypes.client.GetModule("UIAutomationCore.dll")
            from comtypes.gen import UIAutomationClient as U
            uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
            walker, p = uia.ControlViewWalker, POINT()
            while self.running:
                found = None
                try:
                    if double_click_target():
                        ctypes.windll.user32.GetCursorPos(ctypes.byref(p))
                        el = uia.ElementFromPoint(p)
                        for _ in range(4):
                            if not el or el.CurrentControlType == 50007:     # ListItem
                                break
                            el = walker.GetParentElement(el)
                        if el and el.CurrentControlType == 50007:
                            r, k = el.CurrentBoundingRectangle, self.scale
                            found = (el.CurrentName, QRect(round(r.left / k), round(r.top / k), round((r.right - r.left) / k), round((r.bottom - r.top) / k)))
                except (OSError, ValueError, comtypes.COMError):
                    found = None
                self.found = found
                time.sleep(.07)
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"


class Hotkeys(QAbstractNativeEventFilter):
    KEYS = {1: 0x4A, 2: 0x48, 3: 0x20}                # Ctrl+Alt+J, Ctrl+Alt+H, Ctrl+Alt+Space

    def __init__(self, act):
        super().__init__()
        self.act, self.failed = act, []
        if WINDOWS:
            self.failed = [k for k, vk in self.KEYS.items() if not ctypes.windll.user32.RegisterHotKey(None, k, 0x4003, vk)]

    def nativeEventFilter(self, kind, message):
        if WINDOWS and bytes(kind) in (b"windows_generic_MSG", b"windows_dispatcher_MSG"):
            from ctypes import wintypes
            msg = wintypes.MSG.from_address(int(message))
            if msg.message == 0x0312 and msg.wParam in self.KEYS:
                self.act(int(msg.wParam))
                return True, 0
        return False, 0


# 말로 닫기, 멈추기 (띄어쓰기를 뺀 말 전체가 맞을 때만)
OPEN = re.compile(r"(.{1,20}?)(?:을|를|좀)?\s*(?:켜|실행|열어|띄워|틀어)\s*(?:해\s*)?(?:줘|주세요|봐|줄래)?")
HAND = re.compile(r"코파일럿\s*(?:창|앱)?(?:에게|한테|에|으로)?\s*(?:넘겨|전달해|물어\s*봐|물어보고)\s*(?:줘|주세요)?\s*(.+)")
CLOSE = re.compile(r"(이제|그만)?(숨어|숨겨|숨기기|들어가|닫아|닫기|닫어|사라져|잘가|대기해?|쉬어|됐어|종료해?|꺼져|고마워)(줘|주세요|요|도돼)?")
STOP = re.compile(r"(이제)?(그만해?|조용히해?|멈춰|중지해?|취소해?|스톱)(줘|주세요|요)?")


class Step(str):
    """AI 가 정한 PC 조작 한 가지. 모르는 말이어도 다시 AI 에게 묻지 않는다"""


class Hologram(QWidget):
    def __init__(self, settings, tools):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.s, self.scene = settings, Scene()
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setWindowTitle("자비스")
        self.events = queue.Queue()
        self.core = C.Core(settings, tools, lambda k, d: self.events.put((k, d)))
        self.recorder, self.camera, self.confirm = C.Recorder(), None, None
        self.ghost, self.fade, self.drag, self.grab = True, 1.0, None, None
        self.last_set, self.pause_until, self.last_cam = None, 0.0, 0.0
        self.record_since = 0.0
        self.reticle, self.marker, self.finder = Reticle(), Marker(), None
        self.pointing = -9.0
        self.aim, self.aim_since, self.aim_done, self.cool = None, 0.0, False, 0.0
        self.ghost_before = True
        self.spoken, self.waiting, self.ear, self.ear_note = "", 0.0, None, ""
        self.ear_seen, self.ear_check, self.ear_wait = (None, 0, 0), 0.0, 5      # 귀가 살아 있는지 살핀 기록
        self.quiet_since, self.leaving, self.told_note, self.told_new = 0.0, 0.0, "", ""
        self.early = ""                                # 답이 다 나오기 전에 먼저 읽은 첫 문장
        self.over = ""                                 # "Done"으로 마친 말. 정밀 귀가 끝말까지 다시 적으면 뗀다
        self.partial, self.holding = None, False       # partial: (글, 소리) 아직 맺어지지 않은 말
        self.core.can_do = self.can_do
        voice.SPEAKING.update(settings["readings"])
        self.voice = Voice(BASE / "models" / "voice", settings["voice"]) if settings["speak"] and Voice.ready(BASE / "models" / "voice") else None
        self.build_controls()
        self.set_size(settings["size"])
        area = QApplication.primaryScreen().availableGeometry()
        self.move(area.right() - self.width() - 10, area.center().y() - self.height() // 2)
        if settings["place"] and any(x.availableGeometry().contains(QPoint(*settings["place"])) for x in QApplication.screens()):
            self.move(QPoint(*settings["place"]) - self.rect().center())
        self.scene.status = pc_status()
        self.clock = time.monotonic()
        self.timer = QTimer(self, timeout=self.tick, interval=25)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.start()
        QTimer(self, timeout=lambda: setattr(self.scene, "status", pc_status()), interval=4000).start()
        if settings["wake"] is not None:
            self.set_ear(settings["wake"], False)
        self.panel, self.briefed = None, ""
        self.popup, self.asked, self.found = Popup(self, settings["popup_sec"]), "", ("", "")
        self.busy_since, self.paint_ms, self.awake, self.last_talk = 0.0, 8.0, False, 0.0
        self.asking, self.queue, self.last_run, self.strict, self.follow_until = None, [], None, False, 0.0
        self.missed, self.dictating, self.alerts, self.files_seen = collections.deque(maxlen=12), None, [], None
        self.claude_said, self.claude_turn, self.coming = [], 0, None      # Claude 창에 시킨 일의 답, 마지막으로 시킨 번호, 열리기를 기다리는 프로그램
        self.pill = Pill(lambda: self.ear.level if self.ear else 0.0)
        self.typing, self.free, self.free_at, self.key_up = False, None, 0.0, 0.0      # 받아쓰기 키를 누르고 있는지, 이어서 받아쓰는 창, 마지막으로 적은 때
        self.writer = writing.Writer(self.hear_well, lambda *a: self.events.put(("writer", a)))
        self.writer.start()
        self.link, self.link_at, self.told_at, self.ask_text = None, 0.0, -999.0, ""      # 책상 위 보드
        self.make_learner()
        QTimer(self, timeout=self.watch, interval=150_000).start()
        QTimer(self, timeout=self.remind, interval=5000).start()

    # ── 조작부 ──
    def build_controls(self):
        self.bar = QWidget(self)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.entry = QLineEdit(placeholderText="지시를 입력하세요")
        self.entry.returnPressed.connect(self.send)
        row.addWidget(self.entry, 1)
        self.mic = QPushButton("말하기", clicked=self.talk)
        self.act = QPushButton("보내기", clicked=self.send_or_stop)
        self.yes = QPushButton("승인", clicked=lambda: self.answer(True), objectName="yes")
        self.no = QPushButton("취소", clicked=lambda: self.answer(False), objectName="no")
        for b in (self.mic, self.act, self.yes, self.no):
            b.setCursor(Qt.PointingHandCursor)
            b.setFocusPolicy(Qt.TabFocus)
            row.addWidget(b)
        self.bar.setStyleSheet(f"""
            * {{ font-family: '{FONT}'; font-size: 14px; }}
            QLineEdit {{ background: rgba(14,18,25,240); color: #F6F8FB; border: 1px solid #8E9BAB; padding: 8px 10px; selection-background-color: #56616F; }}
            QPushButton {{ background: rgba(44,52,63,245); color: #F6F8FB; border: 1px solid #B9C4D1; padding: 8px 14px; }}
            QPushButton:hover, QPushButton:focus {{ background: #56616F; }}
            QPushButton#yes {{ background: #FFBE5A; color: #1A1002; border-color: #FFD998; font-weight: 600; padding: 8px 28px; }}
            QPushButton#no {{ padding: 8px 28px; }}""")
        self.controls()

    def controls(self):
        c = self.confirm is not None
        busy = self.scene.state in ("thinking", "acting")
        self.bar.setVisible(not self.ghost)
        self.scene.controls = not self.ghost
        self.entry.setVisible(not c)
        self.mic.setVisible(not c)
        self.act.setVisible(not c)
        self.yes.setVisible(c)
        self.no.setVisible(c)
        self.act.setText("중지" if busy else "보내기")
        self.mic.setText("듣기 끝" if self.recorder.active else "말하기")

    def set_size(self, size):
        center = self.geometry().center()
        size = round(max(420, min(1000, size)))
        self.resize(size, size)
        self.move(center.x() - size // 2, center.y() - size // 2)
        w = min(520, size - 60)
        self.bar.setGeometry((size - w) // 2, size - 62, w, 42)

    def set_ghost(self, on):
        self.ghost = on
        if WINDOWS:
            u, h = ctypes.windll.user32, ctypes.c_void_p(int(self.winId()))
            u.GetWindowLongPtrW.restype = u.SetWindowLongPtrW.restype = ctypes.c_ssize_t
            u.SetWindowLongPtrW.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
            style = u.GetWindowLongPtrW(h, -20)
            u.SetWindowLongPtrW(h, -20, (style | 0x20) if on else (style & ~0x20))    # WS_EX_TRANSPARENT
        self.controls()
        if not on:
            self.activateWindow()
            self.entry.setFocus()

    def showEvent(self, e):
        super().showEvent(e)
        self.set_ghost(self.ghost)

    def hotkey(self, k):
        if k == 1:
            self.show()
            self.set_ghost(not self.ghost)
        elif k == 2:
            self.sleep() if self.isVisible() else self.appear()
        else:
            self.called("", None)

    # ── 지시 ──
    def wrap(self, text):
        lines, f = [], QFontMetricsF(self.scene.font(17))
        for raw in text.splitlines():
            cur = ""
            for ch in raw:
                if f.horizontalAdvance(cur + ch) > 440:
                    head, _, tail = cur.rpartition(" ")     # 단어 중간에서 끊지 않는다
                    lines.append(head or cur)
                    cur = tail if head else ""
                cur += ch
            if cur.strip():
                lines.append(cur.strip())
        return lines

    def note(self, text, me=False):
        self.scene.speaking = False
        lines = self.wrap(("> " if me else "") + text)
        self.scene.lines, self.scene.read, self.scene.scroll = lines[:3], 1e9, 0.0
        if len(lines) > 3:
            self.scene.lines[2] = lines[2][:-1] + "…"

    def send_or_stop(self):
        if self.scene.state in ("thinking", "acting"):
            self.core.stop()
        else:
            self.send()

    def send(self):
        text = self.entry.text().strip()[:1000]
        if text and self.command(text):
            self.entry.clear()

    def command(self, text):
        self.asked, self.found = text, ("", "")
        if self.local(text):
            return True
        text = phrases.canon(text)
        if isinstance(self.asked, Step) and not self.known(text):
            self.say(f"'{self.asked}'는 할 수 없어 건너뜁니다.")
            return True
        if self.recorder.active or not self.core.submit(self.core.ask, text):
            self.scene.title = "앞 작업을 먼저 마치거나 중지해 주세요"
            return False
        self.note(text, me=True)
        return True

    def local(self, text):
        """화면에 관한 지시는 업무로 넘기지 않고 바로 처리한다"""
        text = phrases.canon(text)
        t = text.replace(" ", "")
        meeting = any(k in t for k in ("일정", "스케줄", "회의", "미팅", "약속"))
        if writing.starts(text):
            if isinstance(self.asked, Step):               # 사용자가 직접 말한 때만 켠다
                return False
            self.type_free(True)
        elif writing.again(text):
            self.type_again()
        elif self.free and TYPING_END.fullmatch(t):
            self.type_free(False)
        elif any(k in t for k in ("할수있는일", "할수있는거", "할수있는게", "뭐할수있", "도움말", "명령어알려")):
            self.scene.set_state("done", "할 수 있는 일")
            self.board(0)
            self.say("화면에 할 수 있는 일을 띄웠습니다. 눌러서 바로 해 보실 수 있습니다.")
        elif re.fullmatch(r"(자비스|벤자민)?대시보드(를|좀)?(열어|보여|띄워|켜)?(줘|주세요)?", t):
            self.board(0)
            self.scene.set_state("done", "대시보드")
        elif re.search(r"(AI|에이아이|인공지능|코파일럿)(로|으로).{0,3}(정리|요약)", t, re.I) and self.panel and self.panel.rep.toPlainText():
            self.panel.organize()
        elif re.fullmatch(r"(자비스|프로그램|벤자민)?(를|을)?업데이트(를|좀)?(해|시작해|받아)?(줘|주세요)?", t):
            self.update_app()
        elif t == "새버전확인해줘":
            self.update_app(False)
        elif m := re.fullmatch(r"(?:이|지금|현재|여기)?(?:화면|페이지|주소|사이트|창)?(?:을|를|좀)?(메일함|메일|이피|EP|ep)(?:으로|로|주소로)(?:등록|저장|기억)(?:해)?(?:줘|주세요)?", t):
            self.core.submit(self.keep_site, "메일함" if m[1].startswith("메일") else "EP")
        elif place := weather.home(text):
            self.s["city"] = place
            C.save_settings(self.s)
            self.scene.set_state("done", "날씨 지역")
            self.say(f"{place}, 기억했습니다. 지역을 말하지 않으면 {place} 날씨를 알려 드리겠습니다.")
        elif ask := claudeapp.parse(text):
            self.set_ghost(True)
            self.core.submit(self.claude_do, ask)
        elif d := pcdo.parse(text):
            if d.kind == "shot":
                self.shot()
            else:
                self.set_ghost(True)
                self.core.submit(self.pc_do, d)
        elif re.fullmatch(r"(자비스|벤자민|자가|프로그램|기능|마이크)?(를|을)?(자가)?진단(을|를|결과)?(해|시작해|시작|보여|알려)?(줘|주세요|봐)?", t):
            self.core.submit(self.diagnose)
        elif re.fullmatch(r"(방금|이전|아까|마지막)?(답|대답|답변)(을|를)?(다시|한번더)?(보여|띄워|열어)(줘|주세요)?", t):
            if self.popup.past:
                self.popup.draw(0)
            else:
                self.say("아직 보여 드릴 답이 없습니다.")
        elif self.dictating and re.fullmatch(r"받아쓰기(를)?(끝|그만|종료|멈춰|완료)(내|해|내줘|해줘)?", t):
            self.dictate(False)
        elif re.fullmatch(r"받아쓰기(를)?(시작|켜|해)(해)?(줘|주세요)?", t):
            self.dictate(True)
        elif r := next((r for r in self.s["routines"] if re.fullmatch(re.escape(r["name"].replace(" ", "")) + r"(모드|루틴|준비|해줘|해|시작|실행|켜|줘)+", t)), None):
            self.routine(r)
        elif self.panel and self.panel.rep.toPlainText() and re.fullmatch(phrases.WHAT + r"(?:내)?일정(에|으로)?(다)?(넣어|추가해?|등록해?|올려)(줘|주세요)?", t):
            self.core.submit(self.plan_report)
        elif self.panel and self.panel.rep.toPlainText() and re.fullmatch(phrases.WHAT + r"(?:내)?할일(에|로|에다)?(다)?(넣어|추가해?|등록해?|올려)(줘|주세요)?", t):
            self.core.submit(self.todo_report)
        elif self.panel and self.panel.rep.toPlainText() and re.fullmatch(phrases.WHAT + r"(파일|워드|문서)(로|에)(저장|만들어|내보내).{0,4}", t):
            self.save_report()
        elif (m := re.fullmatch(r"(.+?)(?:을|를)?\s*(?:인터넷에서|구글에서|인터넷|구글)?\s*검색\s*해?\s*(?:줘|주세요|봐)?", text.strip())) and m[1].strip() and not re.search(r"메일|파일|폴더|문서", t):
            if WINDOWS:
                os.startfile("https://www.google.com/search?q=" + urllib.parse.quote(m[1].strip()))
            self.scene.set_state("done", "검색했습니다")
        elif answer := extra.calc(text):
            self.scene.set_state("done", "계산")
            self.say(answer)
        elif "마이크" in t and "진단" not in t and any(k in t for k in ("점검", "확인", "설정", "테스트", "맞추", "맞춰")):
            self.open_mic()
        elif re.search(r"(일정|스케줄|알림).{0,4}(취소|지워|삭제)", t):
            self.scene.set_state("done", "일정")
            self.say(agenda.cancel_last())
        elif re.search(r"(일정|스케줄).{0,3}(추가|등록|넣어|잡아|기록)", t):
            self.scene.set_state("done", "일정")
            self.say(agenda.add(text))
        elif re.search(r"(뒤|후|이따|시|분|반)에?.{0,16}(알려|알람|깨워)", t) and "일정" not in t and agenda.read(text)[1]:
            self.scene.set_state("done", "알림")
            self.say(agenda.add(text, alarm=True))
        elif (m := re.fullmatch(r"(?:자비스|벤자민|너|화면|창|위치)?(?:를|을|좀)?(왼쪽|오른쪽|가운데|중앙)?(위|아래)?(?:쪽)?(?:에|으로|로)?(?:좀)?(?:옮겨|이동해?|비켜|가)(?:줘|주세요|봐)?", t)) and (m[1] or m[2]):
            self.go_to(m[1], m[2])
        elif m := re.fullmatch(r"(?:자비스|벤자민|너|화면|창)?(?:를|을|좀)?(?:더|좀)?(작게|크게)(?:해|보여|만들어)?(?:줘|주세요)?", t):
            self.set_size(self.width() * (1.25 if m[1] == "크게" else .8))
            self.keep_place()
            self.scene.set_state("done", "크기를 바꿨습니다")
        elif re.search(r"(소리|볼륨|음량|음소거)", t) and re.search(r"(키워|올려|높여|크게|줄여|낮춰|작게|음소거)", t):
            self.volume("mute" if "음소거" in t else "up" if re.search(r"(키워|올려|높여|크게)", t) else "down")
        elif "화면" in t and re.search(r"(잠가|잠궈|잠금|잠그)", t):
            if WINDOWS:
                ctypes.windll.user32.LockWorkStation()
        elif "복사" in t and "읽어" in t:
            self.scene.set_state("done", "복사한 글")
            self.say(QApplication.clipboard().text().strip()[:600] or "복사해 둔 글이 없습니다.", full=True)
        elif m := HAND.fullmatch(text.strip()):
            self.core.submit(self.hand_over, m[1])
        elif "카메라" in t and any(k in t for k in ("켜", "꺼", "끄")):
            self.set_camera("켜" in t)
        elif CLOSE.fullmatch(t):
            self.popup.close_now()
            self.sleep()
        elif STOP.fullmatch(t):
            if self.voice:
                self.voice.stop()
            self.scene.speaking, self.queue = False, []
            self.core.stop()
            self.scene.set_state("idle", "무엇을 도와드릴까요?")
        elif ("몇시" in t or "며칠" in t or "무슨요일" in t) and not meeting:
            n = time.localtime()
            self.scene.set_state("done", "지금은")
            self.say(f"{n.tm_mon}월 {n.tm_mday}일 {'월화수목금토일'[n.tm_wday]}요일, {'오전' if n.tm_hour < 12 else '오후'} {n.tm_hour % 12 or 12}시 {n.tm_min}분입니다.")
        elif "상태" in t and not re.search(r"(프로그램|작업|코파일럿|연결)", t) and any(k in t for k in ("보여", "알려", "PC", "피씨", "pc", "컴퓨터")):
            mem, bat = pc_status()
            self.scene.want_status = True
            self.scene.set_state("done", "PC 상태")
            self.say(f"메모리를 {mem} 퍼센트 쓰고 있습니다." + (f" 배터리는 {bat} 퍼센트입니다." if bat is not None else "") + (f" 자비스가 쓰는 메모리는 {mb / 1024:.1f}기가바이트입니다." if (mb := doctor.memory()) else "") if mem is not None else "이 PC에서는 상태를 읽을 수 없습니다.")
        elif "목소리" in t and any(k in t for k in ("바꿔", "변경", "남자", "남성", "여자", "여성")):
            names = [n for n in VOICES if ("남자" not in t and "남성" not in t or n[0] == "M") and ("여자" not in t and "여성" not in t or n[0] == "F")]
            now = self.s["voice"]
            self.set_voice(names[(names.index(now) + 1) % len(names)] if now in names else names[0])
        elif ("파일" in t or "폴더" in t) and any(k in t for k in ("닫", "치워")):
            self.close_files()
        elif ("파일" in t or "폴더" in t) and any(k in t for k in ("보여", "목록", "찾아", "열어")):
            word = text.split("파일")[0].split("폴더")[0].replace("바탕화면", "").replace("내 ", "").replace(" ", "")
            files = desktop_files(self.s)
            found = search_files(word) if word and "찾아" in t else [f for f in files if word.lower() in f.stem.replace(" ", "").lower()] if word else files
            if word and len(found) == 1 and "열어" in t:
                self.open_path(found[0])
            else:
                self.show_files(found, f"'{word}' {len(found)}개" if word else f"바탕화면 {len(files)}개")
        elif (m := OPEN.fullmatch(text.strip())) and (site := self.site(m[1])) is not None:
            if site:
                os.startfile(site) if WINDOWS else None
                self.scene.set_state("done", "열었습니다")
                self.say(f"{m[1].strip()}, 열었습니다. 내용을 정리하려면 '화면 정리해 줘'라고 말씀해 주세요.")
            else:
                self.board(3)
                self.say("아직 주소가 없습니다. 화면에 주소를 한 번만 등록해 주세요.")
        elif (m := OPEN.fullmatch(text.strip())) and "현황판" not in t and (app := find_app(m[1])):
            try:
                before = pcdo.top("")[0] if self.queue else None
                os.startfile(app)
                self.coming = (time.monotonic(), m[1], before, None) if self.queue else None
                self.scene.set_state("done", "프로그램을 열었습니다")
                self.say(f"{m[1].strip()}, 열었습니다.")
            except OSError:
                self.scene.set_state("error", "열지 못했습니다")
                self.say(f"{m[1].strip()}, 열지 못했습니다.")
        else:
            return False
        return True

    def can_do(self, text):
        """AI 없이 할 수 있는 말인지 (실행하지 않고 확인만)"""
        c = phrases.canon(text)
        t = c.replace(" ", "")
        if writing.starts(text) or writing.again(text):
            return True
        if ask := claudeapp.parse(text):
            return not (ask.request and unfinished(text))      # 요청이 아직 덜 끝났으면 이어서 듣는다
        if c != phrases.repair(text) or self.known(c) or pcdo.parse(c) or weather.home(c) or self.learner.nearest(c)[1] >= .88 or extra.calc(c):
            return True
        if re.search(r"(검색|찾아|추가|등록|취소|키워|올려|줄여|낮춰|음소거|잠가|알려|알람)(해)?(줘|주세요)", t) and re.search(r"검색|파일|일정|알림|소리|볼륨|뒤에|시에|분에", t):
            return True
        m = OPEN.fullmatch(c.strip())
        return bool(m and (self.site(m[1]) is not None or find_app(m[1])))

    def claude_do(self, ask):
        """Claude 프로그램에 새 채팅을 열어 요청을 보내고, 답은 뒤에서 기다린다 (작업 쪽 흐름에서 실행)"""
        name = "Claude Code" if ask.place == "code" else "Claude"
        self.core.emit("state", ("acting", f"{name}를 열고 있습니다"))
        since = time.time()
        did = claudeapp.start(ask, stop=lambda: self.core.stopped)
        self.core.log("claude", place=ask.place, did=did)      # 요청한 글은 남기지 않는다
        if did == "stopped":
            return ""
        self.core.ok = True
        if did == "ready":
            return f"{name}를 열었지만 보내지 못했습니다. {name} 창에서 글을 확인하고 Enter를 눌러 주세요."
        if did == "opened":
            self.events.put(("did", f"{name} 새 채팅을 열었습니다."))
        elif ask.place == "code":
            self.claude_turn += 1
            turn = self.claude_turn                            # 새로 시키면 앞의 것은 기다리지 않는다
            threading.Thread(target=claudeapp.wait_answer, daemon=True,
                             args=(ask.request, since, lambda kind, text: self.events.put(("claude", (kind, ask.request, text))), lambda: self.claude_turn != turn)).start()
            self.events.put(("did", "Claude Code에 보냈습니다. 답이 나오면 알려 드리겠습니다."))
        else:
            self.events.put(("did", "Claude에 보냈습니다. 답은 Claude 창에 나옵니다."))
        return ""

    def pc_do(self, d):
        """창 바꾸기, 입력, 단축키 (작업 쪽 흐름에서 실행)"""
        if d.ask and not self.core.confirm(d.label, "저장하지 않은 파일이 있으면 먼저 저장해 주세요."):
            return "승인되지 않아 하지 않았습니다."
        if d.kind == "click":
            window, title, item, why = buttons.look(*d.arg)
            name = item.name[:40]
            if why and not self.core.confirm(f"'{name}' 버튼 클릭", f"{why}\n창: {title[:60]}"):
                return "승인되지 않아 누르지 않았습니다."
            if self.core.stopped:
                return ""
            buttons.press(window, item)
            said = f"'{name}' 눌렀습니다."
        else:
            said = pcdo.run(d)
        self.core.log("pc", what=d.kind, name=d.label)         # 입력한 글은 남기지 않는다
        self.core.ok = True
        self.events.put(("did", said))
        return ""

    def shot(self):
        """화면을 사진 폴더에 저장한다. 어디로도 보내지 않는다"""
        self.popup.hide()
        self.setWindowOpacity(0)

        def go():
            picture, ok, path = QApplication.primaryScreen().grabWindow(0), False, None
            # Windows 의 랜섬웨어 방지가 사진 폴더를 막는 PC 에서는 자비스 폴더에 저장한다
            for folder in (Path(QStandardPaths.writableLocation(QStandardPaths.PicturesLocation) or BASE / "output") / "자비스", BASE / "output" / "캡처"):
                try:
                    folder.mkdir(parents=True, exist_ok=True)
                    path = folder / f"화면 {time.strftime('%Y-%m-%d %H%M%S')}.png"
                    ok = picture.save(str(path))
                except OSError:
                    ok = False
                if ok:
                    break
            self.setWindowOpacity(1)
            self.scene.set_state("done" if ok else "error", "화면을 저장했습니다" if ok else "저장하지 못했습니다")
            self.note(f"{path.parent} 에 저장했습니다." if ok else "사진 폴더와 자비스 폴더 모두에 저장하지 못했습니다.")
        QTimer.singleShot(250, go)

    def keep_site(self, name):
        """지금 브라우저에 띄운 페이지를 EP 나 메일함으로 등록한다"""
        import screen
        title, url = screen.address()
        if not url:
            return "브라우저의 주소를 읽지 못했습니다. 크롬이나 엣지에서 그 페이지를 맨 앞에 띄우고 다시 말씀해 주세요."
        self.s["sites"][name] = url
        self.s["site_titles"][name] = screen.core_title(title)
        C.save_settings(self.s)
        self.events.put(("sites", name))
        self.core.ok = True
        return f"지금 페이지를 {name}으로 등록했습니다.\n- 이제 '{name} 열어 줘'라고 하시면 엽니다." + ("\n- '메일 정리해 줘'라고 하시면 이 페이지를 열어 읽습니다." if name == "메일함" else "")

    # ── 이어서 하는 일 ──
    def routine(self, r):
        """등록한 순서대로 실행한다"""
        steps = [x for x in r["steps"] if x.strip()]
        if steps:
            self.queue = steps[1:]
            self.command(steps[0])

    def next_step(self):
        """앞의 일이 끝나고 말도 마쳤으면 다음 일을 한다"""
        if self.coming and self.queue:                     # 방금 연 프로그램의 창이 앞에 나온 뒤에 이어서 한다
            since, name, before, seen = self.coming
            now, top = time.monotonic(), pcdo.top(name)
            if top[0] and (top[0] != before or top[1] and now - since > 5):      # 새 창이 앞에 나왔거나, 이미 열려 있던 그 프로그램이 앞에 있다
                if seen and seen[0] == top[0] and now - seen[1] > 1:      # 잠깐 떴다 사라지는 시작 그림이 아니다
                    self.coming = None
                else:
                    if not seen or seen[0] != top[0]:
                        self.coming = (since, name, before, (top[0], now))
                    return
            elif now - since < 20:
                return
            else:
                self.coming, self.queue = None, []
                self.say("프로그램 창이 열리지 않아 나머지는 하지 않았습니다.")
                return
        self.coming = None
        if (self.queue and not self.core.busy.locked() and not self.confirm and not self.waiting and not self.scene.speaking
                and not (self.voice and self.voice.speaking) and self.scene.state not in ("thinking", "acting", "listening")):
            step = self.queue.pop(0)
            self.appear()
            self.command(step)

    def plan_report(self):
        """정리 결과의 기한과 회의를 내 일정에 넣는다. 넣기 전에 목록을 보여 주고 승인을 받는다"""
        rows = extra.to_plan(self.panel.rep.toPlainText())[:12]
        if not rows:
            return "정리 결과에서 날짜가 있는 기한이나 회의를 찾지 못했습니다."
        if not self.core.confirm(f"일정 {len(rows)}건을 추가", "\n".join(f"{agenda.say_time(w, t)} {n[:32]}" for w, t, n in rows[:3]) + (f"\n외 {len(rows) - 3}건" if len(rows) > 3 else "")):
            return "넣지 않았습니다."
        for when, timed, title in rows:
            agenda.put(when, timed, title)
        self.core.ok = True
        return f"일정 {len(rows)}건을 넣었습니다."

    def todo_report(self):
        rows = [m[2] for m in re.finditer(r"^\s*(기한|요청):\s*(.+)$", self.panel.rep.toPlainText(), re.M)][:12]
        if not rows:
            return "정리 결과에서 요청이나 기한을 찾지 못했습니다."
        if not self.core.confirm(f"할 일 {len(rows)}건을 추가", "\n".join(r[:40] for r in rows[:3]) + (f"\n외 {len(rows) - 3}건" if len(rows) > 3 else "")):
            return "넣지 않았습니다."
        for r in rows:
            extra.todo_add(r)
        self.core.ok = True
        return f"할 일 {len(rows)}건을 넣었습니다."

    def save_report(self):
        try:
            path = extra.save_docx(self.panel.rep_title.text(), self.panel.rep.toPlainText())
            self.scene.set_state("done", "저장했습니다")
            self.say(f"문서 폴더의 자비스 폴더에 워드 파일로 저장했습니다. {path.name}")
        except OSError as e:
            self.scene.set_state("error", "저장하지 못했습니다")
            self.say(f"저장하지 못했습니다. {e.strerror or e}")

    def dictate(self, on):
        """말하는 대로 대시보드에 적는다. 소리는 남기지 않는다"""
        if on and self.ear:
            self.type_free(False)
            self.board(1)
            self.panel.report(f"받아쓰기 {time.strftime('%m-%d %H:%M')}", "")
            self.dictating = queue.Queue()
            box, ear, put = self.dictating, self.ear, self.events.put

            def work():
                while (item := box.get()) is not None:
                    text, wav = item
                    put(("dictated", self.hear_well(wav) or text))
            threading.Thread(target=work, daemon=True).start()
            self.scene.set_state("done", "받아쓰는 중")
            self.say("받아쓰기를 시작합니다. 다른 분이 함께 있으면 받아쓴다고 알려 주세요. 마치려면 받아쓰기 끝이라고 말씀해 주세요.")
            ear.dictate = True
        elif not on and self.dictating:
            self.ear.dictate = False
            self.dictating.put(None)
            self.dictating = None
            self.appear()
            self.scene.set_state("done", "받아쓰기를 마쳤습니다")
            self.say("받아쓰기를 마쳤습니다. 파일로 저장해 줘, 또는 AI로 정리해 줘라고 말씀하시면 이어서 하겠습니다.")

    # ── 커서 자리에 받아쓰기 ──
    def hear_well(self, wav):
        """정밀 귀로 다시 들은 글. 쓸 수 없으면 빈 글. 소리는 바로 지운다"""
        try:
            sharp = self.ear.sharp() if self.ear else None
            return sharp.text(C.samples(wav)) if sharp else ""
        except Exception:
            return ""
        finally:
            self.drop(wav)

    def type_key(self, what):
        """누르고 있는 동안 한 말을 커서 자리에 적는다. 말한 것은 모두 글이고, 지시로 실행하지 않는다"""
        ear = self.ear
        if what == "down":
            if self.holding:
                return
            if self.voice:
                self.voice.stop()
            if ear and not ear.is_alive():
                self.ear_check = 0.0
                self.watch_ear(time.monotonic())
                ear = self.ear
            if not ear or not ear.engine:
                self.pill.tell("warn", "아직 들을 준비가 되지 않았습니다", 3)
                return
            self.typing, ear.mute_until = True, 0.0
            ear.hold_down((writing.front(),))
            if ear.precise:
                ear.precise.warm()
            self.pill.tell("listen")
        elif self.typing:
            self.typing = False
            ear.hold_up(what == "up")
            if what == "up":
                self.key_up = time.monotonic()
                self.pill.tell("write", seconds=30)
            elif self.free:
                self.pill.tell("listen")
            else:
                self.pill.close_now()

    def type_free(self, on):
        """키를 누르지 않고 이어서 받아쓰기. "입력 끝"이라고 하거나, 창을 바꾸거나, 1분 넘게 조용하면 마친다"""
        if on and self.ear and self.ear.engine:
            if self.dictating:
                self.dictate(False)
            self.set_ghost(True)
            self.scene.set_state("idle", "무엇을 도와드릴까요?")
            self.sleep()
            self.free, self.free_at = (writing.front(),), time.monotonic()
            self.waiting, self.ear.dictate = 0.0, True
            self.pill.tell("listen", "말씀하시면 적습니다 · 마치려면 '입력 끝'")
        elif on:
            self.pill.tell("warn", "아직 들을 준비가 되지 않았습니다", 3)
        elif self.free:
            self.free = None
            if self.ear:
                self.ear.dictate = False
            self.pill.tell("done", "받아쓰기를 마쳤습니다", 2)

    def type_again(self):
        """방금 받아쓴 글을 지금 커서 자리에 다시 적는다"""
        if not self.writer.last:
            self.say("다시 입력할 글이 없습니다.")
            return
        self.set_ghost(True)
        self.scene.set_state("idle", "")
        self.writer.add(self.writer.last, None, writing.front())

    def on_writer(self, kind, text):
        if kind == "mine":                                 # 벤자민의 입력란이나 대시보드
            w = QApplication.focusWidget()
            if isinstance(w, QLineEdit) and w.echoMode() == QLineEdit.Normal and not w.isReadOnly():
                w.insert(text.strip())
            elif isinstance(w, QPlainTextEdit) and not w.isReadOnly():
                w.insertPlainText(text)
            else:
                kind, text = "kept", writing.NO_BOX
        if kind == "end":
            self.type_free(False)
        elif kind == "kept" and not self.free:
            self.pill.tell("warn", text + (f" · {writing.KEPT}" if self.writer.last and "말소리" not in text and writing.PASSWORD not in text else ""), 6)
        elif kind == "kept":
            if "말소리" not in text:                           # 칸이 없거나 창이 바뀌었다: 엉뚱한 곳에 적지 않게 멈춘다
                self.type_free(False)
                self.pill.tell("warn", f"{text} · 받아쓰기를 멈췄습니다", 6)
        else:
            self.free_at = time.monotonic()
            self.core.log("typed", letters=len(text), sec=round(time.monotonic() - self.key_up, 1) if self.key_up else None)      # 글은 남기지 않고 글자 수와 걸린 시간만
            self.key_up = 0.0
            if not self.typing:
                self.pill.tell("listen") if self.free else self.pill.tell("done", "적었습니다", 1)

    def watch(self):
        """새 메일과 새 파일을 살핀다 (대시보드에서 정한 것만)"""
        folder = self.s["watch_folder"]
        if folder:
            try:
                now = {p.name for p in Path(folder).iterdir() if not p.name.startswith(("~$", ".")) and not p.name.endswith((".tmp", ".crdownload", ".part"))}
                new = sorted(now - self.files_seen) if self.files_seen is not None else []
                self.files_seen = now
                if new:
                    self.alerts.append(f"{Path(folder).name} 폴더에 새 파일이 있습니다. " + ", ".join(new[:3]) + (f" 외 {len(new) - 3}개" if len(new) > 3 else ""))
            except OSError:
                pass
        if self.s["watch_mail"].strip():
            exe = re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable, flags=re.I)

            def look():
                import subprocess
                r = subprocess.run([exe, str(BASE / "extra.py"), "newmail"], capture_output=True, stdin=subprocess.DEVNULL, creationflags=0x08000000 if WINDOWS else 0)
                said = C.decode(r.stdout)
                if said and not r.returncode:
                    self.events.put(("alert", said))
            threading.Thread(target=look, daemon=True).start()

    def go_to(self, side, height):
        area = QApplication.primaryScreen().availableGeometry()
        x = {"왼쪽": area.left() - self.width() // 5, "오른쪽": area.right() - self.width() * 4 // 5, None: self.x()}.get(side, area.center().x() - self.width() // 2)
        y = {"위": area.top() - self.height() // 6, "아래": area.bottom() - self.height() * 5 // 6}.get(height, self.y() if side else area.center().y() - self.height() // 2)
        self.move(x, y)
        self.keep_place()
        self.scene.set_state("done", "자리를 옮겼습니다")

    def keep_place(self):
        """옮긴 자리와 크기를 기억한다"""
        c = self.geometry().center()
        self.s.update(place=[c.x(), c.y()], size=self.width())
        C.save_settings(self.s)

    def volume(self, way):
        if WINDOWS:
            key = {"mute": 0xAD, "down": 0xAE, "up": 0xAF}[way]
            for _ in range(1 if way == "mute" else 5):       # 한 번에 10%
                ctypes.windll.user32.keybd_event(key, 0, 0, 0)
                ctypes.windll.user32.keybd_event(key, 0, 2, 0)
        self.scene.set_state("done", {"mute": "음소거", "down": "소리를 줄였습니다", "up": "소리를 키웠습니다"}[way])

    def hand_over(self, text):
        self.events.put(("copy", text))
        work = BASE / "workspace"
        work.mkdir(exist_ok=True)
        return C.brain.hand_over(text, work)

    def open_mic(self):
        """마이크 점검. 이름을 다르게 듣는 까닭을 직접 보고 고친다"""
        if self.ear is None:
            self.set_ear(bool(self.s["wake"]), False)
        self.board(2)

    def board(self, page):
        if self.panel is None:
            self.panel = panel.Panel(self)
        self.panel.open(page)

    def site(self, name):
        """등록한 주소. 주소를 쓰는 이름이 아니면 None"""
        n = name.replace(" ", "").lower().replace("이피", "ep")
        for k, url in self.s["sites"].items():
            if n == k.replace(" ", "").lower():
                return url
        return None

    def restart(self, board=True):
        import subprocess
        subprocess.Popen([sys.executable, str(BASE / "jarvis.pyw"), "--wait", *(["--board"] if board is True else [board] if board else [])], cwd=BASE)
        QApplication.instance().quit()

    def update_app(self, install=True):
        """새 버전이 있는지 보고, 있으면 받아서 다시 켠다. 결과는 말로도 알려 준다"""
        if self.panel is None:
            self.panel = panel.Panel(self)
        if self.panel.proc:
            self.say("업데이트를 확인하는 중입니다. 잠시만 기다려 주세요.")
            return
        zip_way = "GitHub 에 연결하지 못했습니다.\n- 회사 PC 라면 브라우저로 GitHub 저장소를 열어 Code, Download ZIP 으로 받아 주세요.\n- 그다음 대시보드의 '집 · 회사 맞추기'에서 '받아 둔 ZIP 으로 업데이트'를 눌러 주세요."
        self.scene.set_state("acting", "새 버전을 확인하고 있습니다")

        def fail():
            self.scene.set_state("error", "업데이트하지 못했습니다")
            self.say("업데이트하지 못했습니다. 지금 버전은 그대로 쓸 수 있습니다.\n- 까닭은 대시보드의 '집 · 회사 맞추기'에 있습니다.")

        def then():
            new, now = self.panel.newest, self.panel.version()
            if not new:
                self.scene.set_state("error", "확인하지 못했습니다")
                self.say(zip_way)
            elif not self.panel.is_old():
                self.scene.set_state("done", "최신 버전입니다")
                self.say(f"이미 최신 버전인 {now}입니다.")
            elif not install:
                self.scene.set_state("done", "새 버전이 있습니다")
                self.say(f"지금은 {now}이고, 새 버전 {new}이 있습니다.\n- '업데이트해 줘'라고 하시면 받아서 다시 켭니다.")
            else:
                self.say(f"{new} 버전을 받아 다시 켜겠습니다.")
                self.scene.set_state("acting", "업데이트하고 있습니다")
                self.panel.update_now(fail=fail)
        self.panel.look_new(then=then)

    def new_version(self):
        """하루 몇 번 새 버전을 확인한다. 허용했으면 쉬고 있을 때 스스로 바꾼다"""
        if self.panel is None:
            self.panel = panel.Panel(self)

        def then():
            if not self.panel.is_old():
                return
            if self.s["auto_update"] and not self.isVisible() and not self.panel.isVisible() and not self.core.busy.locked():
                self.panel.update_now()
            elif self.told_new != self.panel.newest:
                self.told_new = self.panel.newest
                QApplication.instance()._tray[0].showMessage("자비스 새 버전", f"{self.panel.newest} 버전이 있습니다. '벤자민, 업데이트해 줘'라고 말씀하시거나 대시보드에서 누르세요.", QSystemTrayIcon.Information, 8000)
        self.panel.look_new(then=then)

    def remind(self):
        """시간이 된 일정과 알림을 나타나서 말해 준다. 다른 일을 하는 중이면 끝난 뒤에 알린다"""
        if getattr(self.ear, "precise", None):
            self.ear.precise.rest()
        if self.confirm or self.core.busy.locked() or self.waiting or (self.voice and self.voice.speaking):
            return
        now = agenda.dt.datetime.now()
        if self.s["brief_at"] == f"{now:%H:%M}" and self.briefed != f"{now:%m%d}" and now.weekday() < 5:
            self.briefed = f"{now:%m%d}"
            self.appear()
            self.command("아침 브리핑 해 줘")
            return
        for r in self.s["routines"]:
            if r.get("at") == f"{now:%H:%M}" and now.weekday() < 5 and self.briefed != f"{now:%m%d}{r['name']}":
                self.briefed = f"{now:%m%d}{r['name']}"
                self.appear()
                self.routine(r)
                return
        self.settle()
        if self.claude_said:
            request, text = self.claude_said.pop(0)
            self.appear()
            self.scene.celebrate()
            self.scene.set_state("done", "Claude Code가 답했습니다")
            self.asked, self.found = request, ("Claude Code의 답", text)
            self.say(C.brain.plain(text))
            return
        if self.alerts:
            self.appear()
            self.scene.celebrate()
            self.scene.set_state("done", "알림")
            self.say("\n".join(self.alerts))
            self.alerts.clear()
            return
        rows = agenda.due()
        if rows:
            self.appear()
            self.scene.celebrate()
            self.scene.set_state("done", "알림")
            self.say("\n".join((f"{r['title']} 시간입니다." if r["title"] != "알림" else "말씀하신 시간입니다.") if r["alarm"] else
                               f"{agenda.say_time(agenda.dt.datetime.fromisoformat(r['when']))}, {r['title']} 일정이 있습니다." for r in rows))

    def show_files(self, files, title):
        s = self.scene
        if not s.want_files:
            self.ghost_before = self.ghost
        s.files, s.page, s.want_files, s.icons = files, 0, True, {}
        s.set_state("done", title)
        s.show_lines([])
        self.show()
        self.set_ghost(False)

    def close_files(self):
        if self.scene.want_files:
            self.scene.want_files = False
            self.scene.set_state("idle", "무엇을 도와드릴까요?")
            self.set_ghost(self.ghost_before)

    # ── 부르면 깨어나기 ──
    def set_ear(self, on, keep=True):
        """on: 늘 이름을 듣는다. 끄면 단축키를 눌렀을 때만 마이크를 연다"""
        self.s["wake"] = on
        if keep:
            C.save_settings(self.s)
        if self.ear and self.ear.is_alive():
            self.ear.on_demand = not on
        elif not Ear.ready(BASE / "models" / "ear"):
            self.ear, self.ear_note = None, "이름을 듣는 모델이 없습니다. 설치 대시보드 4단계를 설치해 주세요."
        else:
            token = object()
            self.ear_token = token
            old, self.ear_seen = self.ear, (None, 0, 0)
            self.ear = Ear(BASE / "models" / "ear", self.s["wake_words"], lambda *a: self.events.put(("ear", (token, *a))),
                           self.s["mic"], self.s["wake_heard"], not on)
            self.ear.pause = max(.1, self.s["pause"] - .6)      # 말소리 감지기가 이미 0.6초를 기다린다
            self.ear.is_job = lambda t: phrases.canon(t) != t or self.learner.nearest(t)[1] >= .88
            self.ear.precise = old and old.precise or Precise(BASE / "models" / "precise", [*self.s["wake_words"], *phrases.WORDS, *self.s["terms"]])
            self.ear.dictate = bool(old and old.dictate)
            self.ear.start()
            self.ear.precise.on = bool(self.s["precise"])
            if roomy():
                self.ear.precise.warm()

    def watch_ear(self, now):
        """귀가 죽었거나 2분 넘게 꼼짝하지 않으면 다시 켠다. 자꾸 죽으면 점점 드물게(최대 5분) 해 본다"""
        if now < self.ear_check:
            return
        self.ear_check, ear = now + 5, self.ear
        if not ear or not ear.running:
            return
        who, beat, same = self.ear_seen
        same = same + 1 if who is ear and beat == ear.beat else 0
        self.ear_seen = (ear, ear.beat, same)
        if ear.is_alive() and same < 24:
            if ear.blocks > 2000:                      # 1분쯤 잘 들었다
                self.ear_wait = 5
            return
        guard.note("귀를 다시 켬", "멎음" if not ear.is_alive() else "2분 넘게 응답 없음")
        ear.running = False                            # 꼼짝하지 않던 귀가 나중에 풀려도 둘이 함께 듣지 않게 한다
        self.ear_check, self.ear_wait = now + self.ear_wait, min(300, self.ear_wait * 2)
        self.ear = types.SimpleNamespace(is_alive=lambda: False, precise=ear.precise if not ear.is_alive() else None, dictate=ear.dictate)
        self.set_ear(self.s["wake"], False)

    def appear(self):
        self.leaving, self.quiet_since = 0.0, time.monotonic()
        if not self.isVisible():
            self.scene.boot = 0.0                      # 입자가 모여 구체가 만들어지며 나타난다
            self.clock = time.monotonic()
            self.show()
        self.timer.setInterval(33)

    def sleep(self):
        """숨지만 끝나지는 않는다. 이름을 부르면 다시 나타난다"""
        if self.confirm or self.scene.state in ("thinking", "acting"):
            return
        self.close_files()
        self.scene.want_status, self.leaving = False, 0.0
        if self.voice:
            self.voice.stop()
        if self.scene.camera:
            self.set_camera(False)
        self.scene.speaking, self.waiting = False, 0.0
        self.scene.set_state("idle", "무엇을 도와드릴까요?")
        self.scene.show_lines([])
        self.set_ghost(True)
        self.hide()
        self.timer.setInterval(120)

    def idle(self, now):
        """할 일이 없으면 서서히 옅어지며 사라진다. 부르면 다시 나타난다"""
        s = self.scene
        typing = not self.ghost and (self.entry.text() or self.entry.hasFocus() and now - self.quiet_since < 45)
        if (s.state not in ("idle", "done", "error") or s.speaking or self.waiting or self.confirm or self.core.busy.locked() or s.want_files or self.holding
                or s.camera or self.recorder.active or self.drag is not None or typing or (self.voice and self.voice.speaking)):
            self.quiet_since, self.leaving = now, 0.0
            return
        if s.boot < 1:
            return
        rest = self.s["hide_after"] * (2 if s.state == "error" else 1)
        if self.s["hide_after"] and now - self.quiet_since > rest:
            self.leaving = min(1.0, (now - self.quiet_since - rest) / .8)
            if self.leaving >= 1:
                self.sleep()

    def hold_key(self, what):
        """키를 누르고 있는 동안만 듣는다. 이름을 부르지 않아도 되고, 말하다 쉬어도 끊지 않는다"""
        ear = self.ear
        if what == "down":
            if self.typing:
                return
            if self.voice:
                self.voice.stop()                          # 자비스가 말하는 중이면 멈추고 듣는다
            if ear and not ear.is_alive():
                self.ear_check = 0.0                   # 기다리지 않고 바로 다시 켠다
                self.watch_ear(time.monotonic())
                ear = self.ear
            if not ear or not ear.engine:
                self.appear()
                self.scene.set_state("error", "아직 들을 준비가 되지 않았습니다")
                self.note(self.ear_note or "잠시 뒤 다시 눌러 주세요.")
                return
            self.was_hidden, self.holding, self.waiting, self.partial = not self.isVisible(), True, 0.0, None
            ear.mute_until = 0.0
            ear.hold_down()
            if ear.precise:
                ear.precise.warm()
            self.appear()
            if not self.confirm and not self.core.busy.locked():
                self.scene.speaking = False
                self.scene.set_state("listening", "듣고 있습니다")
            self.note("말씀을 마치고 키를 떼세요.")
        elif self.holding:
            self.holding = False
            ear.hold_up(what == "up")
            if what == "cancel":
                self.scene.set_state("idle", "무엇을 도와드릴까요?")
                self.scene.show_lines([])
                if self.was_hidden:
                    self.sleep()
            elif not self.confirm and not self.core.busy.locked():
                self.scene.set_state("listening", "알아듣고 있습니다")

    def held(self, text, wav):
        rest = match(text, self.s["wake_words"], heard=self.s["wake_heard"]) if text else None
        text = text if rest is None else rest
        if not text:
            self.drop(wav)
            self.scene.set_state("idle", "말소리가 들리지 않았습니다")
            self.note("키를 누른 채로 말씀하시고, 다 말한 뒤에 떼세요.")
            return
        self.called(text, wav, True)

    def called(self, rest, wav, whole=False):
        self.appear()
        if getattr(self.ear, "precise", None):
            self.ear.precise.warm()
        if self.confirm or self.core.busy.locked():
            self.drop(wav)
            rest = done_word(rest, is_job=self.can_do)[0]
            if STOP.fullmatch(rest.replace(" ", "")):          # 일하는 중에도 말로 멈출 수 있다
                self.local("멈춰")
            elif self.confirm:
                self.note("승인이나 취소 버튼을 먼저 눌러 주세요.")
            elif rest and len(self.queue) < 3:                 # 버리지 않고 기억했다가 이어서 한다
                self.queue.append(rest)
                self.note(f"이어서 하겠습니다: {rest}")
            else:
                self.note("앞의 일을 하고 있습니다. 멈추려면 '벤자민, 멈춰'라고 하세요.")
            return
        self.scene.celebrate()
        if rest:
            self.spoken_command(rest, wav, whole=whole)
            return
        if not self.ear or not self.ear.engine:
            if self.s["stt_model_dir"] and WINDOWS:
                self.talk()                            # 호출 엔진이 없으면 직접 녹음으로 대신한다
            else:
                self.set_ghost(False)
            return
        self.scene.set_state("listening", "네, 말씀하세요")
        self.scene.show_lines([])
        self.waiting = -1.0                            # 대답을 마친 뒤부터 기다리는 시간을 센다
        if self.voice and self.s["greet"]:
            self.voice.say("네, 말씀하세요.")
        elif self.voice:
            self.voice.chime()                         # 목소리로 대답하면 그동안 이어 하는 말을 놓친다

    @staticmethod
    def drop(wav):
        if wav:
            Path(wav).unlink(missing_ok=True)

    def make_learner(self):
        """자비스가 할 수 있는 말의 목록으로 학습기를 만든다. 루틴을 바꾸면 다시 부른다"""
        say = [x[1] for _, rows in panel.features.GROUPS for x in rows if x[4] and x[3] != "ai"]
        say += ["닫아 줘", "멈춰", "대시보드 열어 줘", "파일 보여 줘", "지금 몇 시야", "내일 일정 알려 줘", "오늘 일정 알려 줘", "소리 키워 줘", "음소거 해 줘", "화면 잠가 줘", "마이크 점검해 줘", "AI로 정리해 줘", "업데이트해 줘",
                "정리한 거 일정에 넣어 줘", "정리한 거 할 일로 넣어 줘", "정리한 거 파일로 저장해 줘", "받아쓰기 끝", "타이핑 시작", "정리 되돌려 줘"]
        say += [f"{r['name']} 루틴 시작" for r in self.s["routines"]]
        self.learner = Learner(say + [x for x in phrases.ALSO if x != "EP 열어 줘"], os.environ.get("JARVIS_OUTPUT") or BASE, phrases.ALSO)

    def known(self, text):
        """정해진 말인지 (글자 그대로)"""
        t = phrases.canon(text).replace(" ", "")
        return any(C.fits(k, t) for x in self.core.tools.values() for k in x.get("keywords", []))

    def split(self, text):
        """'메일 정리하고 일정 알려 줘'처럼 이어 말한 지시를 나눈다. 하나라도 모르는 말이면 나누지 않는다"""
        whole_text = text
        if claudeapp.parse(text):
            return [text]
        if pcdo.parse(text) or re.match(r"\s*(메모|할\s*일\s*(추가|에)|일정\s*추가|인계|검색)", text):
            return [text]
        for a, b in (("열고", "열어 줘"), ("켜고", "켜 줘"), ("닫고", "닫아 줘"), ("띄우고", "띄워 줘"), ("내리고", "내려 줘"), ("줄이고", "줄여 줘"), ("키우고", "키워 줘"), ("붙이고", "붙여 줘"), ("넣고", "넣어 줘"), ("가져오고", "가져와 줘")):
            text = re.sub(rf"(?<=[가-힣\s]){a}\s+(?=\S)", b + " 그리고 ", text)
        parts = [p.strip() for p in re.split(r"(?:하고\s*나서|하고\s*또|한\s*다음에?|하고|그리고|그\s*다음에?)\s+", text) if p.strip()]
        if len(parts) < 2:
            return [text]
        out = []
        for p in parts:
            whole = p if re.search(r"(줘|주세요|요|라|봐)$", p) else p + " 해 줘"
            say, score = self.learner.nearest(whole)
            able = self.can_do(whole)
            if not able and score < .8:
                return [whole_text]
            out.append(whole if able else say)
        return out

    def run_known(self, text, heard=(), sound=None):
        """알고 있는 말이면 실행하고, 잘 알아들은 소리는 내 발음으로 배운다"""
        parts = self.split(text)
        if len(parts) > 1:
            self.queue = parts[1:]
            self.command(parts[0])
        elif not self.local(text):
            if not self.known(text):
                return False
            self.command(text)
        say, score = self.learner.nearest(phrases.canon(text))
        if weather.canon(phrases.bare(text)) not in (None, say):      # '부산 날씨'의 소리를 '오늘 날씨'로 배우지 않는다
            score = 0
        self.learned(say if score >= .9 and len(parts) == 1 else "", heard, sound, True)
        return True

    def learned(self, say, heard, sound, now=False):
        """now: 바로 배운다. 아니면 '아니야'라고 할 시간을 준 뒤 배운다"""
        self.settle()
        if sound is None:
            return
        self.last_run = (say, [h for h in heard if h], sound, time.monotonic() + (0 if now else 15), now)
        if self.ear and self.ear.last_call is not None and self.ear.mine.add(self.ear.last_call):
            self.ear.mine.save()
        if self.ear:
            self.ear.last_call = None
        if say and self.missed and time.time() - self.missed[-1]["at"] < 40 and not self.missed[-1]["said"]:
            self.missed[-1]["maybe"] = say               # 못 알아들은 뒤 바로 다시 말해 성공한 것: 같은 말이었을 가능성이 크다
        if now:
            self.settle(True)

    def settle(self, force=False):
        if self.last_run and (force or time.monotonic() >= self.last_run[3]):
            say, heard, sound, _, direct = self.last_run
            if say:
                self.learner.learn(say, heard, sound, sure=False)
            self.learner.tally(0)
            self.last_run = None

    def join(self, text, wav):
        """앞에서 듣다 만 말에 이어 붙인다"""
        before, sound = self.partial
        self.partial = None
        if wav and sound is not None:
            try:
                sound = np.concatenate([sound, np.zeros(3200, np.float32), C.samples(wav)])
                self.drop(wav)
                wav = Ear.save(sound)
            except (OSError, ValueError, EOFError):
                pass
        return (before + " " + text).strip(), wav

    def wait_more(self, text, wav):
        """문장이 맺어지지 않았으면 답하지 않고 이어서 듣는다"""
        try:
            sound = C.samples(wav) if wav else None
        except (OSError, ValueError, EOFError):
            sound = None
        self.drop(wav)
        self.partial = (text, sound)
        self.scene.set_state("listening", "이어서 말씀해 주세요")
        self.note(text[-120:] + " …", me=True)
        self.waiting = time.monotonic() + 2                    # 여기에 6초를 더 기다린다
        if self.ear:
            self.ear.hold, self.ear.listen_until = True, self.waiting + 6

    def spoken_command(self, text, wav, strict=False, whole=False):
        """들은 말 → 아는 말이면 바로, 아니면 더 정확한 귀로 다시 듣고 가장 가까운 말을 고른다. whole: 키를 눌러 끝까지 들은 말"""
        self.waiting, self.over = 0.0, ""
        text = " ".join(clean(text).split())
        ended = re.search(r"(?:^|\s)(끝|이상|이상이야|여기까지|말 끝났어)$", text) if self.partial else None
        text, over = done_word(text, is_job=self.can_do)
        if over:
            whole, ended = True, ended or not text
            if not text and (self.asking or not self.partial):      # 할 일을 말하지 않고 "Done"만 했다. 되물은 것에 대한 대답으로도 보지 않는다
                self.drop(wav)
                if not strict:
                    self.note("할 일을 먼저 말씀하시고 마지막에 Done이라고 해 주세요.")
                    self.waiting = -1.0
                return
        if self.partial and not self.asking:
            if ended:
                self.drop(wav)
                text, wav, whole = self.partial[0], Ear.save(self.partial[1]) if self.partial[1] is not None else None, True
                self.partial = None
            else:
                text, wav = self.join(text, wav)
        self.over = text if over else ""
        if wav and not whole and not strict and not self.asking and unfinished(text) and not self.can_do(text) and not STOP.fullmatch(text.replace(" ", "")) and not CLOSE.fullmatch(text.replace(" ", "")):
            self.wait_more(text, wav)
            return
        if self.asking and self.reply(text):
            self.drop(wav)
            return
        if self.last_run and NO.fullmatch(plain(text)):
            say, heard, sound, _, _ = self.last_run
            self.last_run = None
            self.learner.wrong(say, heard)
            self.miss(heard, sound, "잘못 알아들었습니다. 다시 한 번 말씀해 주세요.")
            self.drop(wav)
            return
        try:
            sound = C.samples(wav) if wav else None
        except (OSError, ValueError, EOFError):
            sound = None
        sure = not (wav and claudeapp.parse(text) and self.ear and getattr(self.ear, "precise", None) and self.s["precise"])      # Claude 에 보낼 글은 더 정확한 귀로 다시 듣고 보낸다
        if sure and self.run_known(text, [text], None if over else sound):      # 끝말이 섞인 소리로는 내 발음을 배우지 않는다
            self.drop(wav)
        elif wav:
            self.strict = strict
            self.scene.set_state("thinking", "다시 확인하고 있습니다")
            if not self.core.submit(self.core.understand, wav, text, self.ear.precise if self.ear and self.s["precise"] else None):
                self.drop(wav)
        else:
            self.decide([text], None)

    def decide(self, texts, sound, tries=50):
        if self.core.busy.locked() and tries:            # 듣기 작업이 막 끝나는 중
            QTimer.singleShot(30, lambda: self.decide(texts, sound, tries - 1))
            return
        strict, self.strict, names = self.strict, False, self.s["wake_words"]
        over, self.over, out = self.over, "", []
        sound = None if over else sound                  # 끝말이 섞인 소리로는 내 발음을 배우지 않는다
        for t in texts:
            t = " ".join(clean(t).split())
            if over and not t.endswith(over[-2:]):       # 먼저 들은 글에는 없는 끝말이 붙었다
                t = done_word(t, is_job=self.can_do)[0] or over
            rest = match(t, names, heard=self.s["wake_heard"])
            if rest == "" and strict:
                self.called("", None)
                return
            out.append(rest or t)
        texts = [t for t in dict.fromkeys(out) if t]
        for t in texts:
            if self.run_known(t, texts, sound):
                return
        for t in texts:
            fixed = self.fix_head(t)
            if fixed and not strict:
                self.command(fixed)
                self.learned("", texts, sound)
                return
        say, score = self.learner.guess([*texts, *map(phrases.repair, texts)], sound)
        careful = phrases.canon(say) in ("업데이트해 줘", "화면 잠가 줘", "받아쓰기 시작", "타이핑 시작", "다운로드 폴더 정리해 줘", "AI로 정리해 줘")      # 짐작으로는 바로 하지 않는 일
        if careful and score >= SURE:                      # 말 전체가 거의 같으면 되묻지 않는다. '엑셀 업데이트해 줘'는 되묻는다
            careful = self.learner.whole(texts, say) < .88
        far = bool(texts) and self.learner.whole([*texts, *map(phrases.repair, texts)], say) < .6      # 끝만 같고 다른 뜻인 말
        if say and score >= SURE and not careful:
            self.command(say)
            self.learned(say, texts, sound)
        elif say and score >= MAYBE and not strict and not (far and self.s["agent"]):      # 연결된 AI 가 있으면 그쪽에 맡긴다
            self.asking = (say, texts, sound)
            self.scene.set_state("listening", "맞으면 '응', 아니면 '아니'")
            self.say(f"'{say}' 말씀이세요?")
            self.waiting = -1.0
        elif strict:
            self.scene.set_state("idle", "무엇을 도와드릴까요?")
        elif texts and len(plain(texts[0])) >= 4:            # 연결된 AI 가 없다: 못 들은 것이 아니라 할 수 없는 말임을 알린다
            self.command(texts[0])
        else:
            self.miss(texts, sound, "잘 알아듣지 못했습니다. 다시 한 번 말씀해 주세요." if texts else "말소리를 알아듣지 못했습니다.")

    def fix_head(self, text):
        """'일쩡 추가해 줘 내일 …'처럼 앞의 명령만 뭉개진 말을 바로잡는다"""
        words = text.split()
        for head in ("일정 추가해 줘", "할 일 추가해 줘", "메모해 줘", "인계해 줘"):
            for n in range(1, min(5, len(words))):
                if near(" ".join(words[:n]), head) >= .78 and " ".join(words[n:]):
                    return head + " " + " ".join(words[n:])
        return ""

    def reply(self, text):
        """되물은 것에 대한 대답. 다른 말을 하면 새 지시로 본다"""
        (say, heard, sound), self.asking, t = self.asking, None, plain(text)
        if YES.fullmatch(t):
            self.learner.learn(say, heard, sound)
            self.learner.tally(1)
            self.command(say)
            return True
        if NO.fullmatch(t):
            self.learner.wrong(say, heard)
            self.miss(heard, sound, "알겠습니다. 다시 한 번 말씀해 주세요.")
            return True
        return False

    def miss(self, heard, sound, say):
        """못 알아들은 말은 '내 발음 학습'에서 가르칠 수 있게 메모리에만 둔다"""
        self.learner.tally(2)
        self.missed.append({"at": time.time(), "heard": [h for h in heard if h], "sound": sound, "maybe": "", "said": ""})
        self.scene.set_state("listening", "다시 말씀해 주세요")
        self.say(say)
        self.waiting = -1.0

    def on_ear(self, kind, text, wav, target=0):
        if kind == "name":
            self.core.log("name", heard=text, loud=round(self.ear.loudest, 3) if self.ear else 0)
        elif kind == "hearing":                          # 아직 말하는 중: 듣고 있음을 바로 보여 준다
            if not self.core.busy.locked() and not self.confirm:
                self.appear()
                if self.ear.precise:
                    self.ear.precise.warm()
                self.scene.set_state("listening", "듣고 있습니다")
                self.note(text[-120:], me=True)
        elif kind == "typed":
            if text:
                self.writer.add(text, wav, target)
            elif not self.typing:
                self.pill.tell("warn", "말소리가 들리지 않았습니다", 2)
        elif kind == "dictate" and self.free:
            self.free_at = time.monotonic()
            self.writer.add(text, wav, self.free[0], True)
        elif kind == "dictate":
            if self.dictating:
                self.dictating.put((text, wav))
            else:
                self.drop(wav)
        elif kind == "dictate_end":
            self.type_free(False) if self.free else self.dictate(False)
        elif kind == "barge":                            # 말하는 중에 "벤자민, 멈춰"라고 했다
            if self.voice and self.voice.speaking:
                self.local("멈춰")
        elif kind == "called":
            self.partial = None
            self.called(text, wav)
        elif kind == "held":
            self.held(text, wav)
        elif kind == "command":
            if self.waiting:
                self.spoken_command(text, wav)
            elif time.monotonic() < self.follow_until + 6 and self.isVisible() and not self.core.busy.locked() and not self.confirm:
                self.spoken_command(text, wav, strict=True)      # 이름 없이 이어서 말한 것: 확실한 말만 받는다
            else:
                self.drop(wav)
        else:
            self.ear_note = "" if text == "ready" else text
            if self.ear_note and self.ear_note != self.told_note and hasattr(QApplication.instance(), "_tray"):
                QApplication.instance()._tray[0].showMessage("자비스가 듣지 못하고 있습니다", self.ear_note, QSystemTrayIcon.Warning, 8000)
            self.told_note = self.ear_note or self.told_note

    def set_voice(self, name):
        self.s["voice"] = name
        C.save_settings(self.s)
        if self.voice:
            self.voice.name = name
            self.appear()
            self.scene.set_state("done", VOICES[name][1])
            self.say("안녕하세요, 자비스입니다. 이 목소리는 어떠세요?")

    def talk(self):
        if self.recorder.active:
            self.finish_talk()
        elif self.core.busy.locked():
            self.scene.title = "앞 작업을 먼저 마치거나 중지해 주세요"
        elif self.ear and self.ear.engine:
            self.called("", None)                      # 말이 끝나는 때를 스스로 알아챈다
        else:
            self.scene.speaking = False
            if self.voice:
                self.voice.stop()
            try:
                self.recorder.start()
            except OSError as e:
                self.scene.set_state("error", "마이크를 열지 못했습니다")
                self.note(str(e))
            else:
                self.record_since = time.monotonic()
                self.scene.set_state("listening", "듣고 있습니다")
        self.controls()

    def finish_talk(self):
        try:
            path = self.recorder.stop()
        except OSError as e:
            self.scene.set_state("error", "녹음을 저장하지 못했습니다")
            self.note(str(e))
        else:
            self.scene.set_state("thinking", "확인하고 있습니다")
            self.core.submit(self.core.listen, path)

    def answer(self, ok):
        if self.confirm:
            self.core.answer_confirm(self.confirm, ok)

    def say(self, text, full=False):
        """요점은 팝업에 정리해 띄우고, 소리로는 결론부터 짧게 말한다. 한마디 안내는 팝업 없이 구체 아래에만 쓴다"""
        text = text.strip()
        title, report = self.found
        self.found = ("", "")
        if report or len(text) > 44 or len(summary.sentences(text)) > 1:
            self.scene.speak([])
            self.popup.show_answer(text, self.asked, title, report)
        else:
            self.scene.speak(self.wrap(text)[:3])
            self.scene.read = 1e8                      # 글자가 흘러가지 않고 한 번에 보인다
        self.quiet_since = time.monotonic()
        self.spoken, self.told_at = text[:600] if full else summary.speech(text), time.monotonic()
        told, self.early = self.early, ""
        if self.voice and not (told and text.startswith(told)):      # 이미 읽은 결론은 되풀이하지 않는다
            self.voice.say(self.spoken)

    def talking(self):
        """대답하거나 일하는 중인지 (팝업이 스스로 닫히는 시간을 멈춘다)"""
        return bool(self.voice and self.voice.speaking or self.core.busy.locked() or self.waiting or self.holding)

    def show_detail(self, title, text):
        if self.panel is None:
            self.panel = panel.Panel(self)
        if not self.panel.reports or self.panel.reports[0] != (title, text):
            self.panel.report(title, text)
        self.board(1)

    def diagnose(self):
        """실제로 하나씩 해 보고 무엇이 막혔는지 알려 준다"""
        import doctor
        self.core.emit("state", ("acting", "하나씩 확인하고 있습니다"))
        said, body = doctor.examine(self)
        self.core.emit("report", ("자가 진단 결과", body))
        self.core.ok = True
        return said

    def follow_voice(self, now):
        s, v = self.scene, self.voice
        live = bool(v and v.speaking)
        s.voice_level = v.level if live else None
        if self.ear and live:
            self.ear.mute_until, self.ear.own = now + .35, v.saying
        elif self.ear:
            self.ear.own = ""
        if self.waiting == -1.0 and not live:
            self.waiting = now + 10
            if self.ear:
                self.ear.hold = True
                self.ear.listen_until = self.waiting + 6     # 8초 안에 시작한 말은 끝까지 듣는다
        elif self.waiting > 0 and now > self.waiting + 6 and not getattr(self.ear, "hearing", False):
            self.waiting, self.asking = 0.0, None
            s.set_state("idle", "무엇을 도와드릴까요?")
            if self.partial:                               # 더 말하지 않으면 들은 데까지로 처리한다. 뜻이 안 되면 AI 도 답하지 않고 되돌려 준다
                (text, sound), self.partial = self.partial, None
                if text:
                    self.spoken_command(text, Ear.save(sound) if sound is not None else None, whole=True)
        if not s.speaking:
            return
        total = sum(map(len, s.lines))
        if live:
            pass
        elif v or s.read >= total + 6:
            s.speaking, s.read = False, 1e9
            if s.state == "done":
                s.title = "무엇을 도와드릴까요?"
            if self.s["follow"] and self.ear and not self.waiting and not self.asking and not self.queue and self.isVisible():
                self.ear.hold = False
                self.follow_until = now + 7                  # 이름을 다시 부르지 않고 이어서 말할 수 있는 시간
                self.ear.listen_until = now + 7

    # ── 카메라와 손동작 ──
    def set_camera(self, on):
        if on and not self.s["camera_allowed"]:
            self.scene.set_state("error", "이 PC에서는 카메라를 쓰지 않도록 설정했습니다")
            return
        if self.camera:
            self.camera.stop()
            self.camera = None
        self.scene.camera, self.scene.hands, self.scene.armed, self.scene.arming = on, [], False, 0.0
        self.reticle.hide()
        self.marker.hide()
        self.grab = self.aim = None
        if self.finder:
            self.finder.running = False
            self.finder = None
        if on:
            token = object()
            self.cam_token = token
            self.camera = HandCamera(BASE / "models" / "hand_landmarker.task", self.s["camera_index"],
                                     lambda *a: self.events.put(("hand", (token, *a))), lambda m: self.events.put(("camfail", (token, m))))
            self.camera.start()
            if WINDOWS:
                self.finder = IconFinder(QApplication.primaryScreen().devicePixelRatio())
                self.finder.start()
            self.scene.set_state("idle", "손바닥을 카메라에 보여 주세요")
            self.scene.show_lines(["영상은 저장하지 않습니다"])
        else:
            self.scene.set_state("idle", "카메라를 껐습니다")

    def on_hand(self, events, hands, armed):
        s, now = self.scene, time.monotonic()
        s.hands, s.armed, s.arming, self.last_cam = hands, armed, 0.0, now
        for e in events:
            kind = e[0]
            if kind == "arming":
                s.arming = e[1]
            elif kind == "arm":
                s.set_state("done", "손동작 조작을 시작합니다")
                s.show_lines(["검지로 가리키고 기다리기, 또는 두 번 집기: 열기", "집고 움직이기: 이동   주먹: 끝내기"])
                self.last_set = None
            elif kind == "disarm":
                s.set_state("idle", "손동작 조작을 마쳤습니다")
                s.show_lines([])
                self.grab = None
                self.reticle.hide()
                self.marker.hide()
                self.aim = None
            elif kind == "release":
                self.grab = None
            elif now < self.pause_until:
                continue
            elif kind == "point":
                self.pointing = now
            elif kind == "move":
                self.hand_move(e[1], e[2], now)
            elif kind == "zoom":
                self.set_size(self.width() * (1 + (e[1] - 1) * .8) if .5 < e[1] < 2 else self.width())
            elif kind == "grab":
                if self.over_core(QCursor.pos()):
                    self.grab = QCursor.pos() - self.pos()
            elif kind in ("tap", "double"):
                self.hand_click(kind == "double")
        self.reticle.pinch = self.grab is not None
        self.follow_aim(now)

    def hand_move(self, x, y, now):
        cur = QCursor.pos()
        if self.last_set and (cur - self.last_set).manhattanLength() > 30:
            self.pause_until, self.last_set, self.grab = now + 2.0, None, None       # 실제 마우스를 쓰면 손동작이 양보한다
            self.reticle.hide()
            return
        g = QApplication.primaryScreen().geometry()
        target = QPointF(g.x() + x * (g.width() - 1), g.y() + y * (g.height() - 1)).toPoint()
        QCursor.setPos(QApplication.primaryScreen(), target)
        self.last_set = QCursor.pos()
        if self.grab is not None:
            self.move(target - self.grab)
        self.reticle.move(target.x() - 42, target.y() - 42)
        if not self.reticle.isVisible():
            self.reticle.show()

    def follow_aim(self, now):
        """가리키는 대상을 표시하고, 검지로 가리킨 채 머물면 연다"""
        s, pos = self.scene, QCursor.pos()
        aim, i = None, self.hit_at(pos)
        if s.armed and self.last_set and now >= self.pause_until and self.grab is None:
            if i >= 0:
                aim = ("hit", s.page, i)
            elif self.finder and self.finder.found and self.finder.found[1].contains(pos) and not (self.over_core(pos)):
                aim = ("desk", *self.finder.found)
        if aim != self.aim:
            self.aim, self.aim_since, self.aim_done = aim, now, False
        if now - self.pointing > .3:                   # 가리키는 손 모양이 아니면 시간을 세지 않는다
            self.aim_since = now
        dwell = 0.0 if aim is None or self.aim_done or now < self.cool else min(1.0, (now - self.aim_since) / DWELL_SEC)
        self.reticle.dwell = self.marker.dwell = s.dwell = dwell
        if aim and aim[0] == "desk":
            self.marker.point_to(aim[1], aim[2])
        else:
            self.marker.hide()
        if dwell >= 1:
            self.aim_done, self.cool = True, now + 1.5
            self.reticle.flash = 1.0
            self.reticle.dwell = self.marker.dwell = s.dwell = 0.0
            if aim[0] == "hit":
                self.press(i)
            else:
                self.open_desktop(aim[1])

    def open_desktop(self, name):
        if double_click_target():
            mouse_click(2)
            self.scene.celebrate()
            self.scene.set_state("done", "열었습니다")
            self.scene.show_lines([name])
            self.core.log("open", file=name)

    def hand_click(self, double):
        self.reticle.flash = 1.0
        pos = QCursor.pos()
        i = self.hit_at(pos)
        if i >= 0:
            if double or self.scene.hits[i][1] != "open":
                self.press(i)
        elif self.over_core(pos):
            if double:
                self.toggle_files()
        elif self.over_window(pos):
            pass
        elif double_click_target():
            if double:
                self.open_desktop(self.finder.found[0] if self.finder and self.finder.found else "바탕화면")
            else:
                mouse_click(1)
        else:
            self.reticle.blocked = .6

    def local_point(self, pos):
        k = 2 * HALF / self.width()
        d = pos - self.pos()
        return QPointF(d.x() * k - HALF, d.y() * k - HALF)

    def over_core(self, pos):
        p, (cy, k) = self.local_point(pos), self.scene.core_place()
        return self.isVisible() and math.hypot(p.x(), p.y() - cy) < 200 * k

    def over_window(self, pos):
        return self.isVisible() and self.scene.show_files > .5 and QRectF(-372, -132, 744, 446).contains(self.local_point(pos))

    def hit_at(self, pos):
        if self.isVisible() and self.scene.show_files > .5:
            p = self.local_point(pos)
            for i, (r, _, _) in enumerate(self.scene.hits):
                if r.contains(p):
                    return i
        return -1

    def press(self, i):
        _, action, target = self.scene.hits[i]
        if action == "close":
            self.close_files()
        elif action == "open":
            self.open_path(target)
        else:
            self.scene.page += 1 if action == "next" else -1

    def toggle_files(self):
        if self.scene.want_files:
            self.close_files()
        else:
            self.local("파일 보여줘")

    def open_path(self, f):
        try:
            if WINDOWS:
                os.startfile(f)
            self.close_files()
            self.scene.set_state("done", "폴더를 열었습니다" if f.is_dir() else "파일을 열었습니다")
            self.scene.celebrate()
            self.scene.show_lines([f.name])
            self.core.log("open", file=f.name)
        except OSError as e:
            self.scene.set_state("error", "열지 못했습니다")
            self.note(str(e))

    # ── 마우스 ──
    def mousePressEvent(self, e):
        i = self.hit_at(e.globalPosition().toPoint())
        if i >= 0:
            if self.scene.hits[i][1] != "open":
                self.press(i)
            return
        self.drag = e.globalPosition().toPoint() - self.pos()

    def mouseMoveEvent(self, e):
        if self.drag is not None and e.buttons():
            self.move(e.globalPosition().toPoint() - self.drag)

    def mouseReleaseEvent(self, _):
        if self.drag is not None:
            self.keep_place()
        self.drag = None

    def mouseDoubleClickEvent(self, e):
        pos = e.globalPosition().toPoint()
        i = self.hit_at(pos)
        if i >= 0:
            if self.scene.hits[i][1] == "open":
                self.press(i)
        elif self.over_core(pos):
            self.toggle_files()

    def wheelEvent(self, e):
        self.set_size(self.width() * (1.06 if e.angleDelta().y() > 0 else 1 / 1.06))

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_F2:
            self.talk()
        elif e.key() == Qt.Key_Escape:
            if self.scene.want_files:
                self.close_files()
            else:
                self.set_ghost(True)

    # ── 매 프레임 ──
    def tick(self):
        now = time.monotonic()
        dt, self.clock = min(.1, now - self.clock), now
        while not self.events.empty():
            kind, d = self.events.get()
            try:
                self.handle(kind, d)
            except Exception:                              # 한 가지가 잘못돼도 나머지는 계속한다
                guard.note("화면 처리 오류", traceback.format_exc())
                self.scene.set_state("error", "처리하지 못했습니다")
        if self.recorder.active and now - self.record_since > C.MAX_RECORD_SEC:
            self.finish_talk()
        s = self.scene
        self.follow_voice(now)
        self.watch_ear(now)
        if self.free and now - self.free_at > 60 and not self.typing:
            self.type_free(False)
        self.tell_board(now)
        self.next_step()
        self.stay_awake(now)
        if not self.isVisible():
            return
        if s.state in ("thinking", "acting") and now - self.busy_since > 10:
            s.show_lines([f"{int(now - self.busy_since)}초째 하고 있습니다. 멈추려면 '벤자민, 멈춰'"])
        self.draw(now, dt)

    def stay_awake(self, now):
        """듣고, 일하고, 말하는 동안에는 모니터가 꺼지지 않게 한다. 끝나면 바로 Windows 설정대로 돌려놓는다"""
        if self.scene.state not in ("thinking", "acting"):
            self.busy_since = now
        talking = self.talking()
        if talking:
            self.last_talk = now
        on = talking or self.popup.isVisible() and now - self.last_talk < 180      # 팝업을 읽는 동안
        if on != self.awake:
            self.awake = on
            if WINDOWS:
                if on:                                     # 이미 꺼진 모니터는 마우스가 움직여야 켜진다
                    ctypes.windll.user32.mouse_event(1, 0, 1, 0, 0)
                    ctypes.windll.user32.mouse_event(1, 0, -1, 0, 0)
                ctypes.windll.kernel32.SetThreadExecutionState(0x3)                 # 꺼지기까지의 시간을 처음부터 다시 센다
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000000 | (0x3 if on else 0))

    def handle(self, kind, d):
        if kind == "hold":
            self.hold_key(d)
        elif kind == "type":
            self.type_key(d)
        elif kind == "writer":
            self.on_writer(*d)
        elif kind == "hand":
            if self.camera and d[0] is self.cam_token:
                self.on_hand(*d[1:])
        elif kind == "ear":
            if self.ear and d[0] is self.ear_token:
                self.on_ear(*d[1:])
            else:
                self.drop(d[3])
        elif kind == "board":
            self.on_board(*d)
        elif kind == "camfail":
            if self.camera and d[0] is self.cam_token:
                self.set_camera(False)
                self.scene.set_state("error", "카메라를 쓸 수 없습니다")
                self.note(d[1])
        else:
            self.on_core(kind, d)

    def listen_more(self):
        self.waiting = time.monotonic() + 8
        if self.ear:
            self.ear.hold, self.ear.listen_until = True, self.waiting + 6
        text = self.partial and self.partial[0]
        QTimer.singleShot(14500, lambda: self.partial and self.partial[0] == text and setattr(self, "partial", None))

    def draw(self, now, dt):
        s = self.scene
        s.step(dt)
        pos = QCursor.pos()
        s.hot = self.hit_at(pos)
        near = self.over_core(pos) or (self.geometry().contains(pos) and s.want_files)
        # 통과 모드에서 마우스가 다가오면 옅어져 뒤의 파일이 보인다 (손동작·승인·파일 목록 중에는 유지)
        hide = self.ghost and near and not s.armed and not self.confirm and not s.want_files
        self.fade += ((.14 if hide else 1.0) - self.fade) * min(1, dt * 9)
        self.idle(now)
        r = self.reticle
        r.flash, r.blocked = max(0, r.flash - dt * 3), max(0, r.blocked - dt)
        if r.isVisible():
            r.update()
        if self.marker.isVisible():
            self.marker.update()
        if self.isVisible():
            self.update()

    # ── 책상 위 보드 ──
    def set_link(self, on):
        if on and not self.link:
            self.link = board.Link(lambda action, ask: self.events.put(("board", (action, ask))))
            self.link.start()
        elif not on and self.link:
            self.link.stop()
            self.link = None

    def tell_board(self, now):
        """지금 상태와 방금 답을 보드에 보인다. 바뀐 것만 나간다"""
        if not self.link or not self.link.linked or now - self.link_at < .15:
            return
        self.link_at, s = now, self.scene
        if self.confirm:
            t = " ".join(self.ask_text.split())
            self.link.show("confirm", s.title, t if len(t) < 90 else t[:70] + "… (전체 내용은 PC 화면에 있습니다)", self.confirm)
        elif s.state in ("thinking", "acting", "listening"):
            self.link.show(s.state, s.title, " ".join(s.lines))
        elif self.voice and self.voice.speaking:
            self.link.show("speaking", "", self.spoken)
        elif self.spoken and now - self.told_at < max(20, self.s["popup_sec"]):      # 화면에서 사라진 뒤에도 잠시 남긴다
            self.link.show("error" if s.state == "error" else "done", s.title if s.state != "idle" else "", self.spoken)
        elif s.state == "idle":
            self.link.show("idle", "")
        else:
            self.link.show(s.state, s.title, " ".join(s.lines))

    def on_board(self, action, ask):
        """보드의 단추. 승인은 보드에 보인 그 요청이 아직 기다리고 있을 때만 통한다"""
        if action in ("yes", "no"):
            if self.confirm and ask == str(self.confirm):
                self.answer(action == "yes")
        elif action == "stop":
            if self.scene.state in ("thinking", "acting") and not self.confirm:
                self.core.stop()
            elif self.voice:
                self.voice.stop()
        elif not self.confirm and not self.core.busy.locked():
            self.hotkey(3)

    def on_core(self, kind, d):
        s = self.scene
        if kind == "state":
            s.set_state(*d)
            if d[0] == "error" and self.queue and isinstance(self.queue[0], Step):      # 앞의 일이 안 되었으면 이어지는 일은 엉뚱한 곳에 하게 된다
                self.queue = []
        elif kind == "heard":
            self.note(d, me=True)
        elif kind == "report":
            if self.panel is None:
                self.panel = panel.Panel(self)
            self.found = tuple(d)
            self.panel.report(*d)
        elif kind == "early":                            # 첫 문장을 먼저 말한다. 나머지는 다 나오면 팝업에 정리한다
            self.early, self.quiet_since = d, time.monotonic()
            self.note(d)
            if self.voice:
                self.voice.say(summary.speech(d))
        elif kind == "answer":
            self.quiet_since = time.monotonic()
            self.close_files()
            if self.panel and self.panel.isVisible():
                self.panel.told(d)
            self.say(d)
            if self.core.ok:
                s.celebrate()
        elif kind == "copy":
            QApplication.clipboard().setText(d)
        elif kind == "did":                              # PC 조작은 말없이 글로만 알린다. 음악이나 회의를 방해하지 않게
            self.quiet_since = time.monotonic()
            s.set_state("done", "했습니다")
            self.note(d)
        elif kind == "steps":
            self.queue = [Step(x) for x in d]
            s.set_state("done", "차례대로 하겠습니다")
        elif kind == "more":                             # AI 가 보기에 말이 덜 끝났다
            self.partial = (d, None)
            s.set_state("listening", "이어서 말씀해 주세요")
            self.note(d[-120:] + " …", me=True)
            QTimer.singleShot(60, self.listen_more)
        elif kind == "sites":
            if self.panel:
                self.panel.sites[d].setText(self.s["sites"][d])
        elif kind == "understood":
            QTimer.singleShot(30, lambda: self.decide(*d))
        elif kind == "dictated":
            self.panel.rep.appendPlainText(d)
        elif kind == "alert":
            self.alerts.append(d)
        elif kind == "claude":                           # Claude 창에 시킨 일: 다른 일을 하는 중이면 끝난 뒤에 알린다
            if d[0] == "answer":
                self.claude_said.append(d[1:])
            else:
                self.alerts.append(d[2])
            self.remind()
        elif kind == "brief":
            if self.voice:
                self.voice.say(d)
        elif kind == "confirm":
            self.confirm, name, detail = d
            self.ask_text = detail
            s.set_state("confirm", f"{name} 할까요?")
            self.close_files()
            s.set_state("confirm", f"{name} 할까요?")
            self.note(detail)
            if self.voice:
                self.voice.say(f"{name} 할까요? 승인 버튼을 눌러 주세요.")
            self.appear()
            self.set_ghost(False)
        elif kind == "confirm_closed":
            self.confirm = None
        self.controls()

    def paintEvent(self, _):
        t = time.perf_counter()
        p = QPainter(self)
        self.scene.paint(p, self.width(), self.s["opacity"] * self.fade * (1 - self.leaving))
        p.end()
        self.paint_ms += ((time.perf_counter() - t) * 1000 - self.paint_ms) * .1
        want = int(max(33, min(100, self.paint_ms * 3)))          # 느린 PC 에서는 그림을 덜 그려 듣기와 말하기에 양보한다
        if abs(want - self.timer.interval()) > 6 and self.isVisible():
            self.timer.setInterval(want)

    def shutdown(self):
        self.popup.close_now()
        self.pill.close_now()
        self.set_link(False)
        self.core.stop()
        if self.ear:
            self.ear.running = False
        if self.voice:
            self.voice.stop()
        if self.recorder.active:
            try:
                Path(self.recorder.stop()).unlink(missing_ok=True)
            except OSError:
                pass
        if self.finder:
            self.finder.running = False
        if self.camera:
            self.camera.stop()
            self.camera.join(3)


def autostart(on=None):
    """Windows 로그인 때 숨은 채로 시작하는 설정. 값을 주면 바꾸고, 현재 상태를 돌려준다"""
    if not WINDOWS:
        return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run", 0, winreg.KEY_ALL_ACCESS) as k:
        if on:
            winreg.SetValueEx(k, "JarvisHolo", 0, winreg.REG_SZ, f'"{BASE / ".venv" / "Scripts" / "pythonw.exe"}" "{BASE / "jarvis.pyw"}"')
        try:
            if on is False:
                winreg.DeleteValue(k, "JarvisHolo")
            return bool(winreg.QueryValueEx(k, "JarvisHolo")[0])
        except FileNotFoundError:
            return False


def only_one(show, wait=0):
    """이미 실행 중이면 그 자비스를 부르고 끝낸다. wait: 업데이트 뒤 다시 켤 때, 앞의 자비스가 닫히기를 기다리는 초"""
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    end = time.monotonic() + wait
    while time.monotonic() < end:
        old = QLocalSocket()
        old.connectToServer("jarvis-holo")
        if not old.waitForConnected(400):
            break
        old.abort()
        time.sleep(.5)
    s = QLocalSocket()
    s.connectToServer("jarvis-holo")
    if s.waitForConnected(400):
        s.write(b"show")
        s.waitForBytesWritten(400)
        return None
    QLocalServer.removeServer("jarvis-holo")
    server = QLocalServer()
    server.listen("jarvis-holo")
    server.newConnection.connect(lambda: (server.nextPendingConnection().deleteLater(), show()))
    return server


def tray(app, w):
    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing)
    for r, width in ((26, 5), (12, 8)):
        p.setPen(QPen(QColor(*SILVER), width))
        p.drawEllipse(QPointF(32, 32), r, r)
    p.end()
    icon = QSystemTrayIcon(QIcon(pix), app)
    icon.setToolTip("자비스")
    menu = QMenu()
    menu.addAction("말로 지시하기 (Ctrl+Alt+Space)", lambda: w.hotkey(3))
    ghost = menu.addAction("조작 모드 (Ctrl+Alt+J)", lambda: w.hotkey(1))
    ghost.setCheckable(True)
    show = menu.addAction("보이기 (Ctrl+Alt+H)", lambda: w.hotkey(2))
    show.setCheckable(True)
    menu.addSeparator()
    menu.addAction("바탕화면 파일 창", lambda: (w.show(), w.local("파일 보여줘")))
    cam = menu.addAction("카메라 손동작", lambda: w.set_camera(not w.scene.camera))
    cam.setCheckable(True)
    cam.setEnabled(w.s["camera_allowed"])
    menu.addAction("자비스 대시보드", lambda: w.board(0))
    menu.addAction("마이크 점검 · 내 목소리 등록", w.open_mic)
    ear = menu.addAction("늘 이름을 듣기 (끄면 단축키 때만)", lambda: w.set_ear(not w.s["wake"]))
    ear.setCheckable(True)
    boot = menu.addAction("Windows 시작 때 대기", lambda: autostart(not autostart()))
    boot.setCheckable(True)
    boot.setEnabled(WINDOWS)
    who = menu.addMenu("AI 연결")
    minds = {}
    for key, label in ({**C.brain.MODES, **{k: n + "만" for k, n in C.brain.NAMES.items()}, "": "사용 안 함"}).items():
        minds[key] = who.addAction(label, lambda k=key: (w.s.__setitem__("agent", k), C.save_settings(w.s)))
        minds[key].setCheckable(True)
    menu.addAction("자가 진단 (안 될 때)", lambda: (w.appear(), w.command("진단해 줘")))
    menu.addAction("방금 답 다시 보기", lambda: w.command("답 다시 보여 줘"))
    menu.addAction("설치 대시보드 열기", lambda: __import__("subprocess").Popen([sys.executable, str(BASE / "setup.pyw")], cwd=BASE))
    menu.addAction("업무 현황판 열기", lambda: w.core.share("open") if w.core.shared() else w.say("현황판이 아직 연결되지 않았습니다. 설치 대시보드에서 연결해 주세요."))
    app._share = QTimer()                                  # 다른 PC의 기록을 5분마다 받는다
    app._share.timeout.connect(lambda: w.core.shared() and w.core.share("sync"))
    app._share.start(300_000)
    app._new = QTimer()
    app._new.timeout.connect(lambda: (app._new.setInterval(4 * 3600_000), w.new_version()))
    app._new.start(90_000)
    heard = menu.addMenu("최근에 들은 말")                  # 불러도 대답이 없을 때 까닭을 본다

    def fill():
        heard.clear()
        for t, text, ok in reversed(w.ear.recent if w.ear else ()):
            heard.addAction(f"{'✓' if ok else '–'} {t}  {text[:40]}").setEnabled(False)
        if heard.isEmpty():
            heard.addAction("아직 들은 말이 없습니다").setEnabled(False)
    heard.aboutToShow.connect(fill)
    talk = menu.addMenu("목소리")
    picks = {}
    for name, (_, label, _) in VOICES.items():
        picks[name] = talk.addAction(label, lambda n=name: w.set_voice(n))
        picks[name].setCheckable(True)
    talk.setEnabled(w.voice is not None)
    sub = menu.addMenu("투명도")
    for v in (1.0, .9, .7, .5):
        sub.addAction(f"{v:.0%}", lambda v=v: w.s.__setitem__("opacity", v))
    menu.addSeparator()
    menu.addAction("숨기고 대기", w.sleep)
    menu.addAction("완전히 종료", app.quit)
    menu.aboutToShow.connect(lambda: (ghost.setChecked(not w.ghost), show.setChecked(w.isVisible()), cam.setChecked(w.scene.camera),
                                      ear.setChecked(w.s["wake"]), boot.setChecked(autostart()), [a.setChecked(n == w.s["voice"]) for n, a in picks.items()],
                                      [a.setChecked(n == w.s["agent"]) for n, a in minds.items()],
                                      icon.setToolTip("자비스 · " + (w.ear_note or ("부르면 나타납니다" if w.ear and w.s["wake"] else "Ctrl+Alt+Space 로 말하기")))))
    icon.setContextMenu(menu)
    icon.activated.connect(lambda r: w.board(0) if r == QSystemTrayIcon.Trigger else None)
    icon.show()
    app._tray = (icon, menu)


def main():
    guard.listen()
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    box = []
    server = only_one(lambda: box and box[0].appear(), 40 if "--wait" in sys.argv else 0)      # 다시 실행하면 이미 떠 있는 자비스를 보여 준다
    if server is None:
        return 0
    sys.addaudithook(C.only_local)
    try:
        w = Hologram(C.load_settings(), C.load_tools())
    except (ValueError, KeyError, OSError) as e:
        QMessageBox.critical(None, "자비스", f"설정 파일을 확인해 주세요.\n\n{e}")
        return 1
    keys = Hotkeys(w.hotkey)
    app.installNativeEventFilter(keys)
    if holdkey.WINDOWS:
        w.hold = holdkey.HoldKey(lambda what: w.events.put(("hold", what)), w.s["talk_key"])
        w.hold.start()
        w.hold_type = holdkey.HoldKey(lambda what: w.events.put(("type", what)), w.s["type_key"])
        w.hold_type.start()
    w.set_link(w.s["board"])                               # 시험에서는 켜지 않도록 여기서 시작한다
    tray(app, w)
    app.aboutToQuit.connect(w.shutdown)
    box.append(w)
    if "--board" in sys.argv or "--mic" in sys.argv or "--learn" in sys.argv:
        QTimer.singleShot(800, lambda: w.board(2 if "--mic" in sys.argv else 6 if "--learn" in sys.argv else 0))
    if "--updated" in sys.argv and not guard.revived():
        w.appear()
        w.scene.set_state("done", "업데이트했습니다")
        QTimer.singleShot(1500, lambda: w.say(f"업데이트를 마쳤습니다. 지금 버전은 {(BASE / 'VERSION').read_text().strip()}입니다."))
    elif "--show" in sys.argv and not guard.revived():
        w.appear()
    else:
        w.timer.setInterval(120)
        if guard.revived():
            app._tray[0].showMessage("자비스를 다시 켰습니다", "갑자기 꺼져서 다시 시작했습니다. '벤자민, 진단해 줘'라고 하시면 기록을 보여 드립니다.", QSystemTrayIcon.Warning, 8000)
        else:
            app._tray[0].showMessage("자비스가 기다리고 있습니다", f"'{w.s['wake_words'][0]}'이라고 부르세요. 단축키는 Ctrl+Alt+Space 입니다.", QSystemTrayIcon.Information, 5000)
    if keys.failed:
        w.scene.lines = ["단축키를 다른 프로그램이 쓰고 있어 작업 표시줄 아이콘으로 조작합니다"]
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
