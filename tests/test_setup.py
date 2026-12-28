# -*- coding: utf-8 -*-
import importlib.machinery
import importlib.util
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

loader = importlib.machinery.SourceFileLoader("jsetup", str(Path(__file__).resolve().parent.parent / "setup.pyw"))
m = importlib.util.module_from_spec(importlib.util.spec_from_loader("jsetup", loader))
loader.exec_module(m)


class Test(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.s = m.Setup(self.dir / "app", lambda t: None)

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


if __name__ == "__main__":
    unittest.main()
