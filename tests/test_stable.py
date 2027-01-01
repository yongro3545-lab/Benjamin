# -*- coding: utf-8 -*-
"""끊김, 꺼짐, 막힌 PC 에 대비한 부분"""
import queue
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

    def test_done_does_not_wait(self):
        self.assertEqual(self.hear(("벤자민", 1.0), ("이번 달 실적을 표로", .8), ("던", .7))[1:], [("command", "이번 달 실적을 표로 done")])
        self.assertEqual(self.hear(("벤자민 실적 표를 만들어줘던", .7)), [("called", "실적 표를 만들어줘 done")])
        self.assertEqual(self.hear(("벤자민", 1.0), ("던", .7))[1:], [("command", "done")])
        self.assertEqual(self.hear(("벤자민", 1.0), ("이번 달 나간", .8), ("돈", 4))[1:], [("command", "이번 달 나간 돈")])

    def test_stop_while_he_speaks(self):
        """말하는 동안에는 멈추라는 말만 듣고, 한 번만 알린다"""
        for own, said, want in (("오늘은 맑습니다.", "오늘은벤자민 멈춰", 1), ("오늘은 맑습니다.", "오늘은 맑습니다", 0), ("", "벤자민 멈춰", 0)):
            got, asked = [], []
            ear = wake.Ear("x", ["벤자민"], lambda k, t, w: got.append(k))
            ear.vad, ear.text = Vad(), lambda seg: asked.append(len(seg)) or said
            ear.mute_until, ear.own, now = 110.0, own, 100.0
            for _ in range(int(4 / BLOCK)):
                now += BLOCK
                ear.feed(np.full(512, .2, np.float32), now)
            self.assertEqual(got, ["barge"] * want)
            self.assertLess(len(asked), 11)
            self.assertLessEqual(max(asked, default=0), 2 * wake.RATE)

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


class Alive(unittest.TestCase):
    def listen(self, feed, blocks, until, wait=8):
        """가짜 마이크로 귀를 실제로 돌린다"""
        got, opened = [], []
        ear = wake.Ear("x", ["벤자민"], lambda *a: got.append(a))
        ear.load = lambda: setattr(ear, "vad", Vad())
        ear.feed = feed(ear)

        class Mic:
            def __init__(self, q):
                self.q = q

            def __enter__(self):
                opened.append(1)
                threading.Thread(target=self.fill, daemon=True).start()

            def fill(self):
                for b in blocks:
                    try:
                        self.q.put((b, 0.0), timeout=2)
                    except queue.Full:
                        return

            def __exit__(self, *a):
                return False
        ear.stream = lambda sd, q: Mic(q)
        sd = types.SimpleNamespace(PortAudioError=type("E", (Exception,), {}), _terminate=lambda: None, _initialize=lambda: None)
        real = wake.time.sleep
        with tempfile.TemporaryDirectory() as d, mock.patch.dict(sys.modules, sounddevice=sd), mock.patch.object(guard, "FILE", Path(d) / "c.log"), mock.patch.object(wake.time, "sleep", lambda s: real(min(s, .01))):
            ear.start()
            end = wake.time.monotonic() + wait
            while not until(ear, got, opened) and wake.time.monotonic() < end:
                real(.01)
            alive = ear.is_alive()
            ear.running = False
            ear.join(5)
        return alive, got, opened, ear

    def test_ear_survives_any_error(self):
        for error in (MemoryError("Unable to allocate 1.39 MiB"), RuntimeError("bad"), KeyError("x")):
            times = []

            def feed(ear, error=error):
                def go(block, now):
                    times.append(1)
                    if len(times) == 1:
                        ear.pressed = [block]
                        ear.precise = types.SimpleNamespace(engine=object(), plan=1, lock=threading.Lock(), on=True, ready=lambda: True)
                        raise error
                return go
            alive, got, opened, ear = self.listen(feed, [np.ones(512, np.float32)] * 3, lambda e, g, o: len(times) > 4)
            self.assertTrue(alive and len(opened) >= 2 and len(times) > 4, error)
            self.assertIn(("held", "", None), got)                       # 키를 누르고 말하던 중이면 기다리게 두지 않는다
            self.assertEqual(ear.precise.engine is None, isinstance(error, MemoryError))
            self.assertEqual("메모리" in next(g[1] for g in got if g[0] == "ear" and g[1] != "ready"), isinstance(error, MemoryError))

    def test_dead_silence_reopens_mic(self):
        sec = wake.RATE // 512

        def feed(ear):
            def go(block, now):
                ear.blocks, ear.loudest = ear.blocks + 1, max(ear.loudest, float(block.max()))
            return go
        quiet, loud = np.zeros(512, np.float32), np.ones(512, np.float32)
        _, got, opened, _ = self.listen(feed, [loud] + [quiet] * sec * 61, lambda e, g, o: len(o) > 1)
        self.assertGreater(len(opened), 1)
        _, got, opened, _ = self.listen(feed, [quiet] * sec * 50 + [loud], lambda e, g, o: any("전혀" in x[1] for x in g) and g[-1][1] == "ready")
        self.assertEqual((len(opened), got[-1][1]), (1, "ready"))

    def test_hold_key_survives(self):
        import holdkey
        seen, key = [], None

        def down(k):
            seen.append(1)
            if len(seen) == 1:
                raise MemoryError
            key.running = len(seen) < 5
            return False
        key = holdkey.HoldKey(lambda w: None, down=down)
        with mock.patch.object(holdkey.time, "sleep", lambda s: None):
            key.run()
        self.assertEqual(len(seen), 5)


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
