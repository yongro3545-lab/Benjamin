// 큰 안경과 헤드셋을 쓴 꼬마 벤자민. 눈, 입, 팔, 몸짓으로 지금 상태를 알린다.
// 그림 파일 없이 점과 선으로 적은 그림을 매번 새로 그린다.
#include <string.h>
#include "draw.h"

static const int N = FACE_N;
static const float TAU = 6.2831853f;
static constexpr uint16_t rgb(int c) { return (c >> 8 & 0xF800) | (c >> 5 & 0x07E0) | (c >> 3 & 0x1F); }
static const uint16_t LINE = rgb(0x2B1A1E), SKIN = rgb(0xFFD8B0), SHADE = rgb(0xF2B184), HAIR = rgb(0x6B4029), HAIR2 = rgb(0x8E5A38), HAIR3 = rgb(0x4A2A1C),
                      SHIRT = rgb(0x7A35B8), SHIRT2 = rgb(0x5E2494), TRIM = rgb(0xFFC93C), PANTS = rgb(0xF58A1F), WHITE = 0xFFFF, NAVY = rgb(0x1B3A78), NAVY2 = rgb(0x4F8DF0),
                      AMBER = rgb(0xE09A1E), DARK = rgb(0x1C1420), MOUTH = rgb(0x8E2A3A), TONGUE = rgb(0xFF8C8C), SHOE = rgb(0x2A2E3A), SOLE = rgb(0xE8352E),
                      STEEL = rgb(0x39465A), CYAN = rgb(0x4FD8FF), BLUSH = rgb(0xFF9A8C);

// ── 색칠 도구 ──
static inline void mixIn(uint16_t &d, uint16_t c, int a) {   // a: 0~32
  if (a >= 32) { d = c; return; }
  uint32_t x = (d | (uint32_t)d << 16) & 0x07E0F81F, y = (c | (uint32_t)c << 16) & 0x07E0F81F;
  x = (x + ((y - x) * a >> 5)) & 0x07E0F81F;
  d = x | x >> 16;
}

static void fill(const V2 *q, int n, uint16_t c, float alpha = 1) {        // 한 줄을 넷으로 나눠 가장자리를 부드럽게
  static float cover[N + 2];
  float top = 1e9f, low = -1e9f;
  for (int i = 0; i < n; i++) { top = fminf(top, q[i].y); low = fmaxf(low, q[i].y); }
  int y0 = (int)fmaxf(0, top), y1 = (int)fminf(N - 1, low);
  for (int y = y0; y <= y1; y++) {
    int l = N, r = -1;
    for (int k = 0; k < 4; k++) {
      float sy = y + k * .25f + .125f, cross[24];
      int m = 0;
      for (int i = 0, j = n - 1; i < n; j = i++)
        if ((q[i].y > sy) != (q[j].y > sy) && m < 24) {
          float x = q[i].x + (q[j].x - q[i].x) * (sy - q[i].y) / (q[j].y - q[i].y);
          int w = m++;
          while (w && cross[w - 1] > x) { cross[w] = cross[w - 1]; w--; }
          cross[w] = x;
        }
      for (int i = 0; i + 1 < m; i += 2) {
        float a = fmaxf(0, cross[i]), b = fminf(N, cross[i + 1]);
        if (b <= a) continue;
        int ia = (int)a, ib = (int)b;
        if (r < 0) { memset(cover, 0, sizeof cover); }
        if (ia < l) l = ia;
        if (ib > r) r = ib;
        // 늘고 주는 곳만 적어 두고 나중에 더해 간다
        cover[ia] += 1 - (a - ia); cover[ia + 1] += a - ia;
        cover[ib] -= 1 - (b - ib); cover[ib + 1] -= b - ib;
      }
    }
    if (r < 0) continue;
    uint16_t *row = rowOf(y);
    float sum = 0, g = 8 * alpha;
    if (r > N - 1) r = N - 1;
    for (int x = l; x <= r; x++) {
      sum += cover[x];
      int a = (int)(sum * g + .5f);
      if (a > 0) mixIn(row[x], c, a);
    }
  }
}

static void pen(V2 a, V2 b, float half, uint16_t c, float alpha = 1) {      // 끝이 둥근 선
  float r = half + .7f;
  int x0 = (int)fmaxf(0, fminf(a.x, b.x) - r), x1 = (int)fminf(N - 1, fmaxf(a.x, b.x) + r + 1);
  int y0 = (int)fmaxf(0, fminf(a.y, b.y) - r), y1 = (int)fminf(N - 1, fmaxf(a.y, b.y) + r + 1);
  float dx = b.x - a.x, dy = b.y - a.y, q = dx * dx + dy * dy, iq = q > 1e-4f ? 1 / q : 0, in = half - .5f, in2 = in > 0 ? in * in : 0, g = 32 * alpha;
  for (int y = y0; y <= y1; y++) {
    uint16_t *row = rowOf(y);
    for (int x = x0; x <= x1; x++) {
      float px = x - a.x, py = y - a.y, t = (px * dx + py * dy) * iq;
      t = t < 0 ? 0 : t > 1 ? 1 : t;
      float ex = px - t * dx, ey = py - t * dy, d2 = ex * ex + ey * ey;
      if (d2 >= r * r) continue;
      if (d2 <= in2) { mixIn(row[x], c, (int)g); continue; }
      float k = half + .5f - sqrtf(d2);
      if (k > 0) mixIn(row[x], c, (int)((k > 1 ? 1 : k) * g));
    }
  }
}

// ── 자리 바꾸기 ──
struct Map {                                                 // 기울이고, 늘이고, 옮긴다
  float c, s, sx, sy, x, y;
  V2 operator()(float px, float py) const { px *= sx; py *= sy; return {x + px * c - py * s, y + px * s + py * c}; }
};
static float U = 1;                                          // 그림 한 칸의 크기
static V2 O;                                                 // 그림 한가운데

static Map within(const Map &m, float x, float y, float turn, float sx = 1, float sy = 1) {
  V2 o = m(x, y);
  float c = cosf(turn), s = sinf(turn);
  return {m.c * c - m.s * s, m.s * c + m.c * s, m.sx * sx, m.sy * sy, o.x, o.y};
}

struct Node { float x, y; bool sharp; };
static V2 pts[200];

static int curve(const Node *n, int count, const Map &m, int steps = 5) {  // 점을 부드럽게 잇는다. sharp 는 뾰족한 곳
  int k = 0;
  for (int i = 0; i < count; i++) {
    const Node &a = n[(i + count - 1) % count], &b = n[i], &c = n[(i + 1) % count], &d = n[(i + 2) % count];
    float bx = b.x + (b.sharp ? 0 : (c.x - a.x) / 6), by = b.y + (b.sharp ? 0 : (c.y - a.y) / 6);
    float cx = c.x - (c.sharp ? 0 : (d.x - b.x) / 6), cy = c.y - (c.sharp ? 0 : (d.y - b.y) / 6);
    for (int j = 0; j < steps && k < 200; j++) {
      float t = (float)j / steps, u = 1 - t, w0 = u * u * u, w1 = 3 * u * u * t, w2 = 3 * u * t * t, w3 = t * t * t;
      pts[k++] = m(b.x * w0 + bx * w1 + cx * w2 + c.x * w3, b.y * w0 + by * w1 + cy * w2 + c.y * w3);
    }
  }
  return k;
}

static void outline(int k, float w, uint16_t c) {
  for (int i = 0, j = k - 1; i < k; j = i++) pen(pts[j], pts[i], w * U, c);
}

static void blob(const Node *n, int count, const Map &m, uint16_t c, float w = 1.1f, uint16_t edge = LINE) {
  int k = curve(n, count, m);
  fill(pts, k, c);
  if (w > 0) outline(k, w, edge);
}

static void egg(const Map &m, float x, float y, float rx, float ry, uint16_t c, float alpha = 1, float w = 0, uint16_t edge = LINE) {
  const int k = 22;
  for (int i = 0; i < k; i++) pts[i] = m(x + rx * cosf(i * TAU / k), y + ry * sinf(i * TAU / k));
  fill(pts, k, c, alpha);
  if (w > 0) outline(k, w, edge);
}

// ── 몸짓 ──
enum Eye : uint8_t { OPEN, HAPPY, SHUT, DIZZY };
struct Pose {
  float roll, yaw, pitch, hx, hy;                            // 머리
  float lean, dy, squash;                                    // 몸
  float lx, ly, rx, ry;                                      // 두 손 (몸 가운데에서 잰 자리)
  float gx, gy, big, lid;                                    // 눈동자, 눈 크기, 뜬 정도
  float mw, mh, brow, tilt;                                  // 입 너비와 벌림, 눈썹 높이와 기울기
};
static const int POSE_N = sizeof(Pose) / sizeof(float);
static Pose at_ = {0, 0, 0, 0, 0, 0, 0, 1, -34, 44, 34, 44, 0, 0, 1, 1, 8, 2, 0, 0};
static Eye eye = SHUT;
static Mood was = M_COUNT;

static Pose pose(Mood m, float s, float t, Eye *look) {
  uint32_t beat = (uint32_t)(t / 2.9f);
  float in = fmodf(t, 2.9f), breath = sinf(t * 2.1f);
  Pose p = {.03f * sinf(t * .8f), .08f * sinf(t * .6f), 0, 0, .8f * breath, 0, 0, 1 + .010f * breath, -35, 45, 35, 45, 0, 0, 1, 1, 9, 5, 0, 0};
  *look = OPEN;
  bool blink = in < .14f || (in > .3f && in < .42f && hash(beat) > .7f);
  switch (m) {
    case M_SLEEP:
      *look = SHUT; p.roll = .16f + .03f * sinf(t * 1.2f); p.pitch = .55f; p.hy = 5 + 2.5f * sinf(t * 1.2f); p.squash = .985f + .02f * sinf(t * 1.2f);
      p.mw = 4; p.mh = 1.5f; p.lx = -30; p.ly = 50; p.rx = 30; p.ry = 50; p.brow = -1;
      break;
    case M_IDLE: {
      float h = hash(beat / 2 + 3);
      p.lx = -27; p.ly = 40;                                 // 한 손은 허리에
      if (h > .75f) { p.yaw = -.7f; p.gx = -.7f; }
      else if (h > .55f) { p.yaw = .7f; p.gx = .7f; p.gy = -.3f; }
      else if (h > .35f) { p.rx = 48; p.ry = -6 ; p.rx += 7 * sinf(t * 11); p.roll = .09f; p.mh = 9; *look = HAPPY; blink = false; }      // 손 흔들기
      else { p.mw = 11; p.mh = 7; }
      break;
    }
    case M_LISTEN:                                           // 귀에 손을 대고 몸을 기울인다
      p.roll = .17f + .03f * sinf(s * 3); p.yaw = -.35f; p.hx = 5; p.lean = .09f; p.rx = 51; p.ry = -30 + 1.5f * sinf(s * 6); p.lx = -29; p.ly = 42;
      p.big = 1.12f; p.gx = .55f; p.mw = 5; p.mh = 4; p.brow = 3;
      break;
    case M_THINK:                                            // 턱을 괴고 위를 본다
      p.roll = -.12f + .04f * sinf(s * 1.5f); p.yaw = .35f; p.pitch = -.35f; p.gx = .6f; p.gy = -.9f; p.rx = 17 + 1.5f * sinf(s * 5); p.ry = 4; p.lx = 6; p.ly = 33;
      p.mw = 5; p.mh = .2f; p.brow = 2; p.tilt = .18f;
      break;
    case M_ACT:                                              // 빛나는 자판을 두드린다
      p.pitch = .42f; p.gy = .65f; p.gx = .5f * sinf(s * 3); p.lean = .01f; p.hy = 1.5f + .9f * sinf(s * 16);
      p.lx = -15 + 4 * sinf(s * 5); p.ly = 43 + 4 * sinf(s * 19); p.rx = 15 + 4 * sinf(s * 4 + 1); p.ry = 43 + 4 * sinf(s * 17 + 2);
      p.mw = 6; p.mh = 1.2f; p.tilt = -.30f; p.brow = -2; blink = in < .1f;
      break;
    case M_SPEAK: {
      float talk = fabsf(sinf(s * 7.5f)) * (.55f + .45f * sinf(s * 2.3f + 1));
      p.mw = 9 + 3 * sinf(s * 5); p.mh = 2 + 10 * talk; p.hy = -1.5f * talk; p.roll = .07f * sinf(s * 2.1f); p.yaw = .35f * sinf(s * 1.2f);
      p.rx = 43 + 3 * sinf(s * 3.3f); p.ry = 18 + 6 * sinf(s * 4.1f); p.lx = -40 + 3 * sinf(s * 2.7f); p.ly = 30 + 6 * sinf(s * 3.4f + 2); p.brow = 1 + talk;
      break;
    }
    case M_ASK:                                              // 손을 번쩍 들고 묻는다
      p.rx = 42 + 2 * sinf(s * 7); p.ry = -62 - 5 * fabsf(sinf(s * 3.2f)); p.dy = -4 * fabsf(sinf(s * 3.2f)); p.roll = .10f * sinf(s * 1.6f); p.big = 1.1f; p.mw = 8; p.mh = 7; p.brow = 3;
      p.lx = -27; p.ly = 40;
      break;
    case M_DONE: {                                           // 만세하며 뛴다
      float f = s < 2.2f ? 1 : .35f, hop = fabsf(sinf(s * 5.2f));
      *look = HAPPY; blink = false; p.dy = -20 * hop * f; p.squash = 1 + (hop - .45f) * .10f * f; p.mw = 12; p.mh = 12; p.brow = 3;
      if (s < 2.2f) { p.lx = -46; p.ly = -38 + 6 * sinf(s * 21); p.rx = 46; p.ry = -38 - 6 * sinf(s * 21); }
      else { p.rx = 44; p.ry = -8 + 4 * sinf(s * 9); p.lx = -27; p.ly = 40; p.roll = .08f * sinf(s * 2.4f); }
      break;
    }
    case M_ERROR:                                            // 눈이 빙글빙글 돈다
      *look = DIZZY; p.roll = .17f * sinf(s * 3.1f); p.hx = 5 * sinf(s * 3.1f + .6f); p.lean = .05f * sinf(s * 3.1f - .6f); p.mw = 9; p.mh = 3.5f; p.tilt = .35f; p.brow = 1;
      p.lx = -42 + 3 * sinf(s * 6); p.ly = 30; p.rx = 42 + 3 * sinf(s * 6 + 1); p.ry = 30;
      break;
    default: break;
  }
  if (blink && *look == OPEN) p.lid = .06f;
  return p;
}

// ── 몸 ──
static void arm(const Map &b, float side, float hx, float hy) {
  V2 s = {side * 20.0f, 13}, h = {hx, hy};
  float dx = h.x - s.x, dy = h.y - s.y, d = sqrtf(dx * dx + dy * dy), L = 21;
  if (d > 2 * L - .5f) { float long_ = d / 2; L = long_ + .3f; }             // 만화처럼 조금 늘어난다
  float k = sqrtf(fmaxf(0, L * L - d * d / 4)), nx = -dy / (d + 1e-3f), ny = dx / (d + 1e-3f);
  float out = (nx * side - ny * .2f) > 0 ? 1 : -1;            // 팔꿈치는 바깥쪽
  V2 e = {s.x + dx / 2 + nx * k * out, s.y + dy / 2 + ny * k * out};
  V2 S = b(s.x, s.y), E = b(e.x, e.y), H = b(h.x, h.y), M = b(s.x + (e.x - s.x) * .62f, s.y + (e.y - s.y) * .62f);
  pen(S, E, 5.3f * U, LINE); pen(E, H, 5.0f * U, LINE); pen(H, H, 7.2f * U, LINE);
  pen(S, E, 4.2f * U, SKIN); pen(E, H, 3.9f * U, SKIN); pen(H, H, 6.1f * U, SKIN);
  pen(S, M, 8.0f * U, LINE); pen(S, M, 6.9f * U, SHIRT);
  V2 t0 = b(s.x + (e.x - s.x) * .58f, s.y + (e.y - s.y) * .58f), d2 = {M.x - S.x, M.y - S.y};
  float q = 1 / sqrtf(d2.x * d2.x + d2.y * d2.y + 1e-3f);
  V2 w = {-d2.y * q * 5.6f * U, d2.x * q * 5.6f * U};
  float f = 5.0f * U * q;
  pen({t0.x + w.x + d2.x * f, t0.y + w.y + d2.y * f}, {t0.x - w.x + d2.x * f, t0.y - w.y + d2.y * f}, 1.5f * U, TRIM);
  V2 tip = {H.x + (H.x - E.x) * .22f, H.y + (H.y - E.y) * .22f};
  pen({H.x, H.y}, tip, 3.2f * U, SKIN);
}

static void legs(const Map &ground, const Map &b) {
  for (int i = -1; i <= 1; i += 2) {
    V2 hip = b(i * 12.0f, 70), foot = ground(i * 14.0f, 98), mid = {hip.x + (foot.x - hip.x) * .45f, hip.y + (foot.y - hip.y) * .45f};
    pen(hip, foot, 7.0f * U, LINE); pen(hip, foot, 5.9f * U, SKIN);
    pen(mid, foot, 7.0f * U, LINE); pen(mid, foot, 5.9f * U, SHIRT);
    pen({mid.x - 4.8f * U, mid.y + 1.5f * U}, {mid.x + 4.8f * U, mid.y + 1.5f * U}, 1.3f * U, WHITE);
    Map f = within(ground, i * 14.0f, 98, 0, i, 1);
    static const Node shoe[] = {{-9, -4}, {-9, 8}, {4, 9}, {19, 8}, {18, 0}, {8, -5}, {0, -8}};
    blob(shoe, 7, f, SHOE);
    pen(f(-8, 8.2f), f(18, 8.2f), 2.3f * U, SOLE);
    pen(f(5, -3), f(9, 2), 1.1f * U, WHITE); pen(f(1, -2), f(5, 3), 1.1f * U, CYAN);
  }
}

static void torso(const Map &b) {
  static const Node pants[] = {{-24, 50, true}, {-26, 77, true}, {-3, 78, true}, {0, 68, true}, {3, 78, true}, {26, 77, true}, {24, 50, true}};
  blob(pants, 7, b, PANTS);
  static const Node shirt[] = {{-12, 2}, {-24, 9}, {-25, 32}, {-29, 58, true}, {0, 61}, {29, 58, true}, {25, 32}, {24, 9}, {12, 2}};
  blob(shirt, 9, b, SHIRT);
  static const Node fold[] = {{17, 20}, {22, 34}, {27, 57, true}, {14, 59, true}, {18, 40}};
  blob(fold, 5, b, SHIRT2, 0);
  pen(b(-28, 56.5f), b(0, 59.3f), 1.7f * U, TRIM); pen(b(0, 59.3f), b(28, 56.5f), 1.7f * U, TRIM);
  // 벤자민의 B
  static const V2 B[] = {{-7, 20}, {2, 20}, {6.5f, 23}, {6.5f, 28}, {2, 31.5f}, {-5, 31.5f}, {3, 31.5f}, {8.5f, 35}, {8.5f, 41}, {3, 45}, {-7, 45}, {-7, 20}};
  for (int i = 0; i + 1 < 12; i++) pen(b(B[i].x, B[i].y), b(B[i + 1].x, B[i + 1].y), 2.5f * U, WHITE);
}

// ── 머리 ──
static void hairBack(const Map &h, float sway) {
  Node n[] = {{-49, -18}, {-40, -44}, {0, -55}, {40, -44}, {49, -18}, {53, 8}, {52 + sway, 36}, {55 + sway * 1.5f, 52, true}, {44 + sway, 47}, {41 + sway * 1.4f, 60, true},
              {28 + sway, 48}, {0, 42}, {-28 + sway, 48}, {-41 + sway * 1.4f, 60, true}, {-44 + sway, 47}, {-55 + sway * 1.5f, 52, true}, {-53 + sway, 36}, {-53, 8}};
  blob(n, 18, h, HAIR3);
}

static void oneEye(const Map &f, float side, const Pose &p, float t) {
  float x = side * 19.6f, y = 3;
  switch (eye) {
    case HAPPY:
      for (int i = 0; i < 8; i++) {
        float a = .5f * TAU + i * .5f * TAU / 8, b = a + .5f * TAU / 8;
        pen(f(x + 9 * cosf(a), y + 4 + 9 * sinf(a)), f(x + 9 * cosf(b), y + 4 + 9 * sinf(b)), 1.9f * U, DARK);
      }
      return;
    case SHUT:
      for (int i = 0; i < 6; i++) {
        float a = .08f * TAU + i * .34f * TAU / 6, b = a + .34f * TAU / 6;
        pen(f(x + 10 * cosf(a), y - 3 + 7 * sinf(a)), f(x + 10 * cosf(b), y - 3 + 7 * sinf(b)), 1.6f * U, DARK);
      }
      return;
    case DIZZY: {
      egg(f, x, y, 11, 12, WHITE, 1, .9f);
      V2 a = f(x, y);
      for (int i = 1; i <= 26; i++) {
        float r = i * .36f, w = side * (i * .52f) - t * 7;
        V2 b = f(x + r * cosf(w), y + r * sinf(w));
        pen(a, b, 1.1f * U, DARK);
        a = b;
      }
      return;
    }
    default: break;
  }
  float ry = 13 * p.big * p.lid, rx = 11 * p.big;
  if (p.lid < .25f) { pen(f(x - 10, y + 2), f(x + 10, y + 2), 1.6f * U, DARK); return; }
  egg(f, x, y, rx, ry, WHITE, 1, .9f);
  float ix = x + p.gx * 3.6f, iy = y + p.gy * 4 + 1;
  egg(f, ix, iy, 7.2f * p.big, 9.2f * p.big * p.lid, AMBER, 1, .6f);
  egg(f, ix, iy + .5f, 4.4f * p.big, 6.2f * p.big * p.lid, DARK);
  egg(f, ix - 2.6f, iy - 4 * p.lid, 2.7f, 3.2f * p.lid, WHITE);
  egg(f, ix + 2.8f, iy + 3.6f * p.lid, 1.5f, 1.7f * p.lid, WHITE, .9f);
}

static void glasses(const Map &f, const Pose &p, float t) {
  static const Node lens[] = {{-18, -8}, {-11, -17}, {11, -17}, {18, -8}, {18, 8}, {11, 17}, {-11, 17}, {-18, 8}};
  for (int i = -1; i <= 1; i += 2) {
    Map g = within(f, i * 20.2f, 3, 0);
    pen(f(i * 38.0f, 0), f(i * 47.0f, -3 + p.pitch * 4), 2.1f * U, NAVY);
    int k = curve(lens, 8, g, 4);
    outline(k, 3.2f, DARK);
    k = curve(lens, 8, g, 4);
    outline(k, 2.3f, NAVY);
    pen(g(-9, -17), g(6, -17), .8f * U, NAVY2);
    float z = fmodf(t * .45f + (i > 0 ? .12f : 0), 1.6f);    // 렌즈를 스치는 빛
    if (z < 1) {
      float x = -14 + 24 * z;
      pen(g(x + 4, -11), g(x - 3, 10), 1.4f * U, CYAN, .5f * sinf(z * TAU / 2));
    }
    pen(g(8, -10), g(11, -7), 1.2f * U, WHITE, .8f);
  }
  pen(f(-3, 0), f(3, 0), 2.6f * U, DARK); pen(f(-3, 0), f(3, 0), 1.7f * U, NAVY);
}

static void mouth(const Map &f, const Pose &p) {
  float w = p.mw, h = p.mh, y = 26;
  if (eye == DIZZY) {                                        // 물결 입
    for (int i = -4; i < 4; i++) pen(f(i * 2.7f, y + 2 + 2.2f * sinf(i * 1.7f)), f((i + 1) * 2.7f, y + 2 + 2.2f * sinf((i + 1) * 1.7f)), 1.2f * U, LINE);
    return;
  }
  if (h < 1.6f) {
    for (int i = -3; i < 3; i++) {
      float a = i / 3.0f, b = (i + 1) / 3.0f;
      pen(f(a * w, y + 2.4f * (1 - a * a)), f(b * w, y + 2.4f * (1 - b * b)), 1.2f * U, LINE);
    }
    return;
  }
  Node m[] = {{-w, y - 1, true}, {-w * .8f, y + h * .6f}, {0, y + h}, {w * .8f, y + h * .6f}, {w, y - 1, true}, {0, y + .6f}};
  blob(m, 6, f, MOUTH);
  if (h > 5) egg(f, 0, y + h * .74f, w * .52f, h * .20f, TONGUE);
  if (h > 4) pen(f(-w * .6f, y + 1.3f), f(w * .6f, y + 1.3f), .9f * U, WHITE);
}

static void hairFront(const Map &h, float yaw) {
  float k = yaw * 4;
  Node n[] = {{-49, 12, true}, {-52, -14}, {-43, -42}, {0, -56}, {43, -42}, {52, -14}, {49, 12, true}, {42, -8}, {36 + k, -3, true}, {30 + k, -20}, {20 + k, -9, true}, {12 + k, -24},
              {3 + k, -11, true}, {-7 + k, -25}, {-17 + k, -9, true}, {-25 + k, -21}, {-34 + k, -4, true}, {-41, -10}};
  blob(n, 18, h, HAIR);
  for (int i = 0; i < 9; i++) {                              // 머릿결의 윤기: 끊어진 띠
    if (i == 3 || i == 7) continue;
    float a = -2.45f + i * .19f, b = a + .15f;
    pen(h(41 * cosf(a) + k, 40 * sinf(a) + 1), h(41 * cosf(b) + k, 40 * sinf(b) + 1), 2.3f * U, HAIR2);
  }
  static const float part[][4] = {{-24, -21, -28, -36}, {3, -24, 4, -40}, {26, -20, 31, -35}};
  for (auto &q : part) pen(h(q[0] + k, q[1]), h(q[2] + k * .6f, q[3]), .8f * U, HAIR3);
  Node tuft[] = {{-8, -54, true}, {-5, -66}, {6, -74, true}, {4, -64}, {17, -67, true}, {9, -53, true}};
  blob(tuft, 6, h, HAIR);
}

static void headset(const Map &h, const Pose &p, float glow) {
  for (int i = 0; i < 10; i++) {                             // 머리띠
    float a = -2.93f + i * .272f, b = a + .272f;
    V2 A = h(53 * cosf(a), 58 * sinf(a) + 1), B = h(53 * cosf(b), 58 * sinf(b) + 1);
    pen(A, B, 2.9f * U, DARK); pen(A, B, 1.8f * U, STEEL);
  }
  for (int i = -1; i <= 1; i += 2) {
    Map c = within(h, i * 52.0f - p.yaw * 3, 5, 0);
    egg(c, 0, 0, 7.5f, 13, STEEL, 1, 1.2f);
    egg(c, i * 1.5f, 0, 4.2f, 8, DARK);
    V2 a = c(i * 1.5f, -5), b = c(i * 1.5f, 5);
    pen(a, b, 1.5f * U, CYAN);
    stroke(light, a, b, 1.0f * U, (4 + 5 * glow) * U, 110 + 120 * glow);
  }
}

static void head(const Map &b, const Pose &p, Mood m, float s, float t) {
  Map h = within(b, p.hx, -38 + p.hy, p.roll);
  float fx = p.yaw * 7, fy = p.pitch * 7;
  Map f = within(h, fx, fy, 0, 1 - fabsf(p.yaw) * .05f, 1 - fabsf(p.pitch) * .04f);
  static const Node face[] = {{-41, -12}, {-41, 10}, {-31, 31}, {-12, 41}, {12, 41}, {31, 31}, {41, 10}, {41, -12}, {30, -40}, {0, -48}, {-30, -40}};
  blob(face, 11, h, SKIN);
  egg(f, -30, 22, 6.5f, 4, BLUSH, .55f); egg(f, 30, 22, 6.5f, 4, BLUSH, .55f);
  pen(f(-1.5f, 16), f(1.5f, 16.6f), .9f * U, SHADE);
  mouth(f, p);
  oneEye(f, -1, p, t); oneEye(f, 1, p, t);
  glasses(f, p, t);
  hairFront(h, p.yaw);
  for (int i = -1; i <= 1; i += 2)                           // 눈썹은 앞머리 위에 그려 표정이 또렷하다
    pen(f(i * 12.0f, -18.5f - p.brow - p.tilt * 9), f(i * 26.0f, -19.5f - p.brow + p.tilt * 9), 1.7f * U, DARK);
  headset(h, p, m == M_LISTEN ? .5f + .5f * sinf(s * 8) : m == M_SPEAK ? p.mh / 12 : .1f);
  if (m == M_SLEEP) {                                        // 콧방울이 부풀었다 줄어든다
    float r = 5 + 4.5f * sinf(t * 1.2f);
    egg(f, 7 + r * .7f, 17 + r * .4f, r, r, rgb(0xBFEFFF), .55f, .7f, CYAN);
    egg(f, 7 + r * .4f, 17, r * .25f, r * .25f, WHITE, .9f);
  }
}

static void keyboard(const Map &b, float s) {                // 떠 있는 빛 자판
  float in = ease(s * 4);
  V2 q[4] = {b(-34 * in, 50), b(34 * in, 50), b(42 * in, 66), b(-42 * in, 66)};
  fill(q, 4, rgb(0x0E4A78), .72f);
  for (int i = 0, j = 3; i < 4; j = i++) stroke(light, q[j], q[i], .8f * U, 4 * U, 200);
  for (int r = 0; r < 3; r++)
    for (int c = 0; c < 9; c++) {
      float y = 53.5f + r * 4.6f, w = (35 + r * 2.3f) * in, x = -w + (c + .5f) * 2 * w / 9;
      bool hit = hash((uint32_t)(s * 9) * 31 + r * 9 + c) > .86f;
      pen(b(x - 1.6f, y), b(x + 1.6f, y), 1.1f * U, hit ? WHITE : rgb(0x49B8FF), hit ? 1 : .8f);
    }
}

void kidDraw(Mood m, float s, float t, float dt, float scale) {
  Eye look;
  Pose to = pose(m, s, t, &look);
  float *a = (float *)&at_, *b = (float *)&to, k = was == M_COUNT ? 1 : 1 - expf(-dt * 13), fast = was == M_COUNT ? 1 : 1 - expf(-dt * 30);
  for (int i = 0; i < POSE_N; i++) {
    bool quick = (i >= 6 && i <= 11 && (m == M_ACT || m == M_DONE || m == M_IDLE)) || i == 15 || i == 17;
    a[i] += (b[i] - a[i]) * (quick ? fast : k);
  }
  eye = look;
  was = m;
  const Pose &p = at_;
  U = scale;
  O = {N / 2.0f, N / 2.0f + 6 * scale};
  Map ground = {1, 0, scale, scale, O.x, O.y + p.dy * scale * .9f};
  Map root = {1, 0, scale, scale * p.squash, O.x, O.y + p.dy * scale + (1 - p.squash) * 90 * scale};
  Map b0 = within(root, 0, 90, p.lean);
  Map body_ = within(b0, 0, -90, 0);
  Map h = within(body_, p.hx, -38 + p.hy, p.roll);
  hairBack(h, -p.roll * 26 + 1.5f * sinf(t * 1.7f) - p.hx * .5f);
  legs(ground, body_);
  bool high = p.ly < 8, highR = p.ry < 8;                    // 든 손은 얼굴 앞에, 내린 손은 뒤에
  if (!high) arm(body_, -1, p.lx, p.ly);
  if (!highR) arm(body_, 1, p.rx, p.ry);
  torso(body_);
  bool front = p.lx > -32, frontR = p.rx < 32;               // 몸 앞으로 온 손은 옷 위에
  if (!high && front) arm(body_, -1, p.lx, p.ly);
  if (!highR && frontR) arm(body_, 1, p.rx, p.ry);
  head(body_, p, m, s, t);
  if (high) arm(body_, -1, p.lx, p.ly);
  if (highR) arm(body_, 1, p.rx, p.ry);
  if (m == M_ACT) {
    keyboard(body_, s);
    arm(body_, -1, p.lx, p.ly);
    arm(body_, 1, p.rx, p.ry);
  }
}
