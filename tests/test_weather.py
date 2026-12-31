# -*- coding: utf-8 -*-
"""날씨와 볼륨 숫자. 인터넷과 이 PC 의 스피커를 쓰지 않는다"""
import datetime as dt
import sys
import unittest
import urllib.error
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import core  # noqa: E402
import pcdo  # noqa: E402
import phrases  # noqa: E402
import weather  # noqa: E402

ASK = {
    "날씨 알려 줘": ["날씨", "날씨 어때", "지금 날씨 좀 알려 줘", "밖에 추워", "지금 몇 도야", "여기 날씨 어때", "우리 동네 날씨 알려 줘"],
    "오늘 날씨 알려 줘": ["오늘 날씨", "오늘 날씨 어때?", "오늘 날씨는 어때", "오늘 많이 추워", "오늘 몇 도야", "오늘 기온 알려 줘", "오늘은 날씨가 어떨까"],
    "부산 날씨 알려 줘": ["부산 날씨 어때", "부산은 날씨가 어때", "부산시 날씨 알려 줘", "지금 부산 날씨"],
    "부산 내일 날씨 알려 줘": ["내일 부산 날씨 어때", "부산 내일 날씨", "부산의 내일 날씨 알려 줘"],
    "내일 오후 비 소식 알려 줘": ["내일 오후에 비 와", "내일 오후 비 올까"],
    "내일 비 소식 알려 줘": ["내일 비 와?", "내일 우산 챙겨야 돼", "내일 우산 필요해?", "내일 눈 와", "내일 비 오는지 알려 줘", "내일 비 올 것 같아"],
    "주말 날씨 알려 줘": ["주말 날씨 어때"],
    "도쿄 이번주 날씨 알려 줘": ["이번 주 도쿄 날씨 알려 줘", "도쿄 이번 주 날씨"],
    "의정부 내일 날씨 알려 줘": ["내일 의정부 날씨 어때", "내일은 의정부 날씨가 어때"],
    "은평구 오늘 날씨 알려 줘": ["오늘 은평구 날씨 어때"],
    "가평 주말 날씨 알려 줘": ["주말에 가평 날씨 어때"],
    "해운대 날씨 알려 줘": ["해운대 날씨"],
    "금요일 날씨 알려 줘": ["금요일 날씨 어때"],
    "포항 다음주월요일 날씨 알려 줘": ["다음 주 월요일 포항 날씨"],
    "대전 오늘 저녁 날씨 알려 줘": ["오늘 저녁 대전 날씨 어때"],
}
KEEP = ["날씨 앱 열어 줘", "날씨 앱을 만들어 줘", "준비 와", "용강 온도 알려 줘", "컴퓨터 온도 알려 줘", "비 오면 알려 줘", "눈 아파", "날씨가 매출에 미치는 영향을 정리해 줘", "비용 알려 줘", "장비 와", "날씨 검색해 줘", "비교해 줘", "내일 회의 자료 준비해 줘"]


def fake(rain=(), code=61, cur=1):
    """2026-12-30(수) 10시. rain: 비가 오는 (날, 시)"""
    first = dt.date(2026, 12, 30)
    days = [first + dt.timedelta(n) for n in range(15)]
    hours = [(d, h) for d in range(15) for h in range(24)]
    wet = {d for d, _ in rain}
    return {"current": {"time": "2026-12-30T10:15", "temperature_2m": -0.4, "apparent_temperature": -4.2, "weather_code": cur},
            "daily": {"time": [d.isoformat() for d in days], "weather_code": [code if n in wet else 0 for n in range(15)], "temperature_2m_max": [6.4] * 15, "temperature_2m_min": [-3.2] * 15,
                      "precipitation_probability_max": [80 if n in wet else 10 for n in range(15)]},
            "hourly": {"time": [f"{days[d].isoformat()}T{h:02}:00" for d, h in hours], "temperature_2m": [h / 2 for _, h in hours], "precipitation_probability": [80 if x in rain else 10 for x in hours],
                       "weather_code": [code if x in rain else 0 for x in hours]}}


class Weather(unittest.TestCase):
    def setUp(self):
        self.asked, real = [], weather.get
        self.addCleanup(setattr, weather, "get", real)
        self.data = fake()

        def get(url, **q):
            self.asked.append((url, q))
            return self.data if "forecast" in url else {"results": [{"latitude": 1, "longitude": 2, "country_code": "KR"}, {"latitude": 48.85, "longitude": 2.35, "country_code": "FR", "population": 2138551}]} if q["name"] == "파리" else {}
        weather.get = get

    def test_same_meaning(self):
        for want, rows in ASK.items():
            for t in (want, *rows):
                self.assertEqual(phrases.canon(t), want, t)
                self.assertTrue(any(core.fits(k, want.replace(" ", "")) for k in core.load_tools()["weather"]["keywords"]), want)

    def test_other_words_are_kept(self):
        for t in KEEP:
            self.assertEqual(phrases.canon(t), t)

    def test_days(self):
        wed = dt.date(2026, 12, 30)
        for word, want in (("", ["12-30"]), ("내일", ["12-31"]), ("모레", ["01-01"]), ("글피", ["01-02"]), ("금요일", ["01-01"]), ("월요일", ["01-04"]), ("다음주월요일", ["01-04"]), ("주말", ["01-02", "01-03"]), ("다음주말", ["01-09", "01-10"])):
            self.assertEqual([d.isoformat()[5:] for d in weather.days(word, wed)[1]], want, word)
        self.assertEqual([d.isoformat() for d in weather.days("주말", dt.date(2027, 1, 3))[1]], ["2027-01-03"])

    def test_answers(self):
        self.assertEqual(weather.tell("날씨", "광주", "", "", self.data)[0], "오늘 광주는 맑음, 영하 3도에서 6도입니다. 지금은 0도, 체감 영하 4도입니다. 앞으로 비나 눈 올 확률은 10%입니다.")
        rain = fake({(0, 15), (0, 16), (1, 9)})
        self.assertIn("오후 3시쯤부터 비 소식이 있으니 우산을 챙기세요", weather.tell("날씨", "부산", "", "", rain)[0])
        self.assertTrue(weather.tell("비", "부산", "내일", "", rain)[0].startswith("네, 내일 부산은 오전 9시쯤부터 비"))
        self.assertTrue(weather.tell("비", "부산", "모레", "", rain)[0].startswith("아니요, 모레"))
        self.assertIn("목요일에 눈 소식", weather.tell("날씨", "부산", "이번주", "", fake({(1, 9)}, 73))[0])
        self.assertIn("지금 비가 오고 있으니", weather.tell("날씨", "부산", "", "", fake(cur=63))[0])
        light = fake({(1, 9)}, 71)
        light["hourly"]["precipitation_probability"] = [0] * 360
        self.assertEqual(weather.tell("비", "부산", "내일", "", light)[0], "내일 부산은 확률은 낮지만 눈이 조금 올 수 있습니다.")
        past = weather.tell("날씨", "부산", "", "", fake({(0, 5)}))[0]                  # 새벽에 그친 비
        self.assertIn("맑음", past)
        self.assertNotIn("우산", past)
        self.assertIn("내일 오후 부산은 맑음, 6도에서 8도", weather.tell("날씨", "부산", "내일", "오후", self.data)[0])
        self.assertIn("이미 지났습니다", weather.tell("날씨", "부산", "오늘", "새벽", self.data)[0])

    def test_places(self):
        self.assertEqual([weather.city(x) for x in ("전라남도광양", "광양시", "부산광역시", "제주도", "경기도광주", "해운대")], ["광양", "광양", "부산", "제주", "", ""])
        self.assertEqual(weather.find("파리")[1], 48.85)                             # 같은 이름의 작은 마을보다 큰 도시
        self.assertIn("찾지 못했습니다", weather.main("없는동네 날씨 알려 줘"))
        self.assertIn("\f부산 날씨\n", weather.main("부산 날씨 알려 줘"))
        for _, q in self.asked:
            self.assertFalse({"text", "q"} & set(q))                                 # 말한 문장은 보내지 않는다

    def test_blocked_network_is_told(self):
        def no(*a, **k):
            raise urllib.error.URLError("blocked")
        weather.get = no
        self.assertIn("막았을 수 있습니다", weather.main("부산 날씨 알려 줘"))

    def test_home_region(self):
        for t in ("우리 지역은 광양이야", "우리 지역은 광양으로 기억해 줘", "날씨 지역은 광양시로 해 줘", "기본 지역을 광양으로 바꿔 줘", "날씨는 광양 위주로 알려 줘", "내 지역은 전라남도 광양이야"):
            self.assertEqual(weather.home(t), "광양", t)
        for t in ("광양 날씨 알려 줘", "지역별 매출 정리해 줘", "우리 지역 날씨 알려 줘", "지역은 어디야", "날씨 알려 줘"):
            self.assertEqual(weather.home(t), "", t)
        self.assertEqual(core.DEFAULTS["city"], "")                                 # 개인 지역을 공개 코드에 넣지 않는다


class Volume(unittest.TestCase):
    def test_numbers(self):
        for t, want in (("볼륨 40으로 해 줘", ("to", 40)), ("볼륨 40", ("to", 40)), ("소리 30퍼센트로 맞춰 줘", ("to", 30)), ("볼륨을 사십으로 해 줘", ("to", 40)), ("볼륨 이십오로 줄여 줘", ("to", 25)), ("소리 크기 50%로", ("to", 50)),
                        ("볼륨 백으로 올려 줘", ("to", 100)), ("볼륨 절반으로 줄여 줘", ("to", 50)), ("소리 최대로 해 줘", ("to", 100)), ("소리 10 줄여 줘", ("by", -10)), ("볼륨 20만큼 올려 줘", ("by", 20)), ("볼륨 400으로 해 줘", ("to", 400))):
            d = pcdo.parse(t)
            self.assertEqual((d.kind, d.arg), ("volume", want), t)
            self.assertFalse(core.careful_step(t, t))
        for t in ("소리 키워 줘", "볼륨 줄여 줘", "음소거 해 줘", "소리 설정 열어 줘", "볼륨 알려 줘"):
            self.assertFalse((d := pcdo.parse(t)) and d.kind == "volume", t)

    def test_run(self):
        real, did = (pcdo.mic.speaker, pcdo.WINDOWS), []
        self.addCleanup(lambda: (setattr(pcdo.mic, "speaker", real[0]), setattr(pcdo, "WINDOWS", real[1])))
        self.addCleanup(setattr, pcdo.ctypes, "windll", getattr(pcdo.ctypes, "windll", None))
        if not real[1]:
            pcdo.ctypes.windll = type("W", (), {"user32": None})
        pcdo.WINDOWS, pcdo.mic.speaker = True, lambda to=None, by=None: did.append((to, by)) or 40
        self.assertIn("40%", pcdo.run(pcdo.parse("볼륨 40으로 해 줘")))
        pcdo.run(pcdo.parse("소리 10 줄여 줘"))
        with self.assertRaises(ValueError):
            pcdo.run(pcdo.parse("볼륨 400으로 해 줘"))
        self.assertEqual(did, [(40, None), (None, -10)])
        pcdo.mic.speaker = lambda **k: None
        with self.assertRaises(ValueError):
            pcdo.run(pcdo.parse("소리 10 줄여 줘"))


if __name__ == "__main__":
    unittest.main(verbosity=1)
