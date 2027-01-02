# -*- coding: utf-8 -*-
"""Windows 에서 실제 확인 (직접 실행): python tests/win_claude.py [code|chat] [기다릴 초] [폴더]

키보드와 마우스를 45초 넘게 쉬는 동안에만 Claude 프로그램에 새 채팅을 열어 짧은 시험 요청 하나를 보내고 답을 기다린다."""
import ctypes, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent)); sys.stdout.reconfigure(encoding="utf-8")
import claudeapp, pcdo
u = ctypes.WinDLL("user32")
class L(ctypes.Structure): _fields_ = [("c", ctypes.c_uint), ("t", ctypes.c_uint)]
def idle():
    l = L(8, 0); u.GetLastInputInfo(ctypes.byref(l)); return ((ctypes.windll.kernel32.GetTickCount() - l.t) & 0xFFFFFFFF) / 1000
place = sys.argv[1] if len(sys.argv) > 1 else "code"
print("설치:", claudeapp.installed(), "창:", claudeapp.window(), flush=True)
end = time.time() + float(sys.argv[2] if len(sys.argv) > 2 else 300)
while idle() < 45:
    if time.time() > end: print("BUSY"); sys.exit(3)
    time.sleep(1)
pcdo.press((WIN := 0x5B, 0x4D)); time.sleep(1)               # 바탕화면만 보이는 상태에서 시작한다
ask = claudeapp.parse(f"클로드{' 코드' if place == 'code' else ''} 실행해서 새 채팅 열고 시험 {time.strftime('%H%M%S')}입니다. 도구를 쓰지 말고 일본 도시 세 곳만 한 줄로 알려 줘")
since = t = time.time()
did = claudeapp.start(ask, sys.argv[3] if len(sys.argv) > 3 else "")
print("결과:", did, f"{time.time() - t:.1f}초", "칸:", repr(claudeapp.focused()[:60]), flush=True)
if did == "sent" and place == "code":
    claudeapp.wait_answer(ask.request, since, lambda *a: print("답:", a, f"{time.time() - t:.1f}초"), limit=120)
print("END")
