# -*- coding: utf-8 -*-
"""Claude 프로그램을 열고 새 채팅에 말한 요청을 넣어 보낸 뒤, 답이 끝나면 알려 준다.
"클로드 코드 실행해서 새 채팅 열고 3박 4일 일본 여행 일정 짜서 알려 줘"

커서가 어디에 있든 된다. Claude 가 공식으로 여는 주소(claude://)로 새 채팅을 열고 요청을 채운다. 보내는 Enter 는
Claude 창의 글 칸에 그 요청이 그대로 들어 있는 것을 확인했을 때만 누른다. 폴더를 믿을지 묻는 창 같은 것은 누르지 않는다.
보내는 것은 사용자가 말한 글뿐이고, 요청과 답은 기록에 남기지 않는다."""
import collections
import ctypes
import json
import os
import re
import sys
import time
import urllib.parse
from pathlib import Path

import pcdo

WINDOWS = sys.platform == "win32"
Ask = collections.namedtuple("Ask", "place request")       # place: code(Claude Code) 또는 chat(일반 채팅). request 가 비면 열기만 한다
LONGEST = 2000

WHERE = r"(?:(?:지금|여기서|바탕\s*화면에서|컴퓨터에서|피씨에서|PC에서)\s*)?"
NAME = r"(?:(?P<sure>클로드|클로우드|클러드|claude)|(?:클라우드|cloud)(?=\s*(?:코드|코트|code)))(?:\s*(?P<code>코드|코트|code))?"
THING = r"(?:\s*(?:프로그램|앱|어플|창|화면))?\s*(?:을|를|좀)?\s*"
OPENED = r"(?:(?:실행|오픈)(?:을|를)?\s*(?:해서|하고|시켜서|시키고|에서|한\s*다음에?|한\s*뒤에?|해)|열어서|열고|연\s*다음에?|켜서|켜고|켠\s*다음에?|띄워서|띄우고|들어가서)"
MADE = r"(?:열어서|열고|연\s*다음에?|만들어서|만들고|시작해서|시작하고|켜서|켜고|띄워서|띄우고|에서|에다가?|에|으로|로)"
NEW = r"(?:새|새로운|신규|세|세로운)\s*(?:로\s*)?(?:채팅|대화|챗|세션)\s*(?:방|창|화면)?\s*(?:을|를)?\s*"
CHAT = r"(?:채팅|대화)\s*(?:방|창|화면)\s*(?:을|를)?\s*"                    # "새"가 빠지게 적힌 것. 프로그램을 열라는 말 뒤에서만 받는다
SEP = r"\s*[,.]?\s*"
AND = r"(?:(?:그리고|그다음에?|거기에?|거기서|거기다가?)\s*[,.]?\s*)?"
DO = r"\s*(?:해\s*)?(?:줘|줘요|주세요|줄래|봐)\s*[.!?]?"
FULL = re.compile(rf"\s*{WHERE}{NAME}{THING}(?:{OPENED}{SEP}{AND}(?P<new1>(?:{NEW}|{CHAT}){MADE}{SEP}{AND})?|에서?\s*(?P<new2>{NEW}{MADE}{SEP}{AND}))(?P<ask>\S.*)", re.I | re.S)
# "실행해서"는 "실행에서"로, "코드에"는 "코드의"로 적힐 때가 많다 (목소리 4개로 확인)
GIVE = re.compile(rf"\s*{WHERE}{NAME}(?:\s*(?:프로그램|앱))?\s*(?:에게|한테|에다가?|에|의|보고)\s+(?P<ask>\S.*?)\s*(?:시켜|물어\s*봐|물어봐|질문해|요청해|부탁해|맡겨|전달해){DO}\s*", re.I | re.S)
ORDER = re.compile(rf"\s*{WHERE}{NAME}(?:\s*(?:프로그램|앱))?\s*(?:에|에게)?\s*시켜\s*(?:줘|주세요)\s*[,.:]?\s*(?P<ask>\S.*)", re.I | re.S)
OPEN = re.compile(rf"\s*{WHERE}{NAME}{THING}(?:{OPENED}{SEP}{AND}|에서?\s*)?(?P<new>{NEW})?(?:켜|실행|열어|띄워|시작|만들어){DO}\s*", re.I)
ONLY_NEW = re.compile(rf"\s*{NEW}(?:켜|실행|열어|띄워|시작|만들어){DO}\s*", re.I)


def spoken(ask):
    """전해 달라는 말을 바로 하는 말로: "순서 알려 달라고" → "순서 알려 줘", "안녕하세요라고" → "안녕하세요" """
    ask = re.sub(r"(?<=[가-힣])이라고$|(?<=[요까죠])라고$", "", ask)
    ask = re.sub(r"달라고$", "줘", ask)
    return re.sub(r"(?<=[라냐자다줘])고$", "", ask)


def parse(text):
    """Claude 프로그램에 시키는 말이면 Ask, 아니면 None"""
    if m := OPEN.fullmatch(text):
        return Ask("code" if m["code"] else "chat", "")
    for shape in (FULL, ORDER, GIVE):
        if m := shape.fullmatch(text):
            ask = " ".join(m["ask"].split())
            if shape is GIVE:
                ask = spoken(ask)
            if ONLY_NEW.fullmatch(ask):
                ask = ""
            elif len(re.sub(r"\W", "", ask)) < 4 or pcdo.parse(ask):      # "클로드 열고 저장해 줘"는 창을 다루는 말이다
                return None
            return Ask("code" if m["code"] else "chat", ask[:LONGEST])
    return None


def link(ask, folder=""):
    """Claude 가 공식으로 여는 주소. 요청은 채워지기만 하고 보내지지는 않는다"""
    q = {"q": ask.request} if ask.request else {}
    if ask.place == "code" and folder:
        q["folder"] = str(folder)
    return ("claude://code/new" if ask.place == "code" else "claude://claude.ai/new") + ("?" + urllib.parse.urlencode(q, quote_via=urllib.parse.quote) if q else "")


def same(shown, request):
    """글 칸에 이 요청만 들어 있는지. 띄어쓰기와 줄바꿈은 보지 않는다"""
    flat = lambda s: re.sub(r"[\s\u200b\ufeff]+", "", s or "")
    return bool(flat(request)) and flat(shown) == flat(request)


# ── 답 기다리기 ──
def said(content):
    if isinstance(content, str):
        return content
    return "\n".join(b.get("text") or "" for b in content or () if isinstance(b, dict) and b.get("type") == "text").strip()


def asked(content):
    """사용자가 보낸 글. Claude 프로그램은 주소로 채운 글을 <pasted_content> 로 감싸고 그 사실을 알리는 안내를 앞에 붙여 기록한다"""
    text = re.sub(r"<system-reminder>.*?</system-reminder>", "", said(content), flags=re.S)
    return re.sub(r"</?pasted_content[^>]*>", "", text)


def progress(lines, request):
    """Claude Code 가 남기는 대화 기록에서 이 요청의 진행: (찾았는지, 끝났는지, 마지막 답, 물어보는 중인지)"""
    found = done = asking = False
    texts, turn = [], None
    for raw in lines:
        try:
            d = json.loads(raw)
        except ValueError:                                  # 아직 덜 적힌 마지막 줄
            continue
        if not isinstance(d, dict) or d.get("isSidechain") or d.get("isMeta"):
            continue
        m = d.get("message") if isinstance(d.get("message"), dict) else {}
        if d.get("type") == "user":
            if same(asked(m.get("content")), request):
                found, done, asking, texts, turn = True, False, False, [], None
            else:
                asking = False                              # 도구 결과나 대답이 들어왔다
                if found and done and said(m.get("content")):      # 사용자가 이어서 다른 것을 물었다
                    break
        elif d.get("type") == "assistant" and found:
            if m.get("id") != turn:
                turn, texts = m.get("id"), []
            if t := said(m.get("content")):
                texts.append(t)
            asking = any(isinstance(b, dict) and b.get("type") == "tool_use" and b.get("name") == "AskUserQuestion" for b in m.get("content") or ())
            done = m.get("stop_reason") in ("end_turn", "stop_sequence", "max_tokens", "refusal")
    return found, done, "\n".join(texts).strip(), asking


def records():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "projects"


def wait_answer(request, since, tell, stop=lambda: False, limit=1800, nap=2.0, root=None):
    """답이 끝날 때까지 기록을 본다. tell(종류, 글): "answer" 답, "look" 화면을 봐야 함. since: 보낸 시각"""
    root, mine, size, moved, warned = root or records(), None, -1, time.monotonic(), False
    end, quick = time.monotonic() + limit, time.monotonic() + min(limit, 60)
    while time.monotonic() < end and not stop():
        for p in [mine] if mine else root.glob("*/*.jsonl"):
            try:
                st = p.stat()
                if st.st_mtime < since - 2 or getattr(st, "st_birthtime", since) < since - 5 or p == mine and st.st_size == size:      # 새 채팅이므로 기록도 새로 생긴다. 큰 옛 기록은 읽지 않는다
                    continue
                with open(p, encoding="utf-8", errors="replace") as f:
                    found, done, answer, asking = progress(f, request)
            except OSError:
                continue
            if not found:
                continue
            mine, size, moved = p, st.st_size, time.monotonic()
            if done and answer:
                tell("answer", answer)
                return
            if asking and not warned:
                warned = True
                tell("look", "Claude가 먼저 물어보는 것이 있습니다. Claude 창에서 골라 주세요.")
            break
        if not mine and time.monotonic() > quick:
            tell("look", "Claude가 답하고 있습니다. 답은 Claude 창에서 확인해 주세요.")
            return
        if mine and not warned and time.monotonic() - moved > 90:
            warned = True
            tell("look", "Claude가 오래 멈춰 있습니다. 승인을 기다리는지 Claude 창을 확인해 주세요.")
        time.sleep(nap)


# ── Windows ──
def installed():
    """claude:// 주소를 여는 프로그램이 이 PC 에 있는지"""
    size = ctypes.c_ulong(512)
    name = ctypes.create_unicode_buffer(512)
    return ctypes.windll.shlwapi.AssocQueryStringW(0x1000, 4, "claude", None, name, ctypes.byref(size)) == 0 and bool(name.value)      # ASSOCF_IS_PROTOCOL, FRIENDLYAPPNAME


def window():
    """Claude 창 번호. 없으면 0"""
    return next((r[0] for r in pcdo.windows() if r[1].lower() == "claude"), 0)


def focused():
    """커서가 있는 칸의 글. 비밀번호 칸이거나 읽지 못하면 빈 글"""
    import writing
    try:
        _, secret, readonly = writing.box()
        if secret or readonly:
            return ""
        U, e = writing._uia.U, writing._uia.it.GetFocusedElement()
        if p := e.GetCurrentPattern(U.UIA_TextPatternId):
            if t := p.QueryInterface(U.IUIAutomationTextPattern).DocumentRange.GetText(LONGEST * 2):
                return t
        if p := e.GetCurrentPattern(U.UIA_ValuePatternId):
            return p.QueryInterface(U.IUIAutomationValuePattern).CurrentValue or ""
    except Exception:
        writing._uia.it = None
    return ""


def start(ask, folder="", stop=lambda: False, wait=40):
    """열고, 요청이 있으면 보낸다. 돌려주는 것: "opened" 열기만 함, "sent" 보냄, "ready" 적혀 있지만 보내지 않음, "stopped" """
    if not WINDOWS:
        raise ValueError("Windows 에서만 할 수 있습니다.")
    if not installed():
        raise ValueError("이 PC에 Claude 프로그램이 없습니다. claude.ai/download 에서 설치하고 로그인한 뒤 다시 말씀해 주세요.")
    pcdo.let_go()
    pcdo.press((0xE8,))                                     # 아무 일도 하지 않는 키. 뒤에 있던 프로그램도 창을 앞으로 가져올 수 있게 된다
    os.startfile(link(ask, folder))
    end, seen = time.monotonic() + wait, 0
    while time.monotonic() < end:
        if stop():
            return "stopped"
        time.sleep(.4)
        h = window()
        if not h or not pcdo.front(h):
            continue
        if not ask.request:
            return "opened"
        seen = seen + 1 if same(focused(), ask.request) else 0
        if seen >= 2:                                       # 화면이 다 그려져 글이 그대로 있는 것을 두 번 확인했다
            break
    else:
        if not window():
            raise ValueError("Claude 프로그램이 열리지 않았습니다. 한 번 직접 열어 로그인되어 있는지 확인해 주세요.")
        return "ready"
    pcdo.let_go()
    if stop():
        return "stopped"
    for _ in range(2):
        if ctypes.windll.user32.GetForegroundWindow() != h or not same(focused(), ask.request):
            break
        pcdo.press((0x0D,))
        time.sleep(1.5)
    return "ready" if same(focused(), ask.request) else "sent"
