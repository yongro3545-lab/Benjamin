# -*- coding: utf-8 -*-
import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
import unittest.mock
import zipfile
from pathlib import Path

loader = importlib.machinery.SourceFileLoader("jsetup", str(Path(__file__).resolve().parent.parent / "setup.pyw"))
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("jsetup", loader))
loader.exec_module(m)


class Test(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.s = m.Setup(self.dir / "app", lambda t: None)
        # 시험이 이 PC 에 실제로 설치된 자비스를 찾거나 끄거나 설정을 바꾸지 못하게 한다
        self.s.powershell = lambda script, **env: ""
        self.s.desktop = lambda: self.dir
        for name in ("startfile",):
            p = unittest.mock.patch.object(m.os, name, lambda *a: None, create=True)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(lambda: self.assertEqual(self.s.folder, self.dir / "app"))

    def pack(self, files):
        p = self.dir / "a.zip"
        with zipfile.ZipFile(p, "w") as z:
            for n, t in files.items():
                z.writestr(n, t)
        return p

    def test_update_keeps_my_files(self):
        self.s.unpack(self.pack({"r-main/jarvis.pyw": "1", "r-main/tools.json": "[]", "r-main/VERSION": "1.0"}))
        self.s.settings(voice="M3")
        (self.s.folder / "tools.json").write_text('[{"name": "mine"}]')
        self.s.unpack(self.pack({"r-main/jarvis.pyw": "2", "r-main/tools.json": '[{"name": "mine", "x": 1}, {"name": "new"}]', "r-main/settings.json": "{}", "r-main/VERSION": "1.1"}))
        read = lambda n: (self.s.folder / n).read_text()
        self.assertEqual((read("jarvis.pyw"), json.loads(read("tools.json")), self.s.version()), ("2", [{"name": "mine"}, {"name": "new"}], "1.1"))
        self.assertEqual(json.loads(read("settings.json"))["voice"], "M3")

    def test_bad_path_is_refused(self):
        with self.assertRaises(RuntimeError):
            self.s.unpack(self.pack({"r-main/../../x.txt": "1"}))
        self.assertFalse((self.dir / "x.txt").exists())

    def test_order_is_explained(self):
        for step in (self.s.make_venv, self.s.get_packages, self.s.launch, lambda: self.s.connect("codex")):
            with self.assertRaisesRegex(RuntimeError, "1단계"):
                step()

    def ready(self, place, **broken):
        """설치된 PC 를 흉내 내어 한 번에 하기를 돌린다. broken: 막히는 단계"""
        self.s.unpack(self.pack({"r-main/jarvis.pyw": "1", "r-main/VERSION": "1.0"}))
        did = []

        def job(name):
            def go(*a):
                did.append((name, *a))
                if name in broken:
                    raise RuntimeError(broken[name])
            return go
        for n in ("stop_jarvis", "refresh", "make_venv", "get_packages", "models", "make_shortcut", "connect", "launch"):
            setattr(self.s, n, job(n))
        self.s.has_shortcut = lambda: True
        ok = self.s.one_click(place)
        return ok, did, (self.s.folder / "output" / "설치결과.txt").read_text(encoding="utf-8-sig")

    def test_company_in_one_click(self):
        ok, did, said = self.ready("company", refresh="GitHub 가 막혀 있습니다", connect="Copilot CLI 정책이 꺼져 있습니다")
        self.assertFalse(ok)
        self.assertIn("2가지가 막혔습니다", said)
        self.assertIn("✕ 최신 버전 받기: GitHub 가 막혀 있습니다", said)
        self.assertEqual((did[-1], ("connect", "copilot", True) in did), (("launch",), True))      # 막혀도 자비스는 다시 켠다
        s = self.s.settings()
        self.assertEqual((s["agent"], s["camera_allowed"]), ("copilot", False))

    def test_home_in_one_click(self):
        ok, did, said = self.ready("home")
        self.assertTrue(ok, said)
        self.assertIn(("connect", "claude", True), did)
        self.assertNotIn("camera_allowed", self.s.settings())      # 회사 설정이 섞이지 않는다

    def test_blocked_github_uses_what_i_downloaded(self):
        here = self.dir / "Benjamin-main"
        (here / "models").mkdir(parents=True)
        for n, t in (("jarvis.pyw", "new"), ("VERSION", "2.0"), ("requirements.txt", ""), ("settings.json", "{}"), ("models/big", "x")):
            (here / n).write_text(t)
        self.s.unpack(self.pack({"r-main/jarvis.pyw": "old", "r-main/VERSION": "1.0", "r-main/requirements.txt": ""}))
        self.s.settings(voice="M3")
        self.s.has_packages = lambda: True

        def no():
            raise RuntimeError("받지 못했습니다")
        self.s.get_program = no
        with unittest.mock.patch.dict("os.environ", {"J_HERE": str(here)}):
            self.s.refresh()
        self.assertEqual((self.s.version(), self.s.settings()["voice"], (self.s.folder / "models").exists()), ("2.0", "M3", False))

    def test_login_continues_by_itself(self):
        self.s.unpack(self.pack({"r-main/jarvis.pyw": "1"}))
        state = {"in": False}
        self.s.agent_path, self.s.agent_ready = lambda k: k, lambda k: k == "claude" and state["in"]
        self.s.login = lambda kind, wait: state.update({"in": True})
        self.s.connect("claude", True)
        self.assertEqual(self.s.settings()["agent"], "claude")
        state["in"], self.s.login = False, lambda kind, wait: None
        with self.assertRaisesRegex(RuntimeError, "로그인이 끝나지"):
            self.s.connect("claude", True)

    def test_batch_files_are_plain(self):
        for name in ("company.bat", "home.bat", "setup.bat"):
            data = (Path(__file__).resolve().parent.parent / name).read_bytes()
            self.assertTrue(data.isascii() and data.count(b"\n") == data.count(b"\r\n"), name)


if __name__ == "__main__":
    unittest.main()
