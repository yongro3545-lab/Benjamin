# -*- coding: utf-8 -*-
"""말한 글을 커서가 있는 글 칸에 그대로 적는다 (Wispr Flow 처럼). 적기만 하고 보내지 않는다.

받아쓰기 키를 누르고 한 말은 모두 글이다. 지시로 실행하지 않는다. 소리와 글은 이 PC 밖으로 나가지 않고 기록에도 남기지 않는다.
비밀번호 칸, 글 칸이 아닌 곳, 말하는 동안 바뀐 창에는 적지 않는다."""
import ctypes
import os
import queue
import re
import sys
import threading
from ctypes import wintypes

import pcdo
from wake import TYPING_END, plain_text, unfinished

WINDOWS = sys.platform == "win32"
START = re.compile(r"(?:(?:지금부터|여기에?|여기다|커서에|내말|말하는대로|말하는거|그대로)(?:를|을)?)*(?:(?:타이핑|입력|타자)(?:모드)?(?:를|을)?(?:시작|켜)(?:해)?|(?:여기에?|여기다|커서에|말하는대로)(?:좀)?(?:받아적어|받아써|받아쓰기해?|입력해|타이핑해|적어))(?:줘|주세요)?")
AGAIN = re.compile(r"(?:방금|아까|마지막)?(?:한|말한|적은|받아쓴)?(?:거|것|말|글)?(?:을|를)?(?:한번)?다시(?:한번)?(?:입력|타이핑|적어|써)(?:해)?(?:줘|주세요)?")
PASSWORD, NO_BOX = "비밀번호 칸에는 입력하지 않습니다", "글을 넣을 칸이 아닙니다"
KEPT = "칸을 누르고 '벤자민, 다시 입력해 줘'"


def starts(text):
    return bool(START.fullmatch(plain_text(text)))


def again(text):
    return bool(AGAIN.fullmatch(plain_text(text)))


def pause(word):
    """말하다 쉬었을 뿐인데 마침표가 찍힌 곳: "만들었고." 은 쉼표로, "보고서를." 은 없앤다"""
    if re.search(r"(?:[가-힣]니까|보고|광고|창고|재고|사고|최고)$", word) and not re.search(r"(?:하|으|이|되|보|가|오|주)니까$", word):
        return "."
    if re.search(r"(?:하며|으며|이며|고|지만|는데|은데|면서|려고|때문에|니까|어서|아서|으면|하면)$", word):
        return ","
    return "" if unfinished(word) or re.search(r"[가-힣](?:적|이)$", word) else "."


def tidy(text):
    """군소리를 빼고 한 줄로 만든다. 줄바꿈은 대화창에서 보내기가 되므로 남기지 않는다"""
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())
    out = re.sub(r"(?<!\S)(?:음+|어+|으+음*|흠+)(?:\s*[,.…~]+\s*|\s+)(?=\S)", "", text)      # "음, 어, 내일은" → "내일은"
    out = re.sub(r"(\S*[가-힣])\.(?=\s\S)", lambda m: m[1] + pause(m[1]), out)
    return out.strip() or text


# 화면 읽기 기능(UI Automation)의 종류 번호. 글을 넣을 수 없는 것: 단추, 체크, 링크, 그림, 목록 항목, 메뉴, 진행 막대, 라디오, 스크롤, 슬라이더, 탭, 나무, 창 제목 …
NOT_TEXT = {50000, 50002, 50005, 50006, 50007, 50008, 50009, 50010, 50011, 50012, 50013, 50014, 50015, 50017, 50018, 50019, 50021, 50022, 50023, 50024, 50027, 50031, 50037, 50038}


def refuse(kind, secret, readonly):
    """적으면 안 되는 까닭. 적어도 되면 빈 글"""
    if secret:
        return PASSWORD
    return NO_BOX if kind in NOT_TEXT or readonly else ""


# ── Windows ──
def _user32():
    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = wintypes.HWND
    u.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    return u


def front():
    """지금 쓰고 있는 창 번호"""
    return _user32().GetForegroundWindow() or 0 if WINDOWS else 0


def mine(h):
    """벤자민의 창인지"""
    pid = wintypes.DWORD()
    _user32().GetWindowThreadProcessId(h, ctypes.byref(pid))
    return pid.value == os.getpid()


_uia = threading.local()


def box():
    """커서가 있는 칸: (종류 번호, 비밀번호 칸인지, 읽기만 되는지)"""
    import comtypes
    import comtypes.client
    if not getattr(_uia, "it", None):
        comtypes.CoInitialize()
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as U
        it = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation2)
        it.ConnectionTimeout = it.TransactionTimeout = 2000      # 멎은 프로그램 때문에 함께 멎지 않는다
        _uia.it, _uia.U = it, U
    U, e = _uia.U, _uia.it.GetFocusedElement()
    readonly = False
    if p := e.GetCurrentPattern(U.UIA_ValuePatternId):
        readonly = bool(p.QueryInterface(U.IUIAutomationValuePattern).CurrentIsReadOnly)
    readonly = readonly or "readonly=true" in (e.CurrentAriaProperties or "")      # 브라우저가 알려 주는, 글을 넣을 수 없는 곳
    return e.CurrentControlType, bool(e.CurrentIsPassword), readonly


def check():
    """지금 커서가 있는 곳에 적으면 안 되는 까닭. 적어도 되면 빈 글"""
    h = front()
    name = ctypes.create_unicode_buffer(100)
    _user32().GetClassNameW(h, name, 100)
    if not h or name.value in ("Shell_TrayWnd", "Progman", "WorkerW"):
        return NO_BOX
    try:
        return refuse(*box())
    except Exception:                                  # 무슨 칸인지 모르면 비밀번호 칸일 수도 있으므로 적지 않는다
        _uia.it = None
        return "어떤 칸인지 확인하지 못했습니다"


def put(text, target):
    """target 창의 커서 자리에 적는다. 못 적었으면 그 까닭, 벤자민 자신의 창이면 "mine" """
    if not WINDOWS:
        return "Windows 에서만 할 수 있습니다"
    pcdo.let_go()
    if front() != target:
        return "말하는 동안 창이 바뀌었습니다"
    if mine(target):
        return "mine"
    if why := check():
        return why
    if not pcdo.write(text, lambda: front() == target):
        return "끝까지 입력하지 못했습니다" if front() == target else "입력하는 동안 창이 바뀌었습니다"
    return ""


class Writer(threading.Thread):
    """받아쓴 소리를 차례대로 글로 바꿔 적는다. tell(종류, 글): "wrote" 적음, "kept" 못 적음(까닭), "mine" 벤자민 창, "end" 끝말"""

    def __init__(self, hear, tell, write=put):
        super().__init__(daemon=True)
        self.hear, self.tell, self.write, self.box = hear, tell, write, queue.Queue()
        self.last = ""                                 # 방금 받아쓴 글. 메모리에만 둔다

    def add(self, rough, wav, target, free=False):
        """free: 키를 누르지 않고 이어서 받아쓰는 중. 끝말을 알아듣는다"""
        self.box.put((rough, wav, target, free))

    def run(self):
        while (job := self.box.get()) is not None:
            try:
                self.one(*job)
            except Exception as e:
                self.tell("kept", f"받아쓰다가 오류가 났습니다 ({type(e).__name__})")

    def one(self, rough, wav, target, free):
        text = tidy((self.hear(wav) if wav else "") or rough)
        if not text:
            self.tell("kept", "말소리가 들리지 않았습니다")
        elif free and TYPING_END.fullmatch(plain_text(text)):
            self.tell("end", "")
        else:
            self.last = text
            out = text + " " if free or text[-1] in ".?!" else text      # 이어 말하면 다음 문장이 붙지 않게
            why = self.write(out, target)
            self.tell(*(("mine", out) if why == "mine" else ("kept", why) if why else ("wrote", text)))
