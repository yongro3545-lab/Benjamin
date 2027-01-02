# -*- coding: utf-8 -*-
"""책상 위 보드 연결. 실제 포트는 열지 않는다"""
import importlib.util
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import board  # noqa: E402

HELLO = b'{"t":"hello","device":"benjamin-board","fw":"1.0.0"}\n'


class Fake:
    """정해 둔 차례대로 읽히는 포트. 값이 오류면 그 자리에서 낸다"""

    def __init__(self, *reads):
        self.reads, self.out, self.closed, self.on_end = list(reads), b"", False, lambda: None

    def read(self):
        if not self.reads:
            self.on_end()
            return b""
        x = self.reads.pop(0)
        if isinstance(x, Exception):
            raise x
        return x

    def write(self, data):
        self.out += data

    def close(self):
        self.closed = True

    def sent(self):
        return [json.loads(x) for x in self.out.decode().splitlines()]


class Test(unittest.TestCase):
    def setUp(self):
        self.now, self.pressed = 100.0, []

    def link(self, *tries):
        """tries: 열 때마다 나오는 포트나 오류. 다 쓰면 끝낸다"""
        tries, self.opened = list(tries), []

        def rest(sec):
            self.now += sec

        def find():
            if not tries:
                k.stop()
            return ["COM9"]

        def port(name):
            self.opened.append(self.now)
            x = tries.pop(0) if tries else OSError("없음")
            if isinstance(x, Exception):
                raise x
            return x
        k = board.Link(lambda *a: self.pressed.append(a), find, port, lambda: self.now, rest)
        return k

    def test_shows_and_presses(self):
        p = Fake(b"ESP-ROM boot\r\n" + HELLO[:20], HELLO[20:], b"", b'{"t":"press","action":"yes","id":"77"}\n{"t":"press","action":"format","id":"1"}\n{"t":"ask","text":"x"}\n[1]\n')
        k = self.link(p)
        p.on_end = k.stop
        k.show("confirm", "보낼까요? 🎉", "가" * 500, 77)
        k.run()
        self.assertEqual(self.pressed, [("yes", "77")])
        ping, show = p.sent()[:2]
        self.assertRegex(ping["date"], r"^\d+월 \d+일 .요일$")
        self.assertEqual((show["title"], show["id"], len(show["text"]), show["text"][-1]), ("보낼까요?", "77", 200, "…"))
        self.assertEqual(sum(m["t"] == "show" for m in p.sent()), 1)
        self.assertTrue(p.closed)

    def test_stays_silent_to_other_boards(self):
        p = Fake(*[b"hello from another project\n"] * 3)
        k = self.link(p)
        k.show("idle", "")
        k.run()
        self.assertEqual((p.out, p.closed, self.pressed), (b"", True, []))
        self.assertGreater(k.avoid["COM9"], self.now)
        self.assertEqual(len(self.opened), 1)

    def test_replug_is_tried_at_once(self):
        p = Fake(HELLO)
        k, names = self.link(Fake(), p), iter([["COM9"], [], ["COM9"]])
        p.on_end = k.stop
        k.find = lambda: next(names)
        k.run()
        self.assertEqual(len(self.opened), 2)
        self.assertLess(self.opened[1] - self.opened[0], 30)

    def test_press_before_hello_is_ignored(self):
        p = Fake(b'{"t":"press","action":"yes","id":"77"}\n')
        self.link(p).run()
        self.assertEqual(self.pressed, [])

    def test_unplug_and_blocked_port(self):
        gone, back = Fake(HELLO, OSError("뽑힘")), Fake(HELLO)
        k = self.link(gone, PermissionError("정책"), back)
        seen = []
        back.on_end = lambda: (seen.append(k.linked), k.stop())
        k.find = lambda: ["COM9"]
        k.run()
        self.assertEqual((seen, gone.closed, k.linked), ([True], True, False))

    def test_dead_board_is_dropped(self):
        p = Fake(HELLO)
        k = self.link(p)
        k.run()
        self.assertTrue(p.closed)
        self.assertEqual(k.trouble, "보드가 대답하지 않습니다")

    def test_registry_blocked_or_missing(self):
        reg = mock.MagicMock()
        reg.OpenKey.side_effect = PermissionError("막힘")
        with mock.patch.object(board, "WINDOWS", True), mock.patch.dict(sys.modules, winreg=reg):
            self.assertEqual(board.ports(), [])
        with mock.patch.object(board, "WINDOWS", False):
            self.assertEqual(board.ports(), [])


class FacePackTests(unittest.TestCase):
    """얼굴 그림을 묶는 board/facepack.py"""

    def setUp(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow 가 없습니다")
        spec = importlib.util.spec_from_file_location("facepack", ROOT / "board" / "facepack.py")
        self.tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.tool)
        self.image, self.dir = Image, tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)

    def draw(self, name, box, size=(280, 280)):
        im = self.image.new("RGB", size)
        im.paste((255, 0, 0), box)
        im.save(Path(self.dir.name) / f"{name}.png")

    def test_pack_layout(self):
        for m in self.tool.MOODS:
            self.draw(m, (100, 120, 180, 160))
        self.draw("ask_prop", (200, 10, 220, 30))
        both = self.image.open(Path(self.dir.name) / "idle.png")
        both.paste((0, 255, 0), (120, 130, 140, 140))
        both.save(Path(self.dir.name) / "idle_shut.png")
        pack = self.tool.build(self.dir.name)
        magic, size, total, count, _ = struct.unpack_from("<4sIIHH", pack)
        self.assertEqual((magic, size, count), (b"BFP1", len(pack), 11))
        self.assertEqual(total, self.tool.checksum(pack[12:]))
        rows = [struct.unpack_from("<BBhhhhHI", pack, 16 + 16 * i) for i in range(count)]
        self.assertEqual(rows[0][:6], (0, 0, -42, -22, 84, 44))
        self.assertIn((6, 5), [r[:2] for r in rows])
        self.assertIn((1, 2, -22, -12, 24, 14), [r[:6] for r in rows])     # 눈은 달라진 곳만 담는다
        for r in rows:
            self.assertLessEqual(r[7] + r[4] * r[5] * 2, len(pack))
        self.assertEqual(struct.unpack_from("<H", pack, rows[0][7] + (84 * 2 + 2) * 2)[0], 0xF800)

    def test_missing_or_wrong_size(self):
        with self.assertRaises(SystemExit):
            self.tool.build(self.dir.name)
        for m in self.tool.MOODS:
            self.draw(m, (1, 1, 50, 50), (100, 100))
        with self.assertRaises(SystemExit):
            self.tool.build(self.dir.name)


if __name__ == "__main__":
    unittest.main()
