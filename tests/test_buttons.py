# -*- coding: utf-8 -*-
"""버튼을 이름으로 누르기: 고르기와 승인. 실제 창은 건드리지 않는다"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import buttons  # noqa: E402
import core  # noqa: E402
import pcdo  # noqa: E402

ITEMS = [buttons.Item(n, k, i) for i, (n, k) in enumerate([("확인", "버튼"), ("취소(&C)", "버튼"), ("Save As…", "버튼"), ("다음 페이지", "링크"), ("자세히", "링크"), ("자세히", "링크"), ("삭제", "버튼"), ("보기", "탭"), ("보기", "메뉴"), ("저장 안 함", "버튼")])]


class Test(unittest.TestCase):
    def test_words(self):
        for t, want in (("확인 버튼 눌러 줘", ("확인", "")), ("취소 눌러 줘", ("취소", "")), ("다음 페이지 링크 클릭해 줘", ("다음페이지", "링크")), ("저장이라고 적힌 버튼 눌러", ("저장", "")), ("보기 탭 눌러 줘", ("보기", "탭")), ("화면에 있는 동의 버튼을 눌러 주세요", ("동의", ""))):
            d = pcdo.parse(t)
            self.assertEqual((d and d.kind, d and d.arg), ("click", want), t)
        self.assertEqual(pcdo.parse("엔터 눌러 줘").kind, "keys")
        for t in ("버튼 눌러 줘", "이거 눌러 줘", "확인 버튼을 누르면 어떻게 돼", "저장하고 확인 눌러 줘"):
            d = pcdo.parse(t)
            self.assertFalse(d and d.kind == "click", t)

    def test_choose(self):
        pick = lambda *a: buttons.choose(*a)[0].name
        self.assertEqual([pick("확인", ITEMS), pick("ok", ITEMS), pick("취소", ITEMS), pick("다음페이지", ITEMS), pick("보기", ITEMS, "탭")], ["확인", "확인", "취소(&C)", "다음 페이지", "보기"])
        self.assertEqual(buttons.choose("화긴", ITEMS), (ITEMS[0], True))
        for name in ("자세히", "보기", "결제", "가"):
            with self.assertRaises(ValueError):
                buttons.choose(name, ITEMS)

    def test_approval(self):
        b = lambda n: buttons.Item(n, "버튼", 0)
        for name, text in (("보내기", ""), ("삭제(&D)", ""), ("Send", ""), ("결제하기", ""), ("Pay now", ""), ("확인", "파일 3개를 삭제합니다"), ("OK", "Permanently delete?"), ("저장 안 함", ""), ("아니요", "변경 내용을 저장할까요?"), ("동의함", "")):
            self.assertTrue(buttons.reason(name, b(name), False, text), name)
        self.assertTrue(buttons.reason("화긴", b("확인"), True, ""))
        for name, text in (("확인", "글꼴을 고르세요"), ("취소", "파일을 삭제할까요?"), ("보기", ""), ("다음 페이지", "")):
            self.assertFalse(buttons.reason(name, b(name), False, text), name)

    def test_ai_never_presses_alone(self):
        self.assertTrue(core.careful_step("확인 버튼 눌러 줘", "확인 버튼 눌러 줘"))
        self.assertNotIn("버튼 눌러", pcdo.MENU)
        with self.assertRaises(ValueError):
            pcdo.run(pcdo.parse("확인 버튼 눌러 줘"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
