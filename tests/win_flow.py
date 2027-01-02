# -*- coding: utf-8 -*-
"""Windows 에서 실제 확인 (직접 실행): python tests/win_flow.py [open]

키보드와 마우스를 45초 넘게 쉬면 그림판을 열어 다음 일이 창을 기다리는지 보고, 말 한마디로 Claude Code 에 요청을 보내 답까지 받는다."""
import os, sys, time, importlib.machinery, importlib.util, ctypes, tempfile
from pathlib import Path
os.environ["QT_QPA_PLATFORM"] = "offscreen"
root = Path(__file__).resolve().parent.parent; sys.path.insert(0, str(root)); os.chdir(root); sys.stdout.reconfigure(encoding="utf-8")
os.environ["JARVIS_OUTPUT"] = tempfile.mkdtemp()
l = importlib.machinery.SourceFileLoader("holo", str(root / "jarvis.pyw")); holo = importlib.util.module_from_spec(importlib.util.spec_from_loader("holo", l)); l.exec_module(holo)
import core, pcdo
app = holo.QApplication([])
core.save_settings = lambda s: None
w = holo.Hologram({**core.DEFAULTS, "speak": False, "wake": None, "hide_after": 0, "board": False}, core.load_tools())
w.core.log_file = Path(os.environ["JARVIS_OUTPUT"]) / "log.jsonl"
w.show()
class L(ctypes.Structure): _fields_ = [("c", ctypes.c_uint), ("t", ctypes.c_uint)]
u = ctypes.WinDLL("user32")
def idle():
    i = L(8, 0); u.GetLastInputInfo(ctypes.byref(i)); return ((ctypes.windll.kernel32.GetTickCount() - i.t) & 0xFFFFFFFF) / 1000
e = time.time() + 900
while idle() < 45:
    if time.time() > e: print("BUSY"); os._exit(3)
    time.sleep(1)
def run(sec, done):
    t = time.time()
    while time.time() - t < sec and not done():
        app.processEvents(); time.sleep(.02)
    return round(time.time() - t, 1)
# 1. 프로그램을 연 뒤 창이 앞에 나올 때까지 기다렸다가 다음 일
before = {r[0] for r in pcdo.windows()}
real, did = pcdo.run, []
pcdo.run = lambda d: real(d) if d.kind == "open" else did.append((d.label, [(r[1], r[2]) for r in pcdo.windows()][:1])) or "했습니다."
w.queue = [holo.Step("전체 선택해 줘")]
w.command("그림판 열어 줘")
print("그림판 다음 단계", run(25, lambda: did or not w.queue), did, flush=True)
for r in pcdo.windows():
    if r[0] not in before and r[1].lower() == "mspaint": u.PostMessageW(ctypes.c_void_p(r[0]), 0x10, 0, 0)
pcdo.run = real
w.scene.set_state("idle", ""); w.popup.past.clear(); run(2, lambda: False)
if "open" in sys.argv: os._exit(0)      # 창 기다리기만 확인
# 2. 바탕화면만 보이는 상태에서 말 한마디
pcdo.press((0x5B, 0x4D)); time.sleep(1)
w.spoken_command("클로드 코드 프로그램 실행해서, 새 채팅 화면을 열고, 도구를 쓰지 말고 3박 4일 일본 여행지 한 곳과 날짜별 일정을 네 줄로 짜서 알려 줘", None, whole=True)
print("답까지", run(100, lambda: len(w.popup.past) > 0), "초", [p["text"] for p in w.popup.past], "맨 앞:", pcdo.windows()[:1], flush=True)
print(w.core.log_file.read_text(encoding="utf-8"))
os._exit(0)
