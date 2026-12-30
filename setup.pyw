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
AGENTS = {"claude": ("Claude Code", "@anthropic-ai/claude-code"), "codex": ("Codex", "@openai/codex"), "copilot": ("GitHub Copilot", "@github/copilot")}
WORK = f"https://github.com/{REPO.split('/')[0]}/Benjamin-Work"
EAR = ("silero_vad.onnx", "model.int8.onnx", "tokens.txt")
VOICE = ("duration_predictor.int8.onnx", "text_encoder.int8.onnx", "vector_estimator.int8.onnx", "vocoder.int8.onnx",
         "tts.json", "unicode_indexer.bin", "voice.bin")


def first_folder():
    here = Path(__file__).resolve().parent
    if (here / "jarvis.pyw").exists():
        return here
    known = Path("C:/AI_프로그램/jarvis-holo")
    return known if WINDOWS and known.exists() else Path.home() / "Jarvis"


def fetch(url, out, wait=60):
    """받는다. 회사 프록시나 인증서 때문에 파이썬이 못 받으면 Windows 설정을 그대로 쓰는 PowerShell 로 다시 받는다"""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers={"Accept": "application/vnd.github.raw, */*", "User-Agent": "setup"}), timeout=wait) as r, open(out, "wb") as f:
            shutil.copyfileobj(r, f)
    except (OSError, ValueError) as e:
        if not WINDOWS:
            raise
        env = {**os.environ, "J_URL": url, "J_OUT": str(out)}
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "$ProgressPreference='SilentlyContinue';[Net.ServicePointManager]::SecurityProtocol='Tls12';$p=[Net.WebRequest]::GetSystemWebProxy();"
                            "$p.Credentials=[Net.CredentialCache]::DefaultCredentials;[Net.WebRequest]::DefaultWebProxy=$p;Invoke-WebRequest -UseBasicParsing -Uri $env:J_URL -OutFile $env:J_OUT "
                            f"-TimeoutSec {wait}"], capture_output=True, stdin=subprocess.DEVNULL, env=env, creationflags=HIDE)
        if r.returncode or not Path(out).exists():
            raise OSError(f"GitHub 에서 받지 못했습니다. ({e})") from None


def newest():
    """GitHub 의 최신 버전 번호. 한 주소가 막혀 있으면 다른 주소로 묻는다"""
    with tempfile.TemporaryDirectory() as t:
        for url in (LATEST, f"https://api.github.com/repos/{REPO}/contents/VERSION"):
            try:
                fetch(url, Path(t) / "v", 8)
                v = (Path(t) / "v").read_text(encoding="utf-8", errors="replace").strip()
                if re.fullmatch(r"\d+(\.\d+)+", v):
                    return v
            except OSError:
                pass
    raise OSError("GitHub 의 최신 버전을 확인하지 못했습니다.")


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
            try:
                fetch(ZIP, pack)
            except OSError as e:
                raise RuntimeError(f"{e}\n브라우저로 https://github.com/{REPO} 를 열어 Code → Download ZIP 으로 받은 뒤, '받아 둔 ZIP 으로 업데이트'를 눌러 주세요.") from None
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
                    try:                                         # 내가 등록한 업무는 그대로 두고 새로 생긴 업무만 더한다
                        mine = json.loads(out.read_text(encoding="utf-8-sig"))
                        have = {t["name"] for t in mine}
                        mine += [t for t in json.loads(data) if t["name"] not in have]
                        data = json.dumps(mine, ensure_ascii=False, indent=2).encode("utf-8")
                    except (ValueError, KeyError, TypeError):
                        out = out.with_name("tools.new.json")
                        self.log("tools.json 을 읽지 못해 그대로 두고, 새 파일은 tools.new.json 으로 넣었습니다.")
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(data)

    def update(self, pack=None):
        """새 프로그램을 받고, 필요한 부품이 달라졌으면 함께 설치한다. pack: 브라우저로 받아 둔 ZIP"""
        need = self.folder / "requirements.txt"
        old = need.read_bytes() if need.exists() else b""
        if pack:
            with zipfile.ZipFile(pack) as z:
                if not any(n.partition("/")[2] == "jarvis.pyw" for n in z.namelist()):
                    raise RuntimeError("자비스 ZIP 이 아닙니다. GitHub 저장소의 Code → Download ZIP 으로 받은 파일을 골라 주세요.")
            self.unpack(pack)
            self.log(f"버전 {self.version()} 을 넣었습니다.")
        else:
            self.get_program()
        if need.read_bytes() != old or not self.has_packages():
            self.get_packages()

    def register_mcp(self):
        """Copilot 의 도구 목록에 자비스를 넣는다 (사용자 설정 ~/.copilot)"""
        path = self.agent_path("copilot")
        if not path:
            raise RuntimeError("먼저 2번에서 Copilot CLI 를 설치해 주세요.")
        subprocess.run([path, "mcp", "remove", "jarvis"], capture_output=True, stdin=subprocess.DEVNULL, creationflags=HIDE)
        r = subprocess.run([path, "mcp", "add", "jarvis", "--", str(self.python()), str(self.folder / "jarvis_mcp.py")], capture_output=True, stdin=subprocess.DEVNULL, creationflags=HIDE)
        if r.returncode:
            raise RuntimeError("등록하지 못했습니다. 회사의 MCP 정책을 확인해 주세요.\n" + (r.stdout + r.stderr).decode("utf-8", "replace").strip()[-300:])
        self.log("등록했습니다. Copilot CLI 를 새로 열고 '자비스로 오늘 일정 확인해 줘'라고 해 보세요.")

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

    def get_precise(self):
        self.need("program", "venv", "packages")
        self.log("더 정확하게 듣는 모델을 받는 중 (약 940MB)")
        self.models("precise")

    # ── 8 AI 연결 ──
    def agent_path(self, kind):
        if p := shutil.which(kind):
            return p[:-4] + ".cmd" if p.lower().endswith(".ps1") else p
        for p in (Path(os.environ.get("APPDATA", "")) / "npm" / f"{kind}.cmd", Path.home() / ".local" / "bin" / f"{kind}.exe",
                  Path(os.environ.get("LOCALAPPDATA", "")) / "Microsoft" / "WinGet" / "Links" / f"{kind}.exe"):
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

    @staticmethod
    def node():
        try:
            out = subprocess.run(["node", "-v"], capture_output=True, creationflags=HIDE).stdout.decode()
            return int(re.match(r"v(\d+)", out)[1])
        except (OSError, TypeError):
            return 0

    def login(self, kind, wait):
        """로그인은 사용자가 직접 한다. wait: 이 창에서 끝날 때까지 기다린다 (한 번에 하는 파일)"""
        command = [self.agent_path(kind), *(["auth", "login"] if kind == "claude" else ["login"])]
        if wait:
            subprocess.run(command)
        else:
            subprocess.Popen(command, creationflags=0x10 if WINDOWS else 0)

    def connect(self, kind, wait=False):
        self.need("program")
        title = AGENTS[kind][0]
        if not self.agent_path(kind):
            npm = shutil.which("npm")
            if kind == "copilot" and (not npm or self.node() < 22) and shutil.which("winget"):
                self.log("GitHub Copilot CLI 설치 중 (winget)")
                self.run(["winget", "install", "-e", "--id", "GitHub.Copilot", "--accept-source-agreements", "--accept-package-agreements"])
                if not self.agent_path(kind):
                    raise RuntimeError("설치했습니다. 이 창을 닫았다가 다시 연 뒤 Copilot 을 한 번 더 눌러 주세요.")
                return self.connect(kind, wait)
            if not npm:
                webbrowser.open("https://nodejs.org/")
                raise RuntimeError(f"{title} 설치에는 Node.js 가 필요합니다. 열린 페이지에서 설치한 뒤 다시 눌러 주세요.")
            self.log(f"{title} 설치 중")
            self.run([npm, "install", "-g", AGENTS[kind][1]])
        if kind == "copilot":                             # 로그인 상태를 묻는 명령이 없어 실제로 한 번 물어본다
            self.need("program", "venv")
            self.log("GitHub Copilot 에 한 번 물어 연결을 확인하는 중입니다. (크레딧을 조금 씁니다)")
            r = subprocess.run([str(self.python()), str(self.folder / "brain.py"), "check", "copilot"], capture_output=True, stdin=subprocess.DEVNULL, creationflags=HIDE)
            said = r.stdout.decode("utf-8", "replace").strip()
            self.log(said)
            if r.returncode and "로그인이 필요" in said:
                if wait == "again":
                    raise RuntimeError("로그인이 끝나지 않았습니다. 이 파일을 다시 눌러 로그인해 주세요.")
                self.log("회사에서 Copilot 을 쓰는 계정으로 로그인해 주세요. 끝나면 저절로 이어집니다." if wait else "로그인 창을 엽니다. 회사에서 Copilot 을 쓰는 계정으로 로그인한 뒤, 이 단추를 다시 눌러 주세요.")
                self.login(kind, wait)
                return self.connect(kind, "again") if wait else None
            if r.returncode:
                self.settings(agent="handoff")
                raise RuntimeError(said.splitlines()[0] + " 우선 말씀하신 내용을 Copilot 창으로 넘기는 방식으로 설정했습니다.")
        elif not self.agent_ready(kind):
            if wait == "again":
                raise RuntimeError("로그인이 끝나지 않았습니다. 이 파일을 다시 눌러 로그인해 주세요.")
            self.log(f"{title} 로그인 창을 엽니다. 로그인은 직접 해 주세요. " + ("끝나면 저절로 이어집니다." if wait else "끝나면 이 단추를 다시 누르면 연결됩니다."))
            self.login(kind, wait)
            return self.connect(kind, "again") if wait else None
        others = [k for k in ("claude", "codex") if k != kind and self.agent_ready(k)]
        change = {"agent": "auto" if others and kind != "copilot" else kind}
        if self.folder.parent.name == "AI_프로그램" and not self.settings().get("projects_root"):
            change["projects_root"] = str(self.folder.parent)
        self.settings(**change)
        self.log(f"{title} 를 연결했습니다." + (" 이제 Claude Code 를 먼저 쓰고, 한도가 차면 Codex 가 이어받습니다." if change["agent"] == "auto" else "") + " 자비스가 켜져 있으면 종료했다가 다시 실행해 주세요.")

    # ── 11 현황판, 12 회사 PC ──
    def share_role(self):
        try:
            return json.loads((self.folder / "share" / ".device").read_text(encoding="utf-8"))["role"]
        except (OSError, ValueError, KeyError):
            return ""

    def connect_share(self, url, role):
        self.need("program", "venv")
        if not shutil.which("git"):
            webbrowser.open("https://git-scm.com/downloads/win")
            raise RuntimeError("git 이 필요합니다. 열린 페이지에서 설치한 뒤 다시 눌러 주세요.")
        try:
            self.run([self.python(), self.folder / "share.py", "init", url.strip(), "--role", role])
        except RuntimeError:
            raise RuntimeError("연결하지 못했습니다. 아래 안내를 확인해 주세요. 저장소가 없으면 '저장소 만들기'에서 비공개로 만들면 됩니다.") from None

    def company_mode(self):
        """회사 PC: 외부 AI 와 카메라를 끄고 Copilot 만 쓴다"""
        self.need("program")
        self.settings(agent="copilot", camera_allowed=False, projects_root="")
        self.log("외부 AI(Claude, Codex)와 카메라를 껐습니다. 일정, 메일, 프로그램 상태 같은 기본 기능은 바로 쓸 수 있고, 8단계에서 Copilot 을 연결하면 자유로운 지시도 됩니다.")

    # ── 한 번에 하기 (company.bat, home.bat) ──
    def powershell(self, script, **env):
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script], capture_output=True, stdin=subprocess.DEVNULL,
                           env={**os.environ, **env}, creationflags=HIDE, timeout=60)
        return r.stdout.decode("utf-8", "replace").strip()

    def find_install(self):
        """이미 설치한 자비스가 있으면 그 폴더. 켜져 있는 것, 바탕화면 바로가기 순서로 찾는다"""
        here = Path(os.environ.get("J_HERE") or self.folder)      # 배트 파일이 들어 있는 폴더
        if (here / "jarvis.pyw").exists() and (here / ".venv").exists():
            return here
        if self.python().exists() or not WINDOWS:
            return self.folder
        found = self.powershell("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\"|%{if($_.CommandLine -match '([A-Za-z]:[^\"]*?)[\\\\/]jarvis\\.pyw'){$Matches[1]}};"
                                "if(Test-Path $env:J_LINK){(New-Object -ComObject WScript.Shell).CreateShortcut($env:J_LINK).WorkingDirectory}", J_LINK=str(self.desktop() / "자비스.lnk"))
        for line in found.splitlines():
            if line.strip() and (Path(line.strip()) / "jarvis.pyw").exists():
                return Path(line.strip())
        return self.folder

    def stop_jarvis(self):
        """켜져 있는 자비스를 끈다. 자비스는 한 번에 하나만 켜진다. 다른 파이썬 프로그램은 건드리지 않는다"""
        if WINDOWS:
            self.powershell("Get-CimInstance Win32_Process -Filter \"Name like 'python%'\"|?{$_.CommandLine -match '(^|[\\s\"\\\\/])jarvis\\.pyw'}|%{Stop-Process -Id $_.ProcessId -Force}")

    def spare(self, temp):
        """GitHub 가 막혔을 때 쓸 ZIP: 브라우저로 받아 둔 것이나, 이 파일이 들어 있던 압축 푼 폴더"""
        here = Path(os.environ.get("J_HERE") or Path(__file__).parent).resolve()
        if (here / "jarvis.pyw").exists() and here != self.folder.resolve():
            out = Path(temp) / "here.zip"
            with zipfile.ZipFile(out, "w") as z:
                for p in here.rglob("*"):
                    rel = p.relative_to(here)
                    if p.is_file() and rel.parts[0] not in (".git", ".venv", "models", "output", "backups", "__pycache__", "settings.json"):
                        z.write(p, Path("x") / rel)
            return out
        zips = sorted((Path.home() / "Downloads").glob("Benjamin-main*.zip"), key=lambda p: p.stat().st_mtime)
        return zips[-1] if zips else None

    def refresh(self):
        try:
            self.update()
        except RuntimeError as e:
            if self.has_program() and "명령이 실패" in str(e):      # 프로그램은 받았고 부품 설치에서 막혔다
                raise
            with tempfile.TemporaryDirectory() as t:
                pack = self.spare(t)
                if not pack:
                    raise
                self.log("GitHub 에서 바로 받지 못해, 받아 둔 파일로 업데이트합니다.")
                self.update(pack)

    def one_click(self, place):
        """업데이트부터 AI 연결, 실행, 진단까지. 한 가지가 막혀도 나머지는 계속하고, 막힌 것을 알려 준다"""
        self.folder = self.find_install()
        self.log(f"설치 폴더: {self.folder}")
        kind = "copilot" if place == "company" else "claude"
        parts = [("실행 환경", self.make_venv, lambda: self.python().exists()), ("필요한 부품", self.get_packages, self.has_packages), ("귀 모델", lambda: self.models("ear"), lambda: self.has("ear", EAR)),
                 ("목소리 모델", lambda: self.models("voice"), lambda: self.has("voice", VOICE)), ("바탕화면 바로가기", self.make_shortcut, self.has_shortcut)]
        jobs = [("켜져 있던 자비스 끄기", self.stop_jarvis), ("최신 버전 받기", self.refresh)] + [(n, lambda f=f, ok=ok: ok() or f()) for n, f, ok in parts]
        jobs += [("회사 PC 설정", self.company_mode)] if place == "company" else []
        jobs += [(f"{AGENTS[kind][0]} 연결", lambda: self.connect(kind, True)), ("자비스 켜기", self.launch)]
        result = []
        for n, (name, job) in enumerate(jobs, 1):
            self.log(f"\n[{n}/{len(jobs)}] {name}")
            try:
                job()
                result.append((True, name, f"버전 {self.version()}" if name == "최신 버전 받기" else ""))
            except Exception as e:                       # 하나가 막혀도 할 수 있는 데까지 한다
                self.log(f"막힘: {e}")
                result.append((False, name, str(e)))
        bad = [r for r in result if not r[0]]
        text = "모두 끝났습니다. '벤자민'이라고 부르거나 Ctrl + Alt 를 누른 채 말씀해 주세요." if not bad else f"{len(result)}가지 중 {len(bad)}가지가 막혔습니다. 나머지는 됐습니다."
        text += "\n\n" + "\n".join(f"{'○' if ok else '✕'} {name}" + (f": {why}" if why else "") for ok, name, why in result)
        if self.python().exists() and (self.folder / "doctor.py").exists():
            self.log("\n마지막으로 자가 진단을 합니다. 1분쯤 걸립니다.")
            try:
                r = subprocess.run([str(self.python()), "-X", "utf8", str(self.folder / "doctor.py"), "--print"], capture_output=True, stdin=subprocess.DEVNULL, cwd=self.folder, timeout=300, creationflags=HIDE)
                text += "\n\n[자가 진단]\n" + r.stdout.decode("utf-8", "replace").strip()
            except (OSError, subprocess.TimeoutExpired) as e:
                text += f"\n\n[자가 진단] 하지 못했습니다: {e}"
        try:
            out = self.folder / "output" / "설치결과.txt"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8-sig")
            if WINDOWS:
                os.startfile(out)
        except OSError:
            pass
        self.log("\n" + text)
        return not bad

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
        agent = lambda: {"auto": "자동 전환", "turn": "번갈아 쓰기", "handoff": "Copilot 창으로 넘기기", **{k: v[0] + " 연결됨" for k, v in AGENTS.items()}}.get(self.settings().get("agent", ""), "")
        company = lambda: self.settings().get("agent") in ("copilot", "handoff") and self.settings().get("camera_allowed") is False and "적용됨"
        return [
            ("프로그램 받기", "GitHub 에서 최신 자비스를 받습니다", lambda: self.has_program() and f"버전 {self.version() or '이전'}", self.get_program, "받기", True),
            ("실행 환경", "자비스 전용 Python 공간을 만듭니다", lambda: self.python().exists(), self.make_venv, "만들기", True),
            ("필요한 부품", "화면·음성·손 인식 부품", self.has_packages, self.get_packages, "설치", True),
            ("귀 · 벤자민 호출", "이름을 듣고 말을 알아듣는 모델, 설치 후 약 230MB", lambda: self.has("ear", EAR), lambda: self.models("ear"), "받기", True),
            ("목소리", "한국어 목소리 21가지, 설치 후 약 140MB", lambda: self.has("voice", VOICE), lambda: self.models("voice"), "받기", True),
            ("손동작 (선택)", "카메라로 폴더를 가리켜 여는 모델", lambda: self.has("", ("hand_landmarker.task",)), lambda: self.models("hand"), "받기", True),
            ("정밀 귀 (권장)", "뭉개진 발음도 더 잘 듣습니다, 약 940MB. 메모리를 1~1.5GB 씁니다",
             lambda: self.has("precise", ("decoder.int8.onnx", "encoder.int8.onnx", "conv_frontend.onnx", "tokenizer/vocab.json")), self.get_precise, "받기", True),
            ("AI 업무 비서 연결 (선택)", "둘 이상 연결하면 한도가 찰 때 이어받습니다. 대화와 읽은 파일은 해당 회사로 전송됩니다", agent,
             [(v[0].split()[0].replace("GitHub", "Copilot"), lambda k=k: self.connect(k)) for k, v in AGENTS.items()], "", False),
            ("바탕화면 바로가기", "더블클릭으로 자비스를 부릅니다", self.has_shortcut, self.make_shortcut, "만들기", True),
            ("자동 시작 (선택)", "Windows 를 켜면 숨은 채 대기합니다", lambda: self.autostart() and "켜짐", self.toggle_autostart, "켜기/끄기", False),
            ("업무 현황판 공유 (선택)", "비공개 저장소로 집과 회사, 여러 AI 가 한 일을 이어받습니다",
             lambda: {"home": "집 PC", "company": "회사 PC · 받기 전용"}.get(self.share_role(), ""), [("만들기", None), ("집 PC", "home"), ("회사 PC", "company")], "", False),
            ("회사 PC 설정 (회사에서만)", "외부 AI 와 카메라를 끄고 Copilot 만 씁니다", company, self.company_mode, "적용", False),
        ]


def window():
    import tkinter as tk
    from tkinter import filedialog, simpledialog, ttk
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

    def share_button(role):
        if role is None:
            webbrowser.open(f"https://github.com/new?name={WORK.rsplit('/', 1)[1]}&visibility=private")
            now.config(text="열린 페이지에서 Private 인지 확인하고 Create repository 를 누른 뒤, '집 PC'를 눌러 주세요.", fg=GOLD)
            return
        url = simpledialog.askstring("업무 현황판", "비공개 저장소 주소" + ("\n회사 PC는 받기 전용으로 연결합니다." if role == "company" else ""), initialvalue=WORK, parent=root)
        if url:
            work([("업무 현황판", lambda: s.connect_share(url, role))])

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
        c.grid(row=i // 2, column=i % 2, sticky="nsew", padx=6, pady=4)
        c.columnconfigure(1, weight=1)
        mark = label(c, "○", 13, DIM)
        mark.grid(row=0, column=0, padx=(12, 6), pady=(9, 0))
        label(c, f"{i + 1}. {name}", 11, bold=True).grid(row=0, column=1, sticky="w", pady=(9, 0))
        state = label(c, "", 9, DIM)
        state.grid(row=0, column=2, padx=12, pady=(9, 0), sticky="e")
        label(c, desc, 9, DIM, wraplength=165 if isinstance(run, list) else 310).grid(row=1, column=1, sticky="w", pady=(2, 10))
        side = tk.Frame(c, bg=CARD)
        side.grid(row=1, column=2, padx=12, pady=(2, 10), sticky="e")
        if not isinstance(run, list):
            acts = [(text, lambda i=i: work([(s.steps()[i][0], s.steps()[i][3])]))]
        elif name.startswith("AI"):
            acts = [(t, lambda t=t, f=f: work([(t + " 연결", f)])) for t, f in run]
        else:
            acts = [(t, lambda r=r: share_button(r)) for t, r in run]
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
    log = tk.Text(foot, height=5, highlightthickness=0, bg="#080b0f", fg=DIM, relief="flat", font=("Consolas", 9), state="disabled", padx=10, pady=8, wrap="word")
    log.pack(fill="both", expand=True)

    def newer():
        try:
            events.put(("latest", newest()))
        except (OSError, ValueError):
            pass
    threading.Thread(target=newer, daemon=True).start()
    show_all()
    pump()
    root.update_idletasks()
    w = int(940 * max(1.0, root.winfo_fpixels("1i") / 96))
    root.geometry(f"{w}x{min(root.winfo_reqheight(), root.winfo_screenheight() - 90)}+60+30")
    return root


def do(name):
    """자비스 대시보드가 맡기는 일. 진행 상황을 글로 내보낸다"""
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    s = Setup(first_folder(), lambda t: print(t, flush=True), lambda p: None)
    try:
        if name == "newest":
            print(newest())
        elif name == "update":
            s.update()
        elif name == "zip":
            s.update(sys.argv[sys.argv.index("--do") + 2])
        elif name in AGENTS:
            s.connect(name)
        elif name in ("company-all", "home-all"):
            return 0 if s.one_click(name[:-4]) else 1
        elif name == "company":
            s.company_mode()
        elif name == "precise":
            s.get_precise()
        elif name == "mcp":
            s.register_mcp()
        else:
            raise RuntimeError("모르는 작업입니다.")
    except (RuntimeError, OSError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as e:
        print(e)
        return 1
    return 0


if __name__ == "__main__":
    if "--do" in sys.argv:
        sys.exit(do(sys.argv[sys.argv.index("--do") + 1]))
    if "--check" in sys.argv:
        for n, step in enumerate(Setup(first_folder()).steps(), 1):
            print(n, step[0], "=>", step[2]() or "아직")
    else:
        window().mainloop()
