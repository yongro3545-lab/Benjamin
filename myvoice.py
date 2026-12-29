# -*- coding: utf-8 -*-
"""내 목소리로 부른 이름 알아듣기. 글자로 바꾸지 않고, 등록해 둔 소리의 모양과 직접 비교한다.

녹음은 남기지 않는다. 소리의 특징값만 이 PC의 my_voice.npz 에 저장한다."""
from pathlib import Path

import numpy as np

RATE, HOP, WIN, FFT, MELS, CEPS = 16000, 160, 400, 512, 26, 13
FILE = Path(__file__).resolve().parent / "my_voice.npz"
NEED = 5                                               # 등록에 필요한 횟수


def _mel():
    m = lambda f: 2595 * np.log10(1 + f / 700)
    edge = 700 * (10 ** (np.linspace(m(80), m(7600), MELS + 2) / 2595) - 1)
    f, bank = np.fft.rfftfreq(FFT, 1 / RATE), []
    for a, b, c in zip(edge, edge[1:], edge[2:]):
        bank.append(np.clip(np.minimum((f - a) / (b - a), (c - f) / (c - b)), 0, None))
    return np.array(bank, np.float32)


BANK = _mel()
DCT = np.cos(np.pi / MELS * (np.arange(MELS) + .5) * np.arange(1, CEPS)[:, None]).astype(np.float32)


def features(x):
    """말소리 부분만 잘라 0.01초마다의 특징값으로. (특징값, 잘라낸 앞부분의 길이)"""
    x = np.asarray(x, np.float32)
    x = np.append(x[:1], x[1:] - .97 * x[:-1])
    n = 1 + (len(x) - WIN) // HOP
    if n < 20:
        return np.zeros((0, 2 * (CEPS - 1)), np.float32), 0
    frames = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP][:n] * np.hanning(WIN)
    power = np.abs(np.fft.rfft(frames, FFT)) ** 2
    loud = 10 * np.log10(power.sum(1) + 1e-10)
    on = np.flatnonzero(loud > loud.max() - 32)
    a, b = on[0], on[-1] + 1
    c = np.log(power[a:b] @ BANK.T + 1e-7) @ DCT.T
    pad = np.pad(c, ((2, 2), (0, 0)), "edge")
    delta = (2 * (pad[4:] - pad[:-4]) + pad[3:-1] - pad[1:-3]) / 10
    return np.hstack([c, delta * 2.5]).astype(np.float32), int(a) * HOP


def compare(name, said):
    """등록한 소리(name)와 들은 말의 앞부분(said)의 차이, 이름이 끝난 위치. 말 속도가 달라도 맞춰 본다"""
    n, said = len(name), said[:int(len(name) * 1.7) + 5]
    m = len(said)
    if m < n * .55:
        return 9.0, 0
    d = np.sqrt(((name[:, None] - said[None]) ** 2).mean(2)).tolist()
    big = 1e9
    cost, size = [big] * (m + 1), [0] * (m + 1)
    cost[0] = 0.0
    for i in range(n):
        row, new, long = d[i], [big] * (m + 1), [0] * (m + 1)
        for j in range(1, m + 1):
            a, b, c = cost[j - 1], cost[j], new[j - 1]
            if a <= b and a <= c:
                new[j], long[j] = a + row[j - 1], size[j - 1] + 1
            elif b <= c:
                new[j], long[j] = b + row[j - 1] * 1.1, size[j] + 1
            else:
                new[j], long[j] = c + row[j - 1] * 1.1, long[j - 1] + 1
        cost, size = new, long
    ends = [(cost[j] / size[j], j) for j in range(max(1, int(n * .55)), m + 1) if size[j]]
    return min(ends) if ends else (9.0, 0)


class MyVoice:
    def __init__(self, names=None, limit=0.0, mean=None, std=None):
        self.names, self.limit, self.mean, self.std = names or [], limit, mean, std

    @classmethod
    def load(cls, file=None):
        try:
            with np.load(file or FILE) as z:
                names = [z[f"n{i}"] for i in range(int(z["count"]))]
                usual = np.median([len(n) for n in names]) if names else 0
                names = [n for n in names if usual * .62 <= len(n) <= usual * 1.5]      # 예전 버전이 넣은, 두 번 이어 부른 소리는 뺀다
                return cls(names, float(z["limit"]), z["mean"], z["std"])
        except (OSError, KeyError, ValueError):
            return cls()

    def save(self, file=None):
        np.savez(file or FILE, count=len(self.names), limit=self.limit, mean=self.mean, std=self.std, **{f"n{i}": n for i, n in enumerate(self.names)})

    @classmethod
    def learn(cls, sounds):
        """이름만 부른 소리들로 등록한다. 서로 너무 다른 것은 뺀다"""
        raw = [features(s)[0] for s in sounds]
        raw = [r for r in raw if 25 <= len(r) <= 160]
        if raw:                                        # 이름을 두 번 이어 부른 것처럼 유난히 길거나 짧은 소리는 뺀다
            usual = np.median([len(r) for r in raw])
            raw = [r for r in raw if usual * .62 <= len(r) <= usual * 1.5]
        if len(raw) < NEED:
            raise ValueError(f"이름만 짧게 {NEED}번 이상 불러 주세요. 지금은 {len(raw)}번입니다.")
        every = np.vstack(raw)
        me = cls(mean=every.mean(0), std=every.std(0) + 1e-3)
        z = [(r - me.mean) / me.std for r in raw]
        far = np.array([[0 if i == j else compare(a, b)[0] for j, b in enumerate(z)] for i, a in enumerate(z)])
        mid = np.array([np.median(np.delete(far[:, i], i)) for i in range(len(z))])
        keep = [i for i in range(len(z)) if mid[i] <= np.median(mid) * 1.35]
        if len(keep) < NEED - 1:
            raise ValueError("부른 소리가 서로 많이 다릅니다. 조용한 곳에서 같은 말투로 다시 불러 주세요.")
        near = [min(far[j, i] for j in keep if j != i) for i in keep]
        me.names = [z[i] for i in keep][:10]
        me.limit = float(np.clip(np.mean(near) * cls.LOOSE, cls.LOW, cls.HIGH))
        return me
    LOOSE, LOW, HIGH = 1.3, .55, .95                   # 합성 음성 8명으로 고른 값: 이름 64/64, 다른 말은 거의 같은 이름에만 반응

    def distance(self, sound):
        """(가장 가까운 차이, 이름이 끝난 위치(표본 수))"""
        f, start = features(sound)
        if not self.names or not len(f):
            return 9.0, 0
        f = (f - self.mean) / self.std
        best = sorted(compare(n, f) for n in self.names)
        return float(np.mean([b[0] for b in best[:2]])), start + best[0][1] * HOP

    def add(self, sound, keep=14):
        """쓰면서 확인된 소리를 더한다. 처음 등록한 것과 너무 다르면 넣지 않는다"""
        f, _ = features(sound)
        if not self.names or not 25 <= len(f) <= 160:
            return False
        z = (f - self.mean) / self.std
        usual = np.median([len(n) for n in self.names])
        if not usual * .62 <= len(z) <= usual * 1.5 or min(compare(n, z)[0] for n in self.names) > self.limit * 1.3:
            return False
        self.names.append(z.astype(np.float32))
        if len(self.names) > keep:
            self.names.pop(5)                          # 처음 등록한 5개는 남기고 오래된 것부터 버린다
        return True

    def length(self):
        """평소 이름을 부르는 데 걸리는 길이 (표본 수)"""
        return int(np.median([len(n) for n in self.names])) * HOP if self.names else 0

    def called(self, sound, likeness=0.0):
        """이름을 부른 소리인지. likeness: 글자로 들은 말이 이름과 비슷한 정도"""
        d, _ = self.distance(sound)
        return d <= self.limit or likeness >= .45 and d <= self.limit * 1.1
