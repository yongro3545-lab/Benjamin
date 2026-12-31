# -*- coding: utf-8 -*-
"""마이크 목록, Windows 음소거와 음량, 점검 결과 판단"""
import ctypes
import sys
import threading

WINDOWS = sys.platform == "win32"
SOUND = threading.RLock()       # 소리를 내는 동안과 장치 목록을 다시 읽는 동안을 겹치지 않게 한다. 겹치면 프로그램 전체가 죽는다


def devices():
    """고를 수 있는 마이크 이름. 맨 앞이 Windows 기본 마이크"""
    import sounddevice as sd
    if not SOUND.acquire(timeout=.5):                  # 말하는 중에도 목록은 읽을 수 있다 (다시 읽기만 막힌다)
        return _devices(sd)
    try:
        return _devices(sd)
    finally:
        SOUND.release()


def refresh():
    """새로 꽂은 마이크가 보이도록 장치 목록을 다시 읽는다. 소리를 내는 중이면 하지 않고 False"""
    import sounddevice as sd
    if not SOUND.acquire(blocking=False):
        return False
    try:
        sd._terminate()
        sd._initialize()
    except Exception:
        pass
    finally:
        SOUND.release()
    return True


def _devices(sd):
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


def endpoint(change=False, flow=1, by=None):
    """Windows 기본 마이크(flow=1)나 스피커(flow=0)의 (음소거, 음량 0~1). 모르면 None

    change=True 면 음소거를 풀고 음량을 90%로, 수(0~1)면 그 값으로 맞춘다. by 는 지금 값에 더할 양"""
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
        v = e.GetDefaultAudioEndpoint(flow, 0).Activate(ctypes.byref(Volume._iid_), 23, None).QueryInterface(Volume)
        if by is not None:
            change = v.GetMasterVolumeLevelScalar() + by
        if change is not False:
            v.SetMute(0, None)
            v.SetMasterVolumeLevelScalar(.9 if change is True else min(max(float(change), 0.), 1.), None)
        return bool(v.GetMute()), float(v.GetMasterVolumeLevelScalar())
    except Exception:                                      # 장치가 없으면 comtypes.COMError 가 난다
        return None


def speaker(to=None, by=None):
    """스피커 볼륨(0~100)을 맞추고 맞춘 값을 돌려준다. 둘 다 없으면 읽기만 한다. 못 하면 None"""
    got = endpoint(False if to is None else to / 100, 0, None if by is None else by / 100)
    return None if got is None else round(got[1] * 100)


def verdict(problem, state, heard_any, silent, loudest, heard):
    """점검 결과를 한 문장 진단과 할 일로. heard: [(들은 글, 알아들었는지)]"""
    if problem and "켜지 못" in problem:
        return "호출 기능이 켜지지 않았습니다.", problem
    if problem and "모델이 없" in problem:
        return "이름을 듣는 모델이 없습니다.", "설치 대시보드 4단계 '귀 · 벤자민 호출'을 설치해 주세요."
    if state and state[0]:
        return "Windows에서 마이크가 음소거되어 있습니다.", "2번에서 음소거를 풀거나 키보드의 마이크 끄기 버튼을 확인해 주세요."
    if not heard_any:
        return "마이크를 열지 못했습니다.", "다른 마이크를 골라 보세요. 회사 정책으로 막혀 있으면 권한 설정 화면에 조직에서 관리한다고 나옵니다."
    if silent:
        return "마이크는 열렸지만 소리가 전혀 들어오지 않습니다.", "1번에서 '데스크톱 앱이 마이크에 액세스하도록 허용'을 켜거나, 다른 마이크를 골라 보세요."
    good = sum(ok for _, ok in heard)
    if heard and good >= max(1, len(heard) - 1):
        return f"정상입니다. {len(heard)}번 중 {good}번 알아들었습니다.", "대시보드를 닫고 '벤자민'이라고 불러 보세요."
    if heard:
        return f"소리는 들리지만 이름을 다르게 듣고 있습니다. ({len(heard)}번 중 {good}번)", "'벤자민'을 5번쯤 부른 뒤 '내 목소리로 등록'을 눌러 주세요."
    if loudest < .02:
        return "소리가 너무 작습니다.", "마이크에 가까이 대고 말하거나 2번에서 음량을 올려 주세요. 헤드셋이나 노트북 마이크로 바꿔 보는 것도 좋습니다."
    return "'벤자민'이라고 불러 보세요.", "막대가 움직이면 소리가 들어오는 것입니다. 1~2초 간격으로 5번 불러 주세요."
