# -*- coding: utf-8 -*-
"""대답을 팝업에 올릴 요점으로 줄인다: 결론 한 줄 + 짧은 항목. 없는 말은 만들지 않고 고르고 자르기만 한다."""
import re

MOST = 6
POINT = re.compile(r"^\s*(?:[-–•·*]|\d{1,2}[.)])\s+")
ASIDE = re.compile(r"(자세한 내용은 |나머지는 )?화면(에서|에) .{0,12}(정리했습니다|확인|복사)")      # 팝업에서는 필요 없는 안내


def cut(s, n):
    s = " ".join(s.split())
    return s if len(s) <= n else s[:n - 1].rstrip(" ,.") + "…"


def sentences(text):
    out = []
    for line in text.splitlines():
        line = POINT.sub("", line).strip()
        out += [s.strip() for s in re.split(r"(?<=[가-힣a-zA-Z)\]\"'][.!?])\s+", line) if re.search(r"\w", s)]
    return out


def from_report(body):
    """정리 결과에서 제목과 그에 딸린 기한·요청만 뽑는다"""
    blocks, out = re.split(r"^■ ?", body, flags=re.M)[1:], []
    for b in blocks:
        name, *rest = [x.strip() for x in b.strip().splitlines()] or [""]
        points = [POINT.sub("", x) for x in rest if POINT.match(x)]
        key = next((x for x in rest if x.startswith("기한:")), None) or next((x for x in rest if x.startswith("요청:")), "")
        if points:
            out.append(f"{name}: " + ", ".join(cut(p, 30) for p in points[:3]) + (f" 외 {len(points) - 3}건" if len(points) > 3 else ""))
        elif name:
            out.append(cut(name, 44) + (f" → {key}" if key else ""))
    if not blocks:
        out = [x.strip() for x in body.splitlines() if re.match(r"\s*(기한|요청|회의):", x)]
    return out


def shape(text, report=""):
    """(결론, 항목들, 줄인 것이 있는지)"""
    rows = [s for s in sentences(text) if not ASIDE.search(s)] or sentences(text) or [text.strip()]
    head, items = rows[0], rows[1:]
    if report:
        items += from_report(report)
    items = [s for s in dict.fromkeys(items) if s != head]
    short = [cut(s, 96) for s in items[:MOST]]
    more = len(head) > 110 or len(items) > MOST or short != [" ".join(s.split()) for s in items[:MOST]]
    if len(items) > MOST:
        short.append(f"그 밖에 {len(items) - MOST}가지가 더 있습니다")
    return cut(head, 110), short, more


def speech(text, most=170):
    """소리로는 결론부터 짧게 말한다. 길면 뒷부분은 팝업에 맡긴다"""
    if len(text) <= most:
        return text
    out, rows = "", sentences(text)
    for s in rows:
        if out and len(out) + len(s) > most:
            break
        out += ("\n" if out else "") + s[:240]
    return out + "\n나머지는 화면에 정리했습니다."
