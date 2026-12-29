# -*- coding: utf-8 -*-
"""이름을 부르면 깨어나는 귀. 소리는 이 PC 안에서만 처리하고, 부르지 않은 말은 저장하지 않는다."""
import collections
import queue
import re
import tempfile
import threading
import time
import wave
from pathlib import Path

import numpy as np

RATE = 16000
CHO, JUNG, JONG = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ", "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ", " ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"
ENGLISH = (("hey", "헤이"), ("jarvis", "자비스"), ("benjamin", "벤자민"), ("ja mean", "자민"), ("jamin", "자민"), ("ja min", "자민"), ("자民", "자민"))


def jamo(ch):
    n = ord(ch) - 0xAC00
    return [CHO[n // 588], JUNG[n % 588 // 28]] + ([JONG[n % 28]] if n % 28 else [])


def clean(text):
    text = text.lower()
    for a, b in ENGLISH:
        text = re.sub("".join(f"{c}+" for c in a), b, text)
    text = re.sub(r"^(\W*)(벤 ?잠이|[벤앤은팬] ?자민|벤 ?저민|[벤앤]자미\b)", r"\1벤자민", text)      # 자주 잘못 들리는 모양
    return re.sub(r"[^가-힣a-z0-9 ]", " ", text)


def cost(a, b):
    """비슷하게 들리는 소리는 절반만 틀린 것으로 친다"""
    if a == b:
        return 0
    return .5 if any(a in g and b in g for g in ("ㄱㄲㅋ", "ㄷㄸㅌ", "ㅂㅃㅍ", "ㅈㅉㅊ", "ㅅㅆ", "ㅓㅗ", "ㅜㅡ", "ㅐㅔㅖㅒ", "ㅣㅟㅢ")) else 1


def match(text, names, threshold=.82):
    """말의 앞부분에 이름이 있으면 그 뒤의 말을, 없으면 None 을 돌려준다"""
    text = clean(text)
    syll = [(i, c) for i, c in enumerate(text) if "가" <= c <= "힣"]
    best = (0, None)
    for name in names:
        want = [j for c in clean(name).replace(" ", "") if "가" <= c <= "힣" for j in jamo(c)]
        size = len(clean(name).replace(" ", ""))
        for s in range(min(4, len(syll))):
            for n in range(max(2, size - 1), size + 2):
                part = syll[s:s + n]
                if len(part) < n:
                    break
                got = [j for _, c in part for j in jamo(c)]
                row = list(range(len(got) + 1))
                for i, a in enumerate(want, 1):
                    last, row = row, [i]
                    for k, b in enumerate(got, 1):
                        row.append(min(last[k] + 1, row[k - 1] + 1, last[k - 1] + cost(a, b)))
                score = 1 - row[-1] / max(len(want), len(got))
                if score > best[0]:
                    best = (score, text[part[-1][0] + 1:].strip())
    short = len(re.sub(r"\W", "", text)) <= 3          # 이름만 부른 짧은 말은 조금 너그럽게
    if best[0] >= (min(threshold, .74) if short else threshold):
        return best[1]
    for name in names:                                 # 첫소리가 잘려 "벤자민"이 "자민"으로 들린 경우
        tail = clean(name).replace(" ", "")[1:]
        if len(tail) >= 2 and (m := re.match(re.escape(tail) + r"(?:아|이)?(?:\s+|$)", text.strip())):
            return text.strip()[m.end():].strip()
    return None


class Ear(threading.Thread):
    """마이크 → 말소리 구간 → 글자. emit("called", 이어 말한 지시, wav) / emit("command", 글자, wav) / emit("ear", 상태)"""

    def __init__(self, folder, names, emit):
        super().__init__(daemon=True)
        self.folder, self.names, self.emit = Path(folder), names, emit
        self.running, self.listen_until, self.mute_until = True, 0.0, 0.0
        self.engine = None
        self.recent = collections.deque(maxlen=8)      # 최근에 들은 말 (저장하지 않고 끄면 사라진다)
        self.past, self.first = np.zeros(0, np.float32), 0      # 말의 첫소리를 되찾기 위한 직전 소리

    @staticmethod
    def ready(folder):
        f = Path(folder)
        return all((f / n).exists() for n in ("model.int8.onnx", "tokens.txt", "silero_vad.onnx"))

    def load(self):
        import sherpa_onnx as S
        f = lambda n: str((self.folder / n))
        rec = S.OfflineRecognizer.from_sense_voice(model=f("model.int8.onnx"), tokens=f("tokens.txt"), language="ko", use_itn=False, num_threads=2)
        config = S.VadModelConfig()
        config.silero_vad.model = f("silero_vad.onnx")
        config.silero_vad.threshold = .3
        config.silero_vad.min_silence_duration = .6
        config.silero_vad.min_speech_duration = .1
        config.silero_vad.max_speech_duration = 14
        config.sample_rate = RATE
        self.engine, self.vad = rec, S.VoiceActivityDetector(config, buffer_size_in_seconds=30)

    def text(self, samples):
        s = self.engine.create_stream()
        s.accept_waveform(RATE, np.concatenate([np.zeros(3200, np.float32), samples, np.zeros(4800, np.float32)]))
        self.engine.decode_stream(s)
        return s.result.text.strip()

    def feed(self, block, now=None):
        now = time.monotonic() if now is None else now
        if now < self.mute_until:                      # 자비스가 말하는 동안에는 자기 목소리를 듣지 않는다
            self.vad.reset()
            self.past, self.first = np.zeros(0, np.float32), 0
            return
        self.vad.accept_waveform(np.tanh(block * 5))   # 작은 소리도 말소리로 알아채게 키운다 (판별에만 쓴다)
        self.past = np.concatenate([self.past, block])
        if len(self.past) > RATE * 24:
            drop = len(self.past) - RATE * 18
            self.past, self.first = self.past[drop:], self.first + drop
        while not self.vad.empty():
            seg, at = np.array(self.vad.front.samples, dtype=np.float32), self.vad.front.start - self.first
            self.vad.pop()
            if at >= 0:                                # 원래 소리에서, 잘린 첫소리까지 0.35초 앞에서부터 꺼낸다
                seg = self.past[max(0, at - 5600):at + len(seg)]
            peak = float(np.abs(seg).max())
            if peak < .004:
                continue
            seg = seg * min(20.0, .3 / peak)
            text = self.text(seg)
            rest = match(text, self.names)
            if text:
                self.recent.append((time.strftime("%H:%M:%S"), text, rest is not None or now < self.listen_until))
            if rest is not None:
                more = sum("가" <= c <= "힣" for c in rest) >= 2
                self.emit("called", rest if more else "", self.save(seg) if more else None)
            elif now < self.listen_until and text:
                self.listen_until = 0.0
                self.emit("command", text, self.save(seg))

    @staticmethod
    def save(samples):
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            path = f.name
        with wave.open(path, "wb") as w:
            w.setparams((1, 2, RATE, 0, "NONE", ""))
            w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())
        return path

    def run(self):
        try:
            import sounddevice as sd
            self.load()
        except Exception as e:
            self.emit("ear", f"호출 기능을 켜지 못했습니다: {type(e).__name__} {e}", None)
            return
        while self.running:
            q = queue.Queue(maxsize=100)

            def put(data, *_):
                try:
                    q.put_nowait(data[:, 0].copy())
                except queue.Full:
                    pass
            try:
                with sd.InputStream(samplerate=RATE, channels=1, dtype="float32", blocksize=512, callback=put):
                    self.emit("ear", "ready", None)
                    while self.running:
                        self.feed(q.get(timeout=3))
            except (queue.Empty, sd.PortAudioError, OSError):
                if self.running:                       # 마이크가 빠졌거나 절전에서 돌아온 경우 다시 연결
                    self.emit("ear", "마이크를 기다리는 중", None)
                    time.sleep(4)
