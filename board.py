# -*- coding: utf-8 -*-
"""책상 위 작은 보드(ESP32-S3 1.64인치 터치)와의 연결. USB 직렬만 쓰고 네트워크는 쓰지 않는다.

보드가 없거나 회사 정책이 USB 를 막은 PC 에서는 가끔 찾아보기만 하고 아무 일도 하지 않는다. 막힌 것을 우회하지 않는다.
보드에서 오는 것은 정해진 네 가지 단추뿐이다. 글이나 명령은 받지 않는다."""
import ctypes
import json
import re
import sys
import threading
import time

WINDOWS = sys.platform == "win32"
DEVICE = "benjamin-board"
USB = r"SYSTEM\CurrentControlSet\Enum\USB\VID_303A&PID_1001&MI_00"      # ESP32-S3 에 들어 있는 USB
ACTIONS = ("yes", "no", "stop", "talk")
DAYS = "월화수목금토일"
ODD = re.compile(r"[^\n\x20-\x7e가-힣…·–—‘’“”℃±×→°]")                     # 보드 글꼴에 없는 글자


def ports():
    """지금 꽂혀 있는 ESP32-S3 의 COM 이름"""
    if not WINDOWS:
        return []
    import winreg
    live, found = set(), []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM") as k:
            for i in range(winreg.QueryInfoKey(k)[1]):
                live.add(winreg.EnumValue(k, i)[1])
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, USB) as k:
            for i in range(winreg.QueryInfoKey(k)[0]):
                try:
                    with winreg.OpenKey(k, winreg.EnumKey(k, i) + r"\Device Parameters") as p:
                        name = winreg.QueryValueEx(p, "PortName")[0]
                except OSError:
                    continue
                if name in live:
                    found.append(name)
    except OSError:                                        # 꽂은 적이 없거나 읽을 수 없다
        pass
    return found


class Port:
    """Windows 직렬 포트. 읽기는 기다리지 않고, 쓰기는 0.5초 안에 끝나지 않으면 오류로 본다"""

    def __init__(self, name):
        from ctypes import wintypes as t

        class DCB(ctypes.Structure):
            _fields_ = [("size", t.DWORD), ("baud", t.DWORD), ("flags", t.DWORD), ("r1", t.WORD), ("xon", t.WORD), ("xoff", t.WORD),
                        ("bits", ctypes.c_ubyte), ("parity", ctypes.c_ubyte), ("stop", ctypes.c_ubyte), ("chars", ctypes.c_char * 5), ("r2", t.WORD)]
        k = self.k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = t.HANDLE
        k.CreateFileW.argtypes = [t.LPCWSTR, t.DWORD, t.DWORD, ctypes.c_void_p, t.DWORD, t.DWORD, t.HANDLE]
        for f in (k.ReadFile, k.WriteFile):
            f.argtypes = [t.HANDLE, ctypes.c_void_p, t.DWORD, ctypes.POINTER(t.DWORD), ctypes.c_void_p]
        k.CloseHandle.argtypes = [t.HANDLE]
        k.GetCommState.argtypes = k.SetCommState.argtypes = [t.HANDLE, ctypes.POINTER(DCB)]
        k.SetCommTimeouts.argtypes = [t.HANDLE, ctypes.POINTER(t.DWORD * 5)]
        self.h = k.CreateFileW("\\\\.\\" + name, 0xC0000000, 0, None, 3, 0, None)
        if self.h in (None, ctypes.c_void_p(-1).value):
            self.h = None
            raise ctypes.WinError(ctypes.get_last_error())
        d = DCB(size=ctypes.sizeof(DCB))
        try:
            self.check(k.GetCommState(self.h, ctypes.byref(d)))
            d.baud, d.bits, d.parity, d.stop, d.flags = 115200, 8, 0, 0, 1      # DTR·RTS 를 쓰지 않아야 보드가 다시 켜지지 않는다
            self.check(k.SetCommState(self.h, ctypes.byref(d)))
            self.check(k.SetCommTimeouts(self.h, ctypes.byref((t.DWORD * 5)(0xFFFFFFFF, 0, 0, 0, 500))))
        except OSError:
            self.close()
            raise

    @staticmethod
    def check(ok):
        if not ok:
            raise ctypes.WinError(ctypes.get_last_error())

    def read(self):
        buf, n = ctypes.create_string_buffer(1024), ctypes.c_ulong()
        self.check(self.k.ReadFile(self.h, buf, 1024, ctypes.byref(n), None))
        return buf.raw[:n.value]

    def write(self, data):
        n = ctypes.c_ulong()
        self.check(self.k.WriteFile(self.h, data, len(data), ctypes.byref(n), None))
        if n.value != len(data):
            raise OSError("보드가 받지 않습니다")

    def close(self):
        if self.h is not None:
            self.k.CloseHandle(self.h)
            self.h = None


def plain(text, most):
    """보드 글꼴에 있는 글자만 남기고 길이를 줄인다. 줄였으면 … 을 붙인다"""
    text = re.sub(r"[ \t]+", " ", ODD.sub("", str(text))).strip()
    return text if len(text) <= most else text[:most - 1] + "…"


class Link(threading.Thread):
    """보드를 찾아 잇고, 끊기면 다시 찾는다. 무슨 일이 있어도 자비스의 다른 부분을 멈추게 하지 않는다"""

    def __init__(self, press, find=ports, port=Port, clock=time.monotonic, rest=time.sleep):
        super().__init__(daemon=True, name="board")
        self.press, self.find, self.port, self.clock, self.rest = press, find, port, clock, rest
        self.running, self.linked, self.version, self.trouble = True, False, "", ""
        self.want, self.avoid = None, {}                   # avoid: {포트: 이때까지 열지 않는다}

    def show(self, status, title, text="", ask=""):
        """화면 쪽에서 부른다. 마지막 것만 보낸다"""
        self.want = {"t": "show", "status": status, "title": plain(title, 40), "text": plain(text, 200), "id": str(ask or "")}

    def stop(self):
        self.running = False

    def run(self):
        while self.running:
            try:
                names = self.find()
                self.avoid = {n: t for n, t in self.avoid.items() if n in names}      # 뺐다 다시 꽂으면 바로 다시 본다
                for name in names:
                    if self.running and self.clock() >= self.avoid.get(name, 0):
                        self.talk(name)
            except Exception as e:                         # 뽑혔거나, 다른 프로그램이 쓰고 있거나, 정책이 막았다
                self.trouble = str(e)[:120]
            self.linked = False
            for _ in range(20):
                if not self.running:
                    return
                self.rest(.2)

    def talk(self, name):
        try:
            p = self.port(name)
        except OSError as e:
            self.avoid[name], self.trouble = self.clock() + 15, str(e)[:120]
            return
        try:
            self.serve(p, name)
        finally:
            self.linked = False
            p.close()

    def serve(self, p, name):
        opened = heard = self.clock()
        buf, sent, pinged = b"", None, -99.0
        send = lambda m: p.write((json.dumps(m, ensure_ascii=False) + "\n").encode())
        while self.running:
            now = self.clock()
            data = p.read()
            if data:
                buf = (buf + data)[-4096:]
                *lines, buf = buf.split(b"\n")
                for line in lines:
                    m = self.parse(line)
                    kind = m.get("t")
                    if kind == "hello" and m.get("device") == DEVICE:
                        self.linked, self.version, self.trouble, heard = True, str(m.get("fw", ""))[:12], "", now
                        sent, pinged = None, -99.0         # 보드가 다시 켜졌으니 처음부터 보낸다
                    elif self.linked and kind == "pong":
                        heard = now
                    elif self.linked and kind == "press" and m.get("action") in ACTIONS:
                        heard = now
                        self.press(m["action"], str(m.get("id", ""))[:24])
            if not self.linked:
                if now - opened > 12:                      # 벤자민 보드가 아니다. 다른 일에 쓰는 보드를 붙잡지 않는다
                    self.avoid[name], self.trouble = now + 300, "벤자민 프로그램이 들어 있지 않은 보드입니다"
                    return
            else:
                if now - heard > 12:
                    raise OSError("보드가 대답하지 않습니다")
                if now - pinged > 3:
                    pinged, d = now, time.localtime()
                    send({"t": "ping", "clock": f"{d.tm_hour:02}:{d.tm_min:02}", "date": f"{d.tm_mon}월 {d.tm_mday}일 {DAYS[d.tm_wday]}요일"})
                want = self.want
                if want is not None and want != sent:
                    send(want)
                    sent = want
            self.rest(.04)

    @staticmethod
    def parse(line):
        try:
            m = json.loads(line)
        except ValueError:                                 # 보드가 켜지며 내보내는 글
            return {}
        return m if isinstance(m, dict) else {}
