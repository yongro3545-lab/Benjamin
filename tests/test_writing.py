# -*- coding: utf-8 -*-
"""적으면 안 되는 칸에 글을 넣지 않는지"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import writing


class Where(unittest.TestCase):
    def test_refuse(self):
        edit, document, button, cell = 50004, 50030, 50000, 50029
        self.assertEqual([writing.refuse(k, False, False) for k in (edit, document, cell, 50033)], [""] * 4)
        self.assertEqual(writing.refuse(edit, True, False), writing.PASSWORD)
        self.assertEqual(writing.refuse(document, False, True), writing.NO_BOX)      # 읽기만 되는 웹 페이지
        self.assertEqual(writing.refuse(button, False, False), writing.NO_BOX)


if __name__ == "__main__":
    unittest.main(verbosity=1)
