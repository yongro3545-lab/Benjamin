// 화면: 은빛 고리와 두 눈, 승인을 기다릴 때는 황금빛
#include <Arduino_GFX_Library.h>
#include <Wire.h>
#include <lvgl.h>
#include "app.h"

LV_FONT_DECLARE(font_kr_20);
LV_FONT_DECLARE(font_kr_26);

static const uint32_t SILVER = 0xC9D3DF, GOLD = 0xFFBE5A, RED = 0xFF8D7A, GREY = 0x6B7683;
static const uint32_t DIM_AFTER = 60000, OFF_AFTER = 900000, TOUCH_GUARD = 700;
static const int BODY_Y = 244;

static Arduino_CO5300 *panel;
static lv_obj_t *dot, *badge, *clk, *ring, *eyes[2], *title, *body, *bigClock, *dateText, *btn[3], *btnText[3];
static Shown now_;
static bool online = false;
static int bright = 200;
static uint32_t lastActive = 0, nextBlink = 3000, blinkEnd = 0, askedAt = 0;

static bool is(const char *s) { return !strcmp(now_.status, s); }
static bool asking() { return online && now_.id[0]; }
static bool working() { return online && (is("thinking") || is("acting")); }
static bool resting() { return online && !asking() && is("idle") && !now_.text[0]; }

static const char *badgeText() {
  static const char *names[][2] = {{"idle", "대기"}, {"listening", "듣는 중"}, {"thinking", "생각 중"}, {"acting", "하는 중"},
                                   {"speaking", "말하는 중"}, {"confirm", "승인 대기"}, {"done", "완료"}, {"error", "확인 필요"}};
  if (!online) return "연결 중";
  for (auto &n : names) if (is(n[0])) return n[1];
  return "";
}

static int eyeHeight() {
  if (!online || is("error")) return 8;
  if (asking() || is("listening")) return 54;
  if (working()) return 20;
  if (is("done") || is("speaking")) return 30;
  return 42;
}

static void setEyes(int h) {
  bool small = asking();
  if (small) h = h > 4 ? 32 : 3;
  for (int i = 0; i < 2; i++) {
    lv_obj_set_size(eyes[i], small ? 17 : 28, h);
    lv_obj_align(eyes[i], LV_ALIGN_CENTER, (i ? 1 : -1) * (small ? 16 : 27), 0);
  }
}

static void setBright(int v) {
  if (v != bright) { bright = v; panel->setBrightness(v); }
}

void uiWake() {
  lastActive = millis();
  setBright(200);
}

static void refresh() {
  bool ask = asking(), busy = working() || (online && is("speaking"));
  uint32_t rgb = !online ? GREY : ask || is("done") ? GOLD : is("error") ? RED : SILVER;
  lv_color_t c = lv_color_hex(rgb);
  lv_obj_set_style_arc_color(ring, c, LV_PART_INDICATOR);
  lv_obj_set_style_text_color(badge, c, 0);
  for (auto *e : eyes) lv_obj_set_style_bg_color(e, c, 0);
  lv_obj_set_style_bg_color(dot, lv_color_hex(online ? 0x5FE3B0 : 0x777777), 0);
  lv_arc_set_value(ring, working() ? 30 : 100);
  if (!working()) lv_arc_set_rotation(ring, 270);
  lv_label_set_text(badge, badgeText());
  lv_label_set_text(title, online ? now_.title : "벤자민을 찾는 중");
  lv_label_set_text(body, online ? now_.text : "PC에서 벤자민을 켜면\n저절로 연결됩니다.");
  bool rest = resting();
  lv_obj_set_flag(title, LV_OBJ_FLAG_HIDDEN, rest);
  lv_obj_set_flag(body, LV_OBJ_FLAG_HIDDEN, rest);
  lv_obj_set_flag(clk, LV_OBJ_FLAG_HIDDEN, rest || !online);
  lv_obj_set_flag(bigClock, LV_OBJ_FLAG_HIDDEN, !rest);
  lv_obj_set_flag(dateText, LV_OBJ_FLAG_HIDDEN, !rest);
  // 승인할 때는 얼굴을 줄이고 무엇을 승인하는지 더 많이 보여 준다
  int face = ask ? 88 : 144, titleY = ask ? 142 : 206, bodyY = ask ? 218 : BODY_Y;
  lv_obj_set_size(ring, face, face);
  lv_obj_set_height(title, ask ? 72 : 36);
  lv_obj_align(title, LV_ALIGN_TOP_MID, 0, titleY);
  lv_obj_align(body, LV_ALIGN_TOP_MID, 0, bodyY);
  lv_obj_set_height(body, LCD_H - bodyY - (ask || busy ? 88 : 20));
  lv_obj_set_flag(btn[0], LV_OBJ_FLAG_HIDDEN, !ask);
  lv_obj_set_flag(btn[1], LV_OBJ_FLAG_HIDDEN, !ask);
  lv_obj_set_flag(btn[2], LV_OBJ_FLAG_HIDDEN, ask || !busy);
  setEyes(eyeHeight());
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

static void button(int i, const char *name, uint32_t rgb, int w, lv_align_t at, int dx) {
  lv_obj_t *b = btn[i] = lv_button_create(lv_screen_active());
  lv_obj_set_size(b, w, 62);
  lv_obj_align(b, at, dx, -16);
  lv_obj_set_style_radius(b, 18, 0);
  lv_obj_set_style_shadow_width(b, 0, 0);
  lv_obj_set_style_bg_color(b, lv_color_hex(rgb), 0);
  lv_obj_set_style_bg_color(b, lv_color_white(), LV_STATE_PRESSED);
  lv_obj_add_event_cb(b, onButton, LV_EVENT_CLICKED, (void *)(intptr_t)i);
  btnText[i] = lv_label_create(b);
  lv_obj_set_style_text_font(btnText[i], &font_kr_26, 0);
  lv_obj_set_style_text_color(btnText[i], lv_color_hex(0x0B0F14), 0);
  lv_label_set_text(btnText[i], name);
  lv_obj_center(btnText[i]);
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
  dot = lv_obj_create(s);
  lv_obj_set_size(dot, 10, 10);
  lv_obj_set_style_radius(dot, 5, 0);
  lv_obj_set_style_border_width(dot, 0, 0);
  lv_obj_set_pos(dot, 26, 24);
  badge = label(&font_kr_20, 16, 0, 0);
  clk = label(&font_kr_20, 16, 0, 0);
  lv_obj_align(clk, LV_ALIGN_TOP_RIGHT, -22, 16);

  ring = lv_arc_create(s);
  lv_obj_set_size(ring, 144, 144);
  lv_obj_align(ring, LV_ALIGN_TOP_MID, 0, 50);
  lv_arc_set_rotation(ring, 270);
  lv_arc_set_bg_angles(ring, 0, 360);
  lv_obj_remove_style(ring, nullptr, LV_PART_KNOB);
  lv_obj_remove_flag(ring, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_set_style_arc_width(ring, 4, LV_PART_MAIN);
  lv_obj_set_style_arc_width(ring, 4, LV_PART_INDICATOR);
  lv_obj_set_style_arc_color(ring, lv_color_hex(0x20262E), LV_PART_MAIN);
  for (auto &e : eyes) {
    e = lv_obj_create(ring);
    lv_obj_set_size(e, 28, 42);
    lv_obj_set_style_radius(e, 14, 0);
    lv_obj_set_style_border_width(e, 0, 0);
    lv_obj_remove_flag(e, (lv_obj_flag_t)(LV_OBJ_FLAG_SCROLLABLE | LV_OBJ_FLAG_CLICKABLE));
  }
  lv_obj_t *face = lv_obj_create(s);          // 얼굴을 누르면 이름을 부르지 않아도 듣는다
  lv_obj_remove_style_all(face);
  lv_obj_set_size(face, 200, 180);
  lv_obj_align(face, LV_ALIGN_TOP_MID, 0, 40);
  lv_obj_add_flag(face, LV_OBJ_FLAG_CLICKABLE);
  lv_obj_add_event_cb(face, onFace, LV_EVENT_CLICKED, nullptr);

  title = label(&font_kr_26, 206, 260, 32);
  body = label(&font_kr_20, BODY_Y, 256, 190);
  bigClock = label(&lv_font_montserrat_48, 236, 0, 0);
  lv_obj_set_style_text_color(bigClock, lv_color_hex(SILVER), 0);
  dateText = label(&font_kr_20, 300, 0, 0);
  lv_obj_set_style_text_color(dateText, lv_color_hex(0x8E9BAB), 0);
  button(0, "승인", GOLD, 120, LV_ALIGN_BOTTOM_LEFT, 14);
  button(1, "취소", 0xB9C4D1, 120, LV_ALIGN_BOTTOM_RIGHT, -14);
  button(2, "멈추기", 0xB9C4D1, 252, LV_ALIGN_BOTTOM_MID, 0);
  refresh();
}

void uiLoop() {
  uint32_t now = millis();
  if (!blinkEnd && now > nextBlink) { setEyes(4); blinkEnd = now + 120; }
  if (blinkEnd && now > blinkEnd) { setEyes(eyeHeight()); blinkEnd = 0; nextBlink = now + random(2500, 6000); }
  if (working()) lv_arc_set_rotation(ring, (now / 4) % 360);
  if (!asking() && !working()) {
    uint32_t quiet = now - lastActive;
    if (quiet > OFF_AFTER) setBright(0);      // 오래 쉬면 화면을 꺼 아몰레드에 자국이 남지 않게 한다
    else if (quiet > DIM_AFTER) setBright(35);
  }
  lv_timer_handler();
}
