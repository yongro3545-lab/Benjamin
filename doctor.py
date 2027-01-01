# -*- coding: utf-8 -*-
"""자가 진단: 하나씩 실제로 해 보고 무엇이 막혔는지, 어떻게 풀지 알려 준다. AI 연결이나 인터넷이 없어도 된다.

python doctor.py   자비스가 켜지지 않을 때 (check.bat). 결과를 output 폴더에 저장하고 연다. 메일이나 문서 내용은 적지 않는다."""
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import guard

BASE = Path(__file__).resolve().parent
WINDOWS = sys.platform == "win32"
PARTS = ("PySide6", "numpy", "sherpa_onnx", "sounddevice") + (("comtypes",) if WINDOWS else ())
MODELS = (("ear", ("silero_vad.onnx", "model.int8.onnx", "tokens.txt"), "이름을 듣는 모델", "설치 대시보드 4번 '받기'", True), ("voice", ("vocoder.int8.onnx", "voice.bin"), "목소리 모델", "설치 대시보드 5번 '받기'", True),
          ("precise", ("decoder.int8.onnx",), "정밀 귀", "내 발음 학습 → 정밀 귀 받기 (없어도 됩니다)", False))
JOBS = (("작업 현황", ["pcinfo.py", "work"]), ("프로그램 상태", ["pcinfo.py", "apps", ""]), ("일정 확인", ["pcinfo.py", "schedule", "오늘"]), ("할 일", ["extra.py", "todo"]), ("메모", ["notes.py", "read"]))
SECRET = re.compile(r"(?i)[A-Z]:\\Users\\[^\\\s\"']+")


def memory():
    """자비스가 지금 쓰는 메모리 (MB). 모르면 None"""
    try:
        if not WINDOWS:
            return int(re.search(r"VmRSS:\s+(\d+)", Path("/proc/self/status").read_text())[1]) // 1024
        import ctypes
        from ctypes import wintypes as w

        class M(ctypes.Structure):
            _fields_ = [("cb", w.DWORD), ("faults", w.DWORD)] + [(n, ctypes.c_size_t) for n in ("peak", "rss", "a", "b", "c", "d", "page", "ppage")]
        m, k = M(), ctypes.windll.kernel32
        m.cb = ctypes.sizeof(M)
        k.GetCurrentProcess.restype = w.HANDLE
        k.K32GetProcessMemoryInfo.argtypes = [w.HANDLE, ctypes.c_void_p, w.DWORD]
        return m.page // 2**20 if k.K32GetProcessMemoryInfo(k.GetCurrentProcess(), ctypes.byref(m), m.cb) else None
    except (OSError, TypeError, AttributeError):
        return None


def job(command, wait=40):
    """기본 업무를 실제로 실행한다: (됨, 걸린 시간, 오류)"""
    import core
    exe, t = re.sub(r"pythonw(\.exe)?$", r"python\1", sys.executable, flags=re.I), time.monotonic()
    try:
        p = core.launch([exe, str(BASE / command[0]), *command[1:]], cwd=BASE, env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
        try:
            out, err = p.communicate(timeout=wait)
        except subprocess.TimeoutExpired:
            p.kill()
            p.communicate()
            return False, wait, f"{wait}초 안에 끝나지 않음", ""
        why = (core.decode(err).splitlines() or [f"종료 코드 {p.returncode}"])[-1]
        return p.returncode == 0, time.monotonic() - t, "" if p.returncode == 0 else why[:200], core.decode(out)
    except OSError as e:
        return False, time.monotonic() - t, f"실행이 막힘: {e.strerror or e}", ""


def sounds(add, w):
    if w is not None:
        ear = w.ear
        if w.ear_note:
            add(False, "마이크", w.ear_note, "대시보드 → 마이크 · 내 목소리")
        elif ear and not ear.is_alive():
            add(False, "마이크", "듣는 부분이 멎었음", "곧 스스로 다시 켭니다. 1분 뒤에도 그대로면 작업 표시줄 아이콘 → 완전히 종료 후 다시 실행")
        elif ear and ear.blocks and ear.broken:
            add(None, "마이크", f"듣는 중, 오류로 {ear.broken}번 다시 켬", "자주 생기면 쓰지 않는 프로그램을 닫아 메모리를 비우세요")
        elif ear and ear.blocks and ear.loudest == 0:
            add(False, "마이크", "열렸지만 소리가 전혀 들어오지 않음", "대시보드 → 마이크 · 내 목소리 1번에서 권한 켜기")
        else:
            add(bool(ear and ear.blocks) or None, "마이크", f"듣는 중, 지금까지 가장 큰 소리 {ear.loudest:.0%}" if ear and ear.blocks else "지금은 마이크를 열지 않음", "대시보드 → 마이크 · 내 목소리")
        if w.voice and w.voice.error:
            add(False, "목소리", w.voice.error[:160], "스피커나 헤드셋 연결 확인. 소리가 없어도 답은 팝업에 나옵니다")
        return
    try:
        import sounddevice as sd
        for kind, name in (("input", "마이크"), ("output", "스피커")):
            try:
                add(True, name, sd.query_devices(kind=kind)["name"], "")
            except Exception:
                add(False, name, "쓸 수 있는 장치가 없음", "Windows 설정 → 시스템 → 소리")
    except (ImportError, OSError) as e:
        add(False, "소리 부품", f"{type(e).__name__}: {e}", "설치 대시보드 3번 '설치'")


def rows(w=None):
    """[(됨 True/막힘 False/참고 None, 이름, 결과, 할 일)]"""
    out = []
    add = lambda ok, name, result, todo="": out.append((ok, name, SECRET.sub("(내 폴더)", str(result)), todo))
    try:
        version = (BASE / "VERSION").read_text().strip()
    except OSError:
        version = "?"
    fetch = job(["setup.pyw", "--do", "newest"], 30)
    newest = (re.findall(r"^\d+\.\d+[\d.]*$", fetch[3], re.M) or [""])[-1]
    num = lambda v: [int(x) for x in re.findall(r"\d+", v)]
    if not newest:
        add(None, "프로그램 버전", f"{version}, GitHub 최신 버전은 확인하지 못함", "브라우저로 GitHub 저장소를 열어 Code → Download ZIP 으로 받은 뒤, 대시보드 → 집 · 회사 맞추기 → '받아 둔 ZIP 으로 업데이트'")
    else:
        add(num(version) >= num(newest), "프로그램 버전", f"{version} (최신 {newest})", "대시보드 → 집 · 회사 맞추기 → 업데이트하고 다시 켜기")
    missing = [n for n in PARTS if importlib.util.find_spec(n) is None]
    add(not missing, "필요한 부품", "모두 있음" if not missing else "없음: " + ", ".join(missing), "설치 대시보드 3번 '설치'")
    for folder, files, name, todo, must in MODELS:
        ok = all((BASE / "models" / folder / f).exists() for f in files)
        add(True if ok else False if must else None, name, "있음" if ok else "없음", todo)
    try:
        probe = BASE / "output" / "probe.tmp"
        probe.parent.mkdir(exist_ok=True)
        probe.write_text("ok")
        probe.unlink()
        add(True, "저장", "자비스 폴더에 쓸 수 있음")
    except OSError as e:
        add(False, "저장", f"자비스 폴더에 쓸 수 없음: {e.strerror}", "회사 보안 프로그램이 막는지 확인하거나 다른 폴더에 설치")
    if not missing:
        sounds(add, w)
    for name, command in JOBS:
        ok, sec, why, _ = job(command)
        add(ok, f"기본 업무 · {name}", f"됨 ({sec:.1f}초)" if ok else why, "회사 보안 프로그램이 .venv 폴더의 python.exe 를 막는지 IT 부서에 확인" if "막힘" in why else "이 화면의 내용을 복사해 알려 주세요")
    if WINDOWS:
        ok, _, why, said = job(["pcinfo.py", "outlook"])
        add(None if ok and not said.startswith("연결됨") else ok, "메일 · 아웃룩", said or why, "클래식 아웃룩을 켜거나, 새 아웃룩·웹메일은 메일을 화면에 띄우고 '화면 정리해 줘'")
    try:
        import brain
        agent = json.loads((BASE / "settings.json").read_text(encoding="utf-8-sig")).get("agent", "")
        name = brain.NAMES.get(agent, brain.MODES.get(agent, ""))
        gone = agent in brain.NAMES and not brain.find(agent)
        add(None if gone or not agent else True, "AI 연결 (없어도 기본 업무는 됩니다)", f"{name} 설정됨, 프로그램은 없음" if gone else name or "연결 안 함", "대시보드 → Copilot 연결" if gone or not agent else "")
    except (OSError, ValueError):
        add(None, "설정", "settings.json 이 아직 없거나 읽을 수 없음", "")
    link = getattr(w, "link", None)
    if link and (link.linked or link.trouble):             # 보드를 쓰지 않는 PC 에서는 적지 않는다
        add(True if link.linked else None, "책상 위 보드", f"이어져 있음 (보드 프로그램 {link.version})" if link.linked else link.trouble, "" if link.linked else "USB 를 뺐다 다시 꽂기. 다른 프로그램이 쓰고 있으면 닫기")
    died = guard.deaths()
    add(not died, "갑자기 꺼진 기록 (7일)", f"{len(died)}번, 마지막 {died[-1][0]:%m-%d %H:%M} {died[-1][1]}" if died else "없음", "아래 기록을 복사해 알려 주세요")
    if w is not None and (mb := memory()):
        add(True, "자비스가 쓰는 메모리", f"{mb:,}MB")
    return out


def last_errors():
    try:
        text = guard.FILE.read_text(encoding="utf-8", errors="replace")[-2500:].strip()
    except OSError:
        return ""
    return SECRET.sub("(내 폴더)", text)


def examine(w=None):
    """(말할 요점, 자세한 결과)"""
    got = rows(w)
    bad = [r for r in got if r[0] is False]
    tell = f"{len(got)}가지를 확인했고, {len(bad)}가지가 막혀 있습니다." if bad else f"{len(got)}가지를 확인했고, 모두 정상입니다."
    tell += "".join(f"\n- {n}: {r}" + (f" → {t}" if t else "") for _, n, r, t in bad)
    body = "\n".join(f"{'○' if ok else '✕' if ok is False else '–'} {n}: {r}" + (f"\n     할 일: {t}" if t and not ok else "") for ok, n, r, t in sorted(got, key=lambda x: (x[0] is not False, x[0] is not None)))
    errors = last_errors()
    return tell, f"{time.strftime('%Y-%m-%d %H:%M')}  ○ 정상  ✕ 막힘  – 참고\n\n{body}" + (f"\n\n[최근 오류 기록]\n{errors}" if errors else "")


if __name__ == "__main__":
    if "--print" in sys.argv:                              # company.bat, home.bat 이 결과를 한 파일에 모을 때
        print("\n\n".join(examine()))
        sys.exit()
    print("자비스를 확인하고 있습니다. 1분쯤 걸립니다.", flush=True)
    said, detail = examine()
    folder = BASE / "output"
    try:
        folder.mkdir(exist_ok=True)
        path = folder / "진단결과.txt"
        path.write_text(said + "\n\n" + detail, encoding="utf-8-sig")
        if WINDOWS:
            os.startfile(path)
    except OSError:
        pass
    sys.stdout.reconfigure(errors="replace")
    print(said + "\n\n" + detail)
