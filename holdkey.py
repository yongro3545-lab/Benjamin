# -*- coding: utf-8 -*-
"""키를 누르고 있는 동안만 듣기. 정한 키가 눌려 있는지만 확인하고, 어떤 글자를 쳤는지는 보거나 남기지 않는다."""
import ctypes
import sys
import threading
import time

WINDOWS = sys.platform == "win32"
CHOICES = {"ctrl+alt": ("Ctrl + Alt", (0x11, 0x12)), "rctrl": ("오른쪽 Ctrl", (0xA3,)), "f9": ("F9", (0x78,)), "alt+win": ("Alt + Windows", (0x12, 0x5B)), "ctrl+win": ("Ctrl + Windows (Wispr Flow 를 쓰지 않을 때)", (0x11, 0x5B)), "": ("쓰지 않음", ())}
MODS = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}


class HoldKey(threading.Thread):
    """act("down") 누르기 시작, act("up") 뗌, act("cancel") 다른 키와 함께 눌러 다른 단축키였음"""

    def __init__(self, act, choice="ctrl+alt", down=None, wait=.25, mask=None):
        super().__init__(daemon=True)
        self.act, self.choice, self.wait, self.running = act, choice, wait, True
        self.down = down or (lambda k: bool(ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000))
        self.mask = mask or (lambda: [ctypes.windll.user32.keybd_event(0xE8, 0, up, 0) for up in (0, 2)])
        self.since, self.on, self.spoiled = 0.0, False, False

    def step(self, now):
        keys = CHOICES.get(self.choice, CHOICES[""])[1]
        held = bool(keys) and all(map(self.down, keys))
        if not held:
            if self.on:
                self.act("up")
            self.since, self.on, self.spoiled = 0.0, False, False
            return
        self.since = self.since or now
        if self.spoiled:
            return
        other = {0x10, 0x11, 0x12, 0x5B, 0x5C} - set(keys) if len(keys) > 1 else set()
        if any(self.down(k) for k in range(0x08, 0xDF) if k not in keys and (k not in MODS or k in other) and k not in (0x15, 0x19)):
            self.spoiled = True                        # Ctrl+Alt+Space 같은 다른 단축키
            if self.on:
                self.on = False
                self.act("cancel")
        elif not self.on and now - self.since >= self.wait:
            self.on = True
            if 0x5B in keys:                           # 뗄 때 시작 메뉴가 열리지 않게, 아무 일도 하지 않는 키를 한 번 섞는다
                self.mask()
            self.act("down")

    def run(self):
        while self.running:
            try:
                self.step(time.monotonic())
            except Exception:                          # 메모리 부족 같은 한때의 오류로 키가 영영 먹통이 되지 않게 한다
                self.since, self.on, self.spoiled = 0.0, False, False
                time.sleep(1)
            time.sleep(.03 if self.since else .05)
