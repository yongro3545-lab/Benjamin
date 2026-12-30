# -*- coding: utf-8 -*-
"""실행: python tests/test_core.py (추가 설치 없음)"""
import http.server
import importlib.machinery
import importlib.util
import json
import os
import socket
import sys
import tempfile
import threading
import time
import unittest
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp())
os.environ["JARVIS_OUTPUT"] = str(TMP)
sys.path.insert(0, str(ROOT))
loader = importlib.machinery.SourceFileLoader("core", str(ROOT / "core.py"))
spec = importlib.util.spec_from_loader("core", loader)
j = importlib.util.module_from_spec(spec)
loader.exec_module(j)
sys.addaudithook(j.only_local)
DEMO = json.loads((ROOT / "tests" / "tools.json").read_text(encoding="utf-8"))
for tool in DEMO:
    tool["cwd"] = "tests"
j_load = lambda: {t["name"]: t for t in DEMO}


def make(**settings):
    seen = []
    core = j.Core({**j.DEFAULTS, **settings}, j_load(), lambda k, d: seen.append((k, d)), TMP / "log.jsonl")
    return core, seen


def wait(seen, kind, sec=8):
    end = time.time() + sec
    while time.time() < end:
        for k, d in list(seen):
            if k == kind:
                return d
        time.sleep(0.02)
    raise AssertionError(f"{kind} 없음: {seen}")


def finished(core):
    assert core.busy.acquire(timeout=8)
    core.busy.release()


class Test(unittest.TestCase):
    def test_external_network_is_blocked(self):
        with self.assertRaises(PermissionError):
            socket.create_connection(("example.com", 443), 2)
        with self.assertRaises(PermissionError):
            socket.socket().connect(("8.8.8.8", 53))
        with self.assertRaises(ValueError):
            make(llm_url="https://api.openai.com/v1")

    def test_read_runs_without_confirm(self):
        core, seen = make()
        core.submit(core.ask, "11월 판매 현황 알려줘")
        self.assertIn("11월", wait(seen, "answer"))
        self.assertNotIn("confirm", [k for k, _ in seen])

    def test_write_needs_confirm(self):
        core, seen = make()
        core.submit(core.ask, "메모 RH 회의")
        cid = wait(seen, "confirm")[0]
        core.answer_confirm(cid + 1, True)
        time.sleep(0.2)
        self.assertFalse((TMP / "memo.txt").exists())
        core.answer_confirm(cid, True)
        finished(core)
        self.assertIn("RH 회의", (TMP / "memo.txt").read_text(encoding="utf-8"))
        (TMP / "memo.txt").unlink()

    def test_cancel_and_stop(self):
        for act in (lambda c, i: c.answer_confirm(i, False), lambda c, i: c.stop()):
            core, seen = make()
            core.submit(core.ask, "메모 취소할 내용")
            act(core, wait(seen, "confirm")[0])
            finished(core)
            self.assertFalse((TMP / "memo.txt").exists())

    def test_stop_kills_program(self):
        core, seen = make()
        core.tools = {"slow": {"name": "slow", "label": "느린 작업", "description": "", "keywords": ["느린"], "risk": "read",
                               "command": ["{python}", "-c", "import time; time.sleep(30)"]}}
        t0 = time.time()
        core.submit(core.ask, "느린 작업")
        while core.proc is None:
            time.sleep(0.02)
        core.stop()
        finished(core)
        self.assertLess(time.time() - t0, 5)

    def fake_agent(self, *answers):
        """진짜 AI 대신 정해진 답을 돌려주는 명령"""
        calls, answers = [], list(answers)

        def command(kind, write, *_):
            calls.append(write)
            return [sys.executable, "-c", "import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write(" + repr(answers.pop(0).encode()) + ")"]
        old, j.brain.command = j.brain.command, command
        self.addCleanup(setattr, j.brain, "command", old)
        return calls

    def test_agent_answers_without_confirm(self):
        calls = self.fake_agent("**회의**는 [열 시](x)입니다.")
        core, seen = make(agent="codex")
        core.submit(core.ask, "회의 언제야")
        self.assertEqual(wait(seen, "answer"), "회의는 열 시입니다.")
        self.assertEqual(calls, [False])

    def test_agent_chooses_pc_steps(self):
        """AI 는 순서만 정한다. 아는 말만 하고, 글 입력처럼 조심할 일은 승인을 받는다"""
        self.fake_agent("PC조작:\n1. 크롬 앞으로 가져와 줘\n- 아래로 내려 줘\n- C드라이브 포맷해 줘")
        core, seen = make(agent="claude")
        core.submit(core.ask, "크롬에서 아래쪽 좀 보자")
        self.assertEqual(wait(seen, "steps"), ["크롬 앞으로 가져와 줘", "아래로 내려 줘"])
        finished(core)
        for ok in (False, True):
            self.fake_agent("PC조작:\n메모장 앞으로 가져와 줘\n입력해 줘 안녕하세요")
            core, seen = make(agent="claude")
            core.submit(core.ask, "메모장에 인사말 써 줘")
            cid, _, detail = wait(seen, "confirm")
            self.assertIn("입력해 줘 안녕하세요", detail)
            core.answer_confirm(cid, ok)
            finished(core)
            self.assertEqual(any(x[0] == "steps" for x in list(seen)), ok)

    def live(self, *rows, code=0, wait=0):
        """답을 조금씩 내보내는 가짜 Claude"""
        body = "\n".join(json.dumps(r, ensure_ascii=False) if isinstance(r, dict) else r for r in rows) + "\n"
        old = j.brain.command
        j.brain.command = lambda *a: [sys.executable, "-c", f"import sys,time; sys.stdin.buffer.read(); sys.stdout.buffer.write({body.encode()!r}); sys.stdout.flush(); time.sleep({wait}); sys.exit({code})"]
        self.addCleanup(setattr, j.brain, "command", old)

    @staticmethod
    def bit(t):
        return {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": t}}}

    def test_first_sentence_comes_early(self):
        self.live({"type": "system"}, self.bit("하루 3~4잔까지는 "), self.bit("괜찮습니다.\n- 카페인"), {"type": "rate_limit_event"}, {"type": "result", "is_error": False, "result": "하루 3~4잔까지는 괜찮습니다.\n- 카페인 400mg"}, wait=3)
        core, seen = make(agent="claude")
        t = time.time()
        core.submit(core.ask, "커피 몇 잔까지 괜찮아")
        self.assertEqual(wait(seen, "early"), "하루 3~4잔까지는 괜찮습니다.")
        self.assertIn("카페인 400mg", wait(seen, "answer"))
        self.assertLess(time.time() - t, 2.5)                      # 프로그램이 닫히기를 기다리지 않는다

    def test_control_words_are_not_read_aloud(self):
        self.live(self.bit("PC조작:\n크롬 앞으로 가져와 줘\n"), {"type": "result", "result": "PC조작:\n크롬 앞으로 가져와 줘"})
        core, seen = make(agent="claude")
        core.submit(core.ask, "크롬 좀 보자")
        self.assertEqual(wait(seen, "steps"), ["크롬 앞으로 가져와 줘"])
        self.assertFalse(any(x[0] == "early" for x in list(seen)))
        for text, want in (("이어", ""), ("이것은 됩니다. 그리고", "이것은 됩니다."), ("약 3.5배입니다", ""), ("작업요청: 표 만들기\n", "")):
            self.assertEqual(j.brain.first_line(text), want, text)

    def test_live_failures_are_explained(self):
        self.live({"type": "rate_limit_event"}, {"type": "result", "is_error": True, "result": "Not logged in · Please run /login"}, code=1)
        core, seen = make(agent="claude")
        core.submit(core.ask, "크롬 좀 보자")
        self.assertIn("로그인이 필요", wait(seen, "answer"))

    def test_agent_waits_for_the_rest(self):
        self.fake_agent("이어듣기:")
        core, seen = make(agent="claude")
        core.submit(core.ask, "내가 말을 하는 과정에서")
        self.assertEqual(wait(seen, "more"), "내가 말을 하는 과정에서")

    def test_talk_in_the_middle_is_not_an_order(self):
        self.assertFalse(j.fits("떠 있", "중간에이렇게떠있는데너의위치를어디에두어야할지모르겠어"))
        self.assertFalse(j.fits("떠 있", "지금화면에떠있는너의모습"))
        self.assertTrue(j.fits("떠 있", "지금떠있는프로그램알려줘"))
        self.assertTrue(j.fits("일정", "오늘일정알려줘"))

    def test_agent_writes_only_after_confirm(self):
        for ok in (False, True):
            calls = self.fake_agent("작업요청: 표 만들기\nresult.csv 를 만든다", "만들었습니다.")
            core, seen = make(agent="codex")
            core.submit(core.ask, "표 만들어 줘")
            cid, _, detail = wait(seen, "confirm")
            self.assertEqual(calls, [False])                       # 승인 전에는 읽기 전용으로만 실행
            self.assertIn("workspace", detail)
            core.answer_confirm(cid, ok)
            finished(core)
            self.assertEqual(calls, [False, True] if ok else [False])

    def test_agent_command_line(self):
        old, j.brain.find = j.brain.find, lambda kind: kind
        self.addCleanup(setattr, j.brain, "find", old)
        for kind in ("codex", "claude", "copilot"):
            read, write = " ".join(j.brain.command(kind, False)), " ".join(j.brain.command(kind, True))
            for c in (read, write):
                self.assertNotRegex(c, "dangerous|full-access|bypass|--trust")
            self.assertNotRegex(read, "workspace-write|Edit|Write|acceptEdits|allow-tool=write")

    def agents(self, script):
        """AI 마다 정해 둔 (종료 코드, 출력)을 차례로 돌려준다"""
        used = []

        def command(kind, write, *_):
            used.append((kind, write))
            code, text = script[kind].pop(0)
            return [sys.executable, "-c", f"import sys; sys.stdin.buffer.read(); sys.stdout.buffer.write({text.encode()!r}); sys.exit({code})"]
        old = j.brain.command, j.brain.find
        j.brain.command, j.brain.find = command, lambda k: k if k in script else None
        self.addCleanup(lambda: (setattr(j.brain, "command", old[0]), setattr(j.brain, "find", old[1])))
        return used

    def test_limit_moves_to_next_ai(self):
        used = self.agents({"claude": [(1, "You've hit your limit · resets 11:59pm")], "codex": [(0, "답 1"), (0, "답 2")]})
        core, seen = make(agent="auto")
        self.assertEqual([core.ask("질문"), core.ask("또 질문")], ["답 1", "답 2"])
        self.assertEqual([k for k, _ in used], ["claude", "codex", "codex"])      # 한도가 풀릴 때까지 다시 묻지 않는다

    def test_write_is_taken_over(self):
        used = self.agents({"claude": [(0, "작업요청: 정리\nx"), (1, "usage limit reached")], "codex": [(0, "끝냈습니다.")]})
        core, seen = make(agent="auto")
        core.submit(core.ask, "정리해 줘")
        core.answer_confirm(wait(seen, "confirm")[0], True)
        self.assertEqual(wait(seen, "answer"), "끝냈습니다.")
        self.assertEqual(used, [("claude", False), ("claude", True), ("codex", True)])

    def test_turns(self):
        used = self.agents({"claude": [(0, "가")] * 2, "codex": [(0, "나")] * 2})
        core, _ = make(agent="turn")
        self.assertEqual([core.ask("질문") for _ in range(4)], ["가", "나", "가", "나"])

    def test_all_resting(self):
        self.agents({"claude": [(1, "Not logged in")], "codex": [(1, "You've hit your usage limit. Try again in 2 hours 5 minutes")]})
        core, _ = make(agent="auto")
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "다시 말씀"):
                core.ask("질문")

    def test_dictation_failure_uses_first_text(self):
        p = TMP / "v.wav"
        with wave.open(str(p), "wb") as w:
            w.setnchannels(1), w.setsampwidth(2), w.setframerate(48000)
            w.writeframes(j.array.array("h", [9000, -9000] * 24000).tobytes())
        self.assertAlmostEqual(len(j.samples(p)), 16000, delta=2)
        core, seen = make(stt_model_dir="x")
        core.transcribe = lambda path: 1 / 0
        core.listen(p, "안녕")
        self.assertEqual(wait(seen, "heard"), "안녕")

    def test_reset_time(self):
        now = j.dt.datetime(2026, 12, 29, 14, 0)
        at = lambda t: f"{j.brain.trouble('codex', t, now).until:%d %H:%M}"
        self.assertEqual([at("limit reached, resets 3pm"), at("usage limit. try again at 1:30 PM"), at("usage limit, try again in 2 hours 5 minutes"), at("rate limit")],
                         ["29 15:00", "30 13:30", "29 16:06", "29 14:30"])

    def test_folder_plan_backup(self):
        root = TMP / "root"
        for n in ("설계 프로그램", "SalesBoard", "API_Key", "x"):
            (root / n).mkdir(parents=True)
        (root / "SalesBoard" / "a.txt").write_text("1")
        pick = lambda t: j.brain.choose_folder(t, str(root), Path("기본")).name
        self.assertEqual([pick("설계프로그램 오류 봐 줘"), pick("salesboard 요약"), pick("오늘 뭐 해"), pick("API_Key 폴더 읽어 줘")], ["설계 프로그램", "SalesBoard", "기본", "기본"])
        self.assertEqual(j.brain.split_plan("작업요청: 가\n나"), ("가", "나"))
        self.assertIsNone(j.brain.split_plan("그 작업요청: 가"))
        self.assertTrue(j.brain.backup(root / "SalesBoard", TMP / "b").exists())

    def test_memo_tools(self):
        real = j.load_tools()
        core, seen = make()
        core.tools = real
        core.submit(core.ask, "메모해 줘 내일 열 시 회의")
        core.answer_confirm(wait(seen, "confirm")[0], True)
        finished(core)
        self.assertIn("내일 열 시 회의", (TMP / "memo.txt").read_text(encoding="utf-8"))
        (TMP / "memo.txt").unlink()

    def test_bad_argument(self):
        with self.assertRaises(ValueError):
            j.build(j_load()["sales_summary"], {"month": "12 & del *"})

    def test_microphone_check(self):
        for value, text in ((0, "거의 들어오지"), (9000, "마이크는 정상")):
            path = TMP / "a.wav"
            with wave.open(str(path), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", ""))
                w.writeframes(value.to_bytes(2, "little") * 16000)
            core, seen = make()
            core.submit(core.listen, path)
            self.assertIn(text, wait(seen, "answer"))
            finished(core)
            self.assertFalse(path.exists())

    def test_local_ai_calls_tool(self):
        class Fake(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                last = body["messages"][-1]
                msg = {"content": "정리: " + last["content"]} if last["role"] == "tool" else {"tool_calls": [
                    {"id": "1", "type": "function", "function": {"name": "sales_summary", "arguments": '{"month":"10"}'}}]}
                data = json.dumps({"choices": [{"message": msg}]}).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        core, seen = make(llm_url=f"http://127.0.0.1:{server.server_port}/v1", llm_model="m")
        core.submit(core.ask, "지난 실적 어때")
        self.assertIn("10월", wait(seen, "answer"))
        server.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
