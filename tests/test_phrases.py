# -*- coding: utf-8 -*-
"""AI 없이 하는 일을 여러 말투로 시켜도 같은 일로 알아듣는지"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import core  # noqa: E402
import extra  # noqa: E402
import phrases  # noqa: E402
from learner import SURE, Learner  # noqa: E402

SAME = {
    "업데이트해 줘": ["프로그램 업데이트해 줘", "프로그램 업데이트", "프로그램 좀 업데이트해 줘", "네 프로그램 업데이트해 줘", "최신 버전으로 업데이트해 줘", "새 버전 받아 줘", "프로그램 업데이트 부탁해", "지금 업데이트해 줘"],
    "새 버전 확인해 줘": ["새 버전 있어", "업데이트 확인해 줘", "지금 버전 뭐야"],
    "메일 정리해 줘": ["메일 좀 읽어 줘", "메일 온 거 있어", "받은 메일 정리해 줘", "중요한 메일 알려 줘", "메일함 열어서 정리해 줘", "메일 좀 봐 줘"],
    "오늘 메일 정리해 줘": ["오늘 온 메일 알려 줘", "오늘 메일 읽어 줘"],
    "내일 일정 알려 줘": ["내일 회의 있어", "내일 일정 뭐야", "내일 스케줄 보여 줘"],
    "다음 주 일정 알려 줘": ["다음 주 일정 보여 줘"],
    "할 일 알려 줘": ["해야 할 일 알려 줘", "오늘 할 일 뭐 있어"],
    "아침 브리핑 해 줘": ["브리핑 시작해 줘", "오늘 뭐 해야 돼"],
    "이번 주 한 일 정리해 줘": ["주간 보고 만들어 줘", "이번 주 업무 정리해 줘"],
    "화면 정리해 줘": ["화면 좀 읽어 줘", "화면에 있는 거 정리해 줘", "이 화면 요약해 줘"],
    "보고서 파일 찾아 줘": ["보고서 찾아 줘", "보고서 좀 찾아 줘"],
}
# 바꾸면 안 되는 말
KEEP = ["김부장 메일 찾아 줘", "일정 추가해 줘 내일 오후 2시 회의", "내일 3시 회의 일정에 넣어 줘", "견적서 확인 할 일에 넣어 줘", "엑셀 업데이트해 줘", "파이썬으로 업데이트 기능을 만들어 줘", "메일 답장 초안 써 줘",
        "프로그램 업데이트하면 뭐가 달라져", "메일 정리하는 매크로를 만들어 줘", "메모해 줘 메일 확인", "일정 관리 프로그램을 만들어 줘", "엑셀 열어 줘", "실적 보고서 파일 찾아 줘", "내일 발표할 내용을 정리해 줘"]


class Test(unittest.TestCase):
    def test_same_meaning(self):
        flat = lambda s: s.replace(" ", "")
        for want, rows in SAME.items():
            for t in (want, *rows):
                self.assertEqual(flat(phrases.canon(t)), flat(want), t)

    def test_other_words_are_kept(self):
        for t in KEEP:
            self.assertEqual(phrases.canon(t), t)

    def test_describing_a_job_is_not_an_order(self):
        self.assertFalse(core.fits("메일정리", "메일정리하는매크로를만들어줘"))
        self.assertTrue(core.fits("메일정리", "메일정리해줘"))

    def test_blurred_variants(self):
        with tempfile.TemporaryDirectory() as d:
            me = Learner(list(phrases.ALSO), d, phrases.ALSO)
            for heard, want in (("프로그램 없데이트 해저", "업데이트해 줘"), ("메일 화긴해 줘", "메일 정리해 줘"), ("주간 보고 만드러 줘", "이번 주 한 일 정리해 줘")):
                say, score = me.guess([heard])
                self.assertEqual(say, want, heard)
                self.assertGreaterEqual(score, SURE, heard)
            self.assertLess(me.whole(["엑셀 업데이트해 줘"], "업데이트해 줘"), .88)

    def test_calc(self):
        self.assertIn("46,250", extra.calc("1250 곱하기 37"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
