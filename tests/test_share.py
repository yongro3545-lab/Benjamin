# -*- coding: utf-8 -*-
"""한 저장소를 집 PC와 회사 PC가 함께 쓰는 상황을 이 PC 안에서 흉내 낸다"""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import share


class Test(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.url = str(self.dir / "r.git")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.url], check=True)
        for pc, role in (("a", "home"), ("b", "company")):
            (self.dir / pc).mkdir()
            shutil.copy(ROOT / "share.py", self.dir / pc)
            self.run_on(pc, "init", self.url, "--role", role)

    def run_on(self, pc, *args, code=0):
        r = subprocess.run([sys.executable, str(self.dir / pc / "share.py"), *args], capture_output=True)
        out = r.stdout.decode() + r.stderr.decode()
        self.assertEqual(r.returncode, code, out)
        return out

    def test_hand_over(self):
        self.run_on("a", "todo", "표 정리")
        self.run_on("b", "sync")
        self.assertIn("표 정리", self.run_on("b", "todos"))
        self.assertIn("받기 전용", self.run_on("b", "add", "회사 일", code=1))
        self.run_on("b", "two-way", "on")
        self.run_on("a", "add", "집에서 한 일")                       # b 가 모르는 사이 a 가 먼저 올림
        n = [json.loads(p.read_text(encoding="utf-8")) for p in (self.dir / "b" / "share" / "records").glob("*/*.json")][0]["id"]
        self.run_on("b", "done", n, "--by", "Copilot")
        self.run_on("a", "sync")
        self.assertIn("없습니다", self.run_on("a", "todos"))
        readme = (self.dir / "a" / "share" / "README.md").read_text(encoding="utf-8")
        self.assertTrue(all(t in readme for t in ("Copilot", "집에서 한 일")))
        share.ROOT = self.dir / "a" / "share"
        self.assertIn("표 정리", share.context(False).split("최근 한 일")[1])
        self.assertNotIn("Copilot", share.context(True))               # 회사 기록은 외부 AI 에 보내지 않는다

    def test_secret_is_refused(self):
        for t in ("api_key: abcd1234", "비밀번호=1234", "sk-abcdefghijklmnop"):
            self.assertIn("기록하지 않았습니다", self.run_on("a", "add", t, code=1))


if __name__ == "__main__":
    unittest.main()
