# -*- coding: utf-8 -*-
"""이름을 부르면 깨어나는 귀. 소리는 이 PC 안에서만 처리하고, 부르지 않은 말은 저장하지 않는다."""
import collections
import os
import queue
import re
import tempfile
import threading
import time
import traceback
import wave
from concurrent.futures import Future
from pathlib import Path

import numpy as np

import guard
import mic
from myvoice import MyVoice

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


def similar(a, b):
    """두 말이 얼마나 비슷하게 들리는지 0~1"""
    a, b = ([j for c in clean(t).replace(" ", "") if "가" <= c <= "힣" for j in jamo(c)] for t in (a, b))
    row = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        last, row = row, [i]
        for k, y in enumerate(b, 1):
            row.append(min(last[k] + 1, row[k - 1] + 1, last[k - 1] + cost(x, y)))
    return 1 - row[-1] / max(len(a), len(b), 1)


# 이름과 닮은 흔한 말은 발음으로 기억하지 않는다
COMMON = ("비타민", "반장님", "사장님", "과장님", "부장님", "주민", "국민", "시민", "재민", "안녕", "여보세요", "아니", "그래", "네네")


def learn(heard, names, known=()):
    """내 목소리가 어떻게 들리는지 배운다. (새로 기억할 발음, 너무 달라 뺀 말)"""
    new, bad = [], []
    for t in heard:
        t = clean(t).replace(" ", "")
        if match(t, names, heard=known) is not None or t in new or t in bad or not t:
            continue
        ok = 2 <= len(t) <= 5 and all("가" <= c <= "힣" for c in t) and t not in COMMON and max(similar(t, n) for n in names) >= .5
        (new if ok else bad).append(t)
    return new, bad


def match(text, names, threshold=.82, heard=()):
    """말의 앞부분에 이름이 있으면 그 뒤의 말을, 없으면 None 을 돌려준다. heard: 기억해 둔 내 발음"""
    for h in heard:
        m = re.match(r"\W*" + r"\s*".join(map(re.escape, h)) + r"(?:아|이)?(?:\W+|$)", clean(text))
        if m:
            return clean(text)[m.end():].strip()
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
    for name in names:                                 # 다른 말 끝에 붙여 부른 경우: "저기 벤자민"
        if re.search(r"(?:^|\s)" + r"\s*".join(map(re.escape, clean(name).replace(" ", ""))) + r"(?:아)?\s*$", text):
            return ""
    return None


def plain_text(text):
    return clean(text).replace(" ", "")


def nearly(text, names):
    """이름과 비슷하지만 확실하지 않은 짧은 말. 두 번 이어 들리면 부른 것으로 본다"""
    t = clean(text).replace(" ", "")
    return 2 <= len(t) <= 5 and t not in COMMON and max(similar(t, n) for n in names) >= .5


def roomy(need=5):
    """남은 메모리가 넉넉한지 (GB)"""
    if os.name != "nt":
        return True
    import ctypes

    class Mem(ctypes.Structure):
        _fields_ = [("n", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [(f"v{i}", ctypes.c_ulonglong) for i in range(7)]
    m = Mem()
    m.n = ctypes.sizeof(Mem)
    ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
    return min(m.v1, m.v3) > need * 2**30      # v3: 가상 메모리까지 합쳐 더 쓸 수 있는 양. 램이 남아도 이것이 바닥나면 할당에 실패한다


DONE = re.compile(r"(줘|주세요|주십시오|요|죠|지|까|니|냐|나|다|라|자|어|아|해|야|봐|래|네|군|돼|함|됨|임|음|할게|볼게|줄게|끝|이상)$")
MORE = re.compile(r"(는데|은데|인데|한데|던데|니까|해서|어서|아서|돼서|라서|그리고|그런데|그래서|하나|있는지|하는지|인지|되는지|이나|거나|라고해|아니라|보다)$")


ENDED = re.compile(r"(줘|주세요|주십시오|줄래|줄래요|까|까요|나요|가요|니|십니까|뭐야|거야|얼마야|언제야|어디야|누구야|어때|어때요|합니다|됩니다|입니다)$")      # 분명히 맺은 말
HANG = re.compile(r"(을|를|은|는|의|에|에서|에게|한테|으로|로|고|면|서|며|려고|도록|처럼|까지|부터|이랑|하고|와|과|도|만|가|든|한|된|할|될|던|쓸|좀|더|내|그|저)$")      # 뒤에 말이 더 있어야 하는 끝
NOUN = re.compile(r"(회의|보고|광고|창고|재고|참고|사고|최고|효과|결과|사과|성과|지도|도로|경로|제도|속도|온도|한도|정도|평가|원가|단가|휴가|추가|허가|물가|주가|증가|제한|권한|기한|북한|국내|안내|사내|대만|화면|측면|비서|문서|순서|부서)$")


def unfinished(text):
    """문장이 맺어지지 않았는지: "…하는데", "…보고서를", "그리고", "…하는 과정에서 나의". '오늘 날씨'처럼 이름으로 끝난 말은 맺은 것으로 본다"""
    t = plain_text(text)
    return bool(t) and (bool(MORE.search(t)) or bool(HANG.search(t)) and not NOUN.search(t) and not ENDED.search(t))


CLOSED = re.compile(r"(줘|줘요|주세요|주십시오|줄래|줄래요|까요|나요|가요|뭐야|언제야|얼마야|어때|어때요|합시다|해봐|하자|봐줘|부탁해)$")
DONE_SURE = r"(?:done|dun|ton|don|던|떤|뎐|턴)"        # "Done"을 따로 말했을 때 적히는 모양 (목소리 5개로 확인)
DONE_MAYBE = r"(?:던|떤|뎐|턴|돈|단|댄|덴|딴|짠)"      # 앞말에 붙여 말했을 때. 맺은 말이나 아는 지시 뒤에서만 받는다
DONE_KO = r"(?:끝|이상|이상이야|이상입니다|여기까지|말 ?끝났어)"


def done_word(text, before="", is_job=lambda t: False):
    """지시를 마친다는 끝말 "Done"을 떼어 낸다: (남은 말, 끝말을 했는지). before: 앞서 들은 말. 따로 말한 "끝", "이상"은 앞말이 있을 때만 끝말로 본다"""
    t = " ".join(clean(text).split())
    if re.fullmatch(DONE_SURE, t) or before and re.fullmatch(DONE_KO, t):
        return "", True
    if before and re.fullmatch(DONE_MAYBE, t) and (CLOSED.search(plain_text(before)) or is_job(before)):
        return "", True
    if m := re.fullmatch(r"(.*[^a-z])(?:done|dun)", t) or re.fullmatch(r"(.+) 던", t):
        return m[1].strip(), True
    if m := re.fullmatch(r"(.*[어아해려켜워여]) ?주던", t):      # "만들어 줘, 던"이 이어지면 이렇게 적힌다
        return m[1] + "줘", True
    if m := re.fullmatch(rf"(.+?) ?{DONE_MAYBE}", t):
        follows = re.search(r"(줘|주세요|메모|추가|입력|검색) ?\S", m[1])      # "메모해 줘 보낼 돈"의 돈은 적을 내용이다
        if CLOSED.search(plain_text(m[1])) or is_job(m[1]) and not follows:
            return m[1].strip(), True
    return text, False


TYPING_END = re.compile(r"(?:벤자민)?(?:받아쓰기|타이핑|입력)(?:를|을)?(?:끝|그만|종료|멈춰|완료)(?:내|해|내줘|해줘)?|벤자민(?:아)?(?:멈춰|그만|끝)|done|던")      # 이어서 받아쓰기를 마치는 말 (따로 말했을 때만)

STOPS = r"(?:멈춰|멈쳐|멈|그만|스톱|스탑|조용)"


def barged(text, names, own=""):
    """자비스가 말하는 소리에 섞여 들린 "벤자민, 멈춰"인지. own: 지금 자비스가 읽는 글"""
    t, own = plain_text(text), plain_text(own)
    if any(w in own for w in map(plain_text, names)) and re.search(STOPS, own):
        return False                                   # 스스로 "벤자민, 멈춰"를 읽고 있다
    for m in re.finditer(STOPS, t):
        if any(similar(t[max(0, m.start() - n):m.start()], name) >= .7 for name in names for n in (2, 3, 4)):
            return True
    return not re.search(STOPS, own) and bool(re.search(r"(?:멈춰|그만해?|스톱|조용히해)(?:줘|주세요)?$", t))


def pieces(x, most=12, least=6):
    """most 초가 넘는 소리를 least~most 초 사이의 가장 조용한 곳에서 나눈다"""
    out = []
    while len(x) > RATE * (most + 1):
        n = RATE // 10
        part = np.abs(x[RATE * least:RATE * most])
        at = RATE * least + int(np.argmin(part[:len(part) // n * n].reshape(-1, n).mean(1))) * n + n // 2
        out.append(x[:at])
        x = x[at:]
    return out + [x]


class Precise:
    """더 정확하게 듣는 두 번째 귀 (Qwen3-ASR 0.6B). 있으면 이름과 지시를 한 번 더 듣는다"""
    NEED = ("conv_frontend.onnx", "encoder.int8.onnx", "decoder.int8.onnx", "tokenizer/vocab.json", "tokenizer/merges.txt", "tokenizer/tokenizer_config.json")

    def __init__(self, folder, words):
        self.folder, self.words, self.engine, self.lock = Path(folder), words, None, threading.RLock()
        self.on, self.used = True, 0.0
        self.plan = None                               # (소리 길이, [미리 듣고 있는 조각]) 말하는 동안 앞부분을 먼저 들어 둔다

    def rest(self, after=300):
        """메모리를 1.6GB쯤 더 쓰므로, 여유가 없는 PC 에서는 한동안 말이 없으면 내려놓는다. 부르면 다시 올린다"""
        if self.engine is not None and time.monotonic() - self.used > after and not roomy() and self.lock.acquire(blocking=False):
            try:
                self.engine = None
            finally:
                self.lock.release()

    def warm(self):
        """말하는 동안 미리 올려 둔다"""
        self.used = time.monotonic()
        if self.on and self.engine is None and self.ready():
            threading.Thread(target=self.load, daemon=True).start()

    def ready(self):
        return all((self.folder / n).exists() for n in self.NEED)

    def load(self):
        with self.lock:
            if self.engine is None and self.ready():
                import sherpa_onnx as S
                f = lambda n: str(self.folder / n)
                self.engine = S.OfflineRecognizer.from_qwen3_asr(conv_frontend=f("conv_frontend.onnx"), encoder=f("encoder.int8.onnx"), decoder=f("decoder.int8.onnx"), tokenizer=f("tokenizer"),
                                                                 num_threads=max(2, min(6, (os.cpu_count() or 4) // 2)), max_new_tokens=256, hotwords=",".join(self.words))
        return self.engine is not None

    def text(self, samples):
        """긴 말은 조용한 곳에서 나누어 듣는다. 한 번에 넣으면 뒷부분이 잘린다"""
        plan, self.plan = self.plan, None
        got = [f.result() for f in plan[1]] if plan and plan[0] == len(samples) else [self.one(p) for p in pieces(samples)]
        return "" if None in got else " ".join(t for t in got if t)      # 한 조각이라도 엉뚱하게 들었으면 기본 귀의 글을 쓰게 한다

    def ahead(self, samples):
        """말이 이어지는 동안 뒤에서 미리 듣는다"""
        f = Future()

        def go():
            try:
                f.set_result(self.one(samples))
            except Exception as e:
                f.set_exception(e)
        threading.Thread(target=go, daemon=True).start()
        return f

    def echo(self, text):
        """잘 안 들리면 미리 알려 준 낱말을 그대로 읊는 버릇이 있다: '메일 일정 할 일 업데이트 …'. 네 낱말 넘게 차례대로 나오면 들은 말이 아니다"""
        t, row = plain_text(text), [w.replace(" ", "") for w in self.words]
        return any("".join(row[i:i + 4]) in t for i in range(len(row) - 3))

    def one(self, samples):
        if not self.load():
            return ""
        peak = float(np.abs(samples).max())
        if peak < .002:
            return ""
        with self.lock:
            self.load()
            self.used = time.monotonic()
            s = self.engine.create_stream()
            s.accept_waveform(RATE, np.concatenate([np.zeros(3200, np.float32), samples * (.3 / peak), np.zeros(4800, np.float32)]).astype(np.float32))
            self.engine.decode_stream(s)
            t = s.result.text.rpartition("<asr_text>")[2].strip()      # 가끔 앞에 붙는 모델의 표시를 뺀다
        if self.echo(t):
            return None
        return t if re.search("[가-힣0-9]", t) else ""


class Ear(threading.Thread):
    """마이크 → 말소리 구간 → 글자. emit("called", 이어 말한 지시, wav) / emit("command", 글자, wav) / emit("ear", 상태)"""

    def __init__(self, folder, names, emit, device="", heard=(), on_demand=False):
        super().__init__(daemon=True)
        self.folder, self.names, self.emit = Path(folder), names, emit
        self.running, self.listen_until, self.mute_until = True, 0.0, 0.0
        self.engine = None
        self.device, self.heard, self.on_demand, self.reopen = device, list(heard), on_demand, False      # on_demand: 단축키를 눌렀을 때만 마이크를 연다
        self.is_job = lambda text: False               # 자비스가 아는 지시인지 (화면 쪽에서 넣어 준다)
        self.dictate = False                           # 받아쓰기: 이름 없이 하는 말도 모두 적는다
        self.precise = None                            # 두 번째 귀 (Precise). 자비스 화면이 넣어 준다
        self.mine, self.test_sounds = MyVoice.load(), []      # 등록한 내 목소리, 점검 창에서 들은 소리(메모리에만 둔다)
        self.tape = None                               # 마이크 시험: 3초만 메모리에 담았다가 들려주고 버린다
        self.last_call = None
        self.near = -99.0                              # 비슷한 말을 마지막으로 들은 때
        self.hold, self.pause = False, .9              # hold: 지시를 기다리는 중. 잠깐 쉬어도 말이 끝날 때까지 이어 붙인다 (말끝 0.6초 + pause)
        self.parts, self.words, self.kind, self.quiet, self.hearing = [], [], "", 0.0, False
        self.early, self.cut = [], 0                   # 정밀 귀가 미리 듣는 조각들, 누르고 말할 때 어디까지 넘겼는지
        self.beat, self.broken = 0, 0                  # beat: 살아 있다는 표시(돌 때마다 는다), broken: 오류에서 되살아난 횟수
        self.over = False                              # "Done"이라고 해서 더 기다리지 않는다
        self.own, self.echoes, self.echo_at = "", collections.deque(maxlen=2 * RATE // 512), 0.0      # 자비스가 지금 읽는 글, 그동안 들어온 소리 2초
        self.pressed = None                            # 키를 누르고 있는 동안의 소리. 누르지 않으면 None
        self.release_at = 0.0
        self.typing = None                             # 받아쓰기 키로 듣는 중이면 (적을 창,). 이때 한 말은 지시로 보지 않는다
        self.level, self.loudest, self.blocks, self.testing, self.test_heard = 0.0, 0.0, 0, False, []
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

    def start_test(self):
        self.level, self.loudest, self.blocks, self.test_heard, self.testing = 0.0, 0.0, 0, [], True
        self.test_sounds = []

    def feed(self, block, now=None):
        now = time.monotonic() if now is None else now
        peak = float(np.abs(block).max())
        if self.tape is not None:
            self.tape.append(block)
        self.level, self.loudest, self.blocks = max(peak, self.level * .85), max(self.loudest, peak), self.blocks + 1
        if self.pressed is not None:                   # 키를 누르고 있는 동안: 쉬어도 끊지 않고 모두 담는다
            self.pressed.append(block)
            if len(self.pressed) % 10 == 0:
                self.cut_ahead()
            full = len(self.pressed) * 512 > RATE * 180
            if self.release_at and now >= self.release_at or full:
                typing = self.typing if full and not self.release_at else None
                self.let_go()
                if typing:                             # 3분이 넘는 받아쓰기는 거기까지 적고 이어서 듣는다
                    self.hold_down(typing)
            return
        if now < self.mute_until:                      # 자비스가 말하는 동안에는 자기 목소리를 듣지 않는다
            self.finish()
            self.vad.reset()
            self.past, self.first, self.hearing = np.zeros(0, np.float32), 0, False
            if self.own:
                self.overhear(block, now)
            return
        self.echoes.clear()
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
            if self.parts and not text:
                continue
            if self.dictate:
                if TYPING_END.fullmatch(plain_text(text)):
                    self.emit("dictate_end", "", None)
                elif text:
                    self.emit("dictate", text, self.save(seg))
                continue
            if text and (self.parts or self.hold and now < self.listen_until) and not self.testing:
                again = match(text, self.names, heard=self.heard) if not self.parts else None
                if again != "":                        # 이름만 다시 부른 것이 아니면 지시로 모은다
                    self.recent.append((time.strftime("%H:%M:%S"), text, True))
                    self.gather("command", again or text, seg, now)
                    continue
            rest = match(text, self.names, heard=self.heard)
            if rest is None and self.mine.names:       # 글자로는 달라도, 등록한 내 목소리로 부른 소리면 알아듣는다
                rest, cut = self.by_voice(seg, text)
                seg = seg[cut:]
            whole = seg
            if rest is None and self.doubt(seg, text) and self.precise and self.precise.on and self.precise.ready():
                again = self.precise.text(seg)         # 이름과 조금이라도 비슷하면 더 정확한 귀로 다시 듣는다
                rest = match(again, self.names, heard=self.heard)
                if rest is not None and rest:
                    text = again
                for heard in (again, text) if rest is None else ():
                    rest = self.name_then_job(heard)
                    if rest is not None:
                        break
            elif rest is None and not self.testing:
                rest = self.name_then_job(text)
            if self.testing:                           # 점검하는 동안에는 깨어나지 않고 들은 말만 보여 준다
                if text:
                    self.test_heard.append((text, rest is not None))
                    self.test_sounds = (self.test_sounds + [seg])[-20:]
                continue
            close = rest is None and bool(text) and nearly(text, self.names)
            if close:
                if now - self.near < 12:               # 대답이 없어 다시 부른 것
                    rest, close = "", False
                self.near = now
            if rest is not None:
                self.near = -99.0
            if rest is not None or close:              # 이름이거나 비슷한 말만 이 PC에 남긴다 (소리는 남기지 않는다)
                self.emit("name", "알아들음" if rest is not None else "비슷함: " + text[:12], None)
            if text:
                self.recent.append((time.strftime("%H:%M:%S"), text, rest is not None or now < self.listen_until))
            if rest is not None:
                more = sum("가" <= c <= "힣" for c in rest) >= 2
                self.last_call = whole                 # 지시까지 잘 이어지면 이 소리도 내 목소리로 배운다
                if more and not self.is_job(rest):     # 이름에 이어 길게 말하는 중일 수 있다
                    self.gather("called", rest, seg, now)
                else:
                    self.listen_until, self.hold = (0.0, False) if more else (now + 10, True)      # 화면이 준비되기 전에 이어 말해도 듣는다
                    self.emit("called", rest if more else "", self.save(seg) if more else None)
            elif now < self.listen_until and text:
                self.listen_until = 0.0
                self.emit("command", text, self.save(seg))
        self.wait_end(now)

    def hold_down(self, typing=None):
        """키를 눌렀다. 누르기 직전 0.4초부터 담아 첫소리가 잘리지 않게 한다"""
        before = self.past[-int(RATE * .4):] if time.monotonic() >= self.mute_until else np.zeros(0, np.float32)
        self.parts, self.words, self.kind, self.release_at = [], [], "", 0.0
        self.typing = typing
        self.pressed, self.early, self.cut, self.over = [before], [], 0, False

    def hold_up(self, keep=True):
        """키를 뗐다. 말끝이 잘리지 않게 0.2초 더 듣는다"""
        if self.pressed is None:
            return
        if keep:
            self.release_at = time.monotonic() + .2
        else:
            self.pressed, self.release_at, self.typing = None, 0.0, None

    def sharp(self):
        """쓸 수 있는 정밀 귀"""
        return self.precise if self.precise and self.precise.on and self.precise.ready() else None

    def cut_ahead(self):
        """키를 누른 채 말하다 잠깐 쉬면, 거기까지를 먼저 듣기 시작한다"""
        if not self.sharp() or len(self.pressed) - self.cut < 3 * RATE // 512:
            return
        x = np.abs(np.concatenate(self.pressed[self.cut:]))
        if x.max() > .004 and x[-RATE // 2:].max() < x.max() * .15:
            self.early += [self.precise.ahead(p) for p in pieces(np.concatenate(self.pressed[self.cut:]))]
            self.cut = len(self.pressed)

    def let_go(self):
        rest = np.concatenate(self.pressed[self.cut:]) if self.pressed[self.cut:] else np.zeros(0, np.float32)
        x, self.pressed, self.release_at = np.concatenate(self.pressed), None, 0.0
        typing, self.typing = self.typing, None
        self.vad.reset()
        self.past, self.first, self.hearing, self.hold, self.listen_until = np.zeros(0, np.float32), 0, False, False, 0.0
        peak = float(np.abs(x).max()) if len(x) else 0
        if len(x) < RATE * .5 or peak < .004:
            self.emit(*(("typed", "", None, *typing) if typing else ("held", "", None)))
            return
        x = x * min(20.0, .3 / peak)
        text = " ".join(t for t in (self.text(p) for p in pieces(x)) if t)
        if text and self.sharp() and (typing or not self.is_job(text)):
            more = [self.precise.ahead(p) for p in pieces(rest)] if len(rest) > RATE * .3 else []
            self.precise.plan = len(x), self.early + more
        self.early = []
        wav = self.save(x) if text else None
        self.emit(*(("typed", text, wav, *typing) if typing else ("held", text, wav)))

    def overhear(self, block, now):
        """자비스가 말하는 동안에는 "벤자민, 멈춰"만 알아듣는다. 들은 글은 남기지 않는다"""
        self.echoes.append(block)
        if now < self.echo_at or len(self.echoes) < RATE // 512:
            return
        x, began = np.concatenate(self.echoes), time.monotonic()
        peak = float(np.abs(x).max())
        if peak >= .004 and barged(self.text(x * min(20.0, .3 / peak)), self.names, self.own):
            self.own = ""
            self.echoes.clear()
            self.emit("barge", "", None)
        self.echo_at = now + max(.4, (time.monotonic() - began) * 2.5)      # 느린 PC 에서는 드물게 확인한다

    def gather(self, kind, text, seg, now):
        """말이 끝날 때까지 모은다"""
        if not self.parts:
            self.early = []
        self.kind = self.kind or kind
        before = " ".join(self.words)
        text, self.over = done_word(text, "" if unfinished(before) else before, self.is_job)
        if self.over and not text:                     # 끝말만 따로 했다: 그 소리는 지시에 넣지 않는다
            self.parts = self.parts or [seg, np.zeros(RATE // 5, np.float32)]
            self.finish()
            return
        self.parts += [seg, np.zeros(RATE // 5, np.float32)]
        self.words.append(text)
        self.early.append(self.precise.ahead(seg) if self.sharp() and not self.is_job(" ".join(self.words)) else seg)
        self.quiet, self.near = now, -99.0
        self.emit("hearing", " ".join(self.words), None)
        if self.over:
            self.finish()

    def wait_end(self, now):
        talking = self.vad.is_speech_detected()
        if self.parts:
            self.listen_until = max(self.listen_until, now + 1)
            if talking:
                self.quiet = now
            text = " ".join(self.words)                # 아는 지시면 오래 기다리지 않고, "…해 줘"처럼 분명히 맺었으면 조금 덜, "…하는데"처럼 맺어지지 않았으면 4초까지 기다린다
            wait = min(.25, self.pause) if self.is_job(text) else self.pause + 2.5 if unfinished(text) else self.pause * .55 if ENDED.search(plain_text(text)) else self.pause
            if now - self.quiet >= wait or sum(map(len, self.parts)) > RATE * 60:
                self.finish()
        elif talking and self.hold and now < self.listen_until:
            self.listen_until = max(self.listen_until, now + 2)      # 시간이 다 되어 갈 때 시작한 말도 끝까지 듣는다
        self.hearing = bool(self.parts) or (talking and now < self.listen_until)

    def finish(self):
        if self.parts:
            kind, text, seg, over = self.kind, " ".join(self.words), np.concatenate(self.parts[:-1]), self.over
            if self.sharp() and not self.is_job(text):
                self.precise.plan = len(seg), [self.precise.ahead(e) if isinstance(e, np.ndarray) else e for e in self.early]
            self.early = []
            self.parts, self.words, self.kind, self.listen_until, self.hold = [], [], "", 0.0, False
            self.over = False
            self.emit(kind, f"{text} done".strip() if over else text, self.save(seg))

    def name_then_job(self, text):
        """이름은 뭉개졌어도 바로 뒤가 분명한 지시면 부른 것으로 본다: '감자민 오늘 일정 알려줘'"""
        first, _, rest = clean(text).strip().partition(" ")
        if rest and 2 <= len(first) <= 4 and first not in COMMON and max(similar(first, w) for w in self.names) >= .42 and self.is_job(rest.strip()):
            return rest.strip()
        return None

    def doubt(self, seg, text):
        """이름일 수도 있는 말인지: 4초보다 짧고, 앞부분이 이름과 조금 비슷하거나 내 목소리 등록과 비슷할 때만"""
        if len(seg) > RATE * 4.5 or time.monotonic() < self.listen_until:
            return False
        t = plain_text(text)
        if t and max(similar(t[:n], w) for w in self.names for n in (2, 3, 4)) >= .34:
            return True
        return bool(self.mine.names) and self.mine.distance(seg)[0] <= self.mine.limit * 1.12

    def by_voice(self, seg, text):
        """(이름 뒤의 말 또는 None, 이름이 끝난 위치)"""
        t = clean(text)
        word = (t.split() or [""])[0]
        if t.replace(" ", "") in COMMON or word in COMMON:
            return None, 0
        likeness = max(similar(t.replace(" ", "")[:n], w) for w in self.names for n in (2, 3, 4)) if t.strip() else 0
        if not self.mine.called(seg, likeness):
            return None, 0
        if len(seg) < self.mine.length() + 5600 + RATE * .8:      # 이름만 부른 길이
            return "", 0
        return " ".join(t.split()[1:]) if len(word) <= 5 else t.replace(" ", "")[3:], min(len(seg), 4000 + self.mine.length())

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
        silent_told, zeros = False, 0                  # zeros: 완전한 무음이 이어진 조각 수. 마이크를 다시 열어도 이어서 센다
        while self.running:
            self.beat += 1
            if not self.wanted():
                time.sleep(.05)
                continue
            q = queue.Queue(maxsize=1000)          # 앞의 말을 알아듣는 동안 들어온 소리도 버리지 않는다
            self.reopen, self.blocks, self.loudest = False, 0, 0.0
            try:
                with self.stream(sd, q):
                    if not silent_told:
                        self.emit("ear", "ready", None)
                    while self.running and self.wanted() and not self.reopen:
                        self.beat += 1
                        block, at = q.get(timeout=3)
                        zeros = 0 if block.any() else zeros + 1
                        self.feed(block, at)
                        sec = RATE // 512
                        if zeros == sec * 60 or zeros and zeros % (sec * 300) == 0:      # 절전이나 장치가 바뀐 뒤 소리 없이 열려만 있는 마이크: 조용히 다시 연다
                            self.reopen = True
                        if (self.blocks == sec * 20 and self.loudest == 0 or zeros == sec * 120) and not silent_told:      # 완전한 무음: 권한이나 장치 문제
                            self.emit("ear", "마이크에서 소리가 전혀 들어오지 않습니다. '마이크 점검'을 열어 주세요", None)
                            silent_told = True
                        elif silent_told and not zeros:
                            self.emit("ear", "ready", None)
                            silent_told = False
            except (queue.Empty, sd.PortAudioError, OSError, ValueError):
                if self.running and not self.reopen:   # 마이크가 빠졌거나 절전에서 돌아온 경우 다시 연결
                    self.emit("ear", "마이크를 열지 못했습니다. '마이크 점검'에서 다른 마이크를 골라 주세요", None)
                    mic.refresh()
                    time.sleep(3)
            except Exception as e:                     # 메모리 부족 같은 오류로 귀가 영영 멎지 않게, 담아 둔 것을 비우고 다시 듣는다
                self.recover(e)
                time.sleep(3)
            try:
                self.finish()
                self.vad.reset()
            except Exception as e:
                self.recover(e)
            self.past, self.first, self.hearing = np.zeros(0, np.float32), 0, False

    def recover(self, e):
        short, held = isinstance(e, MemoryError) or "alloc" in str(e).lower(), self.pressed is not None
        typing, self.typing = self.typing, None
        self.broken += 1
        if self.broken <= 5 or self.broken % 100 == 0:
            guard.note("듣다가 오류, 다시 듣기", "".join(traceback.format_exception(type(e), e, e.__traceback__)))
        self.past, self.first, self.pressed, self.release_at = np.zeros(0, np.float32), 0, None, 0.0
        self.parts, self.words, self.early, self.kind, self.cut, self.hold, self.listen_until = [], [], [], "", 0, False, 0.0
        if self.precise:
            self.precise.plan = None
            if short and self.precise.lock.acquire(blocking=False):      # 가장 큰 덩어리를 내려놓는다. 부르면 다시 올린다
                self.precise.engine = None
                self.precise.lock.release()
        self.emit("ear", "PC의 메모리가 모자라 잠시 듣지 못했습니다. 쓰지 않는 프로그램을 닫아 주세요" if short else "듣는 중에 오류가 나서 다시 듣고 있습니다", None)
        if held:
            self.emit(*(("typed", "", None, *typing) if typing else ("held", "", None)))

    def wanted(self):
        return not self.on_demand or self.testing or self.pressed is not None or time.monotonic() < self.listen_until

    def stream(self, sd, q):
        """고른 마이크를 연다. 16kHz 를 못 여는 장치는 원래 속도로 열어 바꿔 듣는다"""
        index = mic.find(self.device)

        def put(rate):
            left = [np.zeros(0, np.float32)]

            def go(data, *_):
                x = data.mean(axis=1) if data.shape[1] > 1 else data[:, 0].copy()
                if rate != RATE:
                    x = np.interp(np.arange(0, len(x), rate / RATE), np.arange(len(x)), x).astype(np.float32)
                left[0] = np.concatenate([left[0], x])
                while len(left[0]) >= 512:
                    try:
                        q.put_nowait((left[0][:512], time.monotonic()))      # 들어온 시각: 늦게 처리해도 자기 목소리와 구분한다
                    except queue.Full:
                        pass
                    left[0] = left[0][512:]
            return go
        try:
            return sd.InputStream(device=index, samplerate=RATE, channels=1, dtype="float32", blocksize=512, latency="high", callback=put(RATE))
        except (sd.PortAudioError, ValueError):
            info = sd.query_devices(index, "input")
            rate = int(info["default_samplerate"])
            return sd.InputStream(device=index, samplerate=rate, channels=min(2, info["max_input_channels"]), dtype="float32", blocksize=rate * 512 // RATE, latency="high", callback=put(rate))
