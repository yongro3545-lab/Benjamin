// 벤자민 루시: 미리 그린 3D 얼굴 조각(board/lucy, board/facepack.py 로 묶음)을 플래시에서 읽어 기분마다 움직인다.
// 묶음이 없으면 홀로그램 헬멧을 그린다
#include <math.h>
#include <string.h>
#include <stdlib.h>
#include "face.h"
#include "picture.h"
#ifdef ARDUINO
#include <esp_heap_caps.h>
#include <esp_partition.h>
#else
#include <stdio.h>
#endif

enum Kind : uint8_t { HEAD, HALF, SHUT, MID, OPEN, PROP, CLIP, KINDS };     // 얼굴, 눈 반쯤, 눈 감음, 입 반쯤, 입 크게, 소품, 장면 묶음
struct __attribute__((packed)) Entry { uint8_t mood, kind; int16_t x, y, w, h; uint16_t frames; uint32_t at; };   // x, y: 얼굴 칸 가운데에서 잰 왼쪽 위
struct __attribute__((packed)) Top { char magic[4]; uint32_t size, sum; uint16_t count, asIs; };
struct Layer { int w = 0, h = 0; float x = 0, y = 0; const uint16_t *px = nullptr; int frames = 0; };    // x, y: 그림 가운데의 자리
static Layer layers[M_COUNT][KINDS];
static bool asIs = false;                                    // 그림을 손대지 않고 그대로 보인다
static const uint32_t ROOM = 0x360000;
static const int N = FACE_N;

static uint32_t sum(const uint8_t *p, uint32_t n) {          // FNV-1a
  uint32_t h = 2166136261u;
  while (n--) h = (h ^ *p++) * 16777619u;
  return h;
}

static uint8_t *load() {
  Top t;
  auto good = [&] { return !memcmp(t.magic, "BFP1", 4) && t.size > sizeof t && t.size <= ROOM && t.size % 2 == 0; };
#ifdef ARDUINO
  auto *part = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_SPIFFS, nullptr);
  if (!part || esp_partition_read(part, 0, &t, sizeof t) || !good() || t.size > part->size) return nullptr;
  auto *all = (uint8_t *)heap_caps_malloc(t.size, MALLOC_CAP_SPIRAM);
  if (all && esp_partition_read(part, 0, all, t.size)) { free(all); return nullptr; }
#else
  FILE *f = fopen("pack.bin", "rb");
  if (!f) return nullptr;
  if (fread(&t, 1, sizeof t, f) != sizeof t || !good()) { fclose(f); return nullptr; }
  auto *all = (uint8_t *)malloc(t.size);
  rewind(f);
  size_t got = fread(all, 1, t.size, f);
  fclose(f);
  if (got != t.size) { free(all); return nullptr; }
#endif
  if (all && sum(all + 12, t.size - 12) != t.sum) { free(all); return nullptr; }
  return all;
}

bool pictureBegin() {
  uint8_t *all = load();
  if (!all) return false;
  auto *t = (const Top *)all;
  auto *e = (const Entry *)(all + sizeof(Top));
  if (sizeof(Top) + t->count * sizeof(Entry) > t->size) { free(all); return false; }
  for (int i = 0; i < t->count; i++) {
    const Entry &q = e[i];
    if (q.mood >= M_COUNT || q.kind >= KINDS || q.w < 2 || q.h < 2 || q.w > N || q.h > N || q.at % 2 ||
        q.at > t->size || (q.kind == CLIP && (!q.frames || q.frames > 600))) continue;
    uint64_t need = q.kind == CLIP ? 512 + (uint64_t)q.w * q.h * q.frames : q.w * q.h * 2;
    if (need > t->size - q.at) continue;
    Layer &l = layers[q.mood][q.kind];
    l.w = q.w; l.h = q.h;
    l.x = q.x + q.w / 2.0f; l.y = q.y + q.h / 2.0f;
    l.px = (const uint16_t *)(all + q.at);
    l.frames = q.frames;
  }
  asIs = t->asIs;
  for (auto &m : layers) if (!m[HEAD].px && !(asIs && m[CLIP].px)) { free(all); memset((void *)layers, 0, sizeof layers); return false; }
  return true;
}

struct Pose { float x = 0, y = 0, sx = 1, sy = 1, turn = 0, alpha = 1; };

static inline uint32_t wide(uint16_t c) { return (c | (uint32_t)c << 16) & 0x07E0F81F; }

// 그림을 돌리고 늘여서 찍는다. 검은 점은 비어 있는 곳이다
static void stamp(uint16_t *out, const Layer &l, const Pose &p, bool over) {
  if (!l.px || p.alpha < .03f || p.sx < .02f || p.sy < .02f) return;
  float c = cosf(p.turn), s = sinf(p.turn), hw = l.w * p.sx / 2, hh = l.h * p.sy / 2;
  float cx = N / 2.0f + p.x, cy = N / 2.0f + p.y, rx = fabsf(c) * hw + fabsf(s) * hh, ry = fabsf(s) * hw + fabsf(c) * hh;
  int x0 = fmaxf(0, floorf(cx - rx)), x1 = fminf(N, ceilf(cx + rx)), y0 = fmaxf(0, floorf(cy - ry)), y1 = fminf(N, ceilf(cy + ry));
  int ux = c / p.sx * 65536, vx = -s / p.sy * 65536, a = p.alpha * 32;
  int maxU = (l.w - 1) << 16, maxV = (l.h - 1) << 16;
  for (int y = y0; y < y1; y++) {
    float dx = x0 + .5f - cx, dy = y + .5f - cy;
    int u = ((c * dx + s * dy) / p.sx + l.w / 2.0f - .5f) * 65536, v = ((c * dy - s * dx) / p.sy + l.h / 2.0f - .5f) * 65536;
    uint16_t *o = out + y * N + x0;
    for (int x = x0; x < x1; x++, o++, u += ux, v += vx) {
      if (u < 0 || v < 0 || u >= maxU || v >= maxV) continue;
      const uint16_t *q = l.px + (v >> 16) * l.w + (u >> 16);
      if (!(q[0] | q[1] | q[l.w] | q[l.w + 1])) continue;
      uint32_t fu = (u >> 11) & 31, fv = (v >> 11) & 31;
      uint32_t t = (wide(q[0]) * (32 - fu) + wide(q[1]) * fu) >> 5 & 0x07E0F81F;
      uint32_t b = (wide(q[l.w]) * (32 - fu) + wide(q[l.w + 1]) * fu) >> 5 & 0x07E0F81F;
      uint32_t m = (t * (32 - fv) + b * fv) >> 5 & 0x07E0F81F;
      if (a < 32) m = m * a >> 5 & 0x07E0F81F;
      if (over && *o) {                                      // 소품은 밝기만큼 뒤를 가린다
        uint32_t r = m >> 11 & 31, g = m >> 22 & 31, l = m & 31, k = r > g ? r : g;
        k = (k > l ? k : l) * 5 / 4;
        m += wide(*o) * (32 - (k > 32 ? 32 : k)) >> 5 & 0x07E0F81F;
        if (m & 0x08000000) m = (m & ~0x08000000) | 0x07E00000;            // 넘친 칸은 가장 밝게
        if (m & 0x00010000) m = (m & ~0x00010000) | 0xF800;
        if (m & 0x20) m = (m & ~0x20) | 0x1F;
      }
      *o = m | m >> 16;
    }
  }
}

// 장면 묶음(색표 256개 + 장면마다 한 점에 한 바이트)에서 한 장을 늘여 찍는다
static void play(uint16_t *out, const Layer &l, int frame, float size) {
  const uint8_t *src = (const uint8_t *)(l.px + 256) + frame * l.w * l.h;
  int w = l.w * size, h = l.h * size, x0 = (N - w) / 2, y0 = (N - h) / 2, step = 65536 / size;
  for (int y = y0 < 0 ? -y0 : 0; y < h && y + y0 < N; y++) {
    int v = y * step;
    if (v >= (l.h - 1) << 16) break;
    const uint8_t *q = src + (v >> 16) * l.w;
    uint32_t fv = (v >> 11) & 31;
    for (int x = x0 < 0 ? -x0 : 0; x < w && x + x0 < N; x++) {
      int u = x * step;
      if (u >= (l.w - 1) << 16) break;
      const uint8_t *a = q + (u >> 16);
      uint32_t fu = (u >> 11) & 31;
      uint32_t t = (wide(l.px[a[0]]) * (32 - fu) + wide(l.px[a[1]]) * fu) >> 5 & 0x07E0F81F;
      uint32_t b = (wide(l.px[a[l.w]]) * (32 - fu) + wide(l.px[a[l.w + 1]]) * fu) >> 5 & 0x07E0F81F;
      uint32_t m = (t * (32 - fv) + b * fv) >> 5 & 0x07E0F81F;
      out[(y + y0) * N + x + x0] = m | m >> 16;
    }
  }
}

// 그림 바깥을 두르는 빛. 네 귀가 둥글다
static void frameLight(uint16_t *out, float half, const uint8_t *rgb, float power) {
  const float round = 34, fade = 9;
  int a = N / 2 - half, b = N / 2 + half;
  for (int y = a < 0 ? 0 : a; y < b && y < N; y++)
    for (int x = a < 0 ? 0 : a; x < b && x < N; x++) {
      float dx = fabsf(x + .5f - N / 2), dy = fabsf(y + .5f - N / 2), cx = dx - (half - round), cy = dy - (half - round), d;
      if (half - dx > fade + 1 && half - dy > fade + 1 && !(cx > 0 && cy > 0)) { if (cx <= 0) x = fmaxf(x, N / 2 + half - round - 2); continue; }
      d = cx > 0 && cy > 0 ? round - sqrtf(cx * cx + cy * cy) : fminf(half - dx, half - dy);
      if (d < 0 || d > fade) continue;
      float v = d < 3 ? 1 : 1 - (d - 3) / (fade - 3);
      v *= v * power;
      uint16_t &o = out[y * N + x];
      int r = (o >> 11) + (int)(rgb[0] * v) / 8, g = (o >> 5 & 63) + (int)(rgb[1] * v) / 4, l = (o & 31) + (int)(rgb[2] * v) / 8;
      o = (r > 31 ? 31 : r) << 11 | (g > 63 ? 63 : g) << 5 | (l > 31 ? 31 : l);
    }
}

static void plain(uint16_t *out, Mood m, float s, float t, float scale);

static float wave(float t, float period) { return sinf(t * 6.2832f / period); }
static float ease(float x) { return x <= 0 ? 0 : x >= 1 ? 1 : x * x * (3 - 2 * x); }

void pictureDraw(uint16_t *out, Mood m, float s, float t, float scale) {
  static Mood shown = M_COUNT, before = M_COUNT;
  static const float BLINK[] = {1.9f, 4.6f, 4.95f, 8.3f};    // 11초마다 되풀이
  if (m != shown) { before = shown; shown = m; }
  memset(out, 0, N * N * 2);
  if (asIs) return plain(out, m, s, t, scale);
  Pose h;
  Kind eye = HEAD, lip = HEAD;
  float beat = fmodf(t, 11);
  for (float b : BLINK)
    if (beat > b && beat < b + .20f) eye = beat > b + .05f && beat < b + .14f ? SHUT : HALF;
  switch (m) {
    case M_SLEEP:  h.y = 3 + 3 * wave(t, 5); h.sy = 1 + .012f * wave(t, 5); h.turn = .03f * wave(t, 10); eye = HEAD; break;
    case M_IDLE:   h.y = 2.5f * wave(t, 3.6f); h.turn = .035f * wave(t, 7); break;
    case M_LISTEN: h.y = 1.5f * wave(t, 1.6f); h.turn = .03f * wave(t, 3.2f); h.sx = h.sy = 1 + .012f * wave(t, 1.6f); break;
    case M_THINK:  h.turn = .05f * wave(t, 4); h.x = 3 * wave(t, 4); h.y = 2 * wave(t, 2); break;
    case M_ACT:    h.y = -3 * fabsf(wave(t, .9f)); h.turn = .025f * wave(t, 1.8f); break;
    case M_SPEAK: {
      float talk = sinf(t * 15) + .8f * sinf(t * 9.7f);      // 말소리처럼 들쑥날쑥하게
      h.y = 2 * wave(t, .8f); h.turn = .035f * wave(t, 2.6f);
      lip = talk > .75f ? OPEN : talk > -.35f ? MID : HEAD;
      break;
    }
    case M_ASK:    h.turn = -.04f * ease(s / .4f) + .03f * wave(t, 2.4f); h.y = 2 * wave(t, 1.2f); break;
    case M_DONE: {                                           // 폴짝 뛴 뒤 이따금 윙크
      float hop = s < 1.5f ? fabsf(sinf(s * 6.2832f)) * (1 - s / 1.5f) : 0;
      h.y = -14 * hop + 2 * wave(t, 2.4f); h.sy = 1 + .04f * hop; h.turn = .035f * wave(t, 2.4f);
      eye = s > 1.8f && fmodf(s - 1.8f, 4) < 1.3f ? SHUT : HEAD;
      break;
    }
    default:       h.x = s < .5f ? 7 * sinf(s * 50) * (1 - s * 2) : 0; h.y = 3 * ease(s) + 1.5f * wave(t, 3); break;
  }
  if (before != M_COUNT && s < .22f) { float k = .07f * sinf(s / .22f * 3.1416f); h.sx += k; h.sy -= k; }   // 표정이 바뀔 때 말랑하게
  const Layer *set = layers[m];
  const Layer &prop = set[PROP];
  auto put = [&](const Layer &l, Pose p, bool over) {        // 얼굴과 함께 움직이는 그림
    float c = cosf(p.turn), n = sinf(p.turn);
    p.x = (p.x + c * l.x - n * l.y) * scale; p.y = (p.y + n * l.x + c * l.y) * scale;
    p.sx *= scale; p.sy *= scale;
    stamp(out, l, p, over);
  };
  put(set[HEAD], h, false);
  if (eye != HEAD) put(set[eye], h, false);
  if (lip != HEAD) put(set[lip], h, false);
  if (!prop.px) return;
  auto loose = [&](float dx, float dy, float size, float alpha, float turn = 0) {
    Pose p;
    p.x = ((prop.x) + dx) * scale; p.y = (prop.y + dy) * scale;
    p.sx = p.sy = size * scale; p.alpha = alpha * ease(s / .3f); p.turn = turn;
    stamp(out, prop, p, true);
  };
  if (m == M_LISTEN) {                                       // 소리 물결이 귀로 모여든다
    float k = fmodf(t, 1.1f) / 1.1f;
    loose(-4 * (1 - k), 0, 1.25f - .35f * k, sinf(k * 3.1416f));
  } else if (m == M_ACT) {                                   // 톱니가 돈다
    loose(0, 0, 1, 1, t * 1.6f);
  } else if (m == M_THINK || m == M_SLEEP) {                 // 방울과 Z 가 떠오른다
    float k = fmodf(t, 2.6f) / 2.6f;
    loose(3 * wave(t, 2.6f), 9 - 18 * k, .8f + .25f * k, fminf(1, 3.2f * sinf(k * 3.1416f)));
  } else if (m == M_SPEAK) {                                 // 소리 막대가 들쑥날쑥한다
    Pose p;
    p.x = prop.x * scale; p.y = prop.y * scale; p.sx = scale; p.sy = scale * (.75f + .3f * fabsf(sinf(t * 9) * cosf(t * 5.3f)));
    stamp(out, prop, p, true);
  } else if (m == M_DONE) loose(0, -3 * fabsf(wave(t, 1.4f)), .95f + .10f * wave(t, .9f), .75f + .25f * wave(t, .7f), .05f * wave(t, 1.8f));
  else loose(0, -5 * fabsf(wave(t, 1.3f)), 1 + .05f * wave(t, .65f), 1, .10f * wave(t, 1.3f));
}

// 준 그림을 그대로 보인다. 그림은 움직이거나 고치지 않고, 상태는 바깥 테두리 빛으로 알린다
static void plain(uint16_t *out, Mood m, float s, float t, float scale) {
  static const uint8_t LIGHT[M_COUNT][3] = {{0, 0, 0}, {0, 0, 0}, {30, 190, 255}, {165, 110, 255}, {30, 190, 255},
                                            {40, 230, 220}, {255, 180, 40}, {70, 230, 130}, {255, 60, 50}};
  const Layer &l = layers[m][CLIP].px ? layers[m][CLIP] : layers[m][HEAD];
  if (l.frames) play(out, l, (int)(s * 10) % l.frames, scale * (N - 24) / (l.w > l.h ? l.w : l.h));
  else {
    Pose p;
    p.x = l.x * scale; p.y = l.y * scale; p.sx = p.sy = scale;
    stamp(out, l, p, false);
  }
  if (m == M_SLEEP || m == M_IDLE) return;
  float power = m == M_SPEAK ? .35f + .6f * fabsf(sinf(t * 9) * cosf(t * 5.3f)) : .6f + .35f * wave(t, m == M_LISTEN ? 1.1f : 2);
  frameLight(out, N / 2.0f * scale, LIGHT[m], power * ease(s / .3f));
}
