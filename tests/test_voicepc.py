# -*- coding: utf-8 -*-
"""말로 PC 다루기, 키 누르고 말하기, 문장이 끝날 때까지 기다리기"""
import os
import queue
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import numpy as np

import core
import holdkey
import pcdo
import screen
from wake import Ear, Precise, unfinished


class Do(unittest.TestCase):
    def test_words(self):
        for text, want in {
            "저장해 줘": ("keys", "저장"), "이 문서 저장해 줘": ("keys", "저장"), "복사해 줘": ("keys", "복사"), "붙여 넣어 줘": ("keys", "붙여 넣기"), "실행 취소해 줘": ("keys", "되돌리기"),
            "전체 선택해 줘": ("keys", "전체 선택"), "새 탭 열어 줘": ("keys", "새 탭"), "탭 닫아 줘": ("keys", "탭 닫기"), "새로고침해 줘": ("keys", "새로 고침"), "아래로 내려 줘": ("keys", "아래로"),
            "위로 올려 줘": ("keys", "위로"), "화면 확대해 줘": ("keys", "확대"), "음악 재생해 줘": ("keys", "재생·일시정지"), "다음 곡 틀어 줘": ("keys", "다음 곡"),
            "창 다 내려 줘": ("desktop", None), "화면 캡처해 줘": ("shot", None), "블루투스 설정 열어 줘": ("open", None), "다운로드 폴더 열어 줘": ("open", None), "제어판 열어 줘": ("open", None),
            "크롬 앞으로 가져와 줘": ("focus", None), "엑셀 창 최소화해 줘": ("min", None), "엑셀 창 최대화해 줘": ("max", None), "엑셀 왼쪽에 붙여 줘": ("left", None), "크롬 창 닫아 줘": ("close", None),
            "컴퓨터 꺼 줘": ("power", None), "입력해 줘 안녕하세요": ("type", None), "회의는 세 시입니다라고 입력해 줘": ("type", None),
        }.items():
            d = pcdo.parse(text)
            self.assertIsNotNone(d, text)
            self.assertEqual(d.kind, want[0], text)
            if want[1]:
                self.assertEqual(d.label, want[1], text)
        self.assertEqual(pcdo.parse("입력해 줘 안녕하세요").arg, "안녕하세요")
        self.assertTrue(pcdo.parse("컴퓨터 꺼 줘").ask and pcdo.parse("컴퓨터 다시 시작해 줘").ask)

    def test_other_words_are_left(self):
        for text in ("메일 정리해 줘", "정리한 거 파일로 저장해 줘", "보고서 저장하는 방법 알려 줘", "메일 보내 줘", "파일 삭제해 줘", "컴퓨터 상태 알려 줘", "닫아 줘", "바탕화면 파일 보여 줘", "화면 정리해 줘",
                     "다운로드 폴더 정리해 줘", "일정 추가해 줘 내일 회의", "소리 줄여 줘", "새 버전 받아 줘", "엑셀 열어 줘", "컴퓨터가 자꾸 꺼지는데 왜 그래", "휴지통 비워 줘"):
            self.assertIsNone(pcdo.parse(text), text)

    def test_menu_is_understood(self):
        """AI 에게 알려 준 말 가운데 창과 단축키는 모두 실제로 할 수 있어야 한다"""
        for line in pcdo.MENU.splitlines()[:2]:
            for say in line.split(" / "):
                say = say.split(" (")[0]
                if any(k in say for k in ("엑셀 열어", "파일 찾아", "EP 열어", "검색해")):
                    continue
                self.assertIsNotNone(pcdo.parse(say + (" 안녕" if say.startswith("입력") else "")), say)

    def test_risky_steps_need_approval(self):
        for step in ("입력해 줘 안녕", "크롬 창 닫아 줘", "저장해 줘", "컴퓨터 꺼 줘", "할 일 추가해 줘 확인", "금리 전망 검색해 줘", "화면 잠가 줘"):
            self.assertTrue(core.careful_step(step, "환율 좀 찾아봐"), step)
        for step in ("크롬 앞으로 가져와 줘", "아래로 내려 줘", "환율 검색해 줘", "오늘 일정 알려 줘"):
            self.assertFalse(core.careful_step(step, "환율 좀 찾아봐"), step)


class Own(unittest.TestCase):
    def test_only_own_windows_are_left_out(self):
        real = pcdo.pcinfo.handles
        self.addCleanup(setattr, pcdo.pcinfo, "handles", real)
        pcdo.pcinfo.handles = lambda: [(1, "pythonw", "자비스 대시보드"), (2, "claude", "자비스 — Claude"), (3, "excel", "자비스.xlsx")]
        self.assertEqual([r[0] for r in pcdo.windows()], [2, 3])


class Hold(unittest.TestCase):
    def go(self, frames, choice="ctrl+alt"):
        """frames: (시각, 눌린 키들)"""
        got, now = [], set()
        h = holdkey.HoldKey(got.append, choice, lambda k: k in now)
        for t, keys in frames:
            now.clear()
            now.update(keys)
            h.step(t)
        return got

    def test_down_and_up(self):
        both = {0x11, 0x12, 0xA2, 0xA4}
        self.assertEqual(self.go([(1, both), (1.1, both), (1.3, both), (5, both), (6, {0x11}), (7, set())]), ["down", "up"])
        self.assertEqual(self.go([(1, both), (1.1, set())]), [])                          # 스친 것
        self.assertEqual(self.go([(1, {0xA3, 0x11}), (1.3, {0xA3, 0x11}), (2, set())], "rctrl"), ["down", "up"])
        self.assertEqual(self.go([(1, both), (2, both)], ""), [])

    def test_other_shortcuts(self):
        both = {0x11, 0x12, 0xA2, 0xA4}
        self.assertEqual(self.go([(1, both), (1.1, both | {0x20}), (2, both), (3, set())]), [])           # Ctrl+Alt+Space
        self.assertEqual(self.go([(1, both), (1.3, both), (1.5, both | {0x41}), (2, set())]), ["down", "cancel"])


class Vad:
    talking = False

    def accept_waveform(self, x): pass
    def empty(self): return True
    def reset(self): pass
    def is_speech_detected(self): return self.talking


class Listen(unittest.TestCase):
    def ear(self, words="보고서 열어 줘"):
        got = []
        e = Ear("x", ["벤자민"], lambda *a: got.append(a))
        e.vad, e.engine, e.text = Vad(), 1, lambda x: words
        return e, got

    def test_key_keeps_all(self):
        e, got = self.ear()
        loud, still = np.full(512, .1, np.float32), np.zeros(512, np.float32)
        e.hold_down()
        for b in [loud] * 40 + [still] * 200 + [loud] * 40:              # 6초를 쉬어도 끊지 않는다
            e.feed(b, 1.0)
        self.assertEqual(got, [])
        e.hold_up()
        e.feed(still, e.release_at + .1)
        self.assertEqual((got[-1][0], got[-1][1]), ("held", "보고서 열어 줘"))
        self.assertGreater(os.path.getsize(got[-1][2]), 280 * 512 * 2)
        os.remove(got[-1][2])
        self.assertIsNone(e.pressed)

    def test_key_without_voice(self):
        e, got = self.ear()
        e.hold_down()
        e.feed(np.zeros(512, np.float32), 1.0)
        e.hold_up()
        e.feed(np.zeros(512, np.float32), e.release_at + 1)
        self.assertEqual(got, [("held", "", None)])
        e.hold_down()
        e.hold_up(False)
        self.assertIsNone(e.pressed)

    def test_waits_for_the_end(self):
        for t in ("내가 메일을 정리하려고 하는데", "어제 만든 보고서를", "그리고", "내가 말을 하는 과정에서 나의", "이라고 부르고 나면"):
            self.assertTrue(unfinished(t), t)
        for t in ("보고서를 찾아 줘", "이건 왜 안 될까요", "표로 만들어 주세요", "뭐가 달라졌어"):
            self.assertFalse(unfinished(t), t)
        for t in ("오늘 날씨", "내일 회의", "이번 달 실적 보고"):                       # 이름으로 끝난 말은 오래 기다리지 않는다
            self.assertFalse(unfinished(t), t)
        for text, end in (("보고서를 찾아 줘", .825), ("작업이 잘 안 돼", 1.5), ("어제 만든 보고서를", 4.0)):
            e, got = self.ear()
            e.pause = 1.5
            e.gather("called", text, np.zeros(1600, np.float32), 10.0)
            e.wait_end(10 + end - .1)
            self.assertTrue(e.parts, text)
            e.wait_end(10 + end + .1)
            self.assertFalse(e.parts, text)


class Sharp:
    """정밀 귀 흉내: 소리 길이를 글자로 돌려준다"""
    on = True

    def __init__(self):
        self.real = Precise("x", ["벤자민", "메일", "일정", "할 일", "업데이트", "브리핑"])
        self.real.one = lambda x: f"{len(x)}개"
        self.asked = []

    def ready(self): return True

    def ahead(self, x):
        self.asked.append(len(x))
        return self.real.ahead(x)


class Ahead(Listen):
    def test_listens_while_talking(self):
        e, got = self.ear("작업이 잘 안 돼")
        e.precise = s = Sharp()
        loud, still = np.full(512, .1, np.float32), np.zeros(512, np.float32)
        e.hold_down()
        for b in [loud] * 150 + [still] * 40:
            e.feed(b, 1.0)
        self.assertEqual(len(s.asked), 1)                          # 아직 키를 떼지 않았는데 앞부분을 듣고 있다
        for b in [loud] * 60:
            e.feed(b, 1.0)
        e.hold_up()
        e.feed(still, e.release_at + .1)
        n, parts = s.plan
        s.real.plan = s.plan
        self.assertEqual(s.real.text(np.zeros(n, np.float32)), " ".join(f"{k}개" for k in s.asked))
        self.assertEqual(sum(s.asked), n)
        self.assertEqual(e.early, [])                              # 다음 말에 섞이지 않는다
        s.real.plan = s.plan
        self.assertEqual(s.real.text(np.zeros(1600, np.float32)), "1600개")      # 다른 소리에는 쓰지 않는다
        os.remove(got[-1][2])

    def test_echo_is_not_speech(self):
        p = Precise("x", ["벤자민", "메일", "일정", "할 일", "업데이트", "브리핑"])
        self.assertTrue(p.echo("벤자민 메일 일정 할 일 업데이트 브리핑."))
        self.assertTrue(p.echo("지금 내가 메일, 일정, 할 일, 업데이트 해 줘"))
        self.assertFalse(p.echo("메일 일정 할 일 알려 줘"))
        p.one = lambda x: None
        self.assertEqual(p.text(np.zeros(1600, np.float32)), "")


class Screen(unittest.TestCase):
    def test_title(self):
        self.assertEqual(screen.core_title("받은편지함 (12) - Chrome"), "받은편지함")
        self.assertEqual(screen.core_title("[3] 사내 메일 | 포털 - 개인 - Microsoft​ Edge"), "사내 메일")


if __name__ == "__main__":
    unittest.main(verbosity=1)
