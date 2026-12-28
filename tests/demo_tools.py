# -*- coding: utf-8 -*-
"""연동 예시. 실제 프로그램으로 바꿀 때는 '결과를 print 하는 스크립트'만 있으면 된다."""
import datetime as dt
import os
import sys
from pathlib import Path

OUT = Path(os.environ.get("JARVIS_OUTPUT") or Path(__file__).resolve().parent / "output")
cmd = sys.argv[1]

if cmd == "sales":
    print(f"[데모 데이터] {sys.argv[2]}월 판매는 계획 100억원, 실적 97억원으로 달성률 97%입니다.")
elif cmd == "report":
    OUT.mkdir(exist_ok=True)
    path = OUT / f"주간보고_{dt.date.today():%Y%m%d}.md"
    path.write_text("# 주간보고 (초안)\n\n## 금주 실적\n- \n\n## 차주 계획\n- \n", encoding="utf-8")
    print(f"주간보고 초안을 만들었습니다: {path.name}")
elif cmd == "memo":
    OUT.mkdir(exist_ok=True)
    with (OUT / "memo.txt").open("a", encoding="utf-8") as f:
        f.write(f"{dt.datetime.now():%Y-%m-%d %H:%M}  {sys.argv[2]}\n")
    print("메모를 저장했습니다.")
else:
    sys.exit("알 수 없는 명령")
