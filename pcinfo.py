# -*- coding: utf-8 -*-
r"""AI 없이 이 PC의 상태를 읽어 말해 준다. 읽기만 하고, 아무것도 바꾸거나 보내지 않는다.

python pcinfo.py apps [이름] | work | schedule [언제] | mail [찾을 말] | look [창 이름] | brief | day | usage

\f 앞은 읽어 줄 말, 뒤는 대시보드에 보여 줄 자세한 내용이다."""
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
def _windows():
    """앞에 있는 순서대로 화면의 창: [(창 번호, 실행 파일 이름, 제목, 응답 없음, pid)]"""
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
            out.append((h, exe, buf.value, bool(u.IsHungAppWindow(h)), pid.value))
        return True
    u.EnumWindows(each, 0)
    return out


def windows():
    return [x[1:] for x in _windows()]


def handles():
    return [x[:3] for x in _windows()]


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
def recent_files(since=None):
    folder, today, out = Path(os.environ.get("APPDATA", "")) / "Microsoft/Windows/Recent", dt.date.today(), []
    try:
        for p in folder.glob("*.lnk"):
            t = p.stat().st_mtime
            if dt.date.fromtimestamp(t) >= (since or today) and re.search(r"\.\w{2,5}$", p.stem):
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


def inbox(app, unread=True, word="", days=0, limit=12):
    """받은 편지함의 메일. 읽음 표시를 바꾸지 않는다"""
    items = app.GetNamespace("MAPI").GetDefaultFolder(6).Items
    items.Sort("[ReceivedTime]", True)
    since = dt.datetime.combine(dt.date.today() - dt.timedelta(days=days), dt.time(0)) if not unread or word else None
    if unread and not word:
        items = items.Restrict("[UnRead] = true")
        items.Sort("[ReceivedTime]", True)
    out, it, word = [], items.GetFirst(), word.replace(" ", "").lower()
    for _ in range(400):
        if it is None or len(out) >= limit:
            break
        if getattr(it, "Class", 0) == 43:
            at, who, subject = naive(it.ReceivedTime), str(it.SenderName or ""), str(it.Subject or "제목 없음")
            if since and at < since:
                break
            if not word or word in (who + subject).replace(" ", "").lower():
                out.append({"time": at, "from": who, "subject": subject, "body": str(it.Body or "")[:8000], "unread": bool(it.UnRead), "high": it.Importance == 2})
        it = items.GetNext()
    return out


def mail_words(text):
    """찾는 사람이나 제목: '김부장 메일 찾아 줘' → 김부장"""
    m = re.search(r"(.+?)\s*(?:한테서|에게서|이|가|께서)?\s*(?:온|보낸|관련)?\s*(?:된\s*)?(?:이?메일|편지)", text)
    word = re.sub(r"(오늘|어제|안\s*읽은|읽지\s*않은|새로?|온|회사|내|최근|전체|이번\s*주|좀|혹시|지금)(?=\s|$)", " ", m[1]).strip() if m else ""
    return " ".join(word.split())


def mail(text=""):
    """읽어 줄 말 \f 화면에 보여 줄 자세한 내용"""
    import digest
    app, _ = outlook()
    t, word = text.replace(" ", ""), mail_words(text)
    if not app:
        return mail_screen(digest)
    today = "오늘" in t
    rows = inbox(app, not (word or today or "이번주" in t), word, 60 if word else 7 if "이번주" in t else 0, 20)
    kind = f"'{word}' 메일" if word else "이번 주 메일" if "이번주" in t else "오늘 받은 메일" if today else "읽지 않은 메일"
    if not rows:
        return f"{kind}이 없습니다."
    out, due, ask = [], 0, 0
    for r in rows:
        got = digest.pick(r["body"], 3)
        due, ask = due + bool(got["기한"]), ask + bool(got["요청"])
        r["rank"] = (not got["기한"], not r["high"], not got["요청"])
        r["text"] = "\n".join([f"■ {'[중요] ' if r['high'] else ''}{r['subject']}", f"   {r['from']} · {r['time']:%m-%d %H:%M}{' · 안 읽음' if r['unread'] else ''}"] + digest.lines(got))
    out = [r["text"] for r in sorted(rows, key=lambda r: r["rank"])]
    say = f"{kind}은 {len(rows)}통입니다. 기한이 적힌 것이 {due}통, 요청이 있는 것이 {ask}통입니다. 자세한 내용은 화면에 정리했습니다."
    return say + f"\f{kind} 정리\n" + "\n\n".join(out)


def mail_screen(digest):
    """클래식 아웃룩이 없을 때: 화면에 열어 둔 새 아웃룩이나 웹메일을 읽는다"""
    import screen
    s = settings()
    known = [t for t in ((s.get("site_titles") or {}).get("메일함"),) if t]
    title, text = screen.read(["olk"] + known + ["받은 편지함", "받은편지함", "메일함", "메일", "mail", "outlook"])
    url = (s.get("sites") or {}).get("메일함", "")
    if len(text) < 40 and url:                         # 등록한 EP 메일함을 열고, 글이 나타나기를 기다린다
        before = {x[0] for x in handles()}, handles()[:1]
        os.startfile(url)
        end = time.monotonic() + 25
        while time.monotonic() < end and len(text) < 120:
            time.sleep(2)
            r = next((x for x in handles() if x[1].lower() in screen.BROWSERS), None)
            if r and (r[0] not in before[0] or r != (before[1] or [None])[0]):
                title, text = r[2], screen.text_of(r[0], 2.0)
    if re.search(r"비밀번호|password|로그인|log ?in|sign ?in", text, re.I) and len(text) < 1500:
        return "메일함을 열었는데 로그인 화면이 나왔습니다. 직접 로그인한 뒤 '메일 정리해 줘'라고 다시 말씀해 주세요."
    if len(text) < 40:
        return ("메일함은 열었지만 글을 읽지 못했습니다. 보안 프로그램이나 그림으로 된 화면은 읽을 수 없습니다." if url else
                "열려 있는 메일함을 찾지 못했습니다.\n- EP 메일함을 브라우저 맨 앞에 띄우고 '이 화면 메일함으로 등록해 줘'라고 한 번만 말씀해 주세요. 다음부터는 '메일 정리해 줘'라고 하시면 열어서 읽습니다.\n- 클래식 아웃룩을 쓰시면 켜 두기만 하면 됩니다.")
    return page(title, text)


def page(title, text):
    import digest
    got = digest.pick(text, 12)
    n = {k: len(v) for k, v in got.items()}
    body = digest.lines(got, "") if any(n[k] for k in ("기한", "요청", "회의")) else []
    say = f"{short(title)} 화면을 읽었습니다. 기한 {n['기한']}건, 요청 {n['요청']}건, 회의 {n['회의']}건을 찾았습니다."
    return say + f"\f{short(title)}\n" + ("\n".join(["찾은 것"] + body + ["", ""]) if body else "") + "읽은 글\n" + text


def look(text=""):
    """맨 앞의 창, 또는 말 속에 이름이 있는 창(EP 등)을 읽고 정리한다"""
    import screen
    t = text.replace(" ", "").lower()
    names = [k for k in (settings().get("sites") or {}) if k.replace(" ", "").lower() in t] + (["EP"] if "이피" in t or "ep" in t else [])
    title, body = screen.read(names)
    if names and not body:
        return f"{names[0]} 창이 열려 있지 않습니다. '{names[0]} 열어 줘'라고 하신 뒤 다시 말씀해 주세요."
    if len(body) < 20:
        return "이 창에서는 글을 읽지 못했습니다. 그림이나 보안 프로그램으로 보이는 화면은 읽을 수 없습니다."
    return page(title, body)


# ── 하루 ──
def brief():
    """아침 브리핑: 오늘 일정, 메일, 남은 일, 메모"""
    said = [schedule("오늘").split("\n클래식")[0].split("\n새 아웃룩")[0]]
    app, _ = outlook()
    detail = []
    if app:
        m = mail().split("\f")
        said.append(m[0].split(" 자세한")[0])
        detail = m[1:]
    import extra
    rows = extra.todo_open()
    mine = f"할 일은 {len(rows)}건입니다. " + ", ".join(r["title"] for r in rows[:3]) if rows else ""
    said += [x for x in (mine, todo_line(), memo_line()) if x]
    return "\n".join(said) + ("\f" + detail[0] if detail else "")


def todo_line():
    try:
        import share
        if (share.ROOT / ".device").exists():
            rows = share.open_todos(share.records())
            return f"이어서 할 일은 {len(rows)}건입니다. " + ", ".join(r["title"] for r in rows[:3]) if rows else ""
    except ImportError:
        pass
    return ""


def memos(day=None, raw=False):
    try:
        rows = (Path(os.environ.get("JARVIS_OUTPUT") or BASE / "output") / "memo.txt").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    return [r if raw else r[18:] for r in rows if not day or r.startswith(day)]


def memo_line():
    rows = memos(f"{dt.date.today():%Y-%m-%d}")
    return f"오늘 메모는 {len(rows)}건입니다. " + ", ".join(rows[-3:]) if rows else ""


def day():
    """오늘 한 일 초안: 연 파일, 일정, 메모, 깃 기록, 자비스가 한 작업"""
    today = f"{dt.date.today():%Y-%m-%d}"
    files, out = recent_files(), [f"{dt.date.today():%m월 %d일} 업무 정리 (초안)"]
    part = lambda name, rows: out.extend(["", f"■ {name}"] + [f"- {r}" for r in rows]) if rows else None
    part("일정", [f"{agenda.say_time(dt.datetime.fromisoformat(r['when']), r['timed'])} {r['title']}" for r in agenda.load() if r["when"].startswith(today)])
    app, _ = outlook()
    if app:
        try:
            start = dt.datetime.combine(dt.date.today(), dt.time(0))
            part("회의", [f"{a:%H:%M} {s}" for a, _, s, _ in outlook_events(app, start, start + dt.timedelta(days=1))])
        except Exception:
            pass
    part("작업한 파일", files[:20])
    commits = []
    for d in [x for x in (Path(settings().get("projects_root") or ".").iterdir() if settings().get("projects_root") else []) if (x / ".git").exists()]:
        r = subprocess.run(["git", "log", "--since=midnight", "--format=%s"], cwd=d, capture_output=True, creationflags=0x08000000 if WINDOWS else 0)
        commits += [f"{d.name}: {x}" for x in r.stdout.decode("utf-8", "replace").splitlines()[:5]]
    part("프로그램 변경", commits)
    part("메모", memos(today))
    n = sum(1 for x in out if x.startswith("- "))
    return (f"오늘 한 일 {n}건을 모아 초안을 만들었습니다. 화면에서 확인하고 복사해 쓰세요.\f" + "\n".join(out)) if n else "오늘 기록에서 모을 것이 없습니다."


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
    print({"apps": lambda: apps(rest), "work": work, "schedule": lambda: schedule(rest), "mail": lambda: mail(rest), "usage": usage,
           "outlook": lambda: "연결됨" if outlook()[0] is not None else outlook()[1] or "없음", "look": lambda: look(rest), "brief": brief, "day": day}[what]())
