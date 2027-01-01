# -*- coding: utf-8 -*-
"""실행: python tests/test_wake.py"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from voice import SPEAKING, VOICES, readable, split
from wake import Ear, barged, done_word, match, nearly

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

    def test_done(self):
        """집 PC 에서 목소리 5개로 "Done"을 말했을 때 실제로 적힌 모양"""
        job = lambda t: t.replace(" ", "") in ("내일일정", "오늘날씨알려줘")
        for t, want in (("오늘 날씨 알려줘던", "오늘 날씨 알려줘"), ("매일 정리해줘 done", "매일 정리해줘"), ("보고서 초안을 짧게 써줘짠", "보고서 초안을 짧게 써줘"), ("이번달 실적을 표로 만들어주던", "이번달 실적을 표로 만들어줘"),
                        ("내일 일정던", "내일 일정"), ("실적 보고서 던", "실적 보고서"), ("Done.", ""), ("던", ""), ("ton", "")):
            self.assertEqual(done_word(t, is_job=job), (want, True), t)
        for t in ("메모해 줘 보낼 돈", "이번 달 들어온 돈", "화면 하단", "프로그램 진단", "어제 하던", "3 ton", "회의 끝", "1번 끝", "끝", "이상", "돈", "내일 일정 정도", "루틴 실행", "그러니"):
            self.assertEqual(done_word(t, is_job=job), (t, False), t)
        self.assertEqual(done_word("끝", "실적을 표로 만들어 줘"), ("", True))
        self.assertEqual(done_word("돈", "실적을 표로 만들어 줘"), ("", True))
        self.assertEqual(done_word("돈", "이번 달 나간"), ("돈", False))

    def test_stop_over_his_voice(self):
        own = "오늘 부산은 맑고 낮 기온은 8도입니다. 오후에는 바람이 조금 불겠습니다."
        for t in ("벤자민멈", "벤자민 멈춰", "부산은벤자민멈 끼오", "입니다벤자민 멈춰 에는 바람 이", "부산은벤 잠멈 첫 끼온는", "팔도인 벤자민 멈춘 후에는 발", "벤자민 그만", "멈춰"):
            self.assertTrue(barged(t, NAMES, own), t)
        for t in ("오늘 부 산은 말고", "고 낮 기온 은 8도 입니다", "는 바람 이 조금 불겠습니다", "", "벤자민", "그 사람이 멈춘 뒤에", "비가 그만 오면"):
            self.assertFalse(barged(t, NAMES, own), t)
        self.assertFalse(barged("벤자민 멈춰라고 하세요", NAMES, "멈추려면 벤자민, 멈춰라고 하세요."))
        self.assertFalse(barged("작업을 멈춰", NAMES, "작업을 멈춰 두었습니다."))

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
