# -*- coding: utf-8 -*-
"""자비스 목소리: Supertonic 3 (이 PC 안에서만 합성). 문장 단위로 만들어 첫 소리가 빨리 나온다."""
import queue
import re
import threading
from pathlib import Path

import numpy as np

from mic import SOUND

# 제작사가 제공하는 목소리 10개의 번호
PRESET = {"F1": 0, "F2": 1, "F3": 2, "F4": 3, "F5": 4, "M1": 5, "M2": 6, "M3": 7, "M4": 8, "M5": 9}
# 이름: (섞는 비율, 설명, 말하기 속도)
VOICES = {
    "M2": ({"M2": 1}, "남성 1 · 깊고 차분한", 1.05),
    "M25": ({"M2": .6, "M5": .4}, "남성 2 · 깊고 따뜻한", 1.05),
    "M23": ({"M2": .6, "M3": .4}, "남성 3 · 깊고 믿음직한", 1.0),
    "M24": ({"M2": .6, "M4": .4}, "남성 4 · 차분하고 친근한", 1.0),
    "M21": ({"M2": .65, "M1": .35}, "남성 5 · 차분하고 힘 있는", 1.0),
    "M35": ({"M3": .5, "M5": .5}, "남성 6 · 세련되고 따뜻한", 1.0),
    "M45": ({"M4": .5, "M5": .5}, "남성 7 · 부드럽고 느긋한", 1.0),
    "M3": ({"M3": 1}, "남성 8 · 믿음직하고 세련된", 1.0),
    "M5": ({"M5": 1}, "남성 9 · 따뜻하고 느긋한", 1.05),
    "M4": ({"M4": 1}, "남성 10 · 부드럽고 친근한", 1.0),
    "M1": ({"M1": 1}, "남성 11 · 활기찬", 1.0),
    "F5": ({"F5": 1}, "여성 1 · 다정하고 부드러운", 1.0),
    "F51": ({"F5": .5, "F1": .5}, "여성 2 · 다정하고 차분한", 1.0),
    "F1": ({"F1": 1}, "여성 3 · 차분하고 침착한", 1.0),
    "F14": ({"F1": .5, "F4": .5}, "여성 4 · 침착하고 또렷한", 1.0),
    "F4": ({"F4": 1}, "여성 5 · 또렷하고 자신 있는", 1.0),
    "F53": ({"F5": .6, "F3": .4}, "여성 6 · 부드러운 아나운서", 1.0),
    "F3": ({"F3": 1}, "여성 7 · 아나운서", 1.0),
    "F2": ({"F2": 1}, "여성 8 · 밝고 발랄한", 1.0),
    "X1": ({"F1": .5, "M4": .5}, "중성 1 · 부드러운", 1.0),
    "X2": ({"F5": .5, "M5": .5}, "중성 2 · 낮고 포근한", 1.0),
}
SPEAKING = {}                                          # settings.json 의 readings: 특수 용어를 읽는 법
FILES = {"duration_predictor": "duration_predictor.int8.onnx", "text_encoder": "text_encoder.int8.onnx", "vector_estimator": "vector_estimator.int8.onnx",
         "vocoder": "vocoder.int8.onnx", "tts_json": "tts.json", "unicode_indexer": "unicode_indexer.bin", "voice_style": "voice.bin"}


def mix_styles(folder):
    """제작사 목소리의 특징값을 비율대로 섞어 새 목소리 파일을 만든다"""
    raw = (folder / "voice.bin").read_bytes()
    head = np.frombuffer(raw[:48], "<i8").copy()       # 목소리 수와 두 표의 크기
    n, a, b, _, c, d = (int(v) for v in head)
    body = np.frombuffer(raw[48:], "<f4")
    if n != len(PRESET) or len(body) != n * (a * b + c * d):
        raise ValueError("목소리 파일 형식이 다릅니다")
    one, two = body[:n * a * b].reshape(n, -1), body[n * a * b:].reshape(n, -1)
    blend = lambda t: np.stack([sum(w * t[PRESET[k]] for k, w in v[0].items()) for v in VOICES.values()]).astype("<f4")
    head[0] = head[3] = len(VOICES)
    out = folder / "mixed.bin"
    out.write_bytes(head.astype("<i8").tobytes() + blend(one).tobytes() + blend(two).tobytes())
    return out


def split(text):
    """문장으로 나누고, 너무 긴 문장은 쉼표에서 한 번 더 나눈다: [(시작 위치, 문장)]"""
    out = []
    for m in re.finditer(r"[^.!?\n]+(?:[.!?](?=\d)[^.!?\n]*)*[.!?]*", text):
        start, s = m.start(), m.group()
        while len(s) > 90 and "," in s[30:90]:
            cut = s.index(",", 30) + 1
            out.append((start, s[:cut]))
            start, s = start + cut, s[cut:]
        if re.search(r"\w", s):
            out.append((start, s))
    return out


def readable(s):
    """합성기가 어색하게 읽는 기호를 말로 바꾼다"""
    s = re.sub(r"\[([^\]]*)\]", r"\1, ", s)
    s = re.sub(r"(?<=\d),(?=\d{3})", "", s)
    s = re.sub(r"(?<=\d)\.(?=\d)", "점", s)
    for a, b in (*SPEAKING.items(), ("%", " 퍼센트"), ("℃", "도"), ("~", "에서 "), ("&", " 그리고 "), ("_", " ")):
        s = s.replace(a, b)
    return re.sub(r"\.(xlsx?|xlsm|docx?|pptx?|pdf|hwpx?|csv|txt|md|png|jpe?g|mp4|html)\b", " 파일", s, flags=re.I).strip()


class Voice:
    def __init__(self, folder, name="M2"):
        self.folder, self.name = Path(folder), name if name in VOICES else "M2"
        self.speaking, self.level, self.position, self.error = False, 0.0, 0, ""
        self.turn, self.jobs, self.tts, self.saying = 0, queue.Queue(), None, ""      # saying: 지금 읽는 글
        threading.Thread(target=self.run, daemon=True).start()

    @staticmethod
    def ready(folder):
        return all((Path(folder) / f).exists() for f in FILES.values())

    def say(self, text, name=None):
        self.turn += 1
        self.speaking, self.position, self.saying = True, 0, text
        self.jobs.put((self.turn, text, name or self.name))

    def chime(self):
        """부른 것을 알아들었다는 짧은 소리. 말이 아니어서 이어지는 지시를 가리지 않는다"""
        self.turn += 1
        self.speaking, self.level = False, 0.0
        self.jobs.put((self.turn, None, None))

    def stop(self):
        self.turn += 1
        self.speaking, self.level = False, 0.0

    def synth(self, text, name):
        import sherpa_onnx as S
        if self.tts is None:
            files = {k: str(self.folder / f) for k, f in FILES.items()}
            files["voice_style"] = str(mix_styles(self.folder))
            m = S.OfflineTtsSupertonicModelConfig(**files)
            self.tts = S.OfflineTts(S.OfflineTtsConfig(model=S.OfflineTtsModelConfig(supertonic=m, num_threads=4)))
        sid, speed = list(VOICES).index(name), VOICES[name][2]
        c = S.GenerationConfig()
        c.sid, c.speed, c.num_steps, c.extra = sid, speed, 8, {"lang": "ko"}
        a = self.tts.generate(readable(text), c)
        x = np.array(a.samples, dtype=np.float32)
        return x / max(.05, float(np.abs(x).max()) if len(x) else 1) * .75, a.sample_rate

    def run(self):
        try:
            self.synth("준비", self.name)                # 첫 대답이 늦지 않게 미리 올린다
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        while True:
            try:
                self.next_job()
            except Exception as e:                     # 한 번의 오류로 목소리가 영영 멎지 않게 한다
                self.error = f"{type(e).__name__}: {e}"
                self.speaking, self.level = False, 0.0

    def next_job(self):
        turn, text, name = self.jobs.get()
        if turn != self.turn:
            return
        made = queue.Queue(maxsize=2)
        if text is None:
            t = np.arange(int(24000 * .16)) / 24000
            made.put((0, 0, (.12 * np.sin(2 * np.pi * np.where(t < .07, 880, 1175) * t) * np.minimum(1, np.minimum(t, .16 - t) / .012)).astype(np.float32), 24000))
            made.put(None)
            try:
                self.play(turn, made)
            except Exception as e:
                self.error = f"{type(e).__name__}: {e}"
            return
        self.error = ""

        def produce():
            for start, s in split(text):
                if turn != self.turn:
                    break
                try:
                    made.put((start, len(s), *self.synth(s, name)))
                except Exception as e:
                    self.error = f"{type(e).__name__}: {e}"
                    break
            made.put(None)
        worker = threading.Thread(target=produce, daemon=True)
        worker.start()
        try:
            self.play(turn, made)
        except Exception as e:
            self.error = f"{type(e).__name__}: {e}"
        while worker.is_alive():                   # 중간에 멈췄으면 남은 문장을 비운다
            try:
                made.get(timeout=.1)
            except queue.Empty:
                pass
        if turn == self.turn:
            self.speaking, self.level = False, 0.0

    def play(self, turn, made):
        import sounddevice as sd
        first = made.get()                             # 첫 문장이 만들어진 뒤에 장치를 잡는다
        with SOUND:
            self._play(sd, turn, made, first)

    def _play(self, sd, turn, made, item):
        out = None
        try:
            while turn == self.turn and item is not None:
                start, length, x, rate = item
                if out is None:
                    out = sd.OutputStream(samplerate=rate, channels=1, dtype="float32", latency="high")
                    out.start()
                step = rate // 40
                for i in range(0, len(x), step):
                    if turn != self.turn:
                        out.abort()
                        return
                    b = x[i:i + step]
                    self.level = min(1.0, float(np.sqrt((b ** 2).mean())) * 5)     # 실제 목소리 크기
                    self.position = start + round(length * (i + len(b)) / len(x))
                    out.write(b[:, None])
                out.write(np.zeros((rate // 6, 1), np.float32))
                item = made.get()
        finally:
            if out is not None:
                out.stop()
                out.close()
