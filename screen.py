# -*- coding: utf-8 -*-
"""화면에 열려 있는 창의 글을 읽는다 (EP, 웹메일, 새 아웃룩, 문서). 로그인하거나 누르거나 보내지 않는다.

Windows 화면 읽기 기능(UI Automation)으로 지금 보이는 탭의 글만 가져온다."""
import re
import time

MAX = 30000


def targets():
    """앞에 있는 순서대로: [(창 번호, 실행 파일, 제목)]. 자비스 창은 뺀다"""
    import pcinfo
    return [(h, exe, title) for h, exe, title in pcinfo.handles() if not title.startswith(("자비스", "마이크 · "))]


def choose(rows, words=()):
    """이름이 맞는 창을 먼저, 없으면 맨 앞 창"""
    for w in words:
        for r in rows:
            if w and w.replace(" ", "").lower() in (r[2] + r[1]).replace(" ", "").lower():
                return r
    return None if words else (rows[0] if rows else None)


def text_of(handle, wait=4.0):
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()                            # 화면 쪽이 아닌 다른 흐름에서 불러도 되게 한다
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as U
    uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
    root, best, end = uia.ElementFromHandle(handle), "", time.monotonic() + wait
    doc = uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, U.UIA_DocumentControlTypeId)
    while True:                                        # 브라우저는 처음 물으면 그때부터 글을 준비한다
        found, parts = root.FindAll(U.TreeScope_Descendants, doc), []
        for i in range(min(found.Length, 12)):
            try:
                p = found.GetElement(i).GetCurrentPattern(U.UIA_TextPatternId)
                t = p.QueryInterface(U.IUIAutomationTextPattern).DocumentRange.GetText(MAX).strip() if p else ""
            except (comtypes.COMError, ValueError):
                t = ""
            if t and not any(t in x for x in parts):
                parts = [x for x in parts if x not in t] + [t]
        now = "\n".join(parts)
        steady = len(now) > 200 and len(now) <= len(best) * 1.02
        best = max(best, now, key=len)
        if steady or time.monotonic() > end:
            break
        time.sleep(.5)
    if len(best) < 80:                                 # 문서가 없는 프로그램: 보이는 글자를 모은다
        kinds = [uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, k) for k in (U.UIA_TextControlTypeId, U.UIA_ListItemControlTypeId, U.UIA_DataItemControlTypeId, U.UIA_HyperlinkControlTypeId)]
        cond = kinds[0]
        for k in kinds[1:]:
            cond = uia.CreateOrCondition(cond, k)
        cache = uia.CreateCacheRequest()
        cache.AddProperty(U.UIA_NamePropertyId)
        found, out = root.FindAllBuildCache(U.TreeScope_Descendants, cond, cache), []
        for i in range(min(found.Length, 800)):
            t = (found.GetElement(i).CachedName or "").strip()
            if t and t not in out[-40:]:
                out.append(t)
        best = max(best, "\n".join(out), key=len)
    return re.sub(r"\n{3,}", "\n\n", best.replace("\r\n", "\n").replace("\r", "\n").replace("\ufffc", ""))[:MAX]


BROWSERS = ("chrome", "msedge", "whale", "brave", "firefox")


def core_title(title):
    """바뀌는 숫자와 브라우저 이름을 뺀 제목의 중심말"""
    parts = [p.strip() for p in re.split(r"[\d()\[\]|·:]+|\s[-–—]\s", title)]
    parts = [p for p in parts if len(p) >= 2 and not re.search(r"chrome|edge|whale|웨일|firefox|개인|프로필|페이지", p, re.I)]
    return max(parts, key=len, default="")


def address():
    """맨 앞 브라우저의 (제목, 주소). 주소창의 글만 읽는다"""
    r = next((x for x in targets() if x[1].lower() in BROWSERS), None)
    if not r:
        return "", ""
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()                            # 화면 쪽이 아닌 다른 흐름에서 불러도 되게 한다
    comtypes.client.GetModule("UIAutomationCore.dll")
    from comtypes.gen import UIAutomationClient as U
    uia = comtypes.client.CreateObject(U.CUIAutomation, interface=U.IUIAutomation)
    found = uia.ElementFromHandle(r[0]).FindAll(U.TreeScope_Descendants, uia.CreatePropertyCondition(U.UIA_ControlTypePropertyId, U.UIA_EditControlTypeId))
    for i in range(min(found.Length, 20)):
        e = found.GetElement(i)
        if not re.search(r"주소|address|url", e.CurrentName or "", re.I):
            continue
        try:
            p = e.GetCurrentPattern(U.UIA_ValuePatternId)
            v = p.QueryInterface(U.IUIAutomationValuePattern).CurrentValue.strip() if p else ""
        except (comtypes.COMError, ValueError):
            continue
        if re.match(r"https?://\S+$", v):
            return r[2], v
        if re.match(r"[\w\-]+(\.[\w\-]+)+(:\d+)?(/\S*)?$", v):      # 주소창은 https:// 를 숨긴다
            return r[2], "https://" + v
    return r[2], ""


def read(words=()):
    """(창 제목, 글). 읽을 창이 없으면 ('', '')"""
    r = choose(targets(), words)
    return (r[2], text_of(r[0])) if r else ("", "")
