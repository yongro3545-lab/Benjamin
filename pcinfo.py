# -*- coding: utf-8 -*-
"""AI 없이 이 PC의 상태를 읽어 말해 준다. 읽기만 하고, 아무것도 바꾸거나 보내지 않는다.

python pcinfo.py apps [이름] | work | schedule [언제] | mail | usage"""
import ctypes
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import agenda

BASE = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
APPS = {"excel": "엑셀", "winword": "워드", "powerpnt": "파워포인트", "outlook": "아웃룩", "olk": "새 아웃룩", "ms-teams": "팀즈", "teams": "팀즈", "chrome": "크롬",
        "msedge": "엣지", "whale": "웨일", "explorer": "탐색기", "code": "VS Code", "notepad": "메모장", "acrobat": "아크로뱃", "acrord32": "아크로뱃", "hwp": "한글",
        "zoom": "줌", "kakaotalk": "카카오톡", "onenote": "원노트", "calculatorapp": "계산기", "windowsterminal": "터미널", "python": "파이썬", "pythonw": "파이썬",
        "githubdesktop": "깃허브 데스크톱", "msaccess": "액세스", "sapgui": "SAP", "saplogon": "SAP"}
DOCS = {"excel", "winword", "powerpnt", "acrobat", "acrord32", "hwp", "code", "notepad", "onenote", "msaccess"}


def nice(exe):
    return APPS.get(exe.lower(), exe)


# ── 창과 프로그램 ──
def windows():
    """화면에 있는 창: [(실행 파일 이름, 제목, 응답 없음, pid)]"""
    from ctypes import wintypes as w
    u, k, d = ctypes.windll.user32, ctypes.windll.kernel32, ctypes.windll.dwmapi
    k.OpenProcess.restype = w.HANDLE
    out = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, w.HWND, w.LPARAM)
    def each(h, _):
        n = u.GetWindowTextLengthW(h)
        if not n or not u.IsWindowVisible(h) or u.GetWindowLongW(h, -20) & 0x80 or u.GetWindow(h, 4):
            return True
        cloak = ctypes.c_int()
        d.DwmGetWindowAttribute(h, 14, ctypes.byref(cloak), 4)
        if cloak.value:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        u.GetWindowTextW(h, buf, n + 1)
        pid = w.DWORD()
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        exe, p = "", k.OpenProcess(0x1000, False, pid.value)
        if p:
            path, size = ctypes.create_unicode_buffer(1024), w.DWORD(1024)
            if k.QueryFullProcessImageNameW(w.HANDLE(p), 0, path, ctypes.byref(size)):
                exe = Path(path.value).stem
            k.CloseHandle(w.HANDLE(p))
        if exe.lower() not in ("applicationframehost", "textinputhost", "shellexperiencehost", "") and buf.value != "Program Manager":
            out.append((exe, buf.value, bool(u.IsHungAppWindow(h)), pid.value))
        return True
    u.EnumWindows(each, 0)
    return out


def processes():
    """모든 프로그램: {pid: (이름, 메모리 바이트, CPU 초)}"""
    from ctypes import wintypes as w
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = k.CreateToolhelp32Snapshot.restype = w.HANDLE

    class Entry(ctypes.Structure):
        _fields_ = [("size", w.DWORD), ("a", w.DWORD), ("pid", w.DWORD), ("heap", ctypes.c_size_t), ("b", w.DWORD), ("threads", w.DWORD),
                    ("parent", w.DWORD), ("pri", ctypes.c_long), ("flags", w.DWORD), ("exe", ctypes.c_wchar * 260)]

    class Memory(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [(n, ctypes.c_size_t) for n in ("peak", "rss", "c", "d", "e", "f", "g", "h")]
    snap, e, out = w.HANDLE(k.CreateToolhelp32Snapshot(2, 0)), Entry(size=ctypes.sizeof(Entry)), {}
    more = k.Process32FirstW(snap, ctypes.byref(e))
    while more:
        p = k.OpenProcess(0x1000, False, e.pid)
        if p:
            p, m, t = w.HANDLE(p), Memory(cb=ctypes.sizeof(Memory)), [w.FILETIME() for _ in range(4)]
            if k.K32GetProcessMemoryInfo(p, ctypes.byref(m), m.cb) and k.GetProcessTimes(p, *map(ctypes.byref, t)):
                cpu = sum((x.dwHighDateTime << 32 | x.dwLowDateTime) for x in t[2:]) / 1e7
                out[e.pid] = (Path(e.exe).stem, m.rss, cpu)
            k.CloseHandle(p)
        more = k.Process32NextW(snap, ctypes.byref(e))
    k.CloseHandle(snap)
    return out


def wanted(text):
    """말 속의 프로그램 이름 → 실행 파일 이름들"""
    t = text.replace(" ", "").lower()
    return {exe for exe, name in APPS.items() if name.replace(" ", "").lower() in t or (len(exe) > 3 and exe in t)}


def gb(n):
    return f"{n / 2**30:.1f}기가" if n > 2**30 else f"{n / 2**20:.0f}메가"


def apps(text=""):
    wins = windows()
    names = wanted(text)
    if names:
        name = nice(next(iter(names)))
        mine = [x for x in wins if x[0].lower() in names]
        if not mine:
            return f"{name}, 열려 있는 창이 없습니다."
        hung = [x for x in mine if x[2]]
        return f"{name}, 창 {len(mine)}개가 열려 있습니다. " + (f"그중 {len(hung)}개가 응답하지 않습니다." if hung else "정상으로 응답합니다.") + "\n" + "\n".join(short(x[1]) for x in mine[:5])
    a = processes()
    time.sleep(.8)
    b, cpu, mem = processes(), {}, {}
    for pid, (n, rss, sec) in b.items():
        mem[n] = mem.get(n, 0) + rss
        if pid in a:
            cpu[n] = cpu.get(n, 0) + (sec - a[pid][2]) / .8 / (os.cpu_count() or 1) * 100
    opened = list(dict.fromkeys(nice(x[0]) for x in wins))
    hung = list(dict.fromkeys(nice(x[0]) for x in wins if x[2]))
    heavy = sorted(mem.items(), key=lambda x: -x[1])[:3]
    busy = [f"{nice(n)} {v:.0f}퍼센트" for n, v in sorted(cpu.items(), key=lambda x: -x[1])[:2] if v >= 10]
    return (f"창이 열린 프로그램은 {len(opened)}개입니다. {', '.join(opened[:8])}.\n"
            + (f"응답하지 않는 프로그램이 있습니다: {', '.join(hung)}.\n" if hung else "모두 정상으로 응답합니다.\n")
            + "메모리를 많이 쓰는 것은 " + ", ".join(f"{nice(n)} {gb(v)}" for n, v in heavy) + "입니다."
            + (f"\nCPU 는 {', '.join(busy)}를 쓰고 있습니다." if busy else ""))


def short(title):
    title = re.sub(r"\s+[-–—|]\s+(Excel|Word|PowerPoint|Google Chrome|Microsoft.? Edge|Visual Studio Code|메모장|Notepad|Adobe Acrobat.*)$", "", title.replace("\u200b", ""))
    return title[:48]


# ── 지금 하던 일 ──
def recent_files():
    folder, today, out = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Recent", dt.date.today(), []
    try:
        for p in folder.glob("*.lnk"):
            t = p.stat().st_mtime
            if dt.date.fromtimestamp(t) == today and re.search(r"\.\w{2,5}$", p.stem):
                out.append((t, p.stem))
    except OSError:
        pass
    return [n for _, n in sorted(out, reverse=True)]


def git_work(root, limit=3.0):
    """저장하지 않은(커밋 전) 변경이 있는 프로그램 폴더"""
    out, end = [], time.monotonic() + limit
    try:
        folders = [d for d in Path(root).iterdir() if (d / ".git").exists()] if root else []
    except OSError:
        return []
    for d in folders + ([BASE] if (BASE / ".git").exists() else []):
        if time.monotonic() > end:
            break
        try:
            r = subprocess.run(["git", "status", "--porcelain"], cwd=d, capture_output=True, timeout=3, creationflags=0x08000000 if WINDOWS else 0)
            n = len(r.stdout.splitlines())
            if n:
                out.append(f"{d.name} {n}개")
        except (OSError, subprocess.TimeoutExpired):
            pass
    return out


def work():
    wins, files = windows() if WINDOWS else [], recent_files()
    docs = list(dict.fromkeys(f"{nice(x[0])}: {short(x[1])}" for x in wins if x[0].lower() in DOCS))
    out = [f"지금 열려 있는 작업은 {len(docs)}개입니다." if docs else "열려 있는 문서 작업이 없습니다."] + docs[:5]
    if files:
        out.append(f"오늘 연 파일은 {len(files)}개이고, 최근 것은 {', '.join(files[:3])}입니다.")
    changed = git_work(settings().get("projects_root"))
    if changed:
        out.append("깃에 아직 저장하지 않은 변경이 있습니다: " + ", ".join(changed[:4]) + ".")
    try:
        import share
        if (share.ROOT / ".device").exists():
            n = len(share.open_todos(share.records()))
            out.append(f"업무 현황판에 남은 일은 {n}건입니다.")
    except ImportError:
        pass
    return "\n".join(out)


def settings():
    try:
        return json.loads((BASE / "settings.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


# ── 아웃룩 (클래식 아웃룩이 켜져 있을 때만) ──
def outlook():
    """(연결, 안내). 아웃룩을 대신 켜거나 바꾸지 않는다"""
    if not WINDOWS:
        return None, ""
    try:
        import comtypes.client
        return comtypes.client.GetActiveObject("Outlook.Application", dynamic=True), ""
    except (ImportError, OSError):
        pass
    if any(x[0].lower() == "olk" for x in windows()):
        return None, "새 아웃룩은 다른 프로그램이 일정을 읽을 수 없게 되어 있습니다. 클래식 아웃룩을 켜 두면 함께 읽습니다."
    return None, "클래식 아웃룩을 켜 두면 회사 일정도 함께 읽습니다."


def naive(t):
    return dt.datetime(t.year, t.month, t.day, t.hour, t.minute)


def outlook_events(app, start, end):
    items = app.GetNamespace("MAPI").GetDefaultFolder(9).Items
    items.IncludeRecurrences = True
    items.Sort("[Start]")
    form, out = "%Y-%m-%d %H:%M", []
    found = items.Restrict(f"[Start] < '{end:{form}}' AND [End] > '{start:{form}}'")
    it = found.GetFirst()
    for _ in range(200):
        if it is None:
            break
        a, b = naive(it.Start), naive(it.End)
        if a < end and b > start:
            out.append((a, not it.AllDayEvent, str(it.Subject or "제목 없음"), str(it.Location or "")))
        it = found.GetNext()
    return out


def schedule(text=""):
    start, end, name = agenda.span(text)
    rows = [(dt.datetime.fromisoformat(r["when"]), r["timed"], r["title"], "") for r in agenda.load() if start.isoformat() <= r["when"] < end.isoformat()]
    app, note = outlook()
    if app:
        try:
            rows += outlook_events(app, start, end)
        except Exception as e:
            note = f"아웃룩 일정을 읽지 못했습니다. ({type(e).__name__})"
    rows.sort(key=lambda r: (r[0].date(), r[1], r[0]))
    one_day = end - start <= dt.timedelta(days=1)
    line = lambda r: ((agenda.say_time(r[0], r[1]) if not one_day else (agenda.say_time(r[0], True).split(" ", 1)[1] if r[1] else "종일")) + ", " + r[2] + (f", {r[3]}" if r[3] else ""))
    if one_day and rows and start.date() == dt.date.today():
        rows = [r for r in rows if not r[1] or r[0] > dt.datetime.now() - dt.timedelta(minutes=30)]
        name = "오늘 남은"
    out = [f"{name} 일정은 {len(rows)}건입니다."] + [line(r) for r in rows[:8]] if rows else [f"{name} 일정이 없습니다."]
    return "\n".join(out + ([note] if note else []))


def mail():
    app, note = outlook()
    if not app:
        return "메일을 읽지 못했습니다. " + (note or "").replace("회사 일정도 함께 ", "")
    items = app.GetNamespace("MAPI").GetDefaultFolder(6).Items.Restrict("[UnRead] = true")
    items.Sort("[ReceivedTime]", True)
    n, out, it = items.Count, [], items.GetFirst()
    while it is not None and len(out) < 5:
        out.append(str(it.Subject or "제목 없음")[:60])
        it = items.GetNext()
    return f"읽지 않은 메일은 {n}통입니다." + ("\n최근 것부터 " + "\n".join(out) if out else "")


# ── AI 사용량 ──
def usage(open_page=True):
    rows, month, today = [], f"{dt.date.today():%Y-%m}", f"{dt.date.today():%Y-%m-%d}"
    try:
        for line in (BASE / "ai_usage.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["time"].startswith(month):
                rows.append(r)
    except (OSError, ValueError):
        pass
    out = []
    for name in dict.fromkeys(r["agent"] for r in rows):
        mine = [r for r in rows if r["agent"] == name]
        tokens = sum(r.get("in", 0) + r.get("out", 0) for r in mine)
        out.append(f"이번 달 자비스가 {name}을 {len(mine)}번 썼습니다. 오늘은 {sum(r['time'].startswith(today) for r in mine)}번입니다." + (f" 토큰은 약 {man(tokens)}개입니다." if tokens else ""))
    if not out:
        out.append("이번 달에 자비스가 AI 를 쓴 기록이 없습니다.")
    if open_page and (settings().get("agent") in ("copilot", "handoff") or shutil.which("copilot")) and WINDOWS:
        os.startfile("https://github.com/settings/copilot/features")
        out.append("Copilot 전체 사용량은 방금 연 깃허브 페이지의 Usage 에서 확인하세요.")
    return "\n".join(out)


def man(n):
    return f"{n / 10000:.1f}만" if n >= 10000 else f"{n:,}"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    what, rest = sys.argv[1], " ".join(sys.argv[2:])
    print({"apps": lambda: apps(rest), "work": work, "schedule": lambda: schedule(rest), "mail": mail, "usage": usage}[what]())
