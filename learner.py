# -*- coding: utf-8 -*-
"""내 발음에 맞춰 가는 학습기. 쓸수록 알아듣는 말이 늘어난다.

1) 들은 글자가 자비스가 할 수 있는 말과 얼마나 비슷하게 '들리는지' 자모로 비교하고
2) 예전에 내가 한 같은 말의 소리 모양(특징값)과 비교해서 가장 가까운 말을 고른다.
맞다고 하거나 제대로 실행되면 그 소리와 글자를 기억하고, 아니라고 하면 다시 고르지 않는다.
모두 이 PC의 my_speech.json, my_sounds.npz 에만 저장하고 녹음은 남기지 않는다."""
import json
import re
import threading
import time
from pathlib import Path

import numpy as np

from myvoice import features
from wake import clean, similar

BASE = Path(__file__).resolve().parent
EACH = 6                                               # 말 하나에 기억하는 소리 수
SURE, MAYBE = .84, .60                                 # 바로 실행 / 되묻기 기준
YES = re.compile(r"(어+|응+|네+|예+|그래|맞아|맞어|맞습니다|좋아|해|오케이|그렇지|그거야|당연하지)(요|줘|해줘|맞아|맞아요)?")
NO = re.compile(r"(아니|아냐|아니야|아닌데|틀렸어|틀려|취소|됐어|그거말고|노)(요|야|에요|오)?")
FILL = re.compile(r"(?<!\S)(음+|어+|그+|저기|있잖아|그러니까|좀|혹시|지금|나한테|빨리)(?=\s)")


def plain(t):
    return FILL.sub(" ", clean(t) + " ").replace(" ", "")


def near(a, b):
    """들은 말 a 가 b 처럼 들리는 정도. 앞이나 뒤가 조금 잘려도 비교한다"""
    a, b = plain(a), plain(b)
    if not a or not b:
        return 0.0
    best = similar(a, b)
    if len(a) > len(b) >= 4:                           # 이름이나 군말이 앞에 붙은 경우
        best = max(best, similar(a[-len(b):], b) - .03)
    return best


def shape(sound):
    """비교용 소리 모양: 0.03초 간격, 말한 사람과 마이크의 차이를 뺀 값"""
    f, _ = features(sound)
    if len(f) < 24:
        return None
    f = f[:len(f) // 3 * 3].reshape(-1, 3, f.shape[1]).mean(1)[:120]
    return ((f - f.mean(0)) / (f.std(0) + 1e-3)).astype(np.float32)


def gap(a, b):
    """두 소리 모양의 차이 (0에 가까울수록 같다)"""
    n, m = len(a), len(b)
    if max(n, m) > 1.8 * min(n, m):
        return 9.0
    d = np.sqrt(np.maximum(0, (a ** 2).sum(1)[:, None] + (b ** 2).sum(1)[None] - 2 * a @ b.T) / a.shape[1]).tolist()
    big, w = 1e9, max(8, abs(n - m) + 6)
    row = [0.0] + [big] * m
    for i in range(n):
        new, di = [big] * (m + 1), d[i]
        for j in range(max(1, i - w), min(m, i + w) + 1):
            x = di[j - 1]
            new[j] = min(row[j - 1] + 2 * x, row[j] + x, new[j - 1] + x)
        row = new
    return row[m] / (n + m)


class Learner:
    def __init__(self, phrases, folder=BASE, also=None):
        self.phrases, self.also = list(dict.fromkeys(phrases)), also or {}      # also: 말 → 같은 뜻의 다른 말투
        self.text_file, self.sound_file = Path(folder) / "my_speech.json", Path(folder) / "my_sounds.npz"
        self.lock = threading.RLock()
        try:
            d = json.loads(self.text_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            d = {}
        self.said = d.get("said", {})                  # 들은 글자 → {말: 맞다고 한 횟수}
        self.not_this = d.get("not", {})               # 들은 글자 → 아니라고 한 말들
        self.count = d.get("count", {})                # 날짜 → [바로, 되물어서, 못 알아들음]
        self.sounds = {}
        try:
            with np.load(self.sound_file) as z:
                for k in z.files:
                    self.sounds.setdefault(d["names"][int(k.split("_")[0])], []).append(z[k])
        except (OSError, KeyError, ValueError, IndexError):
            self.sounds = {}

    def save(self):
        with self.lock:
            names = list(self.sounds)
            said = dict(sorted(self.said.items(), key=lambda x: -sum(x[1].values()))[:400])
            tmp = self.text_file.with_suffix(".tmp")
            tmp.write_text(json.dumps({"said": said, "not": dict(list(self.not_this.items())[-200:]), "names": names, "count": dict(sorted(self.count.items())[-90:])},
                                      ensure_ascii=False, indent=1), encoding="utf-8")
            np.savez(self.sound_file, **{f"{i}_{k}": s for i, n in enumerate(names) for k, s in enumerate(self.sounds[n])})
            tmp.replace(self.text_file)

    # ── 고르기 ──
    def close(self, text, p):
        """들은 글자가 p 나 같은 뜻의 다른 말투와 비슷한 정도"""
        return max(near(text, p), *(near(text, x) - .01 for x in self.also.get(p, ())), 0)

    def nearest(self, text):
        return max(((p, self.close(text, p)) for p in self.phrases), key=lambda x: x[1], default=("", 0.0))

    def whole(self, texts, p):
        """앞뒤에 다른 말이 붙지 않은, 말 전체가 비슷한 정도"""
        return max((similar(plain(t), plain(x)) for t in texts for x in (p, *self.also.get(p, ()))), default=0.0)

    def guess(self, texts, sound=None):
        """(가장 가까운 말, 확신 0~1). texts: 여러 귀가 들은 글자"""
        with self.lock:
            texts = [t for t in dict.fromkeys(texts) if t and plain(t)]
            score, blocked = {}, set()
            for t in texts:
                key = plain(t)
                blocked |= set(self.not_this.get(key, ()))
                for p, n in self.said.get(key, {}).items():
                    score[p] = max(score.get(p, 0), .9 if n >= 2 else .86)
                for p in self.phrases:
                    score[p] = max(score.get(p, 0), self.close(t, p))
                for heard, target in self.said.items():       # 예전에 이렇게 들렸던 말과도 비교한다
                    s = near(t, heard) * .97
                    if s > .75:
                        p = max(target, key=target.get)
                        score[p] = max(score.get(p, 0), s)
            me = shape(sound) if sound is not None else None
            if me is not None:
                far = {p: float(np.mean(sorted(gap(me, s) for s in rows)[:2])) for p, rows in self.sounds.items() if rows}
                rank = sorted(far.items(), key=lambda x: x[1])
                for p, d in rank[:3]:
                    alone = (rank[1][1] - d) if len(rank) > 1 and p == rank[0][0] else 0
                    s = float(np.clip(.80 - (d - .80) * 2.3, 0, .82)) + min(.12, alone * .9)      # 합성 음성 4명의 뭉갠 발음으로 맞춘 값
                    score[p] = max(score.get(p, 0), s, (score.get(p, 0) + s) / 2 + .10 if min(score.get(p, 0), s) > .5 else 0)
            for p in blocked:
                score[p] = min(score.get(p, 0), MAYBE - .05)
            if not score:
                return "", 0.0
            best = max(score, key=score.get)
            return best, min(1.0, score[best])

    # ── 배우기 ──
    def learn(self, phrase, texts=(), sound=None, sure=True):
        """이 소리가 phrase 였다고 기억한다. sure: 사용자가 맞다고 했거나 고쳐 준 경우"""
        with self.lock:
            for t in texts:
                key = plain(t)
                if key and len(key) >= 2 and sure and key != plain(phrase):
                    row = self.said.setdefault(key, {})
                    row[phrase] = row.get(phrase, 0) + 1
                    self.not_this[key] = [p for p in self.not_this.get(key, []) if p != phrase]
            me = shape(sound) if sound is not None else None
            if me is not None:
                rows = self.sounds.setdefault(phrase, [])
                rows.append(me)
                if len(rows) > EACH:                   # 가장 겹치는 소리를 버려 여러 말투를 남긴다
                    close = [min(gap(a, b) for j, b in enumerate(rows) if j != i) for i, a in enumerate(rows)]
                    rows.pop(int(np.argmin(close[:-1])))
            self.save()

    def wrong(self, phrase, texts):
        with self.lock:
            for t in texts:
                key = plain(t)
                if key:
                    self.not_this.setdefault(key, [])
                    if phrase not in self.not_this[key]:
                        self.not_this[key].append(phrase)
                    self.said.get(key, {}).pop(phrase, None)
            self.save()

    def tally(self, kind):
        """kind: 0 바로 알아들음, 1 되물어서 맞음, 2 못 알아들음"""
        with self.lock:
            self.count.setdefault(time.strftime("%Y-%m-%d"), [0, 0, 0])[kind] += 1
            self.save()

    def report(self, days=7):
        rows = [v for _, v in sorted(self.count.items())[-days:]]
        a, b, c = (sum(r[i] for r in rows) for i in range(3))
        n = a + b + c
        return {"times": n, "direct": a / n if n else 0, "asked": b / n if n else 0, "missed": c / n if n else 0,
                "phrases": len(self.sounds), "sounds": sum(map(len, self.sounds.values())), "words": len(self.said)}
