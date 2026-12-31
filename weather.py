# -*- coding: utf-8 -*-
"""날씨. AI 없이 Open-Meteo(https://open-meteo.com, 무료, 열쇠 없음)에서 받는다.

python weather.py "광양 내일 날씨 알려 줘"
내보내는 것은 물어본 지역의 이름과 좌표뿐이다. 늘 볼 지역은 settings.json 의 city 에만 둔다(공개 저장소에 적지 않는다)."""
import datetime as dt
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
CITY = {
    "서울": (37.57, 126.98), "부산": (35.18, 129.08), "대구": (35.87, 128.60), "인천": (37.46, 126.71), "광주": (35.16, 126.85), "대전": (36.35, 127.38), "울산": (35.54, 129.31), "세종": (36.48, 127.29), "제주": (33.50, 126.53), "서귀포": (33.25, 126.56),
    "수원": (37.26, 127.03), "성남": (37.42, 127.13), "용인": (37.24, 127.18), "고양": (37.66, 126.83), "부천": (37.50, 126.77), "안산": (37.32, 126.83), "안양": (37.39, 126.95), "평택": (36.99, 127.11), "화성": (37.20, 126.83), "파주": (37.76, 126.78), "김포": (37.62, 126.72), "의정부": (37.74, 127.03), "이천": (37.27, 127.44), "여주": (37.30, 127.64), "안성": (37.01, 127.28),
    "춘천": (37.88, 127.73), "원주": (37.34, 127.92), "강릉": (37.75, 128.88), "동해": (37.52, 129.11), "속초": (38.21, 128.59), "삼척": (37.45, 129.17), "태백": (37.16, 128.99),
    "청주": (36.64, 127.49), "충주": (36.99, 127.93), "제천": (37.13, 128.19), "천안": (36.81, 127.15), "아산": (36.79, 127.00), "당진": (36.89, 126.63), "서산": (36.78, 126.45), "보령": (36.33, 126.61), "공주": (36.45, 127.12), "논산": (36.19, 127.10),
    "전주": (35.82, 127.15), "군산": (35.97, 126.74), "익산": (35.95, 126.96), "정읍": (35.57, 126.86), "남원": (35.42, 127.39), "목포": (34.81, 126.39), "여수": (34.76, 127.66), "순천": (34.95, 127.49), "광양": (34.94, 127.70), "나주": (35.02, 126.71),
    "포항": (36.02, 129.36), "경주": (35.86, 129.22), "구미": (36.12, 128.34), "안동": (36.57, 128.73), "김천": (36.14, 128.11), "경산": (35.82, 128.74), "영천": (35.97, 128.94), "영주": (36.81, 128.62), "상주": (36.41, 128.16), "문경": (36.59, 128.19),
    "창원": (35.23, 128.68), "마산": (35.21, 128.57), "진해": (35.15, 128.66), "진주": (35.18, 128.11), "김해": (35.23, 128.89), "양산": (35.34, 129.04), "거제": (34.88, 128.62), "통영": (34.85, 128.43), "사천": (35.00, 128.06), "밀양": (35.50, 128.75), "하동": (35.07, 127.75), "남해": (34.84, 127.89), "울릉도": (37.48, 130.90), "독도": (37.24, 131.87),
}
PROVINCE = r"(?:서울특별시|경기도|강원도|강원특별자치도|충청북도|충청남도|충북|충남|전라북도|전북특별자치도|전라남도|전북|전남|경상북도|경상남도|경북|경남|제주특별자치도)"
HERE = {"", "여기", "우리동네", "동네", "우리지역", "이지역", "이근처", "근처", "밖", "바깥", "우리집", "집", "회사"}
WEEK = "월화수목금토일"
PARTS = {"새벽": (0, 6), "아침": (6, 10), "오전": (6, 12), "낮": (11, 16), "점심": (11, 14), "오후": (12, 18), "저녁": (17, 21), "밤": (19, 24)}
DAY = rf"(?:오늘|내일모레|내일|모레|글피|이번주말|다음주말|주말|주간|일주일|이번주|다음주|담주|(?:이번주|다음주|담주)?[{WEEK}]요일)"
PART = "(?:" + "|".join(PARTS) + ")"
P = r"(?:은|는|이|가|의|에|에는|에서|도|을|를|쪽|지역)?"
END = r"(?:줘|줘요|주세요|줄래|줄래요|봐|봐줘|라|요|지|나|니|나요|까|까요)?"
TELL = r"(?:좀)?(?:알려|보여|읽어|말해|얘기해|확인해?|찾아|체크해?|어때|어떨까|어떤지알려|어떤지|어떠니|어떻게돼|뭐야|궁금해|예보)?"
SAY = [  # (무엇을 묻는지, 모양, 모르는 지역 이름도 받을지)
    ("날씨", r"(?:날씨|일기예보|기상예보|날씨예보|날씨정보)" + P + TELL + END, True),
    ("날씨", r"(?:기온|바깥온도)" + P + r"(?:지금)?" + TELL + r"(?:몇도야|몇도)?" + END, False),
    ("날씨", r"(?:지금)?몇도(?:야|예요|인가|나돼|쯤돼)?" + END, False),
    ("날씨", r"(?:많이|좀)?(?:추워|더워|춥|덥|추울|더울|추운지알려|더운지알려)" + END, False),
    ("비", r"(?:비|눈)" + P + r"(?:많이|좀|또)?(?:와|오|올|온대|온다|오는지|올지|내려|내리|내릴|오는지알려|올지알려|올것같아|올거같아|올까|소식있어|소식알려|소식)" + END, False),
    ("비", r"우산" + P + r"(?:필요해|필요할까|필요하|챙겨|챙길까|챙겨야해|챙겨야돼|챙겨야하|챙겨야되|가져가야해|가져가야돼|가져가야하|있어야돼|있어야해)" + END, False),
]
KNOWN = PROVINCE + "?(?:" + "|".join(sorted(CITY, key=len, reverse=True)) + ")(?:특별자치시|광역시|특별시|시|군|도)?"


def shapes(where, before):
    """before: 날과 지역 사이에 올 수 있는 토. '의정부', '도쿄'의 첫 글자를 토로 보지 않으려고 아는 지역부터 견준다"""
    return [(kind, re.compile(rf"(?:지금|현재)?(?P<a>{DAY})?{before}(?P<p>{PART})?{before}(?P<where>{where})??{P}(?P<b>{DAY})?{P}(?P<q>{PART})?{P}(?:지금|현재)?{P}{shape}"), free) for kind, shape, free in SAY]


SHAPES = shapes(KNOWN, P) + shapes("[가-힣]{1,12}?", "(?:은(?!평)|는|에는|에)?")
CODES = {0: "맑음", 1: "대체로 맑음", 2: "구름 조금", 3: "흐림", 45: "안개", 48: "안개", 51: "약한 이슬비", 53: "이슬비", 55: "이슬비", 56: "어는 비", 57: "어는 비", 61: "약한 비", 63: "비", 65: "강한 비", 66: "어는 비", 67: "어는 비",
         71: "약한 눈", 73: "눈", 75: "많은 눈", 77: "싸락눈", 80: "소나기", 81: "소나기", 82: "강한 소나기", 85: "눈", 86: "많은 눈", 95: "천둥번개", 96: "우박과 천둥번개", 99: "우박과 천둥번개"}
SNOW = {71, 73, 75, 77, 85, 86}


def city(name):
    """표에 있는 지역 이름. 없으면 빈 글"""
    n = re.sub(r"^" + PROVINCE, "", re.sub(r"\s", "", name))
    if name.replace(" ", "").startswith("경기도광주"):
        return ""                                           # 광주광역시와 다른 곳
    n = re.sub(r"(?:특별자치시|광역시|특별시)$", "", n)
    return next((x for x in (n, n[:-1] if n[-1:] in "시군도" else "") if x in CITY), "")


def parse(text):
    """날씨를 묻는 말이면 (무엇, 지역, 날, 때). 아니면 None. text 는 군말과 띄어쓰기를 뺀 글"""
    if not re.search(r"날씨|예보|기온|온도|몇도|추[워울운]|더[워울운]|춥|덥|비|눈|우산", text) or len(text) > 30:
        return None
    for kind, shape, free in SHAPES:
        if m := shape.fullmatch(text):
            where = m["where"] or ""
            where = "" if where in HERE | {"지금", "현재"} else where
            if where and (len(where) < 2 or not (free or city(where))):
                continue
            return kind, city(where) or where, m["a"] or m["b"] or "", m["p"] or m["q"] or ""
    return None


def canon(text):
    """여러 말투를 하나로: '광양 내일 오후 비 소식 알려 줘'"""
    w = parse(text)
    return w and " ".join(x for x in (w[1], w[2], w[3], "비 소식" if w[0] == "비" else "날씨", "알려 줘") if x)


def home(text):
    """'우리 지역은 광양이야'에서 지역 이름. 아니면 빈 글"""
    t = re.sub(r"[^\w]", "", text)
    m = re.fullmatch(r"(?:내|우리|나의|날씨|기본|날씨기본)*(?:지역|동네|위치|도시)(?:은|는|을|를)([가-힣]{2,12}?)(?:이야|야|이에요|예요|입니다|(?:으로|로)?(?:기억|저장|설정|등록|바꿔|변경|해)(?:해)?(?:줘|주세요|둬)?)", t) \
        or re.fullmatch(r"(?:기본)?날씨(?:는|은)?([가-힣]{2,12}?)(?:을|를)?(?:으로|로|기준으로|위주로)(?:기억|저장|설정|등록|바꿔|변경|해|알려)(?:해)?(?:줘|주세요|둬)?", t)
    return (city(m[1]) or m[1]) if m and m[1] not in HERE | {"어디", "무엇", "뭐"} else ""


def days(word, today):
    """말한 날의 (이름, 날짜들)"""
    one = lambda n, name: (name, [today + dt.timedelta(n)])
    if word in ("", "오늘"):
        return one(0, "오늘")
    if word in ("내일", "모레", "내일모레", "글피"):
        return one({"내일": 1, "글피": 3}.get(word, 2), word.replace("내일모레", "모레"))
    monday = today - dt.timedelta(today.weekday())
    nxt = 7 if word.startswith(("다음주", "담주")) else 0
    if word.endswith("요일"):
        d = monday + dt.timedelta(WEEK.index(word[-3]) + nxt)
        if d < today and not word.startswith("이번주"):
            d += dt.timedelta(7)
        return ("다음 주 " if nxt else "") + word[-3:], [d]
    if "주말" in word:
        return "다음 주말" if nxt else "이번 주말", [d for d in (monday + dt.timedelta(n + nxt) for n in (5, 6)) if d >= today]
    if nxt:
        return "다음 주", [monday + dt.timedelta(7 + n) for n in range(7)]
    return "일주일", [today + dt.timedelta(n) for n in range(7)]


def get(url, **q):
    import urllib.parse
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url + "?" + urllib.parse.urlencode(q), headers={"User-Agent": "Mozilla/5.0"}), timeout=6) as r:
        return json.load(r)


def find(name):
    """지역의 (이름, 위도, 경도). 표에 없으면 이름으로 찾는다"""
    if known := city(name):
        return known, *CITY[known]
    short = re.sub(r"^" + PROVINCE, "", name)
    tries = [short, *(short[len(c):] for c in CITY if short.startswith(c) and len(short) - len(c) >= 2), *([short + "시", short + "군"] if len(short) <= 3 else [])]
    for n in dict.fromkeys(tries):
        rows = get("https://geocoding-api.open-meteo.com/v1/search", count=10, language="ko", name=n).get("results") or []
        if rows:
            r = max(rows, key=lambda r: (r.get("population") or 0, r.get("country_code") == "KR"))
            return name, r["latitude"], r["longitude"]
    return None


def deg(x):
    n = round(x)
    return f"영하 {-n}도" if n < 0 else f"{n}도"


def topic(word):
    """은/는"""
    return word + ("은" if "가" <= word[-1] <= "힣" and (ord(word[-1]) - 0xAC00) % 28 else "는")


def tell(kind, place, word, part, data, now=None):
    """받은 예보를 (말할 글, 화면에 적을 글)로"""
    now = now or dt.datetime.fromisoformat(data["current"]["time"])
    label, want = days(word, now.date())
    d, h = data["daily"], data["hourly"]
    at = {day: i for i, day in enumerate(d["time"])}
    rows = [(day, at[day.isoformat()]) for day in want if day.isoformat() in at and d["temperature_2m_max"][at[day.isoformat()]] is not None]
    if not rows:
        return "2주보다 먼 날씨는 아직 예보가 없습니다.", ""
    sky = lambda c: CODES.get(c, "예보 없음")
    line = lambda day, i: f"{day.month}/{day.day}({WEEK[day.weekday()]}) {sky(d['weather_code'][i])}, {deg(d['temperature_2m_min'][i])} ~ {deg(d['temperature_2m_max'][i])}, 비·눈 {d['precipitation_probability_max'][i] or 0}%"
    wet = lambda i: (d["precipitation_probability_max"][i] or 0) >= 50
    fall = lambda codes: "눈" if SNOW & set(codes) else "비"
    if len(rows) > 1:
        bad = [(day, i) for day, i in rows if wet(i)]
        names = [f"{WEEK[day.weekday()]}요일" for day, _ in bad]
        low, high = min(d["temperature_2m_min"][i] for _, i in rows), max(d["temperature_2m_max"][i] for _, i in rows)
        what = fall([d["weather_code"][i] for _, i in bad])
        first = f"{label} {topic(place)} " + (f"{', '.join(names)}에 {what} 소식이 있습니다." if bad else "비나 눈 소식이 없습니다.")
        return first + f" 기온은 {deg(low)}에서 {deg(high)} 사이입니다.", "\n".join(line(*r) for r in rows)
    day, i = rows[0]
    start, end = PARTS.get(part, (0, 24))
    hours = [(dt.datetime.fromisoformat(t), k) for k, t in enumerate(h["time"]) if t.startswith(day.isoformat())]
    hours = [(t, k) for t, k in hours if start <= t.hour < end and (day != now.date() or t.hour >= now.hour) and h["temperature_2m"][k] is not None]
    if part and not hours:
        return f"{label} {part}은 이미 지났습니다. 내일 날씨를 물어봐 주세요." if day == now.date() else "그 시간의 예보가 없습니다.", ""
    chance = lambda k: h["precipitation_probability"][k] or 0
    most = max((chance(k) for _, k in hours), default=0)
    first_wet = next(((t, k) for t, k in hours if chance(k) >= 50), None)
    what = fall([h["weather_code"][k] for _, k in hours if chance(k) >= 50])
    light = [k for _, k in hours if h["weather_code"][k] >= 51]
    clock = lambda n: ("밤 12시" if n == 0 else "낮 12시" if n == 12 else f"오전 {n}시" if n < 12 else f"오후 {n - 12}시")
    raining = day == now.date() and not part and data["current"]["weather_code"] >= 51
    if raining:
        what = fall([data["current"]["weather_code"]])
        rain = f"지금 {what}{'가' if what == '비' else '이'} 오고 있으니 우산을 챙기세요."
    elif first_wet:
        rain = f"{clock(first_wet[0].hour)}쯤부터 {what} 소식이 있으니 우산을 챙기세요."
    elif light:                                             # 확률은 낮은데 약한 비나 눈이 그려진 예보
        what = fall([h["weather_code"][k] for k in light])
        rain = f"확률은 낮지만 {what}{'가' if what == '비' else '이'} 조금 올 수 있습니다."
    else:
        rain = f"{'앞으로 ' if day == now.date() and not part else ''}비나 눈 올 확률은 {most}%입니다."
    if part:
        temps, codes = [h["temperature_2m"][k] for _, k in hours], [h["weather_code"][k] for _, k in hours]
        when, low, high, code = f"{label} {part}", min(temps), max(temps), max(codes, key=codes.count)
    else:
        when, low, high, code = label, d["temperature_2m_min"][i], d["temperature_2m_max"][i], d["weather_code"][i]
        if first_wet is None and not raining and code >= 51 and hours:       # 이미 그친 비를 하루의 날씨로 말하지 않는다
            codes = [h["weather_code"][k] for _, k in hours]
            code = max(codes, key=codes.count)
    c = data["current"]
    head = f"{when} {topic(place)} {sky(code)}, {deg(low)}에서 {deg(high)}입니다."
    cur = f" 지금은 {deg(c['temperature_2m'])}, 체감 {deg(c['apparent_temperature'])}입니다." if day == now.date() and not part else ""
    if kind == "비":
        yes = raining or first_wet
        said = f"{'네, ' if yes else '' if light else '아니요, '}{when} {topic(place)} " + (rain if yes or light else f"비나 눈 소식이 없습니다. 확률은 {most}%입니다.")
    else:
        said = head + cur + " " + rain
    body = [f"{t.hour}시  {sky(h['weather_code'][k])}, {deg(h['temperature_2m'][k])}, 비·눈 {chance(k)}%" for t, k in hours if part or (t.hour - hours[0][0].hour) % 3 == 0]
    later = [line(x, at[x.isoformat()]) for x in (day + dt.timedelta(n) for n in range(1, 4)) if x.isoformat() in at and d["temperature_2m_max"][at[x.isoformat()]] is not None]
    return said, "\n".join(["시간별"] + body + (["", "그 다음 날"] + later if later else []))


def main(text):
    import phrases
    kind, place, word, part = parse(phrases.bare(text)) or ("날씨", "", "", "")
    if not place:
        try:
            place = str(json.loads((BASE / "settings.json").read_text(encoding="utf-8-sig")).get("city") or "")
        except (OSError, ValueError, AttributeError):
            pass
    if not place:
        return "늘 볼 지역을 아직 모릅니다. '우리 지역은 서울이야'처럼 한 번만 말씀해 주세요. '부산 날씨 알려 줘'처럼 지역을 함께 말해도 됩니다."
    try:
        found = find(place)
        if not found:
            return f"'{place}' 지역을 찾지 못했습니다. 시나 군 이름으로 다시 말씀해 주세요."
        name, lat, lon = found
        data = get("https://api.open-meteo.com/v1/forecast", latitude=lat, longitude=lon, timezone="auto", forecast_days=15, current="temperature_2m,apparent_temperature,weather_code",
                   hourly="temperature_2m,precipitation_probability,weather_code", daily="weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max")
        said, body = tell(kind, name, word, part, data)
    except OSError:                                         # 끊김, 시간 초과, 회사에서 막음. 다른 길로 돌아가지 않는다
        return "날씨 서버(open-meteo.com)에 연결하지 못했습니다. 인터넷이 끊겼거나 회사에서 막았을 수 있습니다."
    except (KeyError, ValueError, TypeError, IndexError):
        return "날씨 정보를 읽지 못했습니다. 잠시 뒤에 다시 말씀해 주세요."
    return said + (f"\f{name} 날씨\n{body}\n\n자료: Open-Meteo.com" if body else "")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    print(main(" ".join(sys.argv[1:])))
