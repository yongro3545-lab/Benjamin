# -*- coding: utf-8 -*-
"""자비스 설치 대시보드. 이 파일 하나만 있어도 GitHub 에서 프로그램을 받아 설치한다. (Python 기본 기능만 사용)

[모두 자동 설치] 로 한 번에 하거나, 카드의 단추로 한 단계씩 진행한다.
python setup.pyw --check   창 없이 현재 상태만 출력"""
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
import webbrowser
import zipfile
from pathlib import Path

REPO = "yongro3545-lab/Benjamin"
ZIP = f"https://github.com/{REPO}/archive/refs/heads/main.zip"
LATEST = f"https://raw.githubusercontent.com/{REPO}/main/VERSION"
WINDOWS = sys.platform == "win32"
HIDE = 0x08000000 if WINDOWS else 0
RUN_KEY, RUN_NAME = r"Software\Microsoft\Windows\CurrentVersion\Run", "JarvisHolo"
EAR = ("silero_vad.onnx", "model.int8.onnx", "tokens.txt")
VOICE = ("duration_predictor.int8.onnx", "text_encoder.int8.onnx", "vector_estimator.int8.onnx", "vocoder.int8.onnx",
         "tts.json", "unicode_indexer.bin", "voice.bin")


def first_folder():
    here = Path(__file__).resolve().parent
    if (here / "jarvis.pyw").exists():
        return here
    known = Path("C:/AI_프로그램/jarvis-holo")
    return known if WINDOWS and known.exists() else Path.home() / "Jarvis"


class Setup:
    """설치 단계. log(글), progress(0~100 또는 None) 로 진행 상황을 알린다"""

    def __init__(self, folder, log=print, progress=lambda p: None):
        self.folder, self.log, self.progress = Path(folder), log, progress

    # ── 공통 ──
    def python(self, window=False):
        name = ("pythonw.exe" if window else "python.exe") if WINDOWS else "python"
        return self.folder / ".venv" / ("Scripts" if WINDOWS else "bin") / name

    def run(self, cmd, **kw):
        env = {**os.environ, "PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
        p = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             creationflags=HIDE, env=env, **kw)
        for raw in p.stdout:
            line = raw.decode("utf-8", "replace").rstrip()
            if m := re.match(r"PROGRESS (\d+)", line):
                self.progress(int(m[1]))
            elif line:
                self.log(line[:300])
        if p.wait():
            raise RuntimeError(f"명령이 실패했습니다 (코드 {p.returncode}). 아래 기록을 확인해 주세요.")

    def settings(self, **change):
        path = self.folder / "settings.json"
        try:
            now = json.loads(path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            now = {}
        if change:
            now.update(change)
            path.write_text(json.dumps(now, ensure_ascii=False, indent=2), encoding="utf-8")
        return now

    def need(self, *parts):
        if "program" in parts and not (self.folder / "jarvis.pyw").exists():
            raise RuntimeError("먼저 1단계 '프로그램 받기'를 해 주세요.")
        if "venv" in parts and not self.python().exists():
            raise RuntimeError("먼저 2단계 '실행 환경'을 만들어 주세요.")
        if "packages" in parts and not self.has_packages():
            raise RuntimeError("먼저 3단계 '필요한 부품'을 설치해 주세요.")

    # ── 1 프로그램 ──
    def version(self):
        try:
            return (self.folder / "VERSION").read_text().strip()
        except OSError:
            return ""

    def has_program(self):
        return (self.folder / "jarvis.pyw").exists()

    def get_program(self):
        self.log(f"GitHub 에서 받는 중: {REPO}")
        with tempfile.TemporaryDirectory() as t:
            pack = Path(t) / "main.zip"
            with urllib.request.urlopen(ZIP, timeout=60) as r, open(pack, "wb") as f:
                shutil.copyfileobj(r, f)
            self.unpack(pack)
        self.log(f"버전 {self.version()} 을 {self.folder} 에 넣었습니다. 내 설정과 모델은 그대로입니다.")

    def unpack(self, pack):
        """받은 묶음을 설치 폴더에 푼다. 내 설정 파일과 내가 고친 업무 목록은 덮어쓰지 않는다"""
        self.folder.mkdir(parents=True, exist_ok=True)
        root = self.folder.resolve()
        with zipfile.ZipFile(pack) as z:
            for m in z.infolist():
                rel = m.filename.partition("/")[2]
                if m.is_dir() or not rel:
                    continue
                out = (root / rel).resolve()
                if root not in out.parents:
                    raise RuntimeError("묶음 안에 잘못된 경로가 있습니다.")
                data = z.read(m)
                if rel == "settings.json" and out.exists():
                    continue
                if rel == "tools.json" and out.exists() and out.read_bytes() != data:
                    out = out.with_name("tools.new.json")
                    self.log("고쳐 쓰신 tools.json 은 그대로 두고, 새 파일은 tools.new.json 으로 넣었습니다.")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)

    # ── 2 실행 환경 ──
    def make_venv(self):
        self.need("program")
        if self.python().exists():
            return
        base = [sys.executable] if sys.version_info[:2] == (3, 12) else ["py", "-3.12"]
        if WINDOWS and base[0].lower().endswith("pythonw.exe"):
            base = [base[0][:-5] + ".exe"]
        self.log("이 프로그램만 쓰는 Python 공간(.venv)을 만드는 중")
        self.run([*base, "-m", "venv", self.folder / ".venv"])

    # ── 3 부품 ──
    def site(self):
        return self.folder / ".venv" / ("Lib/site-packages" if WINDOWS else "lib/python3.12/site-packages")

    def has_packages(self):
        return all((self.site() / n).exists() for n in ("PySide6", "mediapipe", "sherpa_onnx", "sounddevice.py", "numpy"))

    def get_packages(self):
        self.need("program", "venv")
        self.log("화면, 음성, 손 인식 부품을 받는 중입니다. 처음에는 몇 분 걸립니다.")
        self.run([self.python(), "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off", "-r", self.folder / "requirements.txt"])

    # ── 4~7 모델 ──
    def models(self, group):
        self.need("program", "venv")
        self.run([self.python(), "-u", self.folder / "get_models.py", group], cwd=self.folder)

    def has(self, group, names):
        return all((self.folder / "models" / group / n).exists() for n in names)

    def get_whisper(self):
        self.need("program", "venv", "packages")
        self.run([self.python(), "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off", "faster-whisper"])
        self.log("정밀 받아쓰기 모델을 받는 중 (약 500MB)")
        self.run([self.python(), "-c", "from faster_whisper import download_model; download_model('small', output_dir='models/whisper')"], cwd=self.folder)

    # ── 8 AI 연결 ──
    def agent_path(self, kind):
        if p := shutil.which(kind):
            return p[:-4] + ".cmd" if p.lower().endswith(".ps1") else p
        for p in (Path(os.environ.get("APPDATA", "")) / "npm" / f"{kind}.cmd", Path.home() / ".local" / "bin" / f"{kind}.exe"):
            if WINDOWS and p.exists():
                return str(p)

    def agent_ready(self, kind):
        """로그인까지 되어 있는지"""
        path = self.agent_path(kind)
        if not path:
            return False
        try:
            r = subprocess.run([path, *(["login", "status"] if kind == "codex" else ["auth", "status"])], capture_output=True, stdin=subprocess.DEVNULL,
                               timeout=30, creationflags=HIDE)
            return r.returncode == 0
        except (OSError, subprocess.TimeoutExpired):
            return False

    def connect(self, kind):
        self.need("program")
        title = {"codex": "Codex", "claude": "Claude Code"}[kind]
        if not self.agent_path(kind):
            npm = shutil.which("npm")
            if not npm:
                webbrowser.open("https://nodejs.org/")
                raise RuntimeError(f"{title} 설치에는 Node.js 가 필요합니다. 열린 페이지에서 설치한 뒤 다시 눌러 주세요.")
            self.log(f"{title} 설치 중")
            self.run([npm, "install", "-g", {"codex": "@openai/codex", "claude": "@anthropic-ai/claude-code"}[kind]])
        if not self.agent_ready(kind):
            self.log(f"{title} 로그인 창을 엽니다. 로그인은 직접 해 주세요. 끝나면 이 단추를 다시 누르면 연결됩니다.")
            subprocess.Popen([self.agent_path(kind), *(["login"] if kind == "codex" else ["auth", "login"])], creationflags=0x10 if WINDOWS else 0)
            return
        change = {"agent": kind}
        if self.folder.parent.name == "AI_프로그램" and not self.settings().get("projects_root"):
            change["projects_root"] = str(self.folder.parent)
        self.settings(**change)
        self.log(f"{title} 를 연결했습니다. 자비스가 켜져 있으면 종료했다가 다시 실행해 주세요.")

    # ── 9 바로가기, 10 자동 시작 ──
    def desktop(self):
        if not WINDOWS:
            return Path.home() / "Desktop"
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            return Path(os.path.expandvars(winreg.QueryValueEx(k, "Desktop")[0]))

    def has_shortcut(self):
        return (self.desktop() / "자비스.lnk").exists()

    def make_shortcut(self):
        self.need("program", "venv")
        env = {**os.environ, "J_LINK": str(self.desktop() / "자비스.lnk"), "J_EXE": str(self.python(True)), "J_APP": f'"{self.folder / "jarvis.pyw"}" --show',
               "J_DIR": str(self.folder)}
        subprocess.run(["powershell", "-NoProfile", "-Command", "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:J_LINK);"
                        "$s.TargetPath=$env:J_EXE;$s.Arguments=$env:J_APP;$s.WorkingDirectory=$env:J_DIR;$s.Save()"], check=True, env=env, creationflags=HIDE)

    def autostart(self, on=None):
        if not WINDOWS:
            return False
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            if on:
                winreg.SetValueEx(k, RUN_NAME, 0, winreg.REG_SZ, f'"{self.python(True)}" "{self.folder / "jarvis.pyw"}"')
            elif on is False:
                try:
                    winreg.DeleteValue(k, RUN_NAME)
                except FileNotFoundError:
                    pass
            try:
                winreg.QueryValueEx(k, RUN_NAME)
                return True
            except FileNotFoundError:
                return False

    def toggle_autostart(self):
        self.need("program", "venv")
        on = self.autostart(not self.autostart())
        self.log("Windows 를 켜면 자비스가 숨은 채로 대기합니다." if on else "자동 시작을 껐습니다.")

    def launch(self):
        self.need("program", "venv", "packages")
        subprocess.Popen([str(self.python(True)), str(self.folder / "jarvis.pyw"), "--show"], cwd=self.folder)

    def steps(self):
        """(이름, 설명, 완료 확인, 실행, 단추 이름, 자동 설치에 포함)"""
        agent = lambda: {"codex": "Codex 연결됨", "claude": "Claude Code 연결됨"}.get(self.settings().get("agent", ""), "")
        return [
            ("프로그램 받기", "GitHub 에서 최신 자비스를 받습니다", lambda: self.has_program() and f"버전 {self.version() or '이전'}", self.get_program, "받기", True),
            ("실행 환경", "자비스 전용 Python 공간을 만듭니다", lambda: self.python().exists(), self.make_venv, "만들기", True),
            ("필요한 부품", "화면·음성·손 인식 부품", self.has_packages, self.get_packages, "설치", True),
            ("귀 · 벤자민 호출", "이름을 듣고 말을 알아듣는 모델, 설치 후 약 230MB", lambda: self.has("ear", EAR), lambda: self.models("ear"), "받기", True),
            ("목소리", "한국어 목소리 21가지, 설치 후 약 140MB", lambda: self.has("voice", VOICE), lambda: self.models("voice"), "받기", True),
            ("손동작 (선택)", "카메라로 폴더를 가리켜 여는 모델", lambda: self.has("", ("hand_landmarker.task",)), lambda: self.models("hand"), "받기", True),
            ("정밀 받아쓰기 (선택)", "긴 문장을 더 정확히 받아씁니다, 약 500MB", lambda: self.has("whisper", ("model.bin",)), self.get_whisper, "받기", False),
            ("AI 업무 비서 연결 (선택)", "Codex 또는 Claude Code. 대화와 읽은 파일이 해당 회사로 전송됩니다", agent, None, "", False),
            ("바탕화면 바로가기", "더블클릭으로 자비스를 부릅니다", self.has_shortcut, self.make_shortcut, "만들기", True),
            ("자동 시작 (선택)", "Windows 를 켜면 숨은 채 대기합니다", lambda: self.autostart() and "켜짐", self.toggle_autostart, "켜기/끄기", False),
        ]


def window():
    import tkinter as tk
    from tkinter import filedialog, ttk
    if WINDOWS:
        import ctypes
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    BG, CARD, LINE, TEXT, DIM, GOLD, OK, BAD = "#0b0f14", "#141b23", "#263340", "#e8eef4", "#8fa0b0", "#f0c265", "#8fe3b4", "#ff8f7f"
    FONT = "Malgun Gothic" if WINDOWS else "Noto Sans CJK KR"
    root = tk.Tk()
    root.title("자비스 설치 대시보드")
    root.configure(bg=BG)
    events, busy, cards = queue.Queue(), [False], []
    s = Setup(first_folder(), lambda t: events.put(("log", t)), lambda p: events.put(("progress", p)))

    def label(parent, text, size=10, color=TEXT, bold=False, **kw):
        return tk.Label(parent, text=text, bg=parent["bg"], fg=color, font=(FONT, size, "bold" if bold else "normal"), anchor="w", justify="left", **kw)

    def button(parent, text, action, main=False):
        return tk.Button(parent, text=text, command=action, bg=GOLD if main else "#22303d", fg="#15110a" if main else TEXT, disabledforeground="#66737f",
                         activebackground="#ffd98c" if main else "#30424f", activeforeground="#15110a" if main else TEXT, relief="flat", bd=0, highlightthickness=0,
                         padx=16 if main else 12, pady=7 if main else 4, font=(FONT, 11 if main else 9, "bold" if main else "normal"), cursor="hand2")

    def show_all():
        done = 0
        for step, (mark, state, _) in zip(s.steps(), cards):
            try:
                ok = step[2]()
            except (OSError, ValueError):
                ok = False
            done += bool(ok)
            mark.config(fg=OK if ok else DIM, text="●" if ok else "○")
            state.config(text=ok if isinstance(ok, str) else "완료" if ok else "아직", fg=OK if ok else DIM)
        count.config(text=f"{done} / {len(cards)} 완료")

    def work(jobs):
        """단계를 순서대로 뒤에서 실행한다"""
        if busy[0]:
            return
        busy[0] = True
        for b in buttons:
            b.config(state="disabled")
        s.folder = Path(folder.get())

        def go():
            try:
                for name, job in jobs:
                    events.put(("now", name))
                    job()
                    events.put(("refresh", None))
                events.put(("end", ("끝났습니다.", OK)))
            except Exception as e:
                events.put(("end", (f"{name}: {e}", BAD)))
        threading.Thread(target=go, daemon=True).start()

    def everything():
        s.folder = Path(folder.get())
        jobs = [(x[0], x[3]) for x in s.steps() if x[5] and not x[2]()]
        work(jobs + [("자비스 실행", s.launch)])

    def pick():
        d = filedialog.askdirectory(title="자비스를 설치할 폴더")
        if d:
            folder.set(d)
            s.folder = Path(d)
            show_all()

    def pump():
        while not events.empty():
            kind, d = events.get()
            if kind == "log":
                log.config(state="normal")
                log.insert("end", d + "\n")
                log.see("end")
                log.config(state="disabled")
            elif kind == "progress":
                bar.stop()
                bar.config(mode="determinate", value=d)
            elif kind == "now":
                now.config(text=f"진행 중 · {d}", fg=GOLD)
                bar.config(mode="indeterminate")
                bar.start(14)
            elif kind == "refresh":
                show_all()
            elif kind == "latest" and s.version() and d != s.version():
                now.config(text=f"새 버전 {d} 이 있습니다. 1단계 '받기'를 누르면 업데이트됩니다.", fg=GOLD)
            elif kind == "end":
                busy[0] = False
                bar.stop()
                bar.config(mode="determinate", value=0)
                now.config(text=d[0], fg=d[1])
                for b in buttons:
                    b.config(state="normal")
                show_all()
        root.after(80, pump)

    buttons = []
    top = tk.Frame(root, bg=BG)
    top.pack(fill="x", padx=24, pady=(18, 6))
    left = tk.Frame(top, bg=BG)
    left.pack(side="left")
    label(left, "자비스 설치 대시보드", 18, bold=True).pack(anchor="w")
    count = label(left, "", 10, DIM)
    count.pack(anchor="w")
    for text, action, main in (("모두 자동 설치", everything, True), ("자비스 실행", lambda: work([("자비스 실행", s.launch)]), False)):
        b = button(top, text, action, main)
        b.pack(side="right", padx=(8, 0))
        buttons.append(b)
    row = tk.Frame(root, bg=BG)
    row.pack(fill="x", padx=24, pady=(0, 8))
    folder = tk.StringVar(value=str(s.folder))
    label(row, "설치 폴더", 9, DIM).pack(side="left")
    tk.Label(row, textvariable=folder, bg=BG, fg=TEXT, font=(FONT, 9)).pack(side="left", padx=8)
    b = button(row, "바꾸기", pick)
    b.pack(side="left")
    buttons.append(b)

    grid = tk.Frame(root, bg=BG)
    grid.pack(fill="x", padx=18)
    grid.columnconfigure((0, 1), weight=1, uniform="card")
    for i, (name, desc, _, run, text, _) in enumerate(s.steps()):
        c = tk.Frame(grid, bg=CARD, highlightbackground=LINE, highlightthickness=1)
        c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=6, pady=5)
        c.columnconfigure(1, weight=1)
        mark = label(c, "○", 13, DIM)
        mark.grid(row=0, column=0, padx=(12, 6), pady=(9, 0))
        label(c, f"{i + 1}. {name}", 11, bold=True).grid(row=0, column=1, sticky="w", pady=(9, 0))
        state = label(c, "", 9, DIM)
        state.grid(row=0, column=2, padx=12, pady=(9, 0), sticky="e")
        label(c, desc, 9, DIM, wraplength=310 if run else 225).grid(row=1, column=1, sticky="w", pady=(2, 10))
        side = tk.Frame(c, bg=CARD)
        side.grid(row=1, column=2, padx=12, pady=(2, 10), sticky="e")
        acts = [(text, lambda i=i: work([(s.steps()[i][0], s.steps()[i][3])]))] if run else [
            (t, lambda k=k, t=t: work([(t + " 연결", lambda: s.connect(k))])) for t, k in (("Codex", "codex"), ("Claude", "claude"))]
        for t, a in acts:
            b = button(side, t, a)
            b.pack(side="left", padx=(6, 0))
            buttons.append(b)
        cards.append((mark, state, side))

    foot = tk.Frame(root, bg=BG)
    foot.pack(fill="both", expand=True, padx=24, pady=(8, 18))
    now = label(foot, "자동 설치를 누르거나, 번호 순서대로 하나씩 눌러 주세요.", 10, DIM, wraplength=860)
    now.pack(fill="x")
    ttk.Style().theme_use("clam")
    ttk.Style().configure("J.Horizontal.TProgressbar", background=GOLD, troughcolor=CARD, bordercolor=BG, lightcolor=GOLD, darkcolor=GOLD, thickness=5)
    bar = ttk.Progressbar(foot, style="J.Horizontal.TProgressbar", maximum=100)
    bar.pack(fill="x", pady=6)
    log = tk.Text(foot, height=7, highlightthickness=0, bg="#080b0f", fg=DIM, relief="flat", font=("Consolas", 9), state="disabled", padx=10, pady=8, wrap="word")
    log.pack(fill="both", expand=True)

    def newer():
        try:
            with urllib.request.urlopen(LATEST, timeout=8) as r:
                events.put(("latest", r.read(40).decode().strip()))
        except (OSError, ValueError):
            pass
    threading.Thread(target=newer, daemon=True).start()
    show_all()
    pump()
    root.update_idletasks()
    w = int(940 * max(1.0, root.winfo_fpixels("1i") / 96))
    root.geometry(f"{w}x{min(root.winfo_reqheight(), root.winfo_screenheight() - 90)}+60+30")
    return root


if __name__ == "__main__":
    if "--check" in sys.argv:
        for n, step in enumerate(Setup(first_folder()).steps(), 1):
            print(n, step[0], "=>", step[2]() or "아직")
    else:
        window().mainloop()
