# -*- coding: utf-8 -*-
"""AI 없이 글에서 기한, 요청, 회의 문장을 골라 준다. 문장을 새로 지어내지 않고 원문에서만 뽑는다."""
import re

DATE = re.compile(r"\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}\s*/\s*\d{1,2}(?!\d|\s*/)|\d{4}[.\-/]\s?\d{1,2}[.\-/]\s?\d{1,2}|(?:오늘|내일|모레|금일|명일|금주|차주|이번\s*주|다음\s*주|[월화수목금]요일)|\d{1,2}\s*:\s*\d{2}|\d{1,2}\s*시")
DUE = re.compile(r"까지|기한|마감|이내|전까지|due|deadline|by\s", re.I)
ASK = re.compile(r"요청|부탁|바랍니다|바라며|해\s?주시|주세요|회신|제출|송부|검토|확인\s*(?:후|부탁|바)|승인|결재|작성|please|required|request", re.I)
MEET = re.compile(r"회의|미팅|교육|방문|출장|세미나|간담회|meeting", re.I)
QUOTE = re.compile(r"^\s*(?:-{2,}\s*(?:Original|원본)|From:\s|보낸\s*사람\s*:|발신\s*:|_{10,})", re.I)
NOISE = re.compile(r"본\s*메일은|무단|수신\s*거부|confidential|unsubscribe|copyright|개인정보\s*처리|안녕하십니까|안녕하세요|감사합니다\.?$|수고하|^\W*$", re.I)


def fresh(body):
    """앞서 주고받은 인용 부분을 뺀 이번 글"""
    out = []
    for line in body.replace("\r", "\n").replace("\xa0", " ").split("\n"):
        if QUOTE.match(line) and any(x.strip() for x in out):
            break
        out.append(line)
    return "\n".join(out)


def sentences(text):
    out = []
    for line in text.split("\n"):
        for s in re.split(r"(?<=[다요오음함]\.)\s+|(?<=[?!])\s+|(?<=[a-z]\.)\s+(?=[A-Z])", line):
            s = " ".join(s.split()).strip(" -·•*>")
            if 6 <= len(s) <= 260 and not NOISE.search(s) and s not in out:
                out.append(s)
    return out


def pick(text, each=4):
    """{기한, 요청, 회의, 앞부분}. 한 문장은 한 곳에만 넣는다"""
    got = {"기한": [], "요청": [], "회의": []}
    rows = sentences(fresh(text))
    for s in rows:
        kind = "기한" if DUE.search(s) and DATE.search(s) else "요청" if ASK.search(s) else "회의" if MEET.search(s) and DATE.search(s) else ""
        if kind and len(got[kind]) < each:
            got[kind].append(s)
    got["앞부분"] = [] if any(got.values()) else rows[:3]
    return got


def lines(got, indent="   "):
    return [f"{indent}{k}: {s}" for k, v in got.items() for s in v]
