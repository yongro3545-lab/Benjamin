# -*- coding: utf-8 -*-
"""AI 없이 하는 일: 일정, 알림, 말 나누기, 발음 기억, 마이크 진단"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

TMP = Path(tempfile.mkdtemp())
os.environ["JARVIS_OUTPUT"] = str(TMP)
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import agenda
import brain
import core
import mic
import pcinfo
from wake import learn, match

NOW = dt.datetime(2026, 12, 29, 14, 0)                 # 화요일


class Test(unittest.TestCase):
    def setUp(self):
        agenda.FILE = TMP / "schedule.json"
        agenda.FILE.unlink(missing_ok=True)

    def test_when(self):
        for text, want in {"내일 오후 2시 회의": "12-30 14:00 회의", "내일 열 시 반 회의": "12-30 10:30 회의", "한 시간 삼십 분 뒤에 전화": "12-29 15:30 전화",
                           "다음 주 월요일 오전 9시 주간 회의": "01-04 09:00 주간 회의", "금요일 3시 보고": "01-01 15:00 보고", "1월 5일 출장": "01-05 00:00 출장",
                           "오후 세 시 이십 분에 전화": "12-29 15:20 전화", "내일 3시간 교육": "12-30 00:00 3시간 교육"}.items():
            when, _, rest = agenda.read(text, NOW)
            self.assertEqual(f"{when:%m-%d %H:%M} {rest}", want, text)
        self.assertIsNone(agenda.read("회의 있어", NOW)[0])

    def test_add_ask_cancel(self):
        now = dt.datetime.now().replace(second=0, microsecond=0)
        self.assertIn("내일 오후 2시, 팀 회의 일정", agenda.add("일정 추가해 줘 내일 오후 2시 팀 회의"))
        self.assertIn("알아듣지 못", agenda.add("일정 추가해 줘 회의"))
        self.assertIn("팀 회의", pcinfo.schedule("내일 일정 알려 줘"))
        self.assertIn("일정이 없습니다", pcinfo.schedule("모레 일정 알려 줘"))
        self.assertIn("팀 회의, 지웠", agenda.cancel_last())
        self.assertIn("알려 드리겠습니다. 커피", agenda.add("10분 뒤에 알려 줘 커피", alarm=True, now=now))
        self.assertEqual(agenda.due(now + dt.timedelta(minutes=9)), [])
        self.assertEqual([r["title"] for r in agenda.due(now + dt.timedelta(minutes=10))], ["커피"])
        self.assertEqual(agenda.due(now + dt.timedelta(minutes=11)), [])           # 한 번만 알린다

    def test_right_job(self):
        c = core.Core({**core.DEFAULTS}, core.load_tools(), lambda k, d: None, TMP / "log")
        ran = []
        c.run_tool = lambda name, args: ran.append((name, args)) or "ok"
        for text, want in {"내일 일정 알려줘": "schedule", "오늘 회의 있어": "schedule", "메일 확인해줘": "mail", "김부장 메일 찾아 줘": "mail", "화면 정리해 줘": "look", "아침 브리핑 해 줘": "brief", "오늘 한 일 정리해 줘": "day", "프로그램 상태 알려줘": "apps", "엑셀 켜져 있어": "apps",
                           "작업 현황 알려줘": "work", "지금 작업하고 있는 상황 알려줘": "work", "코파일럿 사용량 알려줘": "usage", "깃허브 토큰 얼마나 썼어": "usage",
                           "메모해줘 내일 확인": "memo_add", "남은 일 알려줘": "share_list"}.items():
            c.ask(text)
            self.assertEqual(ran[-1][0], want, text)
            core.build(c.tools[want], ran[-1][1])
        self.assertIn("AI 가 연결되어 있지 않아", c.ask("보고서 요약해줘"))

    def test_learn_my_voice(self):
        new, bad = learn(["변자미", "벤자민", "비타민", "밴드민", "오늘 회의"], ["벤자민"])
        self.assertEqual(new, ["밴드민"])
        self.assertIn("비타민", bad)
        self.assertNotIn("벤자민", new + bad)
        self.assertIsNone(match("면자미 몇 시야", ["벤자민"], heard=[]))
        self.assertEqual(match("면자미 몇 시야", ["벤자민"], heard=["면자미"]), "몇 시야")
        self.assertEqual(match("면 자미", ["벤자민"], heard=["면자미"]), "")
        self.assertIsNone(match("면자미술관 갔어", ["벤자민"], heard=["면자미"]))

    def test_verdict(self):
        v = lambda *a: mic.verdict(*a)[0]
        self.assertIn("음소거", v("", (True, .9), True, True, 0, []))
        self.assertIn("열지 못", v("", None, False, False, 0, []))
        self.assertIn("전혀 들어오지", v("", (False, .9), True, True, 0, []))
        self.assertIn("너무 작", v("", None, True, False, .005, []))
        self.assertIn("다르게 듣고", v("", None, True, False, .3, [("벤츠", False)] * 4 + [("벤자민", True)]))
        self.assertIn("정상", v("", None, True, False, .3, [("벤자민", True)] * 4 + [("음", False)]))

    def test_copilot_trouble(self):
        t = lambda s: str(brain.trouble("copilot", s))
        self.assertIn("정책", t("Copilot CLI is disabled by your organization's policy"))
        self.assertIn("네트워크", t("fetch failed: self signed certificate"))
        self.assertIn("로그인", t("No authentication information found."))
        self.assertIn("한도", t("You have exhausted your budget"))

    def outlook(self, mails):
        """아웃룩 대신 쓰는 가짜 받은 편지함"""
        class Box:
            def __init__(self, rows): self.rows, self.i = rows, 0
            def Sort(self, *_): pass
            def Restrict(self, _): return Box([r for r in self.rows if r.UnRead])
            def GetFirst(self): self.i = 0; return self.GetNext()
            def GetNext(self):
                self.i += 1
                return self.rows[self.i - 1] if self.i <= len(self.rows) else None
        rows = [SimpleNamespace(Class=43, ReceivedTime=dt.datetime.now(), SenderName=a, Subject=b, Body=c, UnRead=d, Importance=1) for a, b, c, d in mails]
        app = SimpleNamespace(GetNamespace=lambda _: SimpleNamespace(GetDefaultFolder=lambda _: SimpleNamespace(Items=Box(rows))))
        old, pcinfo.outlook = pcinfo.outlook, lambda: (app, "")
        self.addCleanup(setattr, pcinfo, "outlook", old)

    def test_mail(self):
        self.outlook([("이대리", "점심", "오늘 메뉴는 국수입니다.", True), ("김부장", "실적 자료", "1월 5일까지 양식을 작성해 회신 부탁드립니다.\n-----Original Message-----\n2월 9일까지 제출 바랍니다.", True), ("박과장", "공지", "읽은 메일", False)])
        said, _, report = pcinfo.mail("메일 정리해 줘").partition("\f")
        self.assertIn("2통입니다. 기한이 적힌 것이 1통", said)
        self.assertLess(report.index("실적 자료"), report.index("점심"))              # 기한이 있는 메일이 먼저
        self.assertNotIn("2월 9일", report)
        self.assertNotIn("박과장", report)
        self.assertIn("1통", pcinfo.mail("김부장 메일 찾아 줘"))

    def test_mail_is_not_logged(self):
        c = core.Core({**core.DEFAULTS}, {"mail": {"name": "mail", "label": "메일", "keywords": ["메일"], "risk": "read", "private": True,
                      "command": [sys.executable, "-c", "print('비밀 제목\\f결과\\n비밀 본문')"]}}, lambda k, d: seen.append((k, d)), TMP / "private.jsonl")
        seen = []
        self.assertEqual(c.ask("메일"), "비밀 제목")
        self.assertIn(("report", ("결과", "비밀 본문")), seen)
        self.assertNotIn("비밀", (TMP / "private.jsonl").read_text(encoding="utf-8"))

    def test_ai_gets_text_only_after_yes(self):
        c = core.Core({**core.DEFAULTS, "agent": "copilot"}, {}, lambda k, d: None, TMP / "log")
        sent = []
        c.delegate = lambda p, *a: sent.append(p("copilot")) or ("copilot", "정리")
        c.confirm = lambda *a: False
        self.assertIn("보내지 않았", c.organize("제목", "본문"))
        self.assertEqual(sent, [])
        c.confirm = lambda *a: True
        c.organize("제목", "본문")
        self.assertIn("본문", sent[0])

    def test_copilot_bridge(self):
        import jarvis_mcp as m
        old, pcinfo.settings = pcinfo.settings, lambda: {}
        self.addCleanup(setattr, pcinfo, "settings", old)
        call = lambda: m.answer({"method": "tools/call", "params": {"name": "schedule", "arguments": {}}})["content"][0]["text"]
        self.assertIn("허용하지 않았", call())
        pcinfo.settings = lambda: {"ai_reads_pc": True}
        self.assertIn("일정", call())
        self.assertNotIn("허용하지", call())

    def test_old_tools_file(self):
        old, core.BASE = core.BASE, TMP
        self.addCleanup(setattr, core, "BASE", old)
        (TMP / "builtin.json").write_text((ROOT / "builtin.json").read_text(encoding="utf-8"), encoding="utf-8")
        (TMP / "tools.json").write_text(json.dumps([{"name": "mail", "command": ["{python}", "pcinfo.py", "mail"]}, {"name": "mine", "command": ["{python}", "my.py"]}]), encoding="utf-8")
        t = core.load_tools()
        self.assertIn("메일정리", t["mail"]["keywords"])
        self.assertIn("mine", t)

    def test_token_count(self):
        p = TMP / "t.jsonl"
        row = lambda op, i, o: json.dumps({"attributes": {"gen_ai.operation.name": op, "gen_ai.usage.input_tokens": i, "gen_ai.usage.output_tokens": o}})
        p.write_text("\n".join([row("chat", 100, 5), row("chat", 200, 7), row("invoke_agent", 300, 12), "깨진 줄"]), encoding="utf-8")
        self.assertEqual(brain.spent(p)["in"], 300)


if __name__ == "__main__":
    unittest.main()
