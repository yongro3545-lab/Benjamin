// 벤자민 보드: PC 와 USB 직렬로 한 줄에 JSON 하나씩 주고받는다.
//   PC → 보드  {"t":"show","status":..,"title":..,"text":..,"id":..}   {"t":"ping","clock":..,"date":..}
//   보드 → PC  {"t":"hello","device":"benjamin-board",..}   {"t":"pong"}   {"t":"press","action":..,"id":..}
// 소리, 비밀번호, 인터넷은 다루지 않는다. 승인은 화면에 보이는 그 요청의 번호를 함께 보내야만 통한다.
#include <ArduinoJson.h>
#include <Preferences.h>
#include <Wire.h>
#include "app.h"
#include "face.h"

static const uint32_t LOST_AFTER = 9000;
static char line[2048];
static size_t used = 0;
static bool tooLong = false, online = false;
static uint32_t lastHeard = 0, lastHello = 0;
static int lcdCs = 46, levels = 0;

template <size_t N> static void copy(char (&dst)[N], const char *src) { strlcpy(dst, src ? src : "", N); }

static void sendLine(JsonDocument &d) {
  char s[256];
  size_t n = serializeJson(d, s, sizeof s - 1);
  s[n++] = '\n';
  Serial.write((uint8_t *)s, n);
}

void sendEvent(const char *action, const char *id) {
  JsonDocument d;
  d["t"] = "press";
  d["action"] = action;
  d["id"] = id;
  sendLine(d);
}

// V1.1 은 9번, V1 은 46번에 움직임 센서의 신호선이 있다. 센서에 그 선을 0 으로 내리게 하고
// 풀업을 걸어도 0 인 쪽이 센서, 나머지가 화면의 CS 다. 화면 쪽 핀에는 아무 신호도 내보내지 않는다
static void imuWrite(uint8_t reg, uint8_t v) {
  Wire.beginTransmission(ADDR_IMU);
  Wire.write(reg);
  Wire.write(v);
  Wire.endTransmission();
}

int findLcdCs() {
  auto read = [] {
    pinMode(9, INPUT_PULLUP);
    pinMode(46, INPUT_PULLUP);
    delay(3);
    return digitalRead(9) | digitalRead(46) << 1;
  };
  imuWrite(0x08, 0x00);        // 센서를 쉬게 한다
  imuWrite(0x02, 0x40);        // 신호선을 끊은 상태
  delay(3);
  int off = read();
  imuWrite(0x02, 0x48);        // INT1 을 내보낸다 (쉬는 동안은 0)
  delay(3);
  int on = read();
  imuWrite(0x02, 0x40);
  levels = off | on << 2;
  if (on == 1) return 9;       // 46 이 0 → V1
  return 46;
}

static void onLine() {
  JsonDocument d;
  if (deserializeJson(d, line, used)) return;
  const char *t = d["t"] | "";
  lastHeard = millis();
  if (!online) { online = true; uiLink(true); }
  if (!strcmp(t, "show")) {
    static Shown s;
    copy(s.status, d["status"] | "idle");
    copy(s.title, d["title"] | "");
    copy(s.text, d["text"] | "");
    copy(s.id, d["id"] | "");
    uiShow(s);
  } else if (!strcmp(t, "ping")) {
    uiClock(d["clock"] | "", d["date"] | "");
    JsonDocument r;
    int ms;
    r["t"] = "pong";
    r["fps"] = uiSpeed(&ms);
    r["ms"] = ms;
    r["fast"] = faceFast;
    sendLine(r);
  }
}

static void readSerial() {
  for (int n = Serial.available(); n > 0; n--) {
    int c = Serial.read();
    if (c < 0) break;
    if (c == '\n') {
      if (!tooLong && used) onLine();
      used = 0;
      tooLong = false;
    } else if (used < sizeof line) {
      line[used++] = c;
    } else {
      tooLong = true;          // 너무 긴 줄은 반만 보여 주지 않고 통째로 버린다
    }
  }
}

static void hello() {
  JsonDocument d;
  d["t"] = "hello";
  d["device"] = "benjamin-board";
  d["fw"] = FW_VERSION;
  d["rev"] = lcdCs == 9 ? "V1" : "V1.1";
  d["levels"] = levels;
  d["reset"] = (int)esp_reset_reason();      // 지난번에 왜 꺼졌는가 (1 전원, 4 오류, 6·7 멈춤)
  sendLine(d);
}

static void bootButton(uint32_t now) {
  static uint32_t downAt = 0;
  bool down = digitalRead(PIN_BOOT) == LOW;
  if (down && !downAt) downAt = now;
  if (!down && downAt) {
    if (now - downAt > 30) { uiWake(); uiPress("talk"); }
    downAt = 0;
  }
}

void saveStyle(int style) {
  Preferences p;
  p.begin("board");
  p.putUChar("face", style);
  p.end();
}

static void loadStyle() {
  Preferences p;
  if (p.begin("board", true)) faceStyle = p.getUChar("face", F_PICTURE) == F_HELMET ? F_HELMET : F_PICTURE;
  p.end();
}

void setup() {
  Serial.setRxBufferSize(4096);
  Serial.begin(115200);
  Serial.setTxTimeoutMs(0);    // PC 가 읽지 않아도 화면이 멈추지 않는다
  pinMode(PIN_BOOT, INPUT_PULLUP);
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL, 400000);
  delay(20);
  lcdCs = findLcdCs();
  loadStyle();
  uiBegin(lcdCs);
  enableLoopWDT();             // 화면이 멎으면 스스로 다시 켠다
}

void loop() {
  uint32_t now = millis();
  readSerial();
  if (online && now - lastHeard > LOST_AFTER) { online = false; uiLink(false); }
  if (!online && now - lastHello > 1000) { lastHello = now; hello(); }
  bootButton(now);
  uiLoop();
  delay(2);
}
