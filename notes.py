# -*- coding: utf-8 -*-
"""메모 도구. 업무 프로그램을 연결할 때 참고할 예시이기도 하다: 결과를 print 하면 자비스가 읽어 준다."""
import datetime as dt
import os
import sys
from pathlib import Path

FILE = Path(os.environ.get("JARVIS_OUTPUT") or Path(__file__).resolve().parent / "output") / "memo.txt"
if sys.argv[1] == "add":
    FILE.parent.mkdir(exist_ok=True)
    with FILE.open("a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M}  {sys.argv[2]}\n")
    print("메모했습니다.")
else:
    lines = FILE.read_text(encoding="utf-8").splitlines()[-5:] if FILE.exists() else []
    print("\n".join(l[18:] for l in lines) if lines else "저장된 메모가 없습니다.")
