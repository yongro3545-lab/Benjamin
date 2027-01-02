# -*- coding: utf-8 -*-
"""실행: python tests/test_ui.py (화면을 띄우지 않고 동작만 확인)"""
import importlib.machinery
import importlib.util
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "offscreen"
TMP = Path(tempfile.mkdtemp())
os.environ["JARVIS_OUTPUT"] = str(TMP / "out")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import numpy as np
import core
loader = importlib.machinery.SourceFileLoader("holo", str(ROOT / "jarvis.pyw"))
holo = importlib.util.module_from_spec(importlib.util.spec_from_loader("holo", loader))
loader.exec_module(holo)
from PySide6.QtCore import QPoint, QRect
from PySide6.QtGui import QCursor
app = holo.QApplication([])
import json
TOOLS = {t["name"]: {**t, "cwd": "tests"} for t in json.loads((ROOT / "tests" / "tools.json").read_text(encoding="utf-8"))}
DESK = TMP / "desk"
DESK.mkdir()
for n in ("판매실적.xlsx", "회의록.docx", "위험.exe", "~$임시.docx", *(f"문서{i}.pdf" for i in range(6))):
    (DESK / n).touch()
(DESK / "업무보고").mkdir()


class Test(unittest.TestCase):
    def setUp(self):
        core.save_settings = lambda s: None
        # 시험이 이 PC 의 창을 바꾸거나 글을 입력하거나 화면을 찍지 못하게 한다
        self.did, real = [], holo.pcdo.run
        holo.pcdo.run = lambda d: self.did.append(d.label) or "했습니다."
        self.addCleanup(setattr, holo.pcdo, "run", real)
        self.sent, start, wait = [], holo.claudeapp.start, holo.claudeapp.wait_answer      # Claude 프로그램을 실제로 열지 않는다
        holo.claudeapp.start = lambda ask, *a, **k: self.sent.append(ask) or ("sent" if ask.request else "opened")
        holo.claudeapp.wait_answer = lambda request, since, tell, stop: tell("answer", "후쿠오카를 추천합니다.\n- 첫날은 시내입니다.")
        self.addCleanup(setattr, holo.claudeapp, "start", start)
        self.addCleanup(setattr, holo.claudeapp, "wait_answer", wait)
        shot = holo.Hologram.shot
        holo.Hologram.shot = lambda w: self.did.append("화면 캡처")
        self.addCleanup(setattr, holo.Hologram, "shot", shot)
        holo.agenda.FILE = TMP / "schedule.json"
        holo.agenda.FILE.unlink(missing_ok=True)
        self.w = holo.Hologram({**core.DEFAULTS, "speak": False, "file_folder": str(DESK), "wake": None, "hide_after": 0}, TOOLS)
        self.w.core.log_file = TMP / "log.jsonl"
        self.w.show()
        self.w.move(0, 0)
        self.run_for(.1)

    def test_desk_board(self):
        """보드에는 지금 상태가 보이고, 승인은 그 요청이 기다릴 때만 통한다"""
        w, shown, did = self.w, [], []
        self.assertIsNone(w.link)                          # 시험에서는 실제 보드를 찾지 않는다
        w.link = holo.types.SimpleNamespace(linked=True, show=lambda *a: shown.append(a), stop=lambda: None)
        w.core.answer_confirm = lambda cid, ok: did.append((cid, ok))
        now = iter(range(1000, 9000))
        tell = lambda: (w.tell_board(next(now)), shown[-1])[1]
        self.assertEqual(tell()[0], "idle")
        w.on_core("confirm", (77, "화면 내용을 보내기", "긴 내용 " * 60))
        got = tell()
        self.assertEqual((got[0], got[3]), ("confirm", 77))
        self.assertIn("PC 화면", got[2])
        w.on_board("talk", "")
        w.on_board("yes", "76")
        w.on_board("stop", "77")
        self.assertEqual(did, [])
        w.on_board("yes", "77")
        self.assertEqual(did, [(77, True)])
        w.on_core("confirm_closed", 77)
        w.on_board("no", "77")
        self.assertEqual(len(did), 1)
        w.say("내일은 맑습니다.")
        w.scene.set_state("idle", "")
        w.link_at = -9.0
        w.tell_board(w.told_at + 1)
        self.assertEqual((shown[-1][0], shown[-1][2]), ("done", "내일은 맑습니다."))
        w.tell_board(w.told_at + 999)
        self.assertEqual(shown[-1][0], "idle")
        w.link = None
        w.tell_board(w.told_at + 2000)
        w.on_board("stop", "")

    def test_dead_ear_is_revived(self):
        """귀가 죽거나 멎으면 스스로 다시 켠다"""
        made, w = [], self.w

        class Fake:
            running, blocks, beat, dictate, engine = True, 0, 0, False, None

            def __init__(s, *a):
                s.live = False
                made.append(s)

            def start(s):
                s.live = True

            def is_alive(s):
                return s.live
        real = holo.Ear, holo.Ear.ready, holo.Precise, holo.guard.note
        Fake.ready = staticmethod(lambda f: True)
        holo.Ear, holo.Precise, holo.guard.note = Fake, lambda *a: holo.types.SimpleNamespace(on=True, warm=lambda: None, rest=lambda: None, lock=None), lambda *a: None
        self.addCleanup(lambda: (setattr(holo, "Ear", real[0]), setattr(holo, "Precise", real[2]), setattr(holo.guard, "note", real[3])))
        w.ear = None
        w.set_ear(True, False)
        first = w.ear
        first.dictate, now = True, 1000.0
        w.ear_check = 0
        w.watch_ear(now)
        self.assertIs(w.ear, first)
        first.live = False
        w.watch_ear(now + 6)
        self.assertTrue(w.ear is not first and w.ear.live and w.ear.dictate and w.ear.precise is first.precise and not first.running)
        second, now = w.ear, now + 100
        for i in range(40):                            # 살아 있지만 꼼짝하지 않는다
            w.watch_ear(now + 6 * i)
        self.assertIsNot(w.ear, second)
        third, count = w.ear, len(made)
        for i in range(40):
            third.beat += 1
            w.watch_ear(now + 1000 + 6 * i)
        self.assertEqual(len(made), count)
        third.live = False                             # 키를 누르면 기다리지 않고 바로 다시 켠다
        w.hold_key("down")
        self.assertEqual(len(made), count + 1)
        w.ear = None

    def tearDown(self):
        self.w.timer.stop()
        self.w.shutdown()
        self.w.close()

    def run_for(self, sec):
        end = time.time() + sec
        while time.time() < end:
            app.processEvents()
            time.sleep(.005)

    def until(self, check, sec=6):
        end = time.time() + sec
        while not check():
            self.assertLess(time.time(), end, self.w.scene.title)
            self.run_for(.02)

    def test_read_task(self):
        self.w.command("11월 판매 현황")
        self.until(lambda: self.w.scene.state == "done")
        self.assertIn("11월", self.w.popup.past[0]["text"])
        self.assertTrue(self.w.popup.isVisible())
        self.assertTrue(self.w.ghost)

    def test_gold_only_at_special_moments(self):
        s = self.w.scene
        self.assertEqual(s.gold, 0)
        self.w.command("11월 판매 현황")
        self.until(lambda: s.gold > .95)
        self.until(lambda: s.gold == 0, 8)
        self.w.command("없는 업무")
        self.until(lambda: s.state == "done")
        self.run_for(.5)
        self.assertEqual(s.gold, 0)

    def test_answer_goes_to_popup_not_captions(self):
        w = self.w
        w.asked = "이번 달 실적 알려 줘"
        w.say("전월보다 12.5% 늘었습니다. 부산이 가장 많습니다. 대구는 줄었습니다.")
        self.assertEqual(w.scene.lines, [])
        self.assertEqual((w.popup.head.text(), w.popup.items.count(), w.popup.asked.text()), ("전월보다 12.5% 늘었습니다.", 2, "이번 달 실적 알려 줘"))
        w.say("소리를 줄였습니다.")                                 # 한마디는 팝업을 바꾸지 않는다
        self.assertEqual((w.popup.head.text(), "".join(w.scene.lines)), ("전월보다 12.5% 늘었습니다.", "소리를 줄였습니다."))

    def test_popup_outlives_the_orb(self):
        w = self.w
        w.say("첫째 답입니다. 항목입니다.")
        w.say("둘째 답입니다. 항목입니다.")
        w.sleep()
        self.assertTrue(w.popup.isVisible() and not w.isVisible())
        w.popup.older()
        self.assertEqual(w.popup.head.text(), "첫째 답입니다.")
        w.popup.left, w.popup.seen = .1, time.monotonic() - 5
        w.popup.pin.setChecked(True)
        w.popup.count()
        self.assertTrue(w.popup.isVisible())
        w.popup.pin.setChecked(False)
        w.popup.seen = time.monotonic() - 5
        w.popup.count()
        self.assertFalse(w.popup.isVisible())

    def test_report_waits_behind_the_popup(self):
        w = self.w
        w.asked = "메일 정리해 줘"
        w.on_core("report", ("메일 정리", "■ 자료 요청\n   김부장 · 12-30\n   기한: 31일까지"))
        w.on_core("answer", "읽지 않은 메일은 1통입니다. 자세한 내용은 화면에 정리했습니다.")
        self.assertFalse(w.panel.isVisible())
        self.assertEqual(w.popup.items.count(), 1)
        w.popup.detail()
        self.assertEqual((w.panel.isVisible(), w.panel.stack.currentIndex(), len(w.panel.reports)), (True, 1, 1))
        w.panel.close()

    def test_question_during_work_is_kept(self):
        w, ran, _ = self.hearing()
        w.core.busy.acquire()
        w.called("내일 일정 알려 줘", None)
        self.assertEqual(w.queue, ["내일 일정 알려 줘"])
        w.core.busy.release()
        self.until(lambda: ran == ["내일 일정 알려 줘"])

    def test_one_bad_event_does_not_stop_the_rest(self):
        w, notes = self.w, []
        note, holo.guard.note = holo.guard.note, lambda *a: notes.append(a)
        self.addCleanup(setattr, holo.guard, "note", note)
        w.events.put(("state", None))
        w.events.put(("answer", "이어서 됩니다"))
        self.until(lambda: "이어서" in "".join(w.scene.lines))
        self.assertEqual(len(notes), 1)

    def test_motion_has_no_jumps(self):
        """상태가 바뀌어도 회전과 표면 물결이 한 프레임에 크게 움직이지 않는다"""
        import numpy as np
        s, last, worst = holo.Scene(), None, 0
        for i in range(1200):
            if i % 45 == 0:
                s.state = ("idle", "thinking", "confirm", "listening", "acting", "done")[i // 45 % 6]
                s.speaking = i // 45 % 4 == 0
            s.step(1 / 40)
            now = np.stack(s.project()[3:])
            if last is not None:
                worst = max(worst, float(np.abs(now - last).max()))
            last = now
        self.assertLess(worst, 2.0, f"한 프레임 최대 {worst:.2f}px")

    def test_confirm_opens_controls(self):
        self.w.command("메모 RH 회의")
        self.until(lambda: self.w.confirm)
        self.assertFalse(self.w.ghost)
        self.assertTrue(self.w.yes.isVisible())
        self.assertFalse((TMP / "out" / "memo.txt").exists())
        self.w.no.click()
        self.until(lambda: self.w.scene.state == "done")
        self.assertFalse((TMP / "out" / "memo.txt").exists())

    def aim_at(self, i):
        c, k = self.w.scene.hits[i][0].center(), self.w.width() / 800
        QCursor.setPos(self.w.pos() + QPoint(round((c.x() + 400) * k), round((c.y() + 400) * k)))
        self.w.last_set = QCursor.pos()

    def files(self):
        opened = []
        self.w.open_path = opened.append
        self.w.command("바탕화면 파일 보여줘")
        self.until(lambda: self.w.scene.show_files > .95 and len(self.w.scene.hits) == 8)      # 닫기, 다음, 타일 6개
        return opened

    def test_file_window(self):
        opened, s = self.files(), self.w.scene
        self.assertEqual(len(s.files), 9)                          # exe 와 임시 파일은 제외
        self.assertEqual(s.files[0].name, "업무보고")              # 폴더 먼저
        self.assertFalse(self.w.ghost)
        rects = [r for r, a, _ in s.hits]
        self.assertFalse(any(a.intersects(b) for i, a in enumerate(rects) for b in rects[i + 1:]))
        self.aim_at(2)
        self.w.hand_click(False)
        self.assertEqual(opened, [])
        self.w.hand_click(True)
        self.assertEqual([f.name for f in opened], ["업무보고"])
        self.w.press(1)
        self.assertEqual(s.page, 1)
        self.w.close_files()
        self.assertTrue(self.w.ghost)

    def test_pointing_and_waiting_opens(self):
        opened, w = self.files(), self.w
        self.aim_at(2)
        w.on_hand([], [], True)
        t = time.monotonic()
        while time.monotonic() - t < 1.6:                          # 가리키지 않으면 열리지 않는다
            w.on_hand([], [], True)
            self.run_for(.03)
        self.assertEqual(opened, [])
        t = time.monotonic()
        while time.monotonic() - t < 3.2:                          # 가리키면 한 번만 열린다
            w.on_hand([("point",)], [], True)
            self.run_for(.03)
        self.assertEqual([f.name for f in opened], ["업무보고"])

    def test_pointing_at_real_desktop_icon(self):
        w, opened = self.w, []
        w.open_desktop = opened.append
        w.move(400, 0)
        QCursor.setPos(60, 60)
        w.last_set = QCursor.pos()
        w.finder = type("F", (), {"found": ("업무보고", QRect(20, 20, 80, 90)), "running": True})()
        t = time.monotonic()
        while time.monotonic() - t < 1.5:
            w.on_hand([("point",)], [], True)
            self.run_for(.03)
            if not opened:
                self.assertTrue(w.marker.isVisible())
        self.assertEqual(opened, ["업무보고"])

    def test_open_folder_by_name(self):
        opened = []
        self.w.open_path = opened.append
        self.w.command("업무 보고 폴더 열어줘")
        self.assertEqual([f.name for f in opened], ["업무보고"])
        self.w.command("문서 파일 열어줘")                         # 여러 개면 고르게 한다
        self.assertEqual((len(opened), len(self.w.scene.files)), (1, 6))

    def fake_ear(self):
        self.w.ear = type("E", (), {"engine": 1, "running": True, "mute_until": 0.0, "listen_until": 0.0})()

    def test_spoken_basics(self):
        w, said = self.w, []
        w.say = said.append
        holo.agenda.FILE = TMP / "schedule.json"
        for text, want in {"할 수 있는 일 알려줘": "화면에", "일정 추가해 줘 내일 오후 두 시 회의": "내일 오후 2시, 회의", "10분 뒤에 알려줘": "알려 드리겠습니다",
                           "방금 일정 취소해 줘": "지웠습니다", "지금 몇 시야": "요일", "컴퓨터 상태 알려줘": ""}.items():
            self.assertTrue(w.local(text), text)
            self.assertIn(want, said[-1], text)
        for text in ("내일 일정 알려줘", "내일 회의 몇 시야", "프로그램 상태 알려줘", "작업 상황 알려줘", "메일 확인해줘", "보고서 요약해 줘", "현황판 열어 줘", "매출 대시보드 만들어 줘", "보고서 업데이트해 줘", "없는프로그램이름 열어 줘"):
            self.assertFalse(w.local(text), text)

    def test_dashboard(self):
        w = self.w
        w.board(0)
        p = w.panel
        for i in range(len(p.PAGES)):
            p.go(i)
            p.live()
            self.assertEqual(p.stack.currentIndex(), i)
        w.on_core("report", ("안 읽은 메일 정리", "■ 자료 요청"))
        self.assertEqual((p.stack.currentIndex(), p.rep.toPlainText()), (1, "■ 자료 요청"))
        said = []
        w.say = said.append
        self.assertTrue(w.local("이피 열어 줘"))
        self.assertIn("주소", said[-1])
        p.close()

    def hearing(self):
        """실제 귀 대신 정해 준 글자를 들은 것으로 한다"""
        w, ran, said = self.w, [], []
        w.learner = holo.Learner(w.learner.phrases, tempfile.mkdtemp())
        w.command = lambda t: ran.append(t) or True
        w.local = lambda t: False
        w.core.tools = core.load_tools()
        w.say = said.append
        return w, ran, said

    def test_asks_then_learns(self):
        w, ran, said = self.hearing()
        sound = np.random.default_rng(1).normal(0, .1, 16000).astype(np.float32)
        w.decide(["", "메릴 전니해 저"], sound)
        self.assertEqual(ran, [])
        self.assertIn("메일 정리해 줘", said[-1])
        w.spoken_command("응", None)
        self.assertEqual(ran, ["메일 정리해 줘"])
        w.decide(["", "메릴 전니해 저"], None)                            # 배운 뒤에는 되묻지 않는다
        self.assertEqual(ran, ["메일 정리해 줘"] * 2)

    def test_no_means_no(self):
        w, ran, said = self.hearing()
        w.decide(["메릴 전니해 저"], None)
        w.spoken_command("아니야", None)
        self.assertEqual((ran, len(w.missed)), ([], 1))
        w.decide(["메릴 전니해 저"], None)
        self.assertNotIn("메일 정리해 줘", ran)
        w.board(6)
        w.panel.teach(w.missed[0], "메모 읽어 줘")
        self.assertEqual(w.learner.guess(["메릴 전니해 저"])[0], "메모 읽어 줘")
        w.panel.close()

    def test_followup_takes_only_sure_words(self):
        w, ran, said = self.hearing()
        w.s["agent"] = "copilot"
        w.strict = True
        w.decide(["점심 먹으러 갈까요 우리"], None)
        self.assertEqual((ran, said), ([], []))
        w.decide(["점심 먹으러 갈까요 우리"], None)                        # 이름을 부르고 한 말이면 AI 에게 맡긴다
        self.assertEqual(ran, ["점심 먹으러 갈까요 우리"])

    def test_unfinished_words_are_joined(self):
        w, ran, said = self.hearing()
        w.decide = lambda heard, sound=None: ran.append(" ".join(heard))
        wav = lambda: holo.Ear.save(np.random.default_rng(1).normal(0, .1, 16000).astype(np.float32))
        w.spoken_command("어제 내가 만든 보고서를", wav())
        self.assertEqual((ran, w.partial[0]), ([], "어제 내가 만든 보고서를"))         # 답하지 않고 기다린다
        self.assertTrue(w.waiting)
        w.spoken_command("표로 바꿔서 설명해 줘", wav())
        self.until(lambda: ran)
        self.assertIsNone(w.partial)
        self.assertIn("어제 내가 만든 보고서를 표로 바꿔서 설명해 줘", ran[0])

    def test_done_runs_at_once(self):
        """끝에 "Done"이라고 하면 덜 맺은 말도 기다리지 않고, 끝말은 지시에 넣지 않는다"""
        w, ran, said = self.hearing()
        heard = []
        w.decide = lambda texts, sound=None: heard.append(texts[-1])
        wav = lambda: holo.Ear.save(np.random.default_rng(1).normal(0, .1, 16000).astype(np.float32))
        w.spoken_command("어제 내가 만든 보고서를 done", wav())
        self.until(lambda: heard)
        self.assertEqual((heard, w.partial), (["어제 내가 만든 보고서를"], None))
        heard.clear()
        self.until(lambda: not w.core.busy.locked())
        w.spoken_command("어제 내가 만든 보고서를", wav())                # 먼저 듣다 만 말도 Done 한마디로 마친다
        self.assertEqual(heard, [])
        w.spoken_command("done", wav())
        self.until(lambda: heard)
        self.assertEqual((heard, w.partial), (["어제 내가 만든 보고서를"], None))
        self.until(lambda: not w.core.busy.locked())
        del w.decide
        w.over = "실적을 표로 만들어줘"                             # 정밀 귀가 끝말까지 적은 것도 뗀다
        w.decide(["실적을 표로 만들어 줘 던.", "실적을 표로 만들어줘"], None)
        self.assertEqual(ran, ["실적을 표로 만들어 줘"])

    def test_done_is_not_an_answer_or_approval(self):
        w, ran, said = self.hearing()
        w.asking = ("메모 읽어 줘", ["메모"], None)
        w.spoken_command("done", None)
        self.assertTrue(w.asking and w.waiting and not ran)
        answers, w.asking = [], None
        w.core.answer_confirm = lambda cid, ok: answers.append(ok)
        w.confirm = 7
        w.called("done", None)
        w.called("승인 done", None)
        self.assertEqual((answers, w.confirm), ([], 7))
        w.confirm = None

    def test_stop_while_speaking(self):
        w = self.w
        stopped = []
        w.voice = type("V", (), {"say": lambda s, t: None, "speaking": True, "stop": lambda s: stopped.append(1) or setattr(s, "speaking", False), "error": "", "level": 0, "position": 0, "saying": "오늘은 맑습니다."})()
        w.ear = holo.types.SimpleNamespace(mute_until=0, own="", hold=False, listen_until=0, hearing=False)
        w.queue = ["다음 일"]
        w.follow_voice(5.0)
        self.assertEqual(w.ear.own, "오늘은 맑습니다.")
        w.on_ear("barge", "", None)
        w.follow_voice(6.0)
        self.assertEqual((stopped, w.queue, w.ear.own), ([1], [], ""))
        w.on_ear("barge", "", None)                                # 이미 조용하면 아무 일도 하지 않는다
        self.assertEqual(stopped, [1])
        w.ear = w.voice = None

    def test_press_button_by_name(self):
        """위험한 버튼은 승인해야 누르고, 승인하지 않으면 누르지 않는다"""
        w, real, pressed = self.w, (holo.buttons.look, holo.buttons.press), []
        self.addCleanup(lambda: (setattr(holo.buttons, "look", real[0]), setattr(holo.buttons, "press", real[1])))
        why = {"확인": "", "보내기": "되돌리기 어려울 수 있는 버튼입니다."}
        holo.buttons.look = lambda name, kind: (1, "시험 창", holo.buttons.Item(name, "버튼", 0), why[name])
        holo.buttons.press = lambda h, item: pressed.append(item.name)
        w.command("확인 버튼 눌러 줘")
        self.until(lambda: pressed and not w.core.busy.locked())
        for ok, want in ((False, ["확인"]), (True, ["확인", "보내기"])):
            w.command("보내기 버튼 눌러 줘")
            self.until(lambda: w.confirm)
            self.assertEqual(pressed, ["확인"])
            w.answer(ok)
            self.until(lambda: not w.core.busy.locked())
            self.run_for(.05)
            self.assertEqual(pressed, want)
        self.assertEqual(self.did, [])

    def test_unfinished_words_are_handled_after_silence(self):
        w, ran, said = self.hearing()
        got = []
        w.wait_more("어제 내가 만든 보고서를", None)
        w.spoken_command = lambda t, wav, strict=False, whole=False: got.append((t, whole))
        w.waiting = time.monotonic() - 7
        w.follow_voice(time.monotonic())
        self.assertEqual((got, w.partial), ([("어제 내가 만든 보고서를", True)], None))

    def test_early_sentence_is_said_once(self):
        w, said = self.w, []
        w.voice = type("V", (), {"say": lambda s, t: said.append(t), "speaking": False, "stop": lambda s: None, "error": "", "level": 0, "position": 0})()
        w.on_core("early", "하루 세 잔까지는 괜찮습니다.")
        w.on_core("answer", "하루 세 잔까지는 괜찮습니다.\n카페인은 400mg까지입니다.")
        self.assertEqual(said, ["하루 세 잔까지는 괜찮습니다."])
        w.on_core("answer", "하루 세 잔까지는 괜찮습니다.\n다른 답입니다.")
        self.assertEqual(len(said), 2)
        w.voice = None

    def test_held_key(self):
        w, ran, said = self.hearing()
        got = []
        w.called = lambda *a: got.append(a)
        w.held("벤자민 오늘 일정 알려 줘", None)
        w.held("엑셀 켜 줘", None)
        self.assertEqual([(a[0], a[2]) for a in got], [("오늘 일정 알려 줘", True), ("엑셀 켜 줘", True)])
        w.held("", None)
        self.assertEqual(len(got), 2)

    def test_pc_words_reach_the_pc(self):
        w, did = self.w, self.did
        w.core.log_file = TMP / "pc.jsonl"
        for text in ("크롬 앞으로 가져와 줘", "저장해 줘"):
            self.assertTrue(w.command(text), text)
            self.until(lambda: not w.core.busy.locked())
        self.assertEqual(len(did), 2)
        self.assertNotIn("error", w.core.log_file.read_text(encoding="utf-8"))
        w.command("컴퓨터 꺼 줘")
        self.until(lambda: w.confirm)
        w.answer(False)
        self.until(lambda: not w.core.busy.locked())
        self.assertEqual(len(did), 2)                                      # 승인하지 않으면 끄지 않는다
        self.assertEqual(w.split("크롬 앞으로 가져오고 아래로 내려 줘"), ["크롬 앞으로 가져와 줘", "아래로 내려 줘"])

    def test_claude_window_gets_the_request(self):
        """바탕화면에서 한 말 한마디로 새 채팅에 요청이 들어가고 답이 팝업에 뜬다"""
        w, said = self.w, "클로드 코드 프로그램 실행해서, 새 채팅 화면을 열고, 3박4일 일본 여행지 추천과 일정을 짜서 알려 줘"
        w.core.ask_agent = lambda t: self.fail("뒤에서 답만 만들면 안 된다")
        self.assertEqual(w.split(said), [said])
        w.spoken_command(said, None)
        self.run_for(.6)
        self.assertEqual(self.sent, [("code", "3박4일 일본 여행지 추천과 일정을 짜서 알려 줘")])
        self.assertEqual(w.popup.past[0]["asked"], self.sent[0].request)
        self.assertIn("후쿠오카", w.popup.past[0]["text"])
        self.assertNotIn("일본", w.core.log_file.read_text(encoding="utf-8"))
        self.assertFalse(w.can_do("클로드 코드 열고 새 채팅 열어서 어제 만든 보고서를"))      # 덜 끝난 말은 더 듣는다

    def test_claude_request_is_heard_twice(self):
        """보낼 글은 빠른 귀가 아니라 정확한 귀로 들은 것을 쓴다"""
        w, wav = self.w, TMP / "c.wav"
        wav.write_bytes(b"")
        w.ear = holo.types.SimpleNamespace(precise=1, engine=1, running=True)
        w.core.understand = lambda *a: w.events.put(("understood", (["클로드 코드 열고 새 채팅 열어서 일본 여행 일정 짜 줘", a[1]], None)))
        w.spoken_command("클로드 코드 열고 새 채팅 열어서 일번 여행 일정 짜 줘", str(wav), whole=True)
        self.assertEqual(self.sent, [])
        for _ in range(5):
            w.on_core(*w.events.get()) if not w.events.empty() else None
            time.sleep(.05)
            app.processEvents()
        w.ear = None
        self.run_for(.4)
        self.assertEqual([a.request for a in self.sent], ["일본 여행 일정 짜 줘"])

    def test_next_step_waits_for_the_window(self):
        w, real, tops = self.w, holo.pcdo.top, [(1, False)]
        holo.pcdo.top = lambda name: tops[0]
        self.addCleanup(setattr, holo.pcdo, "top", real)
        t = time.monotonic()
        w.queue, w.coming = [holo.Step("저장해 줘")], (t, "메모장", 1, None)
        w.next_step()
        self.assertEqual(len(w.queue), 1)                  # 아직 앞 창이 그대로다
        tops[0] = (2, True)
        w.next_step()
        w.coming = (*w.coming[:3], (2, t - 2))
        w.next_step()
        self.run_for(.3)
        self.assertEqual(self.did, ["저장"])
        tops[0] = (1, False)
        w.scene.set_state("idle", "")
        w.queue, w.coming = [holo.Step("저장해 줘")], (t - 30, "메모장", 1, None)
        w.next_step()
        self.assertEqual((w.queue, self.did), ([], ["저장"]))      # 창이 안 열리면 엉뚱한 창에 하지 않는다
        w.queue = [holo.Step("저장해 줘")]
        w.on_core("state", ("error", "확인 필요"))
        self.assertEqual(w.queue, [])

    def test_unknown_ai_step_is_skipped(self):
        w, asked, said = self.w, [], []
        w.core.ask = lambda t: asked.append(t)
        w.say = lambda t, full=False: said.append(t)
        w.command(holo.Step("세계 정복해 줘"))
        self.assertEqual(asked, [])
        self.assertIn("건너뜁니다", said[-1])

    def test_mailbox_is_registered(self):
        import screen
        w, old = self.w, screen.address
        screen.address = lambda: ("받은편지함 (3) - Chrome", "https://mail.example.com/in")
        self.addCleanup(setattr, screen, "address", old)
        keep, core.save_settings = core.save_settings, lambda s: None
        self.addCleanup(setattr, core, "save_settings", keep)
        self.assertIn("메일함으로 등록", w.keep_site("메일함"))
        self.assertEqual((w.s["sites"]["메일함"], w.s["site_titles"]["메일함"]), ("https://mail.example.com/in", "받은편지함"))

    def test_chain_and_routine(self):
        w, ran, _ = self.hearing()
        self.assertEqual(w.split("메일 정리하고 오늘 일정 알려 줘"), ["메일 정리 해 줘", "오늘 일정 알려 줘"])
        self.assertEqual(w.split("메모해 줘 사과하고 배 사기"), ["메모해 줘 사과하고 배 사기"])
        self.assertEqual(w.split("김부장님께 전화하고 밥 먹기"), ["김부장님께 전화하고 밥 먹기"])
        w.scene.set_state("done", "")
        w.routine({"name": "출근", "steps": ["가", "나", "다"]})
        self.until(lambda: ran == ["가", "나", "다"])

    def test_report_to_plan(self):
        w = self.w
        w.board(1)
        w.panel.report("메일", "■ 자료\n   기한: 12월 31일까지 회신 부탁드립니다.")
        w.say = lambda t: None
        w.command("정리한 거 일정에 넣어 줘")
        self.until(lambda: w.confirm)
        self.assertEqual(holo.agenda.load(), [])                           # 승인 전에는 넣지 않는다
        w.answer(True)
        self.until(lambda: len(holo.agenda.load()) == 1)
        w.panel.close()

    def test_every_listed_job_is_known(self):
        w, tools = self.w, core.load_tools()
        for _, items in holo.panel.features.GROUPS:
            for name, say, _, need, _ in items:
                if need == "ai" or say in ("소리 줄여 줘", "엑셀 열어 줘", "보고서 파일 찾아 줘"):
                    continue
                w.say = lambda t, full=False: None
                t = say.replace(" ", "")
                score = sorted((sum(len(k) for k in x["keywords"] if k.replace(" ", "") in t), n) for n, x in tools.items())
                w.queue = []
                self.assertTrue(score[-1][0] > score[-2][0] or len(w.split(say)) > 1 or w.local(say) or "정리한 거" in say, f"{name}: {score[-2:]}")
        if w.panel:
            w.panel.close()

    def test_reminder_wakes(self):
        w, said = self.w, []
        holo.agenda.FILE = TMP / "remind.json"
        holo.agenda.save([{"id": "1", "when": holo.agenda.dt.datetime.now().isoformat(), "timed": True, "title": "커피", "remind": holo.agenda.dt.datetime.now().isoformat(), "alarm": True}])
        w.sleep()
        w.say = said.append
        w.remind()
        self.assertTrue(w.isVisible())
        self.assertEqual(said, ["커피 시간입니다."])

    def test_close_words(self):
        import re
        src = (ROOT / "jarvis.pyw").read_text(encoding="utf-8")
        close, stop = (re.compile(re.search(n + r' = re.compile\(r"(.+)"\)', src)[1]) for n in ("CLOSE", "STOP"))
        for t in ("숨어", "이제닫아줘", "닫아", "사라져", "이제됐어요", "들어가", "그만쉬어", "고마워"):
            self.assertTrue(close.fullmatch(t), t)
        for t in ("파일닫아", "보고서닫기버튼고쳐줘", "멈춰", "그만"):
            self.assertFalse(close.fullmatch(t), t)
        self.assertTrue(stop.fullmatch("멈춰줘") and stop.fullmatch("그만"))

    def test_sleep_and_called(self):
        w = self.w
        self.fake_ear()
        w.command("숨어")
        self.assertFalse(w.isVisible())
        self.run_for(.2)
        w.on_ear("command", "11월 판매 현황", None)                 # 부르지 않았으면 무시한다
        self.assertEqual(w.scene.state, "idle")
        w.on_ear("called", "", None)
        self.assertTrue(w.isVisible() and w.ghost)
        self.assertEqual((w.scene.state, w.scene.boot < .5), ("listening", True))
        self.until(lambda: w.ear.listen_until > 0)
        w.on_ear("command", "11월 판매 현황 알려줘", None)
        self.until(lambda: w.scene.state == "done")
        self.assertIn("11월", w.popup.past[0]["text"])

    def test_called_with_command_in_one_breath(self):
        self.fake_ear()
        wav = TMP / "x.wav"
        wav.write_bytes(b"x")
        self.w.on_ear("called", "10월 판매 현황 알려줘", str(wav))
        self.until(lambda: self.w.scene.state == "done")
        self.assertIn("10월", self.w.popup.past[0]["text"])
        self.assertFalse(wav.exists())                             # 녹음은 남기지 않는다

    def test_called_never_approves(self):
        self.fake_ear()
        self.w.command("메모 음성 승인 금지")
        self.until(lambda: self.w.confirm)
        self.w.on_ear("called", "승인", None)
        self.run_for(.2)
        self.assertTrue(self.w.confirm)
        self.w.no.click()
        self.until(lambda: not self.w.confirm)

    def test_hides_when_nothing_to_do(self):
        w = self.w
        w.s["hide_after"] = .5
        w.quiet_since = time.monotonic()
        w.say("말하는 동안에는 사라지지 않습니다")
        self.run_for(1.2)
        self.assertTrue(w.isVisible())
        w.scene.read = 999
        self.until(lambda: not w.isVisible(), 5)
        self.assertFalse(w.scene.want_status or w.scene.speaking)

    def test_panels_are_hidden_by_default(self):
        self.assertFalse(self.w.scene.want_status or self.w.scene.camera)
        self.w.command("컴퓨터 상태 알려줘")
        self.assertTrue(self.w.scene.want_status)

    def test_mesh_is_closed(self):
        """모든 점이 이웃과 이어지고 구멍이 없는지 (오일러 공식 V-E+F=2)"""
        import numpy as np
        for n in (3, 6):
            v, e = holo.geodesic(n)
            degree = np.bincount(e.ravel(), minlength=len(v))
            self.assertEqual((degree.min(), degree.max()), (5, 6))
            self.assertEqual(len(v) - len(e) + 20 * n * n, 2)
        s = holo.Scene()
        self.assertEqual(len(set(s.spokes)), len(s.core_pts))      # 핵의 점마다 바깥 점 하나
        self.assertGreater(float((s.core_pts * s.pts[s.spokes]).sum(1).min()), .999)

    def test_hand_grab_moves_and_real_mouse_wins(self):
        w = self.w
        w.scene.camera = True
        g = app.primaryScreen().geometry()
        c = w.geometry().center()
        at = lambda dx: ("move", (c.x() + dx - g.x()) / (g.width() - 1), (c.y() - g.y()) / (g.height() - 1))
        w.on_hand([("arm",), at(0)], [], True)
        w.on_hand([("grab",)], [], True)
        before = w.x()
        w.on_hand([at(20)], [], True)
        self.assertAlmostEqual(w.x() - before, 20, delta=2)
        QCursor.setPos(5, 5)
        w.on_hand([at(40)], [], True)
        self.assertGreater(w.pause_until, time.monotonic())
        self.assertIsNone(w.grab)
        self.assertEqual(QCursor.pos(), QPoint(5, 5))

    def test_camera_can_be_forbidden(self):
        self.w.s["camera_allowed"] = False
        self.w.command("카메라 켜줘")
        self.assertIsNone(self.w.camera)

    def test_camera_failure_is_explained(self):
        base, holo.BASE = holo.BASE, TMP                           # 모델이 없는 폴더: 실제 카메라는 켜지 않는다
        self.addCleanup(setattr, holo, "BASE", base)
        self.w.command("카메라 켜줘")
        self.until(lambda: self.w.scene.state == "error")
        self.assertIsNone(self.w.camera)
        self.assertTrue("".join(self.w.scene.lines))

    def test_fades_when_mouse_is_near(self):
        QCursor.setPos(self.w.geometry().center())
        self.run_for(.7)
        self.assertLess(self.w.fade, .3)
        QCursor.setPos(self.w.geometry().bottomRight() + QPoint(5, 5))
        self.run_for(.8)
        self.assertGreater(self.w.fade, .9)


    def test_update_by_voice(self):
        w, said, done = self.w, [], []
        w.say = lambda t, full=False: said.append(t)
        w.board(0)
        p = w.panel
        p.version = lambda: "1.5.0"
        p.update_now = lambda *how, fail=None: done.append(fail)

        def newest(v):
            p.look_new = lambda show=False, then=None: (setattr(p, "newest", v), then())
        newest("1.6.0")
        w.command("프로그램 업데이트해 줘")
        self.assertEqual(len(done), 1)
        self.assertIn("1.6.0", said[-1])
        done[0]()
        self.assertIn("업데이트하지 못했습니다", said[-1])
        w.command("새 버전 있어")
        self.assertEqual(len(done), 1)
        newest("1.5.0")
        w.command("최신 버전으로 업데이트해 줘")
        self.assertEqual(said[-1], "이미 최신 버전인 1.5.0입니다.")
        newest("")
        w.command("업데이트 좀 해 줘")
        self.assertIn("ZIP", said[-1])
        self.assertEqual(len(done), 1)

    def test_near_sure_update_runs_without_asking(self):
        w, ran = self.w, []
        w.update_app = lambda install=True: ran.append(install)
        w.decide(["프로그램 없데이트 해저"], None)
        self.assertEqual(ran, [True])
        w.decide(["엑셀 업데이트해 줘"], None)
        self.assertEqual(ran, [True])


    def typist(self, text="안녕하세요."):
        """정밀 귀와 실제 입력을 흉내로 바꾼 받아쓰기"""
        w, wrote = self.w, []
        ear = holo.types.SimpleNamespace(engine=1, is_alive=lambda: True, running=True, beat=0, blocks=0, level=.1, mute_until=0, dictate=False, precise=None, names=["벤자민"], downs=[], ups=[], hearing=False, recent=[])
        ear.hold_down, ear.hold_up, ear.sharp = ear.downs.append, ear.ups.append, lambda: None
        w.ear, w.ear_token, w.ear_check = ear, 5, 1e18
        w.writer.write = lambda t, target: wrote.append((t, target)) or ""
        real = holo.writing.front
        holo.writing.front = lambda: 42
        self.addCleanup(setattr, holo.writing, "front", real)
        return w, ear, wrote

    def test_typing_key_never_runs_commands(self):
        w, ear, wrote = self.typist()
        w.command = w.local = w.called = lambda *a: self.fail("지시로 실행했다")
        w.handle("type", "down")
        self.assertEqual((w.typing, ear.downs, w.pill.state), (True, [(42,)], "listen"))
        w.handle("hold", "down")                           # 받아쓰는 동안 지시 키는 듣지 않는다
        self.assertEqual(len(ear.downs), 1)
        w.handle("type", "up")
        w.handle("ear", (5, "typed", "컴퓨터 꺼 줘", None, 42))
        self.until(lambda: w.pill.state == "done")
        self.assertEqual(wrote, [("컴퓨터 꺼 줘", 42)])
        w.handle("type", "down")
        w.handle("type", "cancel")
        self.assertEqual((ear.ups, w.pill.isVisible()), ([True, False], False))

    def test_typing_while_waiting_for_approval(self):
        w, ear, wrote = self.typist()
        w.on_core("confirm", (77, "보내기", "내용"))
        w.handle("ear", (5, "typed", "응", None, 42))
        self.until(lambda: wrote)
        self.assertEqual(w.confirm, 77)                    # 받아쓴 말은 승인으로 쓰이지 않는다
        w.on_core("confirm_closed", 77)

    def test_free_typing(self):
        w, ear, wrote = self.typist()
        w.command("타이핑 시작해 줘")
        self.assertTrue(w.free and ear.dictate and not w.isVisible())
        w.handle("ear", (5, "dictate", "메일 정리해 줘", None))
        self.until(lambda: wrote)
        self.assertEqual(wrote, [("메일 정리해 줘 ", 42)])
        w.handle("ear", (5, "dictate_end", "", None))
        self.assertFalse(w.free or ear.dictate)
        w.command("타이핑 시작")
        w.writer.write = lambda t, target: "말하는 동안 창이 바뀌었습니다"
        w.handle("ear", (5, "dictate", "비밀 이야기", None))
        self.until(lambda: not w.free)                     # 창이 바뀌면 멈춘다
        self.assertFalse(ear.dictate)
        w.command("타이핑 시작")
        w.free_at -= 61
        self.run_for(.4)
        self.assertFalse(w.free)

    def test_ai_cannot_start_typing(self):
        w, ear, _ = self.typist()
        w.say = lambda *a, **k: None
        w.command(holo.Step("타이핑 시작"))
        self.assertFalse(w.free or ear.dictate)

    def test_type_again_and_own_box(self):
        w, ear, wrote = self.typist()
        w.writer.last = "아까 한 말"
        w.command("다시 입력해 줘")
        self.until(lambda: wrote)
        self.assertEqual(wrote, [("아까 한 말", 42)])
        w.writer.write = lambda t, target: "mine"
        w.set_ghost(False)
        real = holo.QApplication.focusWidget
        holo.QApplication.focusWidget = staticmethod(lambda: w.entry)
        self.addCleanup(setattr, holo.QApplication, "focusWidget", real)
        w.handle("ear", (5, "typed", "내일 일정", None, 42))
        self.until(lambda: w.entry.text())
        self.assertEqual(w.entry.text(), "내일 일정")

    def test_two_keys_are_never_the_same(self):
        w = self.w
        w.board(2)
        p = w.panel
        p.key2.setCurrentIndex(p.key2.findData("ctrl+alt"))
        p.keep_key(True)
        self.assertEqual((w.s["talk_key"], w.s["type_key"]), ("", "ctrl+alt"))
        p.close()


if __name__ == "__main__":
    unittest.main(verbosity=1)
