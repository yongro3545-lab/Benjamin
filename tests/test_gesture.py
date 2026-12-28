# -*- coding: utf-8 -*-
"""실행: python tests/test_gesture.py"""
import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from gesture import GestureEngine, OneEuro


def hand(kind="open", x=0.5, y=0.6, s=0.2):
    """가상의 손. 손목이 아래, 손가락이 위"""
    p = [(0, 0)] * 21
    p[0] = (0, 0)
    for i, (base, off) in enumerate(((5, -0.35), (9, -0.1), (13, 0.12), (17, 0.32))):
        curl = kind == "fist" or (kind in ("pinch_curl", "point") and i)
        for j, r in enumerate((1.0, 1.35, 0.95, 0.75) if curl else (1.0, 1.4, 1.65, 1.9)):
            p[base + j] = (off * (1 + 0.1 * j), -r)
    for j, q in enumerate(((-0.4, -0.3), (-0.65, -0.6), (-0.85, -0.8), (-1.0, -1.0))):
        p[1 + j] = q
    if kind.startswith("pinch"):
        p[7], p[8], p[4] = (-0.5, -1.45), (-0.6, -1.4), (-0.65, -1.35)
    if kind == "fist":
        p[4] = (-0.3, -0.85)
    return [(x + a * s, y + b * s) for a, b in p]


class Test(unittest.TestCase):
    def setUp(self):
        self.e, self.t = GestureEngine(), 0.0

    def play(self, hands, sec):
        out = []
        for _ in range(max(1, round(sec * 30))):
            self.t += 1 / 30
            out += [e for e in self.e.update(hands, self.t)]
        return out

    def names(self, ev):
        return [e[0] for e in ev if e[0] not in ("move", "arming", "point")]

    def arm(self):
        self.assertEqual(self.names(self.play([hand()], 1.0)), ["arm"])

    def test_nothing_before_arming(self):
        ev = self.play([hand("pinch")], 0.2) + self.play([hand("pinch_curl")], 0.2)
        self.assertEqual(ev, [])

    def test_tap_and_double(self):
        self.arm()
        ev = self.play([hand("pinch")], 0.15) + self.play([hand()], 0.2) + self.play([hand("pinch")], 0.15) + self.play([hand()], 0.2)
        self.assertEqual(self.names(ev), ["tap", "double"])
        self.play([hand()], 1.0)
        self.assertEqual(self.names(self.play([hand("pinch")], 0.15) + self.play([hand()], 0.1)), ["tap"])

    def test_slow_taps_are_not_double(self):
        self.arm()
        ev = []
        for _ in range(2):
            ev += self.play([hand("pinch")], 0.15) + self.play([hand()], 1.0)
        self.assertEqual(self.names(ev), ["tap", "tap"])

    def test_grab_moves_and_releases_when_hand_lost(self):
        self.arm()
        ev = self.play([hand("pinch_curl")], 0.7)
        self.assertEqual(self.names(ev), ["grab"])
        moves = [e for e in self.play([hand("pinch_curl", x=0.7)], 0.5) if e[0] == "move"]
        self.assertGreater(moves[-1][1], 0.6)
        self.assertEqual(self.names(self.play([], 0.6)), ["release"])
        self.assertEqual(self.names(self.play([], 3.0)), ["disarm"])

    def test_fist_disarms_without_click(self):
        self.arm()
        self.assertEqual(self.names(self.play([hand("fist")], 1.2)), ["disarm"])

    def test_point_only_with_index_finger(self):
        self.arm()
        has = lambda kind: "point" in [e[0] for e in self.play([hand(kind)], .2)]
        self.assertTrue(has("point"))
        self.assertFalse(has("open") or has("pinch_curl") or has("fist"))

    def test_two_hand_zoom(self):
        self.arm()
        f = 1.0
        for i in range(20):
            for e in self.play([hand("pinch", 0.4 - i * .005), hand("pinch", 0.6 + i * .005)], 1 / 30):
                f *= e[1] if e[0] == "zoom" else 1
        self.assertAlmostEqual(f, 1.95, delta=0.05)

    def test_filter_reduces_jitter(self):
        random.seed(1)
        f, raw, out = OneEuro(), [], []
        for i in range(300):
            raw.append(0.5 + random.gauss(0, 0.004))
            out.append(f(raw[-1], i / 30))
        sd = lambda v: math.sqrt(sum((a - 0.5) ** 2 for a in v[30:]) / len(v[30:]))
        self.assertLess(sd(out), sd(raw) * 0.65)


if __name__ == "__main__":
    unittest.main(verbosity=1)
