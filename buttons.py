# -*- coding: utf-8 -*-
"""맨 앞 창의 버튼을 이름으로 누른다: "확인 버튼 눌러 줘". AI 를 쓰지 않고, 마우스도 움직이지 않는다.

Windows 화면 읽기 기능(UI Automation)이 알려 주는 이름이 하나로 정해질 때만 누른다. 보내기, 삭제, 결제처럼
되돌리기 어려운 버튼과 그런 것을 묻는 창의 '확인'은 사용자가 화면에서 승인한 뒤에 누른다."""
import collections
import os
import re
import time

from wake import similar

Item = collections.namedtuple("Item", "name kind key")      # key: 같은 창에서 다시 찾을 때 쓰는 번호
RISKY = re.compile(r"삭제|제거|지우|지움|비우|초기화|포맷|보내|발송|전송|전달|답장|회신|제출|상신|결재|승인|반려|기안|결제|구매|구입|주문|송금|이체|입금|출금|충전|환불|예약|신청|게시|등록|공유|업로드|설치|동의|수락|서명|탈퇴|해지|로그아웃|종료|다시시작|재시작|덮어|바꾸기|저장안|저장하지|버리|되돌릴수없|영구"
                   r"|delete|remove|erase|clear|reset|format|discard|dontsave|send|submit|reply|forward|approve|reject|pay|buy|purchase|order|checkout|transfer|subscribe|post|publish|share|upload|install|agree|accept|sign|replace|overwrite|restart|shutdown|permanent|merge|deploy|commit|push")
YES = re.compile(r"확인|예|네|계속|계속하기|완료|적용|실행|허용|시작|마침|ok|yes|continue|apply|finish|done|run|allow|confirm|proceed|start")
NO = re.compile(r"아니요|아니오|저장안함|no|dontsave")
ALIAS = [{"확인", "ok", "오케이"}, {"취소", "cancel", "캔슬"}, {"다음", "next", "넥스트"}, {"이전", "back", "previous"}, {"저장", "save", "세이브"}, {"닫기", "close"}, {"예", "네", "yes"}, {"아니요", "아니오", "no"},
         {"적용", "apply"}, {"검색", "찾기", "search"}, {"새로고침", "refresh", "reload"}, {"열기", "open"}, {"설정", "settings"}, {"로그인", "login", "signin"}, {"복사", "copy"}, {"뒤로", "back"}, {"완료", "마침", "done", "finish"},
         {"삭제", "delete"}, {"보내기", "send"}, {"전송", "send"}, {"제출", "submit"}, {"더보기", "more", "showmore"}]


def plain(name):
    """'저장(&S)…' 을 '저장' 으로"""
    name = re.sub(r"\(&?\w\)", "", name or "").replace("&", "")
    return re.sub(r"[\W_]+", "", name).lower()


def choose(name, items, kind=""):
    """말한 이름의 버튼: (Item, 짐작인지). 없거나 여럿이면 ValueError"""
    want = plain(name)
    rows = [x for x in items if plain(x.name)]
    rows = [x for x in rows if x.kind == kind] or rows if kind else rows
    same = {want}.union(*(a for a in ALIAS if want in a))
    found = [x for x in rows if plain(x.name) == want] or [x for x in rows if plain(x.name) in same]
    if not found and len(want) >= 2:
        found = [x for x in rows if want in plain(x.name) and len(plain(x.name)) <= len(want) + 12]
    if len(found) == 1:
        return found[0], False
    if found:
        names = list(dict.fromkeys(x.name.strip()[:20] for x in found))
        raise ValueError(f"'{name}' 버튼이 {len(found)}개라 누르지 않았습니다." + (f" {', '.join(names[:4])} 가운데 이름을 끝까지 말씀해 주세요." if len(names) > 1 else " 마우스로 골라 주세요."))
    near = sorted(((similar(want, plain(x.name)), x) for x in rows if re.search("[가-힣]", x.name) and abs(len(plain(x.name)) - len(want)) <= 1), key=lambda r: -r[0])
    if near and near[0][0] >= .8 and (len(near) < 2 or near[1][0] < near[0][0] - .05):
        return near[0][1], True
    raise ValueError(f"맨 앞 창에서 '{name}' 버튼을 찾지 못했습니다. 누를 창을 앞에 두고 버튼에 적힌 이름대로 말씀해 주세요.")


def reason(spoken, item, guess, text):
    """승인을 먼저 받아야 하면 그 까닭, 아니면 빈 글. text: 그 창의 제목과 글"""
    name, flat = plain(item.name), plain(text)
    if RISKY.search(name) or RISKY.search(plain(spoken)):
        return "되돌리기 어려울 수 있는 버튼입니다."
    if guess:
        return f"'{spoken}'와 비슷한 버튼을 찾았습니다. 맞는지 확인해 주세요."
    if YES.fullmatch(name) and RISKY.search(flat) or NO.fullmatch(name) and re.search("저장|save", flat):
        return "이 창에 보내기, 삭제, 설치처럼 확인이 필요한 글이 있습니다."
    return ""


# ── Windows ──
def front_window():
    """자비스를 뺀 맨 앞 창: (창 번호, 제목). 저장할지 묻는 것 같은 작은 창이 떠 있으면 그 창"""
    import ctypes
    from ctypes import wintypes as w
    import pcdo
    u = ctypes.WinDLL("user32")
    u.GetForegroundWindow.restype = u.GetLastActivePopup.restype = w.HWND
    u.GetLastActivePopup.argtypes = u.IsWindowVisible.argtypes = [w.HWND]
    u.GetWindowThreadProcessId.argtypes = [w.HWND, ctypes.POINTER(w.DWORD)]
    u.GetWindowTextW.argtypes = u.GetClassNameW.argtypes = [w.HWND, w.LPWSTR, ctypes.c_int]

    def about(h):
        pid, name, kind = w.DWORD(), ctypes.create_unicode_buffer(300), ctypes.create_unicode_buffer(100)
        u.GetWindowThreadProcessId(h, ctypes.byref(pid))
        u.GetWindowTextW(h, name, 300)
        u.GetClassNameW(h, kind, 100)
        return pid.value, name.value, kind.value
    for h in [u.GetForegroundWindow(), *(x[0] for x in pcdo.windows())]:
        if not h:
            continue
        h = u.GetLastActivePopup(h) or h
        pid, title, kind = about(h)
        if pid != os.getpid() and u.IsWindowVisible(h) and not title.startswith(("자비스", "마이크 · ")) and kind not in ("Shell_TrayWnd", "Progman", "WorkerW"):      # 자비스의 승인 버튼을 말로 누르지 못하게 한다
            return h, title
    raise ValueError("열려 있는 창이 없습니다.")


def scan(handle):
    """(버튼 목록, 창의 글, {key: 요소}, U)"""
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as U
    uia = comtypes.client.CreateObject(U.CUIAutomation8, interface=U.IUIAutomation2)
    uia.ConnectionTimeout = uia.TransactionTimeout = 4000      # 멎은 프로그램 때문에 함께 멎지 않는다
    kinds = {U.UIA_ButtonControlTypeId: "버튼", U.UIA_SplitButtonControlTypeId: "버튼", U.UIA_HyperlinkControlTypeId: "링크", U.UIA_MenuItemControlTypeId: "메뉴", U.UIA_TabItemControlTypeId: "탭",
             U.UIA_CheckBoxControlTypeId: "체크", U.UIA_RadioButtonControlTypeId: "체크", U.UIA_TextControlTypeId: ""}
    cond = None
    for k in kinds:
        one = uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, k)
        cond = uia.CreateOrCondition(cond, one) if cond else one
    cache = uia.CreateCacheRequest()
    for p in (U.UIA_NamePropertyId, U.UIA_ControlTypePropertyId, U.UIA_IsEnabledPropertyId, U.UIA_IsOffscreenPropertyId, U.UIA_AutomationIdPropertyId):
        cache.AddProperty(p)
    found = uia.ElementFromHandle(handle).FindAllBuildCache(U.TreeScope_Descendants, cond, cache)
    items, text, parts = [], [], {}
    for i in range(min(found.Length, 4000)):
        e = found.GetElement(i)
        name, kind = (e.CachedName or "").strip(), kinds.get(e.CachedControlType, "")
        if not name or e.CachedIsOffscreen:
            continue
        if not kind:
            text.append(name)
        elif e.CachedIsEnabled and e.CachedAutomationId not in ("Close", "Minimize", "Maximize", "Restore", "Minimize-Restore", "Maximize-Restore"):      # 창 제목 줄의 단추는 "창 닫아 줘"로 한다
            items.append(Item(name, kind, i))
            parts[i] = e
    return items, " ".join(text)[:20000], parts, U


def look(name, kind=""):
    """무엇을 누를지 정한다: (창 번호, 창 제목, Item, 승인이 필요한 까닭)"""
    h, title = front_window()
    for turn in range(3):                              # 브라우저는 처음 물으면 그때부터 버튼 이름을 준비한다
        items, text, _, _ = scan(h)
        try:
            item, guess = choose(name, items, kind)
            break
        except ValueError:
            if turn == 2 or any(plain(name) in plain(x.name) for x in items):
                raise
            time.sleep(.6)
    return h, title, item, reason(name, item, guess, title + " " + text)


def press(handle, item):
    """정해 둔 창에서 이름이 똑같은 버튼 하나를 다시 찾아 누른다"""
    items, _, parts, U = scan(handle)
    same = [x for x in items if x.name == item.name and x.kind == item.kind]
    if len(same) != 1:
        raise ValueError("그사이 화면이 바뀌어 누르지 않았습니다. 다시 말씀해 주세요.")
    import comtypes
    e = parts[same[0].key]
    ways = [(U.UIA_TogglePatternId, U.IUIAutomationTogglePattern, "Toggle"), (U.UIA_SelectionItemPatternId, U.IUIAutomationSelectionItemPattern, "Select"), (U.UIA_InvokePatternId, U.IUIAutomationInvokePattern, "Invoke"),
            (U.UIA_ExpandCollapsePatternId, U.IUIAutomationExpandCollapsePattern, "Expand"), (U.UIA_LegacyIAccessiblePatternId, U.IUIAutomationLegacyIAccessiblePattern, "DoDefaultAction")]
    if item.kind not in ("체크", "탭"):
        ways = ways[2:] + ways[:2]
    for number, shape, act in ways:
        p = e.GetCurrentPattern(number)
        if not p:
            continue
        try:
            getattr(p.QueryInterface(shape), act)()
        except comtypes.COMError as x:
            if x.hresult & 0xFFFFFFFF == 0x80131505:   # 누른 뒤 새 창이 떠서 대답이 늦은 것. 두 번 누르지 않는다
                return
            raise ValueError("버튼을 누르지 못했습니다. 관리자 권한으로 켠 프로그램의 버튼은 누를 수 없습니다.") from x
        return
    raise ValueError("이 버튼은 말로 누를 수 없습니다.")
