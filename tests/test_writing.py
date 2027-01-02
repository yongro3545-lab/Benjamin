# -*- coding: utf-8 -*-
"""말로 타이핑: 지시와 섞이지 않는지, 적으면 안 되는 곳에 적지 않는지"""
import os
import sys
import time
import types
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np

import holdkey
import writing
from test_voicepc import Sharp, Vad
from wake import TYPING_END, Ear, plain_text


class Text(unittest.TestCase):
    def test_tidy(self):
        for said, want in {
            "음, 어, 내일은 회의가 있습니다.": "내일은 회의가 있습니다.", "자료는 어 오후에 드릴게요": "자료는 오후에 드릴게요", "검토는 했지만. 아직 멀었습니다.": "검토는 했지만, 아직 멀었습니다.",
            "이것은 지능적. 적응을 다루는. 분야입니다. 끝났습니까. 네.": "이것은 지능적 적응을 다루는 분야입니다. 끝났습니까. 네.", "오늘 회의. 내일 보고. 표를 만들었고. 보냈어요.": "오늘 회의. 내일 보고. 표를 만들었고, 보냈어요.",
            "첫째 줄\n둘째 줄\r\n": "첫째 줄 둘째 줄", "어제 음악을 들었어": "어제 음악을 들었어", "어느 쪽이 나아요?": "어느 쪽이 나아요?", "음.": "음.", "가져갈게요. 네, 하고요.": "가져갈게요. 네, 하고요.", "": "",
        }.items():
            self.assertEqual(writing.tidy(said), want)

    def test_words(self):
        for t in ("타이핑 시작", "타이핑 시작해 줘", "여기에 받아 적어 줘", "말하는 대로 입력해 줘", "입력 모드 켜 줘", "지금부터 타이핑 시작해 줘"):
            self.assertTrue(writing.starts(t), t)
        for t in ("입력해 줘 안녕하세요", "받아쓰기 시작", "메모 적어 줘", "일정 입력해 줘", "여기에 저장해 줘", "안녕하세요라고 입력해 줘", "입력해 줘", "다시 시작해 줘"):
            self.assertFalse(writing.starts(t), t)
        self.assertTrue(writing.again("다시 입력해 줘") and writing.again("방금 말한 거 다시 적어 줘"))
        self.assertFalse(writing.again("다시 시작해 줘") or writing.again("메일 다시 써 줘"))
        for t in ("입력 끝", "받아쓰기 끝내 줘", "타이핑 그만", "벤자민, 멈춰", "Done"):
            self.assertTrue(TYPING_END.fullmatch(plain_text(t)), t)
        for t in ("이제 입력 끝났어요", "그만", "회의는 끝", "작업이 done 상태입니다"):
            self.assertFalse(TYPING_END.fullmatch(plain_text(t)), t)

    def test_where(self):
        edit, document, button, cell = 50004, 50030, 50000, 50029
        self.assertEqual([writing.refuse(k, False, False) for k in (edit, document, cell, 50033)], [""] * 4)
        self.assertEqual(writing.refuse(edit, True, False), writing.PASSWORD)
        self.assertEqual(writing.refuse(document, False, True), writing.NO_BOX)      # 읽기만 되는 웹 페이지
        self.assertEqual(writing.refuse(button, False, False), writing.NO_BOX)


class Write(unittest.TestCase):
    def go(self, rough, better="", why="", free=False):
        told, wrote = [], []
        w = writing.Writer(lambda wav: better, lambda *a: told.append(a), lambda text, target: wrote.append((text, target)) or why)
        w.one(rough, "x.wav", 7, free)
        return w, told, wrote

    def test_writes(self):
        _, told, wrote = self.go("메일 정리해 줘", "메일 정리해 줘.")
        self.assertEqual((told, wrote), ([("wrote", "메일 정리해 줘.")], [("메일 정리해 줘. ", 7)]))
        self.assertEqual(self.go("기본 귀 글")[2], [("기본 귀 글", 7)])                  # 정밀 귀가 없을 때

    def test_keeps_when_refused(self):
        w, told, _ = self.go("안녕하세요", why=writing.NO_BOX)
        self.assertEqual((w.last, told), ("안녕하세요", [("kept", writing.NO_BOX)]))

    def test_end_word_only_when_free(self):
        self.assertEqual(self.go("입력 끝", free=True)[1:], ([("end", "")], []))
        self.assertEqual(self.go("입력 끝")[2], [("입력 끝", 7)])

    def test_error_does_not_stop(self):
        told = []
        w = writing.Writer(lambda wav: "", lambda *a: told.append(a), lambda *a: 1 / 0 if not told else "")
        w.start()
        w.add("하나", None, 1)
        w.add("둘", None, 1)
        end = time.monotonic() + 3
        while len(told) < 2 and time.monotonic() < end:
            time.sleep(.01)
        self.assertEqual([k for k, _ in told], ["kept", "wrote"])
        w.box.put(None)


class Key(unittest.TestCase):
    def test_windows_key(self):
        got, masked, now = [], [], set()
        h = holdkey.HoldKey(got.append, "alt+win", lambda k: k in now, mask=lambda: masked.append(1))
        for t, keys in [(1, {0x12, 0x5B}), (1.3, {0x12, 0x5B}), (3, set()), (4, {0x12, 0x5B, 0x11}), (4.4, {0x12, 0x5B, 0x11}), (5, set())]:
            now.clear()
            now.update(keys)
            h.step(t)
        self.assertEqual((got, masked), (["down", "up"], [1]))      # Ctrl 까지 누르면 다른 단축키로 본다

    def ear(self, words):
        got = []
        e = Ear("x", ["벤자민"], lambda *a: got.append(a))
        e.vad, e.engine, e.text, e.is_job = Vad(), 1, lambda x: words, lambda t: True
        return e, got

    def test_never_a_command(self):
        """받아쓰기 키로 한 말은 아는 지시여도 글로 넘기고, 정밀 귀로 다시 듣는다"""
        e, got = self.ear("메일 정리해 줘")
        e.precise = s = Sharp()
        loud = np.full(512, .1, np.float32)
        e.hold_down((42,))
        for _ in range(60):
            e.feed(loud, 1.0)
        e.hold_up()
        e.feed(loud, e.release_at + .1)
        self.assertEqual((len(got), got[0][0], got[0][1], got[0][3]), (1, "typed", "메일 정리해 줘", 42))
        self.assertTrue(s.asked and s.plan)
        os.remove(got[0][2])
        e.hold_down()                                   # 다음에 지시 키를 누르면 다시 지시다
        for _ in range(60):
            e.feed(loud, 1.0)
        e.hold_up()
        e.feed(loud, e.release_at + .1)
        self.assertEqual(got[1][0], "held")
        os.remove(got[1][2])

    def test_very_long(self):
        e, got = self.ear("긴 글")
        loud = np.full(512, .1, np.float32)
        e.hold_down((42,))
        for _ in range(180 * 16000 // 512 + 30):
            e.feed(loud, 1.0)
        self.assertEqual([g[0] for g in got], ["typed"])
        self.assertTrue(e.pressed and e.typing)          # 이어서 듣고 있다
        os.remove(got[0][2])


if __name__ == "__main__":
    unittest.main(verbosity=1)
