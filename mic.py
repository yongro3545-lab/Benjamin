# -*- coding: utf-8 -*-
"""마이크 점검: 어느 마이크가 쓰이는지, 소리가 들어오는지, 이름을 어떻게 듣는지 보여 주고 고치게 한다."""
import ctypes
import os
import sys

WINDOWS = sys.platform == "win32"


def devices():
    """고를 수 있는 마이크 이름. 맨 앞이 Windows 기본 마이크"""
    import sounddevice as sd
    try:
        first = sd.query_devices(kind="input")
    except (ValueError, sd.PortAudioError):
        return []
    names = [first["name"]] + [d["name"] for d in sd.query_devices() if d["max_input_channels"] and d["hostapi"] == first["hostapi"]]
    return [n for n in dict.fromkeys(names) if "사운드 매퍼" not in n and "Sound Mapper" not in n]


def find(name):
    """저장해 둔 마이크의 번호. 없거나 빠졌으면 None (기본 마이크)"""
    import sounddevice as sd
    if name:
        for i, d in enumerate(sd.query_devices()):
            if d["max_input_channels"] and d["name"] == name:
                return i
    return None


def endpoint(change=False):
    """Windows 기본 마이크의 (음소거, 음량 0~1). change=True 면 음소거를 풀고 음량을 90%로 올린다. 모르면 None"""
    if not WINDOWS:
        return None
    try:
        import comtypes
        from comtypes import COMMETHOD, GUID, HRESULT, IUnknown
        from ctypes import POINTER, c_float, c_int, c_uint, c_void_p

        class Volume(IUnknown):
            _iid_ = GUID("{5CDF2C82-841E-4546-9722-0CF74078229A}")
            _methods_ = [COMMETHOD([], HRESULT, n) for n in ("RegisterControlChangeNotify", "UnregisterControlChangeNotify", "GetChannelCount", "SetMasterVolumeLevel")] + [
                COMMETHOD([], HRESULT, "SetMasterVolumeLevelScalar", (["in"], c_float), (["in"], c_void_p)),
                COMMETHOD([], HRESULT, "GetMasterVolumeLevel", (["out"], POINTER(c_float))),
                COMMETHOD([], HRESULT, "GetMasterVolumeLevelScalar", (["out"], POINTER(c_float)))] + [
                COMMETHOD([], HRESULT, n) for n in ("SetChannelVolumeLevel", "SetChannelVolumeLevelScalar", "GetChannelVolumeLevel", "GetChannelVolumeLevelScalar")] + [
                COMMETHOD([], HRESULT, "SetMute", (["in"], c_int), (["in"], c_void_p)),
                COMMETHOD([], HRESULT, "GetMute", (["out"], POINTER(c_int)))]

        class Device(IUnknown):
            _iid_ = GUID("{D666063F-1587-4E43-81F1-B948E807363F}")
            _methods_ = [COMMETHOD([], HRESULT, "Activate", (["in"], POINTER(GUID)), (["in"], c_uint), (["in"], c_void_p), (["out"], POINTER(POINTER(IUnknown))))]

        class Enumerator(IUnknown):
            _iid_ = GUID("{A95664D2-9614-4F35-A746-DE8DB63617E6}")
            _methods_ = [COMMETHOD([], HRESULT, "EnumAudioEndpoints"),
                         COMMETHOD([], HRESULT, "GetDefaultAudioEndpoint", (["in"], c_uint), (["in"], c_uint), (["out"], POINTER(POINTER(Device))))]
        try:
            comtypes.CoInitialize()
        except OSError:
            pass
        e = comtypes.CoCreateInstance(GUID("{BCDE0395-E52F-467C-8E3D-C4579291692E}"), Enumerator)
        v = e.GetDefaultAudioEndpoint(1, 0).Activate(ctypes.byref(Volume._iid_), 23, None).QueryInterface(Volume)
        if change:
            v.SetMute(0, None)
            v.SetMasterVolumeLevelScalar(.9, None)
        return bool(v.GetMute()), float(v.GetMasterVolumeLevelScalar())
    except (ImportError, OSError, ValueError, AttributeError):
        return None


def verdict(problem, state, heard_any, silent, loudest, heard):
    """점검 결과를 한 문장 진단과 할 일로. heard: [(들은 글, 알아들었는지)]"""
    if problem and "켜지 못" in problem:
        return "호출 기능이 켜지지 않았습니다.", problem
    if problem and "모델이 없" in problem:
        return "이름을 듣는 모델이 없습니다.", "설치 대시보드 4단계 '귀 · 벤자민 호출'을 설치해 주세요."
    if state and state[0]:
        return "Windows에서 마이크가 음소거되어 있습니다.", "'음소거 풀기'를 누르거나 키보드의 마이크 끄기 버튼을 확인해 주세요."
    if not heard_any:
        return "마이크를 열지 못했습니다.", "다른 마이크를 골라 보세요. 회사 정책으로 막혀 있으면 '마이크 권한' 화면에 조직에서 관리한다고 나옵니다."
    if silent:
        return "마이크는 열렸지만 소리가 전혀 들어오지 않습니다.", "'마이크 권한'에서 '데스크톱 앱이 마이크에 액세스하도록 허용'을 켜거나, 다른 마이크를 골라 보세요."
    good = sum(ok for _, ok in heard)
    if heard and good >= max(1, len(heard) - 1):
        return f"정상입니다. {len(heard)}번 중 {good}번 알아들었습니다.", "이 창을 닫고 '벤자민'이라고 불러 보세요."
    if heard:
        return f"소리는 들리지만 이름을 다르게 듣고 있습니다. ({len(heard)}번 중 {good}번)", "'벤자민'을 5번쯤 부른 뒤 '이 발음 기억하기'를 눌러 주세요."
    if loudest < .02:
        return "소리가 너무 작습니다.", "마이크에 가까이 대고 말하거나 '음소거 풀기'로 음량을 올려 주세요. 헤드셋이나 노트북 마이크로 바꿔 보는 것도 좋습니다."
    return "'벤자민'이라고 불러 보세요.", "막대가 움직이면 소리가 들어오는 것입니다. 1~2초 간격으로 5번 불러 주세요."


def window(w, save):
    """점검 창. w: 자비스 화면, save: 설정 저장"""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QProgressBar, QPushButton, QVBoxLayout
    from wake import learn
    d = QDialog()
    d.setWindowTitle("마이크 · 벤자민 호출 점검")
    d.resize(560, 560)
    d.setStyleSheet("""* { font-family: 'Malgun Gothic'; font-size: 13px; } QDialog { background: #12171E; } QLabel, QCheckBox { color: #E6ECF2; }
        QPushButton, QComboBox { background: #2A333E; color: #F4F7FA; border: 1px solid #56616F; padding: 7px 11px; } QPushButton:hover, QPushButton:focus { background: #414D5B; }
        QPushButton:disabled { color: #77828E; } QComboBox QAbstractItemView { background: #2A333E; color: #F4F7FA; }
        QListWidget { background: #0C1015; color: #E6ECF2; border: 1px solid #333D48; } QProgressBar { background: #0C1015; border: 1px solid #333D48; height: 14px; }
        QProgressBar::chunk { background: #FFBE5A; }""")
    box, ear = QVBoxLayout(d), w.ear
    head, todo, info, heard, bar, pick = QLabel(), QLabel(), QLabel(), QListWidget(), QProgressBar(), QComboBox()
    head.setStyleSheet("font-size: 19px; font-weight: 600;")
    for x in (head, todo, info):
        x.setWordWrap(True)
    todo.setStyleSheet("color: #FFD08A; font-size: 14px;")
    bar.setTextVisible(False)
    bar.setMaximum(100)
    names = devices()
    pick.addItem("Windows 기본 마이크" + (f" ({names[0]})" if names else ""), "")
    for n in names:
        pick.addItem(n, n)
    pick.setCurrentIndex(max(0, pick.findData(w.s["mic"])))
    keep = QCheckBox("평소에도 이름을 듣기 (끄면 Ctrl+Alt+Space 를 눌렀을 때만 마이크를 켭니다)")
    keep.setChecked(bool(w.s["wake"]))
    box.setSpacing(10)
    box.setContentsMargins(20, 18, 20, 18)
    for x in (head, todo, QLabel("사용할 마이크"), pick, bar, info, QLabel("들은 말 (저장하지 않습니다)"), heard, keep):
        box.addWidget(x)

    def row(*items):
        r = QHBoxLayout()
        for text, act in items:
            b = QPushButton(text)
            b.clicked.connect(act)
            r.addWidget(b)
        box.addLayout(r)

    def reset():
        if ear:
            ear.start_test()
        heard.clear()

    def choose():
        w.s["mic"] = pick.currentData()
        save(w.s)
        if ear:
            ear.device, ear.reopen = w.s["mic"], True
        reset()

    def remember():
        new, bad = learn([t for t, _ in ear.test_heard] if ear else [], w.s["wake_words"], w.s["wake_heard"])
        if new:
            w.s["wake_heard"] = (w.s["wake_heard"] + new)[-12:]
            ear.heard = w.s["wake_heard"]
            save(w.s)
        QMessageBox.information(d, "발음 기억하기", (f"이제 이렇게 들려도 벤자민으로 알아듣습니다: {', '.join(new)}" if new else "새로 기억할 발음이 없습니다.")
                                + (f"\n\n벤자민과 너무 달라 넣지 않은 것: {', '.join(bad)}" if bad else ""))
        reset()

    def forget():
        w.s["wake_heard"] = []
        if ear:
            ear.heard = []
        save(w.s)
        reset()

    def louder():
        endpoint(True)
        reset()
    row(("이 발음 기억하기", remember), ("기억한 발음 지우기", forget), ("다시 시험", reset))
    row(*(((("음소거 풀기 · 음량 90%", louder), ("마이크 권한", lambda: os.startfile("ms-settings:privacy-microphone")), ("소리 설정", lambda: os.startfile("ms-settings:sound")))) if WINDOWS else ()))
    pick.activated.connect(choose)
    keep.toggled.connect(lambda on: w.set_ear(on))

    def show():
        state = d.state
        said = ear.test_heard if ear else []
        a, b = verdict(w.ear_note, state, bool(ear and ear.blocks), bool(ear and ear.blocks > 90 and ear.loudest == 0), ear.loudest if ear and ear.blocks > 300 else 1, said)      # 10초쯤은 말하기를 기다린다
        head.setText(a)
        todo.setText(b)
        bar.setValue(int(min(1, (ear.level if ear else 0) * 4) * 100))
        info.setText((f"Windows 마이크 음량 {state[1]:.0%}{' · 음소거' if state[0] else ''} · " if state else "") + (f"가장 큰 소리 {ear.loudest:.0%}" if ear else "")
                     + (f"\n기억한 발음: {', '.join(w.s['wake_heard'])}" if w.s["wake_heard"] else ""))
        while heard.count() < len(said):
            t, ok = said[heard.count()]
            heard.addItem(f"{'✓ 벤자민으로 알아들음' if ok else '– 다르게 들음'}   {t}")
            heard.scrollToBottom()
    d.state = endpoint()
    fast, slow = QTimer(d, timeout=show, interval=100), QTimer(d, timeout=lambda: setattr(d, "state", endpoint()), interval=2500)
    fast.start()
    slow.start()

    def closed():
        fast.stop()
        slow.stop()
        if ear:
            ear.testing = False
    d.finished.connect(closed)
    reset()
    show()
    return d
