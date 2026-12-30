# -*- coding: utf-8 -*-
"""지킴이: 자비스가 갑자기 죽으면 까닭을 jarvis_crash.log 에 남기고 다시 켠다. 말한 내용은 기록하지 않는다."""
import datetime as dt
import subprocess
import sys
import threading
import time
import traceback
from pathlib import Path

FILE = Path(__file__).resolve().parent / "jarvis_crash.log"
WINDOWS = sys.platform == "win32"
# 사용자가 껐거나(작업 관리자는 1) Windows 를 끄는 중이면 다시 켜지 않는다
ON_PURPOSE = {0, 1, 0x40010004, 0xC000013A, -15, -9, -2}
_keep = []


def note(what, detail=""):
    try:
        with open(FILE, "a", encoding="utf-8") as f:
            f.write(f"\n## {dt.datetime.now():%Y-%m-%d %H:%M:%S} {what}\n{detail.strip()}\n")
    except OSError:
        pass


def trim(most=300_000):
    try:
        if FILE.stat().st_size > most:
            FILE.write_bytes(FILE.read_bytes()[-most // 3:])
    except OSError:
        pass


def watch(script):
    """자비스를 자식 프로그램으로 켜고 기다린다. 10분에 3번 넘게 죽으면 멈춘다"""
    trim()
    args, died = sys.argv[1:], []
    while True:
        began = time.monotonic()
        try:
            err = open(FILE, "ab")
        except OSError:
            err = subprocess.DEVNULL
        code = subprocess.Popen([sys.executable, str(script), "--child", *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err).wait()
        if err != subprocess.DEVNULL:
            err.close()
        if code == 1 and time.monotonic() - began < 20 and WINDOWS:
            note("자비스가 켜지지 않음 (코드 1)")
            import ctypes
            ctypes.windll.user32.MessageBoxW(None, "자비스가 켜지지 않았습니다.\n자비스 폴더의 check.bat 을 실행하면 까닭을 확인할 수 있습니다.", "자비스", 0x30)
        if code in ON_PURPOSE:
            return code
        died = [t for t in died if time.monotonic() - t < 600] + [time.monotonic()]
        note("갑자기 종료됨", f"종료 코드 {code & 0xFFFFFFFF:#010x}, 켜져 있던 시간 {(time.monotonic() - began) / 60:.0f}분" + (", 다시 켜는 중" if len(died) <= 3 else ", 자꾸 꺼져서 멈춤"))
        if len(died) > 3:
            return code
        time.sleep(2)
        args = ["--revived"]


def revived():
    return "--revived" in sys.argv


def listen():
    """자식 쪽: 죽는 순간의 위치와 처리하지 못한 오류를 파일에 남긴다"""
    import faulthandler
    try:
        f = open(FILE, "a", encoding="utf-8")
        _keep.append(f)
        faulthandler.enable(f)
    except OSError:
        return
    sys.excepthook = lambda kind, e, tb: note("처리하지 못한 오류", "".join(traceback.format_exception(kind, e, tb)))
    threading.excepthook = lambda a: note("처리하지 못한 오류", "".join(traceback.format_exception(a.exc_type, a.exc_value, a.exc_traceback)))


def deaths(days=7):
    """최근에 갑자기 종료된 때: [(시각, 설명)]"""
    out, since = [], dt.datetime.now() - dt.timedelta(days=days)
    try:
        rows = FILE.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return out
    for i, r in enumerate(rows):
        if r.startswith("## ") and "갑자기 종료됨" in r:
            try:
                at = dt.datetime.strptime(r[3:22], "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            if at > since:
                out.append((at, rows[i + 1] if i + 1 < len(rows) else ""))
    return out
