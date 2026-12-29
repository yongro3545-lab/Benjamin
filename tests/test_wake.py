# -*- coding: utf-8 -*-
"""실행: python tests/test_wake.py"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from voice import SPEAKING, VOICES, readable, split
from wake import Ear, match, nearly

NAMES = ["벤자민"]


class Test(unittest.TestCase):
    def test_called(self):
        for t in ("벤자민", "벤자민!", "벤저민", "벤잠이", "Benjamin", "아 벤자민", "벤자미"):
            self.assertEqual(match(t, NAMES), "", t)
        self.assertEqual(match("벤잠이 업무 보고 폴더 열어줘", NAMES), "업무 보고 폴더 열어줘")

    def test_first_sound_is_cut(self):
        self.assertEqual([match(t, NAMES) for t in ("자민", "자민아", "자민 몇 시야")], ["", "", "몇 시야"])
        for t in ("자민당 뉴스", "이자민", "어제 자민"):
            self.assertIsNone(match(t, NAMES), t)

    def test_call_at_end_and_twice(self):
        self.assertEqual(match("저기 벤자민", NAMES), "")
        self.assertEqual(match("야 내 말 좀 들어 봐 벤자민", NAMES), "")
        for t, want in (("변드민", True), ("밴드민", True), ("비타민", False), ("네", False), ("회의 자료 보내", False), ("반장님", False)):
            self.assertEqual(nearly(t, NAMES), want, t)

    def test_blurred_name_with_clear_job(self):
        ear = Ear("x", NAMES, lambda *a: None)
        ear.is_job = lambda t: t == "오늘 일정 알려줘"
        self.assertEqual(ear.name_then_job("감자민 오늘 일정 알려줘"), "오늘 일정 알려줘")
        for t in ("김부장 오늘 일정 알려줘", "감자민 점심 먹자", "오늘 일정 알려줘"):
            self.assertIsNone(ear.name_then_job(t), t)

    def test_not_called(self):
        for t in ("비타민 좀 줘", "벤치마킹 자료", "주민 센터", "벤츠 자동차", "변재민 씨", "배 자민 했어", "반장님 안녕하세요", "글루 스카이", "",
                  "어제 회의에서 만난 사람이 벤자민입니다"):
            self.assertIsNone(match(t, NAMES), t)

    def test_split(self):
        t = "달성률은 97.5%입니다. 다음은 부산입니다!\n끝"
        self.assertEqual([s.strip() for _, s in split(t)], ["달성률은 97.5%입니다.", "다음은 부산입니다!", "끝"])
        self.assertTrue(all(t[i:i + len(s)] == s for i, s in split(t)))
        SPEAKING["RH"] = "알에이치"
        self.assertGreaterEqual(len(VOICES), 20)
        self.assertEqual(readable("RH 자료.pptx 97%"), "알에이치 자료 파일 97 퍼센트")


if __name__ == "__main__":
    unittest.main(verbosity=1)
