# -*- coding: utf-8 -*-
"""말로 PC 를 다룬다: 창 바꾸기, 글 입력, 저장·복사 같은 단축키, 음악, 폴더와 설정 열기.

parse(말) 은 무엇을 할지만 정하고 run(일) 이 실제로 한다. AI 가 짠 순서도 이 목록에 있는 말만 실행한다.
메일 보내기 단축키(Ctrl+Enter 등)와 파일 삭제는 넣지 않는다."""
import collections
import ctypes
import os
import re
import subprocess
import sys
import time

import mic
import pcinfo
import phrases

WINDOWS = sys.platform == "win32"
Do = collections.namedtuple("Do", "kind arg label ask")      # ask: 실행 전에 승인을 받는다
E = r"(?:줘|줘요|주세요|줄래|봐|봐줘|라|요|해|해줘|해주세요|하자)?"
O = r"(?:을|를|은|는|좀)?"
CTRL, ALT, SHIFT, WIN = 0x11, 0x12, 0x10, 0x5B
NAMES = {"엑셀": ("excel",), "워드": ("winword",), "파워포인트": ("powerpnt",), "피피티": ("powerpnt",), "아웃룩": ("outlook", "olk"), "팀즈": ("ms-teams", "teams"), "크롬": ("chrome",), "엣지": ("msedge",),
         "웨일": ("whale",), "탐색기": ("explorer",), "폴더": ("explorer",), "메모장": ("notepad",), "아크로뱃": ("acrobat", "acrord32"), "피디에프": ("acrobat", "acrord32"), "한글": ("hwp",), "줌": ("zoom",),
         "카카오톡": ("kakaotalk",), "카톡": ("kakaotalk",), "원노트": ("onenote",), "계산기": ("calculatorapp",), "터미널": ("windowsterminal",), "코덱스": ("codex",), "챗지피티": ("chatgpt",), "클로드": ("claude",),
         "인터넷": ("chrome", "msedge", "whale"), "브라우저": ("chrome", "msedge", "whale"), "비주얼스튜디오코드": ("code",), "브이에스코드": ("code",), "깃허브데스크톱": ("githubdesktop",), "에스에이피": ("sapgui", "saplogon"), "sap": ("sapgui", "saplogon")}
APP = "(?:" + "|".join(sorted(NAMES, key=len, reverse=True)) + ")"
THIS = r"(?:이|지금|현재|앞|맨앞|열린|보이는|활성)?"

KEYS = [(re.compile(a), k, say) for a, k, say in [
    (r"(?:이|지금|현재)?(?:파일|문서|엑셀|워드|이거|작업|내용|한거)?" + O + r"저장(?:하기|해)?" + E, (CTRL, 0x53), "저장"),
    (r"(?:선택한|선택된|이|지금)?(?:거|것|글|내용|부분|이거)?" + O + r"복사(?:하기|해)?" + E, (CTRL, 0x43), "복사"),
    (r"(?:복사한|아까|이거|여기에|여기다|글|거|내용)*" + O + r"붙여(?:넣기|넣어|놓아|줘)?(?:해)?" + E, (CTRL, 0x56), "붙여 넣기"),
    (r"(?:선택한|이거|글|거)*" + O + r"잘라(?:내기|내)(?:해)?" + E, (CTRL, 0x58), "잘라 내기"),
    (r"(?:방금|아까)?(?:한거|작업|입력|쓴거)?" + O + r"(?:실행취소|되돌리기|되돌려|취소하기)(?:해)?" + E, (CTRL, 0x5A), "되돌리기"),
    (r"다시실행" + E, (CTRL, 0x59), "다시 실행"),
    (r"(?:전체|모두|다|전부)" + O + r"선택(?:해)?" + E, (CTRL, 0x41), "전체 선택"),
    (r"새(?:로운)?탭" + O + r"(?:열어|만들어|띄워)?" + E, (CTRL, 0x54), "새 탭"),
    (r"(?:이|지금|현재)?탭" + O + r"(?:닫아|꺼)" + E, (CTRL, 0x57), "탭 닫기"),
    (r"다음탭(?:으로)?(?:가|넘어가|이동해?|넘겨)?" + E, (CTRL, 0x09), "다음 탭"),
    (r"이전탭(?:으로)?(?:가|넘어가|이동해?|넘겨)?" + E, (CTRL, SHIFT, 0x09), "이전 탭"),
    (r"(?:화면|페이지)?" + O + r"새로고침(?:해)?" + E, (0x74,), "새로 고침"),
    (r"(?:뒤로가기|뒤로가|이전페이지(?:로)?(?:가|이동해?)?|이전화면(?:으로)?(?:가)?)" + E, (ALT, 0x25), "뒤로 가기"),
    (r"(?:다음페이지(?:로)?(?:가|이동해?)?|앞페이지로가)" + E, (ALT, 0x27), "앞으로 가기"),
    (r"(?:화면|페이지|스크롤)?" + O + r"(?:(?:조금|더)?(?:밑|아래)(?:으)?로|스크롤)(?:좀)?(?:내려|스크롤해?|내리기)" + E, (0x22,), "아래로"),
    (r"(?:페이지|스크롤)" + O + r"(?:내려|다운)" + E, (0x22,), "아래로"),
    (r"(?:화면|페이지|스크롤)?" + O + r"(?:조금|더)?위로(?:좀)?(?:올려|스크롤해?|올리기)" + E, (0x21,), "위로"),
    (r"(?:페이지|스크롤)" + O + r"(?:올려|업)" + E, (0x21,), "위로"),
    (r"(?:맨|제일|가장)위로(?:가|올려|이동해?)?" + E, (CTRL, 0x24), "맨 위로"),
    (r"(?:맨|제일|가장)(?:아래|밑|끝)(?:으)?로(?:가|내려|이동해?)?" + E, (CTRL, 0x23), "맨 아래로"),
    (r"(?:엔터|엔터키)" + O + r"(?:쳐|눌러|입력해?)" + E, (0x0D,), "엔터"),
    (r"(?:이에스씨|esc|이스케이프|취소키)(?:키)?" + O + r"(?:눌러|쳐)" + E, (0x1B,), "ESC"),
    (r"(?:탭키|다음칸|다음칸으로)" + O + r"(?:눌러|쳐|가|이동해?)" + E, (0x09,), "다음 칸"),
    (r"(?:한글자|한자|마지막글자)(?:만)?" + O + r"(?:지워|삭제해?)" + E, (0x08,), "한 글자 지우기"),
    (r"(?:찾기|찾기창)" + O + r"(?:열어|띄워|켜)" + E, (CTRL, 0x46), "찾기 창"),
    (r"(?:인쇄|프린트)(?:창|화면)?" + O + r"(?:열어|띄워|해)?" + E, (CTRL, 0x50), "인쇄 창"),
    (r"(?:화면|글자|페이지)" + O + r"확대(?:해)?" + E, (CTRL, 0xBB), "확대"),
    (r"(?:화면|글자|페이지)" + O + r"축소(?:해)?" + E, (CTRL, 0xBD), "축소"),
    (r"(?:음악|노래|영상|동영상|유튜브)" + O + r"(?:재생|틀어|다시틀어|계속해|멈춰|정지|일시정지|꺼|세워)(?:해)?" + E, (0xB3,), "재생·일시정지"),
    (r"다음(?:곡|노래|영상)(?:으로)?" + O + r"(?:틀어|넘겨|넘어가|재생해?)?" + E, (0xB0,), "다음 곡"),
    (r"이전(?:곡|노래|영상)(?:으로)?" + O + r"(?:틀어|넘겨|재생해?)?" + E, (0xB1,), "이전 곡"),
]]
SETTINGS = {"와이파이": "network-wifi", "무선": "network-wifi", "네트워크": "network", "인터넷": "network", "블루투스": "bluetooth", "디스플레이": "display", "화면": "display", "모니터": "display", "소리": "sound", "사운드": "sound",
            "마이크": "privacy-microphone", "프린터": "printers", "배터리": "batterysaver", "전원": "powersleep", "절전": "powersleep", "마우스": "mousetouchpad", "키보드": "keyboard", "알림": "notifications", "앱": "appsfeatures",
            "윈도우업데이트": "windowsupdate", "날짜": "dateandtime", "시간": "dateandtime", "배경": "personalization-background", "저장소": "storagesense", "시작프로그램": "startupapps"}
FOLDERS = {"다운로드": "shell:Downloads", "문서": "shell:Personal", "내문서": "shell:Personal", "바탕화면": "shell:Desktop", "사진": "shell:My Pictures", "동영상": "shell:My Video", "음악": "shell:My Music", "내컴퓨터": "shell:MyComputerFolder", "내피씨": "shell:MyComputerFolder", "휴지통": "shell:RecycleBinFolder"}
TOOLS = {"제어판": "control.exe", "장치관리자": "devmgmt.msc", "캡처도구": "snippingtool.exe", "그림판": "mspaint.exe", "작업관리자": "taskmgr.exe"}

CLICK = re.compile(r"(?:화면(?:에|에서)|여기서)?(?:있는)?([^\W_]{1,16}?)(?:이라는|라는|이라고|라고)?(?:쓰인|적힌|된|써있는|적혀있는)?(버튼|단추|링크|탭|메뉴)?" + O + r"(?:눌러|클릭해?)" + E)      # 버튼 이름. 누르는 일은 buttons.py

# AI 에게 알려 주는 말. 여기에 없는 일은 시킬 수 없다
MENU = """엑셀 열어 줘 (시작 메뉴에 있는 프로그램 이름) / 크롬 앞으로 가져와 줘 / 엑셀 창 최대화해 줘 / 엑셀 창 최소화해 줘 / 엑셀 왼쪽에 붙여 줘 / 크롬 오른쪽에 붙여 줘 / 크롬 창 닫아 줘 / 창 다 내려 줘
다운로드 폴더 열어 줘 (문서, 바탕화면, 사진) / 보고서 파일 찾아 줘 / EP 열어 줘 / 환율 검색해 줘 / 블루투스 설정 열어 줘 (와이파이, 디스플레이, 소리, 프린터, 전원) / 제어판 열어 줘
저장해 줘 / 복사해 줘 / 붙여 넣어 줘 / 실행 취소해 줘 / 전체 선택해 줘 / 새 탭 열어 줘 / 탭 닫아 줘 / 새로고침해 줘 / 아래로 내려 줘 / 위로 올려 줘 / 화면 확대해 줘 / 화면 캡처해 줘 / 입력해 줘 (넣을 글)
음악 재생해 줘 / 다음 곡 틀어 줘 / 소리 키워 줘 / 소리 줄여 줘 / 볼륨 40으로 해 줘 (0~100) / 음소거 해 줘 / 화면 잠가 줘
메일 정리해 줘 / 화면 정리해 줘 / 오늘 일정 알려 줘 / 부산 내일 날씨 알려 줘 / 일정 추가해 줘 내일 오후 2시 회의 / 10분 뒤에 알려 줘 커피 / 할 일 추가해 줘 견적서 확인 / 할 일 알려 줘 / 메모해 줘 (내용) / 컴퓨터 상태 알려 줘 / 프로그램 상태 알려 줘
클로드 코드 열어 줘 / 클로드 코드에 시켜 줘 (시킬 내용을 한 문장으로. 사용자가 클로드 프로그램이나 새 채팅에서 하라고 했을 때만 쓴다. 여는 줄을 따로 쓰지 않는다)"""


DIGIT = {c: i for i, c in enumerate("영일이삼사오육칠팔구")}


def number(word):
    """'40', '사십오', '백' 을 수로. 수가 아니면 None"""
    if word.isdigit():
        return int(word)
    if word in ("백", "일백"):
        return 100
    if word in ("영", "공"):
        return 0
    m = re.fullmatch(r"(?:([이삼사오육칠팔구])?(십))?([일이삼사오육칠팔구])?", word)
    return (DIGIT.get(m[1], 1) * 10 if m[2] else 0) + DIGIT.get(m[3], 0) if m and word else None


def loud(t):
    """'볼륨 40으로', '소리 10 줄여'. 정한 값은 ("to", 수), 더하고 빼는 것은 ("by", 수). 아니면 None"""
    m = re.fullmatch(r"(?:컴퓨터|피씨|스피커|지금)?(?:소리|볼륨|음량|사운드)(?:크기)?" + O + r"(?:(\d{1,3}|[영공일이삼사오육칠팔구십백]{1,4})(?:%|퍼센트|프로)?(?:정도|쯤|만큼|만)?|(절반|반|최대|최고))(으로|로|까지)?" + O
                     + r"(?:(올려|키워|높여|높이|크게)|(줄여|낮춰|내려|작게)|맞춰|설정해?|바꿔|변경해?|조절해?|해)?" + E, t)
    if not m:
        return None
    n = {"절반": 50, "반": 50, "최대": 100, "최고": 100}[m[2]] if m[2] else number(m[1])
    if n is None:
        return None
    return ("to", n) if m[2] or m[3] or not (m[4] or m[5]) else ("by", n if m[4] else -n)


def parse(text):
    """할 일. 모르는 말이면 None"""
    text = phrases.repair(text)
    if m := re.match(r"\s*(?:여기에?|여기다|커서에|지금\s*창에)?\s*(?:입력|타이핑|타자)\s*(?:해\s*)?(?:줘|주세요|쳐\s*줘)\s*[,.:]?\s*(\S.*)$", text, re.S):
        return Do("type", m[1].strip()[:2000], "글 입력", False)
    if m := re.match(r"\s*(?:여기에?|여기다|커서에)?\s*(\S.*?)\s*(?:이?라고)\s*(?:입력|타이핑|적어|써)\s*(?:해\s*)?(?:줘|주세요|넣어\s*줘)\s*[.]?\s*$", text, re.S):
        return Do("type", m[1].strip()[:2000], "글 입력", False)
    t = phrases.bare(text).lower()
    if not 2 <= len(t) <= 30:
        return None
    if want := loud(t):
        return Do("volume", want, "볼륨", False)
    for shape, keys, say in KEYS:
        if shape.fullmatch(t):
            return Do("keys", keys, say, False)
    if re.fullmatch(r"(?:창|모든창|열린창|화면)" + O + r"(?:다|모두|전부|싹)?(?:내려|최소화해?|치워|숨겨)" + E, t) and re.search(r"다|모두|전부|싹|모든", t) or re.fullmatch(r"(?:바탕화면|배경화면)(?:으로|으로만)(?:가|이동해?|나가)?" + E, t):
        return Do("desktop", "", "창 모두 내리기", False)
    if re.fullmatch(r"(?:지금|이|현재)?(?:화면|스크린)?" + O + r"(?:캡처|캡쳐|스크린샷|스샷)" + O + r"(?:해|찍어|떠|저장해)?" + E, t):
        return Do("shot", "", "화면 캡처", False)
    if m := re.fullmatch(r"(?:윈도우|컴퓨터|피씨)?(" + "|".join(sorted(SETTINGS, key=len, reverse=True)) + r")설정(?:창|화면)?" + O + r"(?:열어|보여|띄워|들어가|켜)" + E, t):
        return Do("open", "ms-settings:" + SETTINGS[m[1]], f"{m[1]} 설정", False)
    if m := re.fullmatch(r"(?:내)?(" + "|".join(sorted(FOLDERS, key=len, reverse=True)) + r")(?:폴더|함)?" + O + r"(?:열어|띄워|켜|들어가)" + E, t):
        return Do("open", FOLDERS[m[1]], f"{m[1]} 폴더", False)
    if m := re.fullmatch("(" + "|".join(TOOLS) + ")" + O + r"(?:열어|띄워|켜|실행해?)" + E, t):
        return Do("open", TOOLS[m[1]], m[1], False)
    if m := re.fullmatch(r"(?:컴퓨터|피씨|pc|노트북|윈도우)" + O + r"(꺼|종료해?|끄기|다시시작해?|재시작해?|재부팅해?|껐다켜|절전(?:모드)?(?:로)?(?:해|바꿔|들어가)?|재워)" + E, t):
        way = "절전" if re.match("절전|재워", m[1]) else "다시 시작" if re.match("다시|재시|재부|껐다", m[1]) else "종료"
        return Do("power", way, f"컴퓨터 {way}", True)
    if (m := CLICK.fullmatch(t)) and not re.search(r"하고|그리고|다음에|^(?:이|그|저|여기|거기|이거|그거|저거|아무|버튼|단추|링크|탭|메뉴|마우스|왼쪽|오른쪽|전원)(?:에|을|를|의)?$", m[1]):
        return Do("click", (m[1], {"링크": "링크", "탭": "탭", "메뉴": "메뉴"}.get(m[2], "")), f"'{m[1]}' 누르기", False)
    # 창 하나
    who = rf"(?:({APP})|{THIS})(?:프로그램)?(창|화면|프로그램)?"
    for shape, kind in ((r"(?:을|를|좀|이|가)*(?:맨)?앞으로(?:좀)?(?:가져와|꺼내|보내|띄워|불러와|와)" + E, "focus"), (r"(?:으로|로)(?:화면)?(?:전환해?|바꿔|넘어가|이동해?|돌아가|가)" + E, "focus"),
                        (O + r"(?:최소화(?:해|시켜)?|내려|숨겨)" + E, "min"), (O + r"(?:최대화(?:해|시켜)?|꽉차게(?:해|키워)?|전체화면으로(?:해|바꿔|키워)?|제일크게해?)" + E, "max"), (O + r"(?:원래크기로|이전크기로)(?:해|돌려|바꿔)?" + E, "restore"),
                        (O + r"왼쪽(?:에|으로|절반에|절반으로|반에)?(?:붙여|보내|놓아|배치해?|옮겨|둬)" + E, "left"), (O + r"오른쪽(?:에|으로|절반에|절반으로|반에)?(?:붙여|보내|놓아|배치해?|옮겨|둬)" + E, "right"),
                        (O + r"(?:닫아|닫기|꺼|종료해?|끝내)" + E, "close")):
        m = re.fullmatch(who + shape, t)
        if m and (m[1] or m[2]) and not (m[2] == "화면" and kind in ("min", "close")):
            return Do(kind, m[1] or "", {"focus": "앞으로 가져오기", "min": "최소화", "max": "최대화", "restore": "원래 크기", "left": "왼쪽에 붙이기", "right": "오른쪽에 붙이기", "close": "창 닫기"}[kind], False)
    return None


# ── 실행 ──
def windows():
    """자비스 창을 뺀 창, 앞에 있는 순서대로"""
    return [x for x in pcinfo.handles() if not (x[2].startswith(("자비스", "마이크 · ")) and x[1].lower().startswith("python"))]      # "자비스"라는 이름의 Claude 프로젝트 창은 뺀 것이 아니다


def pick(name, rows):
    """이름에 맞는 창. 이름이 없으면 맨 앞 창"""
    if not name:
        return rows[0] if rows else None
    want = NAMES.get(name, (name.lower(),))
    return next((r for r in rows if r[1].lower() in want), None)


def top(name):
    """맨 앞 창: (창 번호, 그 이름의 프로그램인지). 없으면 (0, False)"""
    r = next(iter(windows()), None) if WINDOWS else None
    if not r:
        return 0, False
    want = name.replace(" ", "").lower()
    return r[0], bool(want) and (r[1].lower() in NAMES.get(want, ()) or want in r[2].replace(" ", "").lower())


def let_go(wait=2.0):
    """말하려고 누른 Ctrl, Alt 가 떨어지기를 기다린다. 눌린 채로 보내면 다른 단축키가 된다"""
    end = time.monotonic() + wait
    while time.monotonic() < end and any(ctypes.windll.user32.GetAsyncKeyState(k) & 0x8000 for k in (CTRL, ALT, SHIFT, WIN, 0x5C)):
        time.sleep(.02)


def front(h):
    """창을 앞으로 가져온다. 됐으면 True"""
    u = ctypes.windll.user32
    if u.IsIconic(h):
        u.ShowWindow(h, 9)
    for way in range(3):
        if u.GetForegroundWindow() == h:
            return True
        if way == 0:
            u.SetForegroundWindow(h)
        else:
            u.SwitchToThisWindow(h, True)
        time.sleep(.12)
    return u.GetForegroundWindow() == h


class _Key(ctypes.Structure):
    _fields_ = [("vk", ctypes.c_ushort), ("scan", ctypes.c_ushort), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("extra", ctypes.c_size_t)]


class _Mouse(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("data", ctypes.c_ulong), ("flags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("extra", ctypes.c_size_t)]


class _Any(ctypes.Union):
    _fields_ = [("key", _Key), ("mouse", _Mouse)]


class _Input(ctypes.Structure):
    _fields_ = [("kind", ctypes.c_ulong), ("any", _Any)]


def send(rows):
    """rows: [(가상 키, 유니코드 글자, 떼기)]"""
    far = {0x21, 0x22, 0x23, 0x24, 0x25, 0x27, 0xB0, 0xB1, 0xB3}
    out = (_Input * len(rows))()
    for x, (vk, uni, up) in zip(out, rows):
        x.kind = 1
        x.any.key = _Key(vk, uni, (4 if uni else 1 if vk in far else 0) | (2 if up else 0), 0, 0)
    return ctypes.windll.user32.SendInput(len(rows), out, ctypes.sizeof(_Input)) == len(rows)


def press(keys):
    return send([(k, 0, False) for k in keys] + [(k, 0, True) for k in reversed(keys)])


def write(text):
    raw = text.encode("utf-16-le")
    units = [int.from_bytes(raw[i:i + 2], "little") for i in range(0, len(raw), 2)]
    for i in range(0, len(units), 40):
        if not send([(0, c, up) for c in units[i:i + 40] for up in (False, True)]):
            return False
        time.sleep(.01)
    return True


def run(d):
    """실제로 하고, 한 일을 짧게 말한다. 못 하면 ValueError"""
    if not WINDOWS:
        raise ValueError("Windows 에서만 할 수 있습니다.")
    u = ctypes.windll.user32
    if d.kind == "click":                              # 승인이 필요한지 알아보지 않고 누르는 길은 두지 않는다
        raise ValueError("버튼은 이름을 확인한 뒤에만 누릅니다.")
    if d.kind == "open":
        os.startfile(d.arg)
        return f"{d.label}, 열었습니다."
    if d.kind == "power":
        if d.arg == "절전":
            ctypes.windll.powrprof.SetSuspendState(0, 0, 0)
        else:
            subprocess.Popen(["shutdown", "/r" if d.arg == "다시 시작" else "/s", "/t", "20"], creationflags=0x08000000)
        return f"20초 뒤에 컴퓨터를 {d.arg}합니다. 저장하지 않은 파일이 있으면 저장해 주세요." if d.arg != "절전" else "절전으로 바꿉니다."
    if d.kind == "volume":
        way, n = d.arg
        if way == "to" and n > 100:
            raise ValueError("볼륨은 0에서 100까지입니다. 다시 말씀해 주세요.")
        got = mic.speaker(n) if way == "to" else mic.speaker(by=n)
        if got is None:
            raise ValueError("스피커 볼륨을 바꾸지 못했습니다. 스피커가 연결되어 있는지 확인해 주세요.")
        return f"볼륨을 {got}%로 맞췄습니다."
    let_go()
    if d.kind == "desktop":
        press((WIN, 0x4D))
        return "창을 모두 내렸습니다."
    if d.kind == "keys" and d.arg[0] in (0xB0, 0xB1, 0xB3):      # 음악 단추는 어느 창에서나 된다
        press(d.arg)
        return f"{d.label}, 했습니다."
    rows = windows()
    r = pick(d.arg if d.kind not in ("keys", "type") else "", rows)
    if not r:
        raise ValueError(f"{d.arg} 창이 열려 있지 않습니다." if d.arg and d.kind not in ("keys", "type") else "열려 있는 창이 없습니다.")
    h, name = r[0], pcinfo.nice(r[1])
    if d.kind == "min":
        u.ShowWindow(h, 6)
    elif d.kind == "close":
        u.PostMessageW(h, 0x10, 0, 0)                  # 저장하지 않은 내용이 있으면 그 프로그램이 스스로 묻는다
        return f"{name} 창을 닫았습니다. 저장할지 물으면 화면에서 골라 주세요."
    else:
        if not front(h):
            raise ValueError(f"{name} 창을 앞으로 가져오지 못했습니다. 한 번 눌러 주세요.")
        if d.kind == "type":
            import writing
            if why := writing.check():
                raise ValueError(f"{why}. 글 칸을 한 번 누른 뒤 다시 말씀해 주세요.")
        if d.kind in ("max", "restore"):
            u.ShowWindow(h, 3 if d.kind == "max" else 9)
        elif d.kind in ("left", "right"):
            u.ShowWindow(h, 9)
            half(h, d.kind)
        elif d.kind in ("keys", "type") and not (press(d.arg) if d.kind == "keys" else write(d.arg)):
            raise ValueError(f"{name} 창에 입력하지 못했습니다. 관리자 권한으로 켠 프로그램에는 입력할 수 없습니다.")
    if d.kind == "type":
        return f"{name}에 입력했습니다."
    return f"{name}, {d.label} 했습니다."


def half(h, side):
    """작업 표시줄을 뺀 화면의 절반에 맞춘다"""
    from ctypes import wintypes as w

    class Info(ctypes.Structure):
        _fields_ = [("cb", w.DWORD), ("all", w.RECT), ("work", w.RECT), ("flags", w.DWORD)]
    u, m = ctypes.windll.user32, Info()
    m.cb = ctypes.sizeof(Info)
    u.MonitorFromWindow.restype = w.HANDLE
    u.GetMonitorInfoW(w.HANDLE(u.MonitorFromWindow(w.HWND(h), 2)), ctypes.byref(m))
    a = m.work
    wide = (a.right - a.left) // 2
    u.MoveWindow(h, a.left if side == "left" else a.left + wide, a.top, wide, a.bottom - a.top, True)
