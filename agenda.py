# -*- coding: utf-8 -*-
"""내 일정과 알림. AI 없이 한국어 날짜·시각을 읽어 이 PC의 schedule.json 에 저장한다."""
import datetime as dt
import json
import os
import re
from pathlib import Path

FILE = Path(os.environ.get("JARVIS_OUTPUT") or Path(__file__).resolve().parent) / "schedule.json"
NATIVE = {"열두": 12, "열한": 11, "열": 10, "아홉": 9, "여덟": 8, "일곱": 7, "여섯": 6, "다섯": 5, "네": 4, "세": 3, "두": 2, "한": 1}
SINO = {c: i for i, c in enumerate("영일이삼사오육칠팔구")}
HOUR = r"(\d{1,2}|열두|열한|열|아홉|여덟|일곱|여섯|다섯|네|세|두|한)"
NUM = r"(\d{1,3}|[일이삼사오육칠팔구십]{1,4})"
WEEK = "월화수목금토일"


def number(s):
    if s.isdigit():
        return int(s)
    if s in NATIVE:
        return NATIVE[s]
    tens, _, ones = s.partition("십") if "십" in s else ("", "", s)
    return (SINO.get(tens, 1) * 10 if "십" in s else 0) + SINO.get(ones, 0)


def read(text, now=None):
    """(시각, 시각을 말했는지, 나머지 글). 날짜나 시각이 없으면 (None, False, 글)"""
    now = now or dt.datetime.now()
    rest, day, at = " " + text + " ", None, None

    def take(pattern):
        nonlocal rest
        m = re.search(pattern, rest)
        if m:
            rest = rest[:m.start()] + " " + rest[m.end():]
        return m
    if m := take(rf"(?:(\d{{1,2}}|{HOUR[1:-1]})\s*시간)?\s*(반|{NUM}\s*분)?\s*(?:있다가|뒤|후|이따)(?:에)?(?=\s)"):
        if m[1] or m[2]:
            minutes = (number(m[1]) * 60 if m[1] else 0) + (30 if m[2] == "반" else number(m[3]) if m[3] else 0)
            return now + dt.timedelta(minutes=minutes), True, " ".join(rest.split())
        rest = " " + text + " "
    if m := take(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일(?:에|날|까지|부터)?"):
        try:
            day = dt.date(now.year, int(m[1]), int(m[2]))
            if day < now.date():
                day = day.replace(year=now.year + 1)
        except ValueError:
            return None, False, text
    elif m := take(r"(오늘|내일모레|내일|모레|글피)(?:은|에|까지|부터)?(?=\s)"):
        day = now.date() + dt.timedelta(days={"오늘": 0, "내일": 1, "모레": 2, "내일모레": 2, "글피": 3}[m[1]])
    elif m := take(r"(이번\s*주|다음\s*주|담주)?\s*([월화수목금토일])요일(?:에|까지|부터)?"):
        monday = now.date() - dt.timedelta(days=now.weekday())
        day = monday + dt.timedelta(days=WEEK.index(m[2]) + (7 if m[1] and m[1][0] in "다담" else 0))
        if not m[1] and day < now.date():
            day += dt.timedelta(days=7)
    elif m := take(r"(?<!\d)(\d{1,2})일(?:에|날|까지)?(?=\s)"):
        first = now.date().replace(day=1)
        for _ in range(3):                                  # 지난 날짜면 다음 달로 본다
            try:
                day = first.replace(day=int(m[1]))
                if day >= now.date():
                    break
            except ValueError:
                pass
            first = (first + dt.timedelta(days=32)).replace(day=1)
    if m := take(rf"(오전|오후|아침|점심|저녁|밤|새벽)?\s*{HOUR}\s*시(?!간)\s*(?:(반)|{NUM}\s*분)?(?:에|까지|부터)?(?=\s)"):
        h = number(m[2])
        minute = 30 if m[3] else number(m[4]) if m[4] else 0
        if h > 24 or minute > 59:
            return None, False, text
        if m[1] in ("오후", "저녁", "밤", "점심") and h < 12 and not (m[1] == "점심" and h == 11):
            h += 12
        elif not m[1] and 1 <= h <= 6:                      # 업무 시간으로 본다
            h += 12
        elif m[1] in ("오전", "새벽", "아침") and h == 12:
            h = 0
        at = dt.time(h % 24, minute)
    if not day and not at:
        return None, False, text
    when = dt.datetime.combine(day or now.date(), at or dt.time(0))
    if at and not day and when <= now:
        when += dt.timedelta(days=1)
    return when, bool(at), " ".join(rest.split())


def say_time(when, timed=True, now=None):
    d = (when.date() - (now or dt.datetime.now()).date()).days
    name = {0: "오늘", 1: "내일", 2: "모레"}.get(d, f"{when.month}월 {when.day}일 {WEEK[when.weekday()]}요일")
    if not timed:
        return name
    return f"{name} {'오전' if when.hour < 12 else '오후'} {when.hour % 12 or 12}시" + (f" {when.minute}분" if when.minute else "")


def load():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def save(rows):
    keep = (dt.datetime.now() - dt.timedelta(days=60)).isoformat()
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(sorted((r for r in rows if r["when"] > keep), key=lambda r: r["when"]), ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(FILE)


def add(text, alarm=False, now=None):
    """일정이나 알림을 저장하고, 알아들은 내용을 그대로 말해 준다"""
    when, timed, rest = read(text, now)
    title = re.sub(r"(?:일정|스케줄)(?:을|를|에|으로)?\s*(?:추가|등록|넣어|잡아|기록|저장)|알려|알람|깨워|말해|(?:맞춰|울려)", " ", rest)
    title = " ".join(re.sub(r"(?<!\S)(?:해|하라고|라고|으로|을|를|좀|줘|주세요|해줘|해주세요)(?!\S)", " ", title).split()).strip(" .,")
    if not when or (alarm and not timed):
        return "언제인지 알아듣지 못했습니다. '일정 추가해 줘 내일 오후 2시 회의'처럼 말씀해 주세요."
    if when < (now or dt.datetime.now()) - dt.timedelta(minutes=1) and timed:
        return f"{say_time(when, timed, now)}는 이미 지났습니다."
    if not title and not alarm:
        return "무슨 일정인지 함께 말씀해 주세요."
    title = title or "알림"
    remind = when if alarm else when - dt.timedelta(minutes=10) if timed else None
    rows = load()
    rows.append({"id": dt.datetime.now().strftime("%y%m%d%H%M%S%f"), "when": when.isoformat(timespec="seconds"), "timed": timed, "title": title,
                 "remind": remind.isoformat(timespec="seconds") if remind else "", "alarm": alarm})
    save(rows)
    if alarm:
        return f"{say_time(when, True, now)}에 알려 드리겠습니다. {title if title != '알림' else ''}".strip()
    return f"{say_time(when, timed, now)}, {title} 일정을 넣었습니다." + (" 10분 전에 알려 드리겠습니다." if timed else "")


def put(when, timed, title):
    """정리 결과에서 뽑은 일정을 넣는다"""
    rows = load()
    remind = (when - dt.timedelta(minutes=10)).isoformat(timespec="seconds") if timed else ""
    rows.append({"id": dt.datetime.now().strftime("%y%m%d%H%M%S%f"), "when": when.isoformat(timespec="seconds"), "timed": timed, "title": title, "remind": remind, "alarm": False})
    save(rows)


def cancel_last():
    rows = load()
    if not rows:
        return "지울 일정이 없습니다."
    last = max(rows, key=lambda r: r["id"])
    save([r for r in rows if r is not last])
    return f"{say_time(dt.datetime.fromisoformat(last['when']), last['timed'])}, {last['title']}, 지웠습니다."


def due(now=None):
    """지금 알릴 것. 한 번 알린 것은 다시 알리지 않고, 꺼져 있던 동안 한 시간 넘게 지난 것은 넘긴다"""
    now = now or dt.datetime.now()
    rows, out = load(), []
    for r in rows:
        if r["remind"] and r["remind"] <= now.isoformat():
            if dt.datetime.fromisoformat(r["remind"]) > now - dt.timedelta(hours=1):
                out.append(r)
            r["remind"] = ""
            r["told"] = True
    if any(r.get("told") for r in rows):
        for r in rows:
            r.pop("told", None)
        save(rows)
    return out


def span(text, now=None):
    """일정을 물을 때의 기간: (시작, 끝, 부르는 이름)"""
    now = now or dt.datetime.now()
    t, day = text.replace(" ", ""), dt.datetime.combine(now.date(), dt.time(0))
    monday = day - dt.timedelta(days=day.weekday())
    if "다음주" in t:
        return monday + dt.timedelta(days=7), monday + dt.timedelta(days=14), "다음 주"
    if "이번주" in t or "일주일" in t:
        return day, monday + dt.timedelta(days=7), "이번 주"
    when, _, _ = read(re.sub(r"일정|스케줄", " ", text), now)
    d = dt.datetime.combine(when.date(), dt.time(0)) if when else day
    return d, d + dt.timedelta(days=1), say_time(d, False, now)
