# -*- coding: utf-8 -*-
"""Claude 프로그램에 시키기: 말 나누기, 주소, 답 기다리기 (실제 창은 열지 않는다)"""
import json
import os
import sys
import tempfile
import time
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import claudeapp
import core

TRIP = "00월 00일부터 3박4일 일본 여행지 추천과 전체 예상일정을 짜서 알려줘."


def line(kind, content, **more):
    return json.dumps({"type": kind, "message": {"content": content, **more}}, ensure_ascii=False)


class Words(unittest.TestCase):
    def test_requests(self):
        for text, want in {
            "클로드 코드 프로그램 실행해서, 새채팅화면을 열고, " + TRIP: ("code", TRIP), "바탕화면에서 클로드 코드 열고 새 채팅 열어서 회의록 양식 만들어 줘": ("code", "회의록 양식 만들어 줘"),
            "클라우드 코드 실행해서 새 채팅 열고 회의록 양식 만들어 줘": ("code", "회의록 양식 만들어 줘"), "클로드 열고 새 채팅에서 환율 전망 정리해 줘": ("chat", "환율 전망 정리해 줘"),
            "클로드 코드에 파이썬 공부 순서 알려 달라고 물어봐 줘": ("code", "파이썬 공부 순서 알려 줘"), "클로드에게 내일 발표 개요 짜라고 시켜 줘": ("chat", "내일 발표 개요 짜라"),
            "클로드 코드에 시켜 줘 여행 일정 짜 줘": ("code", "여행 일정 짜 줘"), "클로드 코드 열어 줘": ("code", ""), "클로드 코드 열고 새 채팅 열어 줘": ("code", ""), "클로드 켜 줘": ("chat", "")}.items():
            self.assertEqual(claudeapp.parse(text), want, text)

    def test_misheard(self):
        """정확한 귀가 실제로 적은 모양"""
        for text, want in {"클로드 코드 프로그램 실행에서 새 채팅 화면을 열고 일본 여행지 추천해줘": "일본 여행지 추천해줘", "클로드 코드 프로그램 실행에서 채팅 화면을 열고 일본 여행지 추천해줘": "일본 여행지 추천해줘",
                           "클로드 코드의 다음주 발표 개요 짜라고 시켜줘": "다음주 발표 개요 짜라"}.items():
            self.assertEqual(claudeapp.parse(text), ("code", want), text)

    def test_other_words_are_left(self):
        for text in ("클로드 창 닫아 줘", "클로드 앞으로 가져와 줘", "클로드 코드 창 최대화해 줘", "클라우드에 파일 올려 줘", "클라우드 열어 줘", "클로드 코드가 뭐야", "클로드 열고 저장해 줘", "클로드 코드에서 저장해 줘",
                     "클로드 코드 사용량 알려 줘", "크롬 열고 환율 검색해 줘", "새 탭 열어 줘", "일본 여행 일정 짜 줘"):
            self.assertIsNone(claudeapp.parse(text), text)

    def test_ai_needs_approval(self):
        self.assertTrue(core.careful_step("클로드 코드에 시켜 줘 여행 일정 짜 줘", "여행 일정"))
        self.assertFalse(core.careful_step("클로드 코드 열어 줘", "클로드"))

    def test_link(self):
        u = urllib.parse.urlsplit(claudeapp.link(claudeapp.Ask("code", "A&B 50% 비교해 줘"), "C:\\작업 폴더"))
        self.assertEqual((u.scheme, u.netloc, u.path), ("claude", "code", "/new"))
        self.assertEqual(urllib.parse.parse_qs(u.query), {"q": ["A&B 50% 비교해 줘"], "folder": ["C:\\작업 폴더"]})
        self.assertEqual(claudeapp.link(claudeapp.Ask("chat", "")), "claude://claude.ai/new")

    def test_same_box(self):
        self.assertTrue(claudeapp.same("여행 일정\n짜 줘\u200b", "여행 일정 짜 줘"))
        for shown in ("", "여행 일정 짜 줘 그리고", "Yes, I trust this folder"):
            self.assertFalse(claudeapp.same(shown, "여행 일정 짜 줘"))
        self.assertFalse(claudeapp.same("", ""))


class Answer(unittest.TestCase):
    def wait(self, rows, **more):
        root, got = Path(tempfile.mkdtemp()), []
        (root / "a").mkdir()
        (root / "a" / "old.jsonl").write_text(line("user", TRIP) + "\n" + line("assistant", [{"type": "text", "text": "옛 답"}], id="0", stop_reason="end_turn"), encoding="utf-8")
        os.utime(root / "a" / "old.jsonl", (1, 1))
        (root / "a" / "new.jsonl").write_text("\n".join(rows), encoding="utf-8")
        claudeapp.wait_answer(TRIP, time.time(), lambda *a: got.append(a), root=root, **{"nap": .01, "limit": .2, **more})
        return got

    def test_final_answer(self):
        rows = [line("user", [{"type": "text", "text": TRIP}]), line("assistant", [{"type": "text", "text": "찾아보겠습니다."}], id="1", stop_reason="tool_use"),
                line("assistant", [{"type": "tool_use", "name": "WebSearch", "input": {}}], id="1", stop_reason="tool_use"), line("user", [{"type": "tool_result", "content": "자료"}])]
        self.assertEqual(self.wait(rows), [])                  # 아직 찾는 중
        end = [line("assistant", [{"type": "text", "text": "후쿠오카를 추천합니다."}], id="2", stop_reason="end_turn")]
        self.assertEqual(self.wait(rows + end), [("answer", "후쿠오카를 추천합니다.")])
        self.assertEqual(self.wait(rows + end + ['{"type": "us']), [("answer", "후쿠오카를 추천합니다.")])      # 덜 적힌 줄

    def test_link_text_is_wrapped(self):
        """집 PC 의 실제 기록 모양: 주소로 채운 글은 안내와 함께 감싸여 적힌다"""
        rows = [line("user", f'\n\n<pasted_content id="bd9c">\n<system-reminder>\nA link filled in this message.\n</system-reminder>\n{TRIP}\n</pasted_content id="bd9c">\n'), line("assistant", [{"type": "text", "text": "도쿄"}], id="1", stop_reason="end_turn")]
        self.assertEqual(self.wait(rows), [("answer", "도쿄")])

    def test_question_and_stop(self):
        rows = [line("user", TRIP), line("assistant", [{"type": "tool_use", "name": "AskUserQuestion", "input": {}}], id="1", stop_reason="tool_use")]
        self.assertEqual([k for k, _ in self.wait(rows)], ["look"])
        self.assertEqual(self.wait(rows, stop=lambda: True), [])

    def test_not_found(self):
        self.assertEqual([k for k, _ in self.wait([line("user", "다른 말")], limit=.3)], [])      # 1분을 기다리기 전에 끝난 경우에는 말하지 않는다


if __name__ == "__main__":
    unittest.main(verbosity=1)
