# -*- coding: utf-8 -*-
"""끊김, 꺼짐, 막힌 PC 에 대비한 부분"""
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import core  # noqa: E402
import guard  # noqa: E402
import mic  # noqa: E402
import summary  # noqa: E402
import wake  # noqa: E402

BLOCK = 512 / wake.RATE


class Vad:
    """소리가 있으면 말소리로 보고, 0.6초 조용하면 한 구간으로 내놓는다"""

    def __init__(self):
        self.total, self.start, self.still, self.out = 0, None, 0, []

    front = property(lambda s: s.out[0])

    def accept_waveform(self, x):
        if np.abs(x).max() > .05:
            self.start = self.total if self.start is None else self.start
            self.still = 0
        elif self.start is not None:
            self.still += len(x)
            if self.still >= wake.RATE * .6:
                n = self.total + len(x) - self.still - self.start
                self.out.append(types.SimpleNamespace(samples=np.zeros(n, np.float32), start=self.start))
                self.start = None
        self.total += len(x)

    empty = lambda s: not s.out
    pop = lambda s: s.out.pop(0)
    is_speech_detected = lambda s: s.start is not None
    reset = lambda s: s.__init__()


class Listening(unittest.TestCase):
    def hear(self, *said, jobs=()):
        """said: (말, 그 뒤에 쉬는 초). [(종류, 글자)]"""
        got, words = [], iter([w for w, _ in said])
        ear = wake.Ear("x", ["벤자민"], lambda k, t, w: got.append((k, t)))
        ear.vad, ear.text, ear.is_job, ear.save = Vad(), lambda seg: next(words), lambda t: t in jobs, lambda s: "x.wav"
        ear.mine = types.SimpleNamespace(names=[])
        now = 100.0
        for _, rest in said:
            for on, sec in ((.2, 1.0), (0.0, rest)):
                for _ in range(int(sec / BLOCK)):
                    now += BLOCK
                    ear.feed(np.full(512, on, np.float32), now)
        return [g for g in got if g[0] in ("called", "command")]

    def test_pause_does_not_cut(self):
        self.assertEqual(self.hear(("벤자민", 1.0), ("용량이 얼마나 되는지", 1.2), ("알려 줘", 4)), [("called", ""), ("command", "용량이 얼마나 되는지 알려 줘")])
        self.assertEqual(self.hear(("벤자민 이번 달 실적", 1.2), ("표로 만들어 줘", 4)), [("called", "이번 달 실적 표로 만들어 줘")])

    def test_unfinished_waits_longer(self):
        self.assertEqual(self.hear(("벤자민", 1.0), ("프로그램이 잘 열리긴 하는데", 2.3), ("작업이 안 돼", 4))[1:], [("command", "프로그램이 잘 열리긴 하는데 작업이 안 돼")])

    def test_known_job_is_quick(self):
        self.assertEqual(self.hear(("벤자민 오늘 일정 알려줘", .7), jobs=["오늘 일정 알려줘"]), [("called", "오늘 일정 알려줘")])

    def test_long_talk_is_not_an_order(self):
        self.assertTrue(core.fits("오늘 일정", "오늘일정알려줘"))
        self.assertFalse(core.fits("작업 현황", "내가지난주에말한내용중에작업현황이라는말이나온문서가있었는지찾아줘"))

    def test_precise_rests_only_when_short_of_memory(self):
        p = wake.Precise("x", ["벤자민"])
        for room, left in ((True, True), (False, False)):
            p.engine, p.used = object(), -1000.0
            with mock.patch.object(wake, "roomy", lambda: room):
                p.rest()
            self.assertEqual(p.engine is not None, left)


class Staying(unittest.TestCase):
    def test_devices_are_not_reread_while_speaking(self):
        calls = []
        sd = types.SimpleNamespace(_terminate=lambda: calls.append(1), _initialize=lambda: None)
        with mock.patch.dict(sys.modules, sounddevice=sd):
            ready, done = threading.Event(), threading.Event()

            def speaking():
                with mic.SOUND:
                    ready.set()
                    done.wait(5)
            t = threading.Thread(target=speaking)
            t.start()
            ready.wait(5)
            self.assertFalse(mic.refresh())
            done.set()
            t.join()
            self.assertEqual(calls, [])
            self.assertTrue(mic.refresh())
            self.assertEqual(calls, [1])

    def test_guard_restarts_after_crash_only(self):
        for codes, runs in (([0], 1), ([1], 1), ([0xC0000005, 0], 2), ([0xC0000005] * 9, 4)):
            left, began = list(codes), []
            fake = lambda cmd, **k: (began.append(cmd), types.SimpleNamespace(wait=lambda: left.pop(0)))[1]
            with tempfile.TemporaryDirectory() as d, mock.patch.object(guard, "FILE", Path(d) / "c.log"), mock.patch.object(guard.subprocess, "Popen", fake), \
                    mock.patch.object(guard.time, "sleep", lambda s: None), mock.patch.object(guard, "WINDOWS", False):
                guard.watch("x")
                self.assertEqual(len(began), runs)
                self.assertEqual(len(guard.deaths()), sum(c > 1 for c in codes[:runs]))

    def test_blocked_python_falls_back(self):
        tried, real = [], subprocess.Popen

        def popen(cmd, **k):
            tried.append(cmd[0])
            if cmd[0] == "blocked-python":
                raise PermissionError(5, "blocked")
            return real(cmd, **k)
        with mock.patch.object(core.subprocess, "Popen", popen):
            p = core.launch(["blocked-python", "-c", "print('ok')"])
            self.assertEqual(p.communicate()[0].strip(), b"ok")
        self.assertEqual(tried, ["blocked-python", sys.executable])


class Summary(unittest.TestCase):
    def test_shape(self):
        head, items, more = summary.shape("달성률은 97.5%입니다.\n- 부산: 12억 원\n- 광양: 9억 원")
        self.assertEqual((head, items, more), ("달성률은 97.5%입니다.", ["부산: 12억 원", "광양: 9억 원"], False))
        head, items, more = summary.shape("결론입니다.\n" + "\n".join(f"- 항목 {i}" for i in range(9)))
        self.assertEqual((len(items), more), (summary.MOST + 1, True))

    def test_speech_is_short(self):
        self.assertEqual(summary.speech("짧은 답입니다."), "짧은 답입니다.")
        self.assertLess(len(summary.speech("이 문장은 꽤 긴 편에 속하는 문장입니다. " * 30)), 220)


class Zip(unittest.TestCase):
    def test_wrong_zip_changes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "a.zip"
            with zipfile.ZipFile(bad, "w") as z:
                z.writestr("x/hello.txt", "hi")
            before = (ROOT / "VERSION").read_bytes()
            p = subprocess.run([sys.executable, str(ROOT / "setup.pyw"), "--do", "zip", str(bad)], capture_output=True)
            self.assertNotEqual(p.returncode, 0)
            self.assertEqual((ROOT / "VERSION").read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=1)
