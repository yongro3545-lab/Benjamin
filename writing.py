# -*- coding: utf-8 -*-
"""커서가 있는 칸에 글을 넣어도 되는지 본다. 비밀번호 칸, 글 칸이 아닌 곳, 무슨 칸인지 모르는 곳에는 넣지 않는다.

말로 타이핑하기는 1.9.1에서 뺐다(되살리려면 커밋 6deba88)."""
import ctypes
import sys
import threading
from ctypes import wintypes

WINDOWS = sys.platform == "win32"
PASSWORD, NO_BOX = "비밀번호 칸에는 입력하지 않습니다", "글을 넣을 칸이 아닙니다"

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
    u.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    return u


def front():
    """지금 쓰고 있는 창 번호"""
    return _user32().GetForegroundWindow() or 0 if WINDOWS else 0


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
