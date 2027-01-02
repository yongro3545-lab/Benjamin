// 화면: 홀로그램 헬멧이 표정과 몸짓으로 상태를 알리고, 읽어야 하는 글(답, 승인 내용)만 글자로 보인다
#include <Arduino_GFX_Library.h>
#include <Wire.h>
#include <lvgl.h>
#include <math.h>
#include "app.h"
#include "face.h"

LV_FONT_DECLARE(font_kr_20);
LV_FONT_DECLARE(font_kr_26);

static const uint32_t SILVER = 0xC9D3DF, GOLD = 0xFFC454, RED = 0xFF8070, STEEL = 0x141C26, BLUE = 0x1EB0FF;
static const uint32_t DIM_AFTER = 60000, SLEEP_AFTER = 120000, OFF_AFTER = 900000, TOUCH_GUARD = 700;

static Arduino_CO5300 *panel;
static lv_obj_t *face, *dot, *clk, *title, *body, *bigClock, *dateText, *btn[3];
static lv_image_dsc_t picture;
static uint16_t *pixels[2];                                  // 한 장을 보이는 동안 다른 장을 그린다
static Shown now_;
static bool online = false;
static int bright = 200;
static uint32_t lastActive = 0, askedAt = 0;
static float scale = 1, centerY = 228;                       // 얼굴의 크기와 자리는 미끄러지듯 바뀐다
static volatile uint32_t drawMs = 0;
static uint32_t frames = 0;

static bool is(const char *s) { return !strcmp(now_.status, s); }
static bool asking() { return online && now_.id[0]; }
static bool working() { return online && (is("thinking") || is("acting")); }
static bool resting() { return online && !asking() && is("idle") && !now_.text[0]; }

static Mood moodNow() {
  if (!online) return M_SLEEP;
  if (asking()) return M_ASK;
  if (is("listening")) return M_LISTEN;
  if (is("thinking")) return M_THINK;
  if (is("acting")) return M_ACT;
  if (is("speaking")) return M_SPEAK;
  if (is("done")) return M_DONE;
  if (is("error")) return M_ERROR;
  return millis() - lastActive > SLEEP_AFTER ? M_SLEEP : M_IDLE;
}

// 듣는 중, 생각 중 같은 안내말은 몸짓이 대신한다. 이때 글로는 알아들은 말("> …")만 보인다
static const char *bodyText() {
  if (!online) return "PC에서 벤자민을 켜면\n저절로 연결됩니다.";
  if (asking() || !(working() || is("listening"))) return now_.text;
  return now_.text[0] == '>' ? now_.text + 1 + (now_.text[1] == ' ') : "";
}

static const char *titleText() {
  return asking() || (online && is("error")) ? now_.title : "";
}

static void setBright(int v) {
  if (v != bright) { bright = v; panel->setBrightness(v); }
}

void uiWake() {
  lastActive = millis();
  setBright(200);
}

static void layout(float *size, float *y) {
  bool text = bodyText()[0] || titleText()[0];
  if (asking()) { *size = .56f; *y = 76; }
  else if (resting()) { *size = 1; *y = 172; }
  else if (text && (working() || (online && is("listening")))) { *size = 1; *y = 180; }      // 알아들은 말은 아래에 작게
  else if (text) { *size = .78f; *y = 122; }
  else { *size = 1; *y = working() ? 190 : 228; }
}

static void refresh() {
  bool ask = asking(), busy = working() || (online && is("speaking")), rest = resting();
  bool heard = working() || (online && is("listening"));
  lv_obj_set_style_bg_color(dot, lv_color_hex(online ? 0x5FE3B0 : 0x777777), 0);
  lv_label_set_text(title, titleText());
  lv_label_set_text(body, bodyText());
  lv_obj_set_style_text_color(title, lv_color_hex(ask ? GOLD : RED), 0);
  lv_obj_set_style_text_color(body, lv_color_hex(heard || !online ? 0x8E9BAB : 0xEEF2F6), 0);
  int titleY = ask ? 148 : 228, bodyY = ask ? 222 : heard ? 326 : titleText()[0] ? 268 : 232;
  lv_obj_set_height(title, ask ? 72 : 36);
  lv_obj_align(title, LV_ALIGN_TOP_MID, 0, titleY);
  lv_obj_align(body, LV_ALIGN_TOP_MID, 0, bodyY);
  lv_obj_set_height(body, LCD_H - bodyY - (ask || busy ? 88 : 16));
  lv_obj_set_flag(clk, LV_OBJ_FLAG_HIDDEN, rest || !online);
  lv_obj_set_flag(bigClock, LV_OBJ_FLAG_HIDDEN, !rest);
  lv_obj_set_flag(dateText, LV_OBJ_FLAG_HIDDEN, !rest);
  lv_obj_set_flag(btn[0], LV_OBJ_FLAG_HIDDEN, !ask);
  lv_obj_set_flag(btn[1], LV_OBJ_FLAG_HIDDEN, !ask);
  lv_obj_set_flag(btn[2], LV_OBJ_FLAG_HIDDEN, ask || !busy);
}

void uiShow(const Shown &s) {
  if (s.id[0] && strcmp(s.id, now_.id)) askedAt = millis();
  now_ = s;
  uiWake();
  refresh();
}

void uiLink(bool on) {
  online = on;
  now_ = Shown{};              // 끊기면 남아 있던 승인 요청도 버린다
  uiWake();
  refresh();
}

void uiClock(const char *clock, const char *date) {
  lv_label_set_text(clk, clock);
  lv_label_set_text(bigClock, clock);
  lv_label_set_text(dateText, date);
}

void uiPress(const char *action) {
  if (online) sendEvent(action, now_.id);
}

static void onButton(lv_event_t *e) {
  static const char *actions[] = {"yes", "no", "stop"};
  int i = (int)(intptr_t)lv_event_get_user_data(e);
  if (i < 2 && (!asking() || millis() - askedAt < TOUCH_GUARD)) return;   // 막 뜬 승인 화면을 스치듯 누르지 않게
  uiPress(actions[i]);
}

static void onFace(lv_event_t *) {
  if (!asking() && !working()) uiPress("talk");
}

static void onHold(lv_event_t *) {                           // 길게 누르면 내 그림과 헬멧을 바꾼다
  faceStyle = faceStyle == F_PICTURE ? F_HELMET : F_PICTURE;
  saveStyle(faceStyle);
}

static void flush(lv_display_t *d, const lv_area_t *a, uint8_t *px) {
  panel->draw16bitRGBBitmap(a->x1, a->y1, (uint16_t *)px, lv_area_get_width(a), lv_area_get_height(a));
  lv_display_flush_ready(d);
}

static void roundArea(lv_event_t *e) {        // CO5300 은 짝수 좌표 단위로만 갱신된다
  lv_area_t *a = (lv_area_t *)lv_event_get_param(e);
  a->x1 &= ~1; a->y1 &= ~1; a->x2 |= 1; a->y2 |= 1;
}

static void readTouch(lv_indev_t *, lv_indev_data_t *data) {
  static bool swallow = false;                // 어두운 화면의 첫 터치는 깨우기만 한다
  data->state = LV_INDEV_STATE_RELEASED;
  Wire.beginTransmission(ADDR_TOUCH);
  Wire.write(0x02);
  if (Wire.endTransmission(false) || Wire.requestFrom(ADDR_TOUCH, 5) != 5) return;
  uint8_t b[5];
  for (auto &v : b) v = Wire.read();
  int points = b[0] & 0x0F;
  if (!points || points > 2) { swallow = false; return; }
  if (bright < 200) swallow = true;
  uiWake();
  if (swallow) return;
  data->point.x = ((b[1] & 0x0F) << 8) | b[2];
  data->point.y = ((b[3] & 0x0F) << 8) | b[4];
  data->state = LV_INDEV_STATE_PRESSED;
}

static lv_obj_t *label(const lv_font_t *font, int y, int w, int h) {
  lv_obj_t *l = lv_label_create(lv_screen_active());
  lv_obj_set_style_text_font(l, font, 0);
  lv_obj_set_style_text_color(l, lv_color_hex(0xEEF2F6), 0);
  lv_obj_set_style_text_align(l, LV_TEXT_ALIGN_CENTER, 0);
  if (w) {
    lv_label_set_long_mode(l, LV_LABEL_LONG_DOT);        // 넘치면 … 으로 잘렸음을 보인다
    lv_obj_set_size(l, w, h);
  }
  lv_obj_align(l, LV_ALIGN_TOP_MID, 0, y);
  lv_label_set_text(l, "");
  return l;
}

static void button(int i, const char *name, uint32_t rgb, bool solid, int w, lv_align_t at, int dx) {
  lv_obj_t *b = btn[i] = lv_button_create(lv_screen_active());
  lv_color_t c = lv_color_hex(rgb);
  lv_obj_set_size(b, w, 62);
  lv_obj_align(b, at, dx, -16);
  lv_obj_set_style_radius(b, 14, 0);
  lv_obj_set_style_shadow_width(b, 0, 0);
  lv_obj_set_style_bg_color(b, solid ? c : lv_color_hex(STEEL), 0);
  lv_obj_set_style_border_width(b, 2, 0);
  lv_obj_set_style_border_color(b, c, 0);
  lv_obj_set_style_bg_color(b, lv_color_white(), LV_STATE_PRESSED);
  lv_obj_add_event_cb(b, onButton, LV_EVENT_CLICKED, (void *)(intptr_t)i);
  if (name) {
    lv_obj_t *l = lv_label_create(b);
    lv_obj_set_style_text_font(l, &font_kr_26, 0);
    lv_obj_set_style_text_color(l, solid ? lv_color_hex(0x1A1002) : c, 0);
    lv_label_set_text(l, name);
    lv_obj_center(l);
  } else {                                                   // 멈춤 표시 ■
    lv_obj_t *q = lv_obj_create(b);
    lv_obj_remove_style_all(q);
    lv_obj_set_size(q, 20, 20);
    lv_obj_set_style_radius(q, 4, 0);
    lv_obj_set_style_bg_opa(q, LV_OPA_COVER, 0);
    lv_obj_set_style_bg_color(q, c, 0);
    lv_obj_remove_flag(q, LV_OBJ_FLAG_CLICKABLE);
    lv_obj_center(q);
  }
}

void uiBegin(int cs) {
  auto *bus = new Arduino_ESP32QSPI(cs, PIN_LCD_CLK, PIN_LCD_D0, PIN_LCD_D1, PIN_LCD_D2, PIN_LCD_D3);
  panel = new Arduino_CO5300(bus, PIN_LCD_RST, 0, LCD_W, LCD_H, LCD_COL_OFFSET, 0, 0, 0);
  panel->begin();
  panel->fillScreen(0);
  panel->setBrightness(bright);
  Wire.beginTransmission(ADDR_TOUCH);
  Wire.write(0x00);
  Wire.write(0x00);
  Wire.endTransmission();

  lv_init();
  lv_tick_set_cb([]() -> uint32_t { return millis(); });
  lv_display_t *d = lv_display_create(LCD_W, LCD_H);
  size_t bytes = LCD_W * 48 * 2;
  void *buf = heap_caps_aligned_alloc(16, bytes, MALLOC_CAP_INTERNAL | MALLOC_CAP_DMA);
  if (!buf) buf = heap_caps_aligned_alloc(16, bytes, MALLOC_CAP_SPIRAM);
  lv_display_set_buffers(d, buf, nullptr, bytes, LV_DISPLAY_RENDER_MODE_PARTIAL);
  lv_display_set_flush_cb(d, flush);
  lv_display_add_event_cb(d, roundArea, LV_EVENT_INVALIDATE_AREA, nullptr);
  lv_indev_t *in = lv_indev_create();
  lv_indev_set_type(in, LV_INDEV_TYPE_POINTER);
  lv_indev_set_read_cb(in, readTouch);

  lv_obj_t *s = lv_screen_active();
  lv_obj_set_style_bg_color(s, lv_color_black(), 0);
  lv_obj_remove_flag(s, LV_OBJ_FLAG_SCROLLABLE);
  size_t room = FACE_N * FACE_N * 2;
  for (auto &p : pixels)
    if ((p = (uint16_t *)heap_caps_aligned_alloc(16, room, MALLOC_CAP_SPIRAM))) memset(p, 0, room);
  if (pixels[0] && pixels[1] && faceBegin()) {
    picture.header.magic = LV_IMAGE_HEADER_MAGIC;
    picture.header.cf = LV_COLOR_FORMAT_RGB565;
    picture.header.w = picture.header.h = FACE_N;
    picture.header.stride = FACE_N * 2;
    picture.data_size = room;
    picture.data = (const uint8_t *)pixels[0];
    face = lv_image_create(s);
    lv_image_set_src(face, &picture);
    lv_obj_add_flag(face, LV_OBJ_FLAG_CLICKABLE);            // 얼굴을 누르면 이름을 부르지 않아도 듣는다
    lv_obj_add_event_cb(face, onFace, LV_EVENT_SHORT_CLICKED, nullptr);
    lv_obj_add_event_cb(face, onHold, LV_EVENT_LONG_PRESSED, nullptr);
  }
  dot = lv_obj_create(s);
  lv_obj_set_size(dot, 8, 8);
  lv_obj_set_style_radius(dot, 4, 0);
  lv_obj_set_style_border_width(dot, 0, 0);
  lv_obj_set_pos(dot, 22, 24);
  clk = label(&font_kr_20, 14, 0, 0);
  lv_obj_align(clk, LV_ALIGN_TOP_LEFT, 38, 14);
  lv_obj_set_style_text_color(clk, lv_color_hex(0x8E9BAB), 0);
  title = label(&font_kr_26, 206, 260, 32);
  body = label(&font_kr_20, 244, 256, 190);
  bigClock = label(&lv_font_montserrat_48, 336, 0, 0);
  lv_obj_set_style_text_color(bigClock, lv_color_hex(SILVER), 0);
  dateText = label(&font_kr_20, 398, 0, 0);
  lv_obj_set_style_text_color(dateText, lv_color_hex(0x8E9BAB), 0);
  button(0, "승인", GOLD, true, 120, LV_ALIGN_BOTTOM_LEFT, 14);
  button(1, "취소", SILVER, false, 120, LV_ALIGN_BOTTOM_RIGHT, -14);
  button(2, nullptr, BLUE, false, 120, LV_ALIGN_BOTTOM_MID, 0);
  refresh();
}

// 얼굴은 다른 코어에서 그린다. 주문(order)을 넣으면 그려서 ready 를 세운다
static struct { uint16_t *out; uint32_t now; float scale; Mood mood; } order;
static volatile bool ready = false;

static void drawOne() {
  uint32_t began = millis();
  faceMood(order.mood, order.now);
  faceDraw(order.out, order.now, order.scale);
  drawMs = millis() - began;
  ready = true;
}

#ifdef ARDUINO
static TaskHandle_t painter;
static void paintTask(void *) {
  for (;;) {
    ulTaskNotifyTake(pdTRUE, portMAX_DELAY);
    drawOne();
  }
}
static void ask() {
  if (!painter) xTaskCreatePinnedToCore(paintTask, "face", 8192, nullptr, 1, &painter, 0);
  xTaskNotifyGive(painter);
}
#else
static void ask() { drawOne(); }
#endif

static void animate(uint32_t now) {
  static uint32_t last = 0;
  static int back = 1;
  static bool busy = false;
  static float y = 228;
  if (!face) return;
  if (busy && ready) {
    busy = ready = false;
    picture.data = (const uint8_t *)pixels[back];
    back ^= 1;
    lv_obj_set_pos(face, (LCD_W - FACE_N) / 2, (int)(y - FACE_N / 2));
    lv_obj_invalidate(face);
    frames++;
  }
  uint32_t gap = bright < 200 ? 80 : 30;                     // 어두울 때는 덜 그려 열을 줄인다
  if (busy || !bright || now - last < gap) return;
  float dt = (now - last) / 1000.0f, size, to;
  last = now;
  layout(&size, &to);
  float k = dt > .3f ? 1 : 1 - expf(-dt * 8);
  scale += (size - scale) * k;
  centerY += (to - centerY) * k;
  y = centerY;
  order.out = pixels[back];
  order.now = now;
  order.scale = scale;
  order.mood = moodNow();
  busy = true;
  ask();
}

int uiSpeed(int *ms) {                                       // 지난번 물은 뒤로 1초에 그린 장수
  static uint32_t last = 0;
  uint32_t now = millis(), span = now - last;
  int fps = span ? frames * 1000 / span : 0;
  *ms = drawMs;
  last = now;
  frames = 0;
  return fps;
}

void uiLoop() {
  uint32_t now = millis();
  if (!asking() && !working()) {
    uint32_t quiet = now - lastActive;
    if (quiet > OFF_AFTER) setBright(0);                     // 오래 쉬면 화면을 꺼 아몰레드에 자국이 남지 않게 한다
    else if (quiet > DIM_AFTER) setBright(45);
  }
  animate(now);
  lv_timer_handler();
}
