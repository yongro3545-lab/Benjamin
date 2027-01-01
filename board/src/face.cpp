// 홀로그램 헬멧: 그물로 만든 3차원 얼굴, 도는 눈금 고리, 기분마다 다른 눈과 몸짓.
// 그림 파일을 쓰지 않고 모두 여기서 계산해 그린다. 밝기 두 장(몸, 빛)을 그린 뒤 한 번에 색을 입힌다.
#include <math.h>
#include <stdlib.h>
#include <string.h>
#include "draw.h"
FaceStyle faceStyle = F_KID;
int faceFast = 0;                                            // 빠른 메모리에 잡힌 장수 (0~2)
#ifdef ARDUINO
  #include <esp_heap_caps.h>
  static uint8_t *room(size_t n) {
    void *p = heap_caps_aligned_alloc(16, n, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    faceFast += p != nullptr;
    return (uint8_t *)(p ? p : heap_caps_aligned_alloc(16, n, MALLOC_CAP_SPIRAM));
  }
#else
  static uint8_t *room(size_t n) { return (uint8_t *)malloc(n); }
#endif

static const int N = FACE_N;
static const float PI_ = 3.14159265f, TAU = 2 * PI_;
uint8_t *body, *light;                                // 몸(은빛)과 빛(눈, 신호)
struct V3 { float x, y, z; };

// ── 헬멧 (오른쪽 반만 적고 왼쪽은 뒤집어 만든다) ──
static const V3 HALF_V[] = {
  {0, 1.28f, .05f}, {0, 1.08f, .62f}, {.44f, 1.14f, .36f}, {.78f, .90f, .06f},                              // 0-3 정수리
  {0, .66f, .98f}, {.46f, .74f, .84f}, {.86f, .56f, .40f},                                                // 4-6 이마
  {0, .26f, 1.12f}, {.46f, .40f, 1.00f}, {.84f, .52f, .58f},                                               // 7-9 눈썹
  {.17f, .02f, 1.07f}, {.76f, .18f, .70f},                                                                // 10-11 눈 아래
  {1.02f, .34f, .12f}, {1.05f, -.22f, .10f},                                                               // 12-13 옆
  {0, -.20f, 1.12f}, {.26f, -.34f, 1.06f}, {.80f, -.26f, .70f},                                             // 14-16 볼
  {0, -.56f, 1.08f}, {.36f, -.60f, .96f}, {.76f, -.80f, .56f}, {.96f, -.64f, .10f},                           // 17-20 입과 턱선
  {0, -1.14f, .90f}, {.38f, -1.12f, .80f}, {.66f, -1.02f, .44f},                                           // 21-23 턱끝
  {0, 1.20f, -.55f}, {.80f, .80f, -.50f}, {.98f, .20f, -.50f}, {.92f, -.60f, -.45f}};                         // 24-27 뒤
static const int HALF_N = sizeof HALF_V / sizeof *HALF_V;
// 세 꼭짓점과 판 번호. 판 번호가 다른 곳의 경계는 밝은 이음선이 된다
static const uint8_t HALF_T[][4] = {
  {0, 2, 1, 0}, {0, 3, 2, 1}, {1, 2, 5, 0}, {1, 5, 4, 0}, {2, 3, 6, 1}, {2, 6, 5, 1}, {4, 5, 8, 0}, {4, 8, 7, 0}, {5, 6, 9, 2}, {5, 9, 8, 2},
  {7, 8, 10, 3}, {8, 11, 10, 3}, {8, 9, 11, 3}, {9, 6, 12, 4}, {9, 12, 11, 4}, {3, 12, 6, 1}, {7, 10, 14, 5}, {10, 15, 14, 5}, {10, 11, 16, 6}, {10, 16, 15, 6},
  {11, 12, 13, 4}, {11, 13, 16, 4}, {14, 15, 17, 5}, {15, 18, 17, 7}, {15, 16, 19, 6}, {15, 19, 18, 6}, {16, 13, 20, 8}, {16, 20, 19, 8},
  {17, 18, 22, 7}, {17, 22, 21, 7}, {18, 19, 23, 8}, {18, 23, 22, 8}, {19, 20, 23, 8},
  {0, 24, 25, 1}, {0, 25, 3, 1}, {3, 25, 26, 9}, {3, 26, 12, 9}, {12, 26, 13, 9}, {13, 26, 27, 9}, {13, 27, 20, 9}};
static const int HALF_TN = sizeof HALF_T / sizeof *HALF_T;

static const int MAXV = 400, MAXT = 2 * HALF_TN * 4, MAXE = 700;
static V3 vert[MAXV], turned[MAXV];
static V2 flat[MAXV];
static int vertN = 0, triN = 0, edgeN = 0;
struct Tri { uint16_t a, b, c; uint8_t plate; };
struct Edge { uint16_t a, b; uint16_t t0, t1; uint8_t seam; };
static Tri *tri;
static Edge *edge;
static uint8_t *facing;
static uint16_t *order;

static int addV(V3 p) {
  for (int i = 0; i < vertN; i++)
    if (fabsf(vert[i].x - p.x) + fabsf(vert[i].y - p.y) + fabsf(vert[i].z - p.z) < 1e-3f) return i;
  vert[vertN] = p;
  return vertN++;
}

static V3 middle(V3 a, V3 b) {                               // 가운데를 조금 부풀려 둥글게 한다
  V3 m = {(a.x + b.x) / 2, (a.y + b.y) / 2, (a.z + b.z) / 2};
  float d = (a.x - b.x) * (a.x - b.x) + (a.y - b.y) * (a.y - b.y) + (a.z - b.z) * (a.z - b.z);
  float k = 1 + d * .045f;
  return {m.x * k, m.y * k, m.z * k};
}

static void addEdge(int a, int b, int t, bool inner) {
  if (a > b) { int c = a; a = b; b = c; }
  for (int i = 0; i < edgeN; i++)
    if (edge[i].a == a && edge[i].b == b) {
      edge[i].t1 = t;
      if (!inner) edge[i].seam = tri[edge[i].t0].plate != tri[t].plate;
      return;
    }
  if (edgeN < MAXE) edge[edgeN++] = {(uint16_t)a, (uint16_t)b, (uint16_t)t, (uint16_t)t, 0};
}

static void build() {
  for (int side = 0; side < 2; side++)
    for (int i = 0; i < HALF_TN; i++) {
      V3 p[3];
      for (int j = 0; j < 3; j++) {
        p[j] = HALF_V[HALF_T[i][j]];
        if (side) p[j].x = -p[j].x;
      }
      if (side) { V3 t = p[1]; p[1] = p[2]; p[2] = t; }
      V3 ab = middle(p[0], p[1]), bc = middle(p[1], p[2]), ca = middle(p[2], p[0]);
      int a = addV(p[0]), b = addV(p[1]), c = addV(p[2]), d = addV(ab), e = addV(bc), f = addV(ca);
      // 판 0, 3, 5, 7 은 가운데를 지나 좌우가 한 판이다
      int k = HALF_T[i][3];
      uint8_t plate = k == 0 || k == 3 || k == 5 || k == 7 ? k : k + side * 20;
      const int t[4][3] = {{a, d, f}, {d, b, e}, {f, e, c}, {d, e, f}};
      for (auto &q : t) tri[triN++] = {(uint16_t)q[0], (uint16_t)q[1], (uint16_t)q[2], plate};
    }
  for (int i = 0; i < triN; i++) {
    addEdge(tri[i].a, tri[i].b, i, false);
    addEdge(tri[i].b, tri[i].c, i, false);
    addEdge(tri[i].c, tri[i].a, i, false);
  }
}

// ── 그리기 도구 ──
static bool colour = false;                                  // 꼬마는 색을 바로 칠하므로 빛도 그 위에 얹는다
static uint16_t inkBody[256], inkLight[256];

static inline void lay(const uint8_t *p, int x, int y, int v) {      // 색마다 더 밝은 쪽을 남긴다
  uint16_t &d = rowOf(y)[x], c = (p == body ? inkBody : inkLight)[v > 255 ? 255 : v];
  uint16_t r = (d & 0xF800) > (c & 0xF800) ? d & 0xF800 : c & 0xF800, g = (d & 0x07E0) > (c & 0x07E0) ? d & 0x07E0 : c & 0x07E0, b = (d & 0x1F) > (c & 0x1F) ? d & 0x1F : c & 0x1F;
  d = r | g | b;
}

static inline void add(uint8_t *p, int x, int y, int v) {
  if ((unsigned)x >= (unsigned)N || (unsigned)y >= (unsigned)N || v <= 0) return;
  if (colour) { lay(p, x, y, v); return; }
  uint8_t &d = p[y * N + x];
  int s = d + v;
  d = s > 255 ? 255 : s;
}

static void line(uint8_t *p, V2 a, V2 b, float v) {          // 가장자리가 부드러운 1점 굵기
  float dx = b.x - a.x, dy = b.y - a.y;
  bool steep = fabsf(dy) > fabsf(dx);
  float len = steep ? fabsf(dy) : fabsf(dx);
  int n = (int)len + 1;
  if (n > 2 * N) return;
  float sx = dx / n, sy = dy / n, x = a.x, y = a.y;
  for (int i = 0; i < n; i++, x += sx, y += sy) {
    float m = (steep ? x : y) + 1024;                        // 음수여도 내림이 되게
    int k = (int)m, w = (int)((m - k) * v), o = (int)((steep ? y : x) + 1024) - 1024;
    k -= 1024;
    if (steep) { add(p, k, o, (int)v - w); add(p, k + 1, o, w); }
    else { add(p, o, k, (int)v - w); add(p, o, k + 1, w); }
  }
}

static inline void most(uint8_t *p, int x, int y, int v) {   // 겹친 곳이 구슬처럼 밝아지지 않게 큰 값만 남긴다
  if (colour) { if (v > 0) lay(p, x, y, v); return; }
  uint8_t &d = p[y * N + x];
  if (v > d) d = v > 255 ? 255 : v;
}

// 굵기와 번짐이 있는 선. 점을 찍을 때는 양 끝을 같게 준다
void stroke(uint8_t *p, V2 a, V2 b, float half, float glow, float v) {
  float r = half + glow;
  int x0 = (int)fmaxf(0, fminf(a.x, b.x) - r), x1 = (int)fminf(N - 1, fmaxf(a.x, b.x) + r + 1);
  int y0 = (int)fmaxf(0, fminf(a.y, b.y) - r), y1 = (int)fminf(N - 1, fmaxf(a.y, b.y) + r + 1);
  float dx = b.x - a.x, dy = b.y - a.y, q = dx * dx + dy * dy, iq = q > 1e-4f ? 1 / q : 0;
  for (int y = y0; y <= y1; y++)
    for (int x = x0; x <= x1; x++) {
      float px = x - a.x, py = y - a.y, t = (px * dx + py * dy) * iq;
      t = t < 0 ? 0 : t > 1 ? 1 : t;
      float ex = px - t * dx, ey = py - t * dy, d2 = ex * ex + ey * ey;
      if (d2 >= r * r) continue;
      float d = sqrtf(d2) - half;
      if (d <= 0) most(p, x, y, (int)v);
      else {
        float g = 1 - d / glow;
        most(p, x, y, (int)(d < 1 ? v * (1 - d * .6f) : v * .4f * g * g));
      }
    }
}

static void dotAt(uint8_t *p, V2 c, float half, float glow, float v) { stroke(p, c, c, half, glow, v); }

static void arc(uint8_t *p, V2 c, float r, float from, float span, float half, float v) {
  int n = (int)(span * r / 7) + 1;
  V2 a = {c.x + r * cosf(from), c.y + r * sinf(from)};
  for (int i = 1; i <= n; i++) {
    float t = from + span * i / n;
    V2 b = {c.x + r * cosf(t), c.y + r * sinf(t)};
    if (half <= .6f) line(p, a, b, v);
    else stroke(p, a, b, half, 1.2f, v);
    a = b;
  }
}

static void fillTri(V2 a, V2 b, V2 c, int v) {               // 뒤의 것을 덮어 속이 비쳐 보이지 않게 한다
  if (a.y > b.y) { V2 t = a; a = b; b = t; }
  if (b.y > c.y) { V2 t = b; b = c; c = t; }
  if (a.y > b.y) { V2 t = a; a = b; b = t; }
  int y0 = (int)fmaxf(0, ceilf(a.y)), y1 = (int)fminf(N - 1, floorf(c.y));
  for (int y = y0; y <= y1; y++) {
    float l = a.x + (c.x - a.x) * (y - a.y) / fmaxf(1e-3f, c.y - a.y);
    float r = y < b.y ? a.x + (b.x - a.x) * (y - a.y) / fmaxf(1e-3f, b.y - a.y) : b.x + (c.x - b.x) * (y - b.y) / fmaxf(1e-3f, c.y - b.y);
    if (l > r) { float t = l; l = r; r = t; }
    int x0 = (int)fmaxf(0, ceilf(l)), x1 = (int)fminf(N - 1, floorf(r));
    if (x1 >= x0) memset(body + y * N + x0, v, x1 - x0 + 1);
  }
}

static void glowPoly(const V2 *q, int n, float glow, float v) {       // 속이 찬 빛과 그 둘레의 번짐
  float x0 = 1e9f, y0 = 1e9f, x1 = -1e9f, y1 = -1e9f, inv[12];
  for (int i = 0, j = n - 1; i < n; j = i++) {
    x0 = fminf(x0, q[i].x); x1 = fmaxf(x1, q[i].x);
    y0 = fminf(y0, q[i].y); y1 = fmaxf(y1, q[i].y);
    float dx = q[j].x - q[i].x, dy = q[j].y - q[i].y;
    inv[i] = 1 / (dx * dx + dy * dy + 1e-3f);
  }
  int ax = (int)fmaxf(0, x0 - glow), bx = (int)fminf(N - 2, x1 + glow), ay = (int)fmaxf(0, y0 - glow), by = (int)fminf(N - 2, y1 + glow);
  float g2 = glow * glow, ig = 1 / g2;
  for (int y = ay; y <= by; y += 2)                          // 번짐은 흐리니 2×2 칸마다 한 번만 잰다
    for (int x = ax; x <= bx; x += 2) {
      float best = g2;
      for (int i = 0, j = n - 1; i < n; j = i++) {
        float dx = q[j].x - q[i].x, dy = q[j].y - q[i].y, px = x + .5f - q[i].x, py = y + .5f - q[i].y;
        float t = (px * dx + py * dy) * inv[i];
        t = t < 0 ? 0 : t > 1 ? 1 : t;
        float ex = px - dx * t, ey = py - dy * t, d = ex * ex + ey * ey;
        if (d < best) best = d;
      }
      if (best >= g2) continue;
      float g = 1 - best * ig;
      int w = (int)(v * .42f * g * g * g);
      most(light, x, y, w); most(light, x + 1, y, w); most(light, x, y + 1, w); most(light, x + 1, y + 1, w);
    }
  for (int y = (int)fmaxf(0, y0); y <= (int)fminf(N - 1, y1); y++) {
    float cross[12];
    int k = 0;
    for (int i = 0, j = n - 1; i < n; j = i++)
      if ((q[i].y > y) != (q[j].y > y)) {
        float x = q[i].x + (q[j].x - q[i].x) * (y - q[i].y) / (q[j].y - q[i].y);
        int m = k++;
        while (m && cross[m - 1] > x) { cross[m] = cross[m - 1]; m--; }
        cross[m] = x;
      }
    for (int i = 0; i + 1 < k; i += 2)
      for (int x = (int)fmaxf(0, cross[i] + 1); x <= (int)fminf(N - 1, cross[i + 1]); x++) most(light, x, y, (int)v);
  }
  for (int i = 0, j = n - 1; i < n; j = i++) line(light, q[i], q[j], v * .45f);
}

// ── 눈: 점 10개를 표정 사이에서 부드럽게 옮긴다 (안쪽 끝 → 위 → 바깥 끝 → 아래) ──
enum { E_SLIT, E_WIDE, E_FOCUS, E_HAPPY, E_SHUT, E_SAD, E_COUNT };
static const V2 EYE[E_COUNT][10] = {
  {{-.25f, -.06f}, {-.14f, .03f}, {0, .08f}, {.14f, .14f}, {.27f, .19f}, {.25f, .02f}, {.16f, -.06f}, {.04f, -.11f}, {-.08f, -.13f}, {-.19f, -.13f}},
  {{-.23f, 0}, {-.18f, .14f}, {-.02f, .21f}, {.14f, .20f}, {.24f, .10f}, {.25f, -.03f}, {.17f, -.16f}, {.02f, -.21f}, {-.12f, -.19f}, {-.20f, -.11f}},
  {{-.25f, -.09f}, {-.14f, -.05f}, {0, 0}, {.14f, .05f}, {.27f, .10f}, {.26f, .02f}, {.15f, -.05f}, {.03f, -.10f}, {-.09f, -.14f}, {-.20f, -.14f}},
  {{-.25f, -.10f}, {-.17f, .08f}, {0, .17f}, {.17f, .08f}, {.25f, -.10f}, {.17f, -.10f}, {.10f, .01f}, {0, .06f}, {-.10f, .01f}, {-.17f, -.10f}},
  {{-.24f, -.02f}, {-.13f, -.06f}, {0, -.075f}, {.13f, -.06f}, {.24f, -.02f}, {.23f, -.07f}, {.13f, -.11f}, {0, -.125f}, {-.13f, -.11f}, {-.23f, -.07f}},
  {{-.22f, .15f}, {-.10f, .13f}, {.02f, .08f}, {.14f, .01f}, {.25f, -.08f}, {.20f, -.13f}, {.10f, -.13f}, {-.02f, -.11f}, {-.13f, -.06f}, {-.21f, .03f}}};
static V2 eyeNow[10];
static float lid = 1;                                        // 0 이면 감은 것

struct Look { float yaw, pitch, roll, dx, dy, gazeX, gazeY, mouth; };
static Look now_ = {};
static Mood mood = M_SLEEP;
static uint32_t since = 0, last = 0;
static float spin = 0, warmth = 0, alarm_ = 0, wake_ = 0;     // 색과 밝기도 서서히 바뀐다

float hash(uint32_t n) {
  n = (n ^ 61) ^ (n >> 16); n *= 9; n ^= n >> 4; n *= 0x27d4eb2d; n ^= n >> 15;
  return (n & 0xffff) / 65535.0f;
}
float ease(float x) { x = x < 0 ? 0 : x > 1 ? 1 : x; return x * x * (3 - 2 * x); }

static V3 rotate(V3 p, const Look &l) {
  float cy = cosf(l.yaw), sy = sinf(l.yaw), cp = cosf(l.pitch), sp = sinf(l.pitch), cr = cosf(l.roll), sr = sinf(l.roll);
  float x = p.x * cy + p.z * sy, z = -p.x * sy + p.z * cy;
  float y = p.y * cp - z * sp;
  z = p.y * sp + z * cp;
  return {x * cr - y * sr, x * sr + y * cr, z};
}

static float K = 60;
static V2 C0;
static V2 project(V3 p) {
  float w = K * 5.2f / (5.2f - p.z);
  return {C0.x + p.x * w, C0.y - p.y * w};
}

static void drawHelmet(float level) {
  for (int i = 0; i < vertN; i++) {
    turned[i] = rotate(vert[i], now_);
    flat[i] = project(turned[i]);
  }
  static float depth[MAXT];
  int n = 0;
  for (int i = 0; i < triN; i++) {
    V3 a = turned[tri[i].a], b = turned[tri[i].b], c = turned[tri[i].c];
    V2 p = flat[tri[i].a], q = flat[tri[i].b], r = flat[tri[i].c];
    facing[i] = (q.x - p.x) * (r.y - p.y) - (q.y - p.y) * (r.x - p.x) > 0;
    if (!facing[i]) continue;
    depth[i] = a.z + b.z + c.z;
    int j = n++;
    while (j && depth[order[j - 1]] > depth[i]) { order[j] = order[j - 1]; j--; }
    order[j] = i;
  }
  for (int k = 0; k < n; k++) {
    const Tri &t = tri[order[k]];
    V3 a = turned[t.a], b = turned[t.b], c = turned[t.c];
    V3 u = {b.x - a.x, b.y - a.y, b.z - a.z}, v = {c.x - a.x, c.y - a.y, c.z - a.z};
    V3 m = {u.y * v.z - u.z * v.y, u.z * v.x - u.x * v.z, u.x * v.y - u.y * v.x};
    float s = 1 / sqrtf(m.x * m.x + m.y * m.y + m.z * m.z + 1e-9f);
    float lit = fabsf(m.x * -.45f + m.y * .65f + m.z * .6f) * s;
    bool socket = t.plate == 3;                              // 눈이 들어가는 어두운 자리
    fillTri(flat[t.a], flat[t.b], flat[t.c], (int)((socket ? 5 : 12 + 62 * lit * lit) * level));
  }
  for (int i = 0; i < edgeN; i++) {
    const Edge &e = edge[i];
    bool f0 = facing[e.t0], f1 = facing[e.t1];
    if (!f0 && !f1) continue;
    bool rim = f0 != f1;
    float high = .55f + .45f * ease((vert[e.a].y + 1.2f) / 2.4f);      // 위쪽이 더 밝다
    float v = (rim ? 190 : e.seam ? 165 : tri[e.t0].plate == 3 ? 12 : 46) * high * level;
    line(body, flat[e.a], flat[e.b], v);
    if (rim || e.seam) line(body, {flat[e.a].x + .5f, flat[e.a].y + .5f}, {flat[e.b].x + .5f, flat[e.b].y + .5f}, v * .35f);
  }
}

static void drawEars(float level, bool front) {                          // 옆에 달린 둥근 장치
  for (int s = -1; s <= 1; s += 2) {
    if ((rotate({(float)s, 0, 0}, now_).z > .04f) != front) continue;      // 먼 쪽은 얼굴에 가려진다
    V2 was[3];
    for (int i = 0; i <= 20; i++) {
      float a = i * TAU / 20;
      for (int k = 0; k < 3; k++) {
        float r = k == 0 ? .25f : k == 1 ? .18f : .08f;
        V2 p = project(rotate({s * (1.09f + k * .02f), .04f + r * sinf(a), .08f + r * cosf(a)}, now_));
        if (i) stroke(k == 2 ? light : body, was[k], p, k ? .3f : .7f, 1.5f, (k == 0 ? 200 : k == 1 ? 110 : 200) * level);
        was[k] = p;
      }
    }
  }
}

static void drawEyes(float level) {
  for (int s = -1; s <= 1; s += 2) {
    V2 q[10];
    for (int i = 0; i < 10; i++) {
      float x = .44f + eyeNow[i].x * .92f + now_.gazeX * s, y = .20f + eyeNow[i].y * lid + now_.gazeY - (1 - lid) * .05f;
      float z = 1.10f - .55f * x * x;                        // 얼굴 굽이를 따라간다
      q[i] = project(rotate({x * s, y, z}, now_));
    }
    glowPoly(q, 10, K * .30f, 235 * level);
  }
}

static void drawMouth(float level, float t) {                // 말할 때 소리 막대가 뛴다
  for (int i = -4; i <= 4; i++) {
    float x = i * .07f, h = .012f + now_.mouth * (.035f + .10f * fabsf(sinf(t * (9 + abs(i) * 1.7f) + i * 1.3f))) * (1 - abs(i) * .14f);
    float z = 1.12f - .5f * x * x - .03f;
    V2 a = project(rotate({x, -.78f + h, z - .10f}, now_)), b = project(rotate({x, -.78f - h, z - .10f}, now_));
    stroke(now_.mouth > .05f ? light : body, a, b, K * .012f, 2.2f, (now_.mouth > .05f ? 210 : 120) * level);
  }
}

static void drawRings(float level, float t) {                // PC 화면의 눈금 고리와 같은 모양
  float u = K / 60;
  V2 c = {N / 2.0f, N / 2.0f};
  arc(body, c, 134 * u, spin * .7f, 1.9f, .5f, 70 * level);
  arc(body, c, 134 * u, spin * .7f + 3.4f, .9f, .5f, 50 * level);
  arc(body, c, 128 * u, -spin + 2.9f, .95f, 1.5f * u, 165 * level);
  arc(body, c, 128 * u, -spin + 5.6f, .62f, 1.5f * u, 150 * level);
  arc(body, c, 128 * u, -spin + 1.3f, .40f, 1.5f * u, 150 * level);
  for (int i = 0; i < 72; i++) {
    float a = i * TAU / 72 + spin * .25f, r = i % 6 ? 116 : 112, cs = cosf(a), sn = sinf(a);
    line(body, {c.x + r * u * cs, c.y + r * u * sn}, {c.x + 119 * u * cs, c.y + 119 * u * sn}, (i % 6 ? 60 : 130) * level);
  }
  arc(body, c, 106 * u, spin * 1.3f, 1.5f, .5f, 110 * level);
  arc(body, c, 106 * u, spin * 1.3f + 2.3f, 1.1f, .5f, 90 * level);
  arc(body, c, 106 * u, spin * 1.3f + 4.2f, 1.3f, .5f, 100 * level);
}

static void drawOrbits(float level, float t, bool front) {   // 둘레를 도는 빛 점. 뒤에 있을 때는 얼굴에 가려진다
  float u = K / 60;
  for (int i = 0; i < 3; i++) {
    float tilt = .5f + i * 1.05f, cs = cosf(tilt), sn = sinf(tilt), a = t * (1.1f + i * .25f) + i * 2;
    V2 was = {};
    for (int j = 0; j <= 28; j++) {
      float b = j * TAU / 28;
      bool near = sinf(b - TAU / 56) > 0;
      float x = 102 * cosf(b), y = 30 * sinf(b);
      V2 p = {N / 2.0f + u * (x * cs - y * sn), N / 2.0f + u * (x * sn + y * cs)};
      if (j && near == front) line(body, was, p, 34 * level);
      was = p;
    }
    if ((sinf(a) > 0) == front) {
      float x = 102 * cosf(a), y = 30 * sinf(a);
      dotAt(light, {N / 2.0f + u * (x * cs - y * sn), N / 2.0f + u * (x * sn + y * cs)}, 1.5f * u, 5 * u, 220 * level);
    }
  }
}

static void drawStage(float level, float t) {                // 발밑의 홀로그램 받침
  float u = K / 60;
  for (int k = 0; k < 3; k++) {
    float rx = (34 + 15 * k + 2 * sinf(t * 2 + k)) * u, ry = rx * .20f;
    V2 was = {};
    for (int i = 0; i <= 32; i++) {
      float a = i * TAU / 32;
      V2 p = {N / 2.0f + rx * cosf(a), N / 2.0f + 117 * u + ry * sinf(a)};
      if (i) stroke(light, was, p, .5f, 2.5f, (150 - 38 * k) * level);
      was = p;
    }
  }
}

// ── 기분을 알리는 신호 (얼굴 옆에 뜨는 것) ──
static V2 at(float x, float y) { return {N / 2.0f + x * K / 60, N / 2.0f + y * K / 60}; }

static void star(V2 c, float r, float v) {                   // 네 갈래 반짝임
  if (r < .5f) return;
  stroke(light, {c.x - r, c.y}, {c.x + r, c.y}, .4f, 2.2f, v);
  stroke(light, {c.x, c.y - r}, {c.x, c.y + r}, .4f, 2.2f, v);
  dotAt(light, c, r * .16f, r * .5f, v);
}

static void path(const V2 *p, int n, float upto, float half, float v) {        // 그려지는 중인 선
  float left = upto * (n - 1);
  for (int i = 0; i + 1 < n && left > 0; i++, left -= 1) {
    float k = left > 1 ? 1 : left;
    stroke(light, p[i], {p[i].x + (p[i + 1].x - p[i].x) * k, p[i].y + (p[i + 1].y - p[i].y) * k}, half, 5 * K / 60, v);
  }
}

static void drawSigns(float s, float t) {                    // s: 이 기분이 된 뒤 지난 초
  float u = K / 60;
  switch (mood) {
    case M_LISTEN:                                           // 양쪽 귀로 소리 물결이 모여든다
      for (int i = 0; i < 3; i++) {
        float k = fmodf(s * .9f + i / 3.0f, 1), r = (1 - k) * 46 + 12, v = 230 * sinf(k * PI_);
        arc(light, at(70, 4), r * u, -.62f, 1.24f, 1.3f * u, v);
        arc(light, at(-70, 4), r * u, PI_ - .62f, 1.24f, 1.3f * u, v);
      }
      break;
    case M_THINK: {                                          // 생각 풍선 속에서 점 세 개가 통통 튄다
      float in = ease(s * 3);
      V2 c = at(84, -92);
      for (int i = 0; i < 18; i++) {                         // 구름 모양 테두리
        float a = i * TAU / 18, b = a + TAU / 18;
        float ra = 1 + .07f * sinf(a * 6 + s), rb = 1 + .07f * sinf(b * 6 + s);
        stroke(light, {c.x + 37 * u * in * ra * cosf(a), c.y + 23 * u * in * ra * sinf(a)}, {c.x + 37 * u * in * rb * cosf(b), c.y + 23 * u * in * rb * sinf(b)}, .7f * u, 3 * u, 170);
      }
      dotAt(light, at(54, -62), 3.6f * u * in, 4 * u, 150);
      dotAt(light, at(45, -51), 2.1f * u * in, 3 * u, 130);
      for (int i = 0; i < 3; i++) {
        float hop = fmaxf(0, sinf(s * 6 - i * .8f));
        dotAt(light, {c.x + (i - 1) * 16 * u * in, c.y + (4 - hop * 10) * u}, 4 * u * in, 5 * u, 150 + 90 * hop);
      }
      break;
    }
    case M_ACT: {                                            // 톱니가 돌고, 훑는 빛이 얼굴을 지나간다
      V2 c = at(88, -88);
      float r = 17 * u * ease(s * 3);
      for (int i = 0; i < 8; i++) {
        float a = i * TAU / 8 + t * 2.2f;
        stroke(light, {c.x + r * cosf(a), c.y + r * sinf(a)}, {c.x + r * 1.34f * cosf(a), c.y + r * 1.34f * sinf(a)}, 2.5f * u, 3 * u, 190);
      }
      arc(light, c, r, 0, TAU, 1.8f * u, 190);
      dotAt(light, c, 4 * u, 4 * u, 220);
      if (colour) break;                                     // 꼬마는 자판을 두드린다
      float y = N / 2.0f + 84 * u * sinf(s * 2.4f), w = 66 * u * sqrtf(fmaxf(0, 1 - powf(sinf(s * 2.4f) * .8f, 2)));
      stroke(light, {N / 2.0f - w, y}, {N / 2.0f + w, y}, .5f, 9 * u, 120);
      break;
    }
    case M_SPEAK:                                            // 입에서 소리가 퍼져 나간다
      for (int i = 0; i < 2; i++) {
        float k = fmodf(s * .8f + i / 2.0f, 1), v = 170 * sinf(k * PI_);
        arc(light, at(0, 46), (52 + 40 * k) * u, .30f, .55f, 1.1f * u, v);
        arc(light, at(0, 46), (52 + 40 * k) * u, PI_ - .85f, .55f, 1.1f * u, v);
      }
      break;
    case M_ASK: {                                            // 물음표가 통통 튀며 부른다
      float hop = fabsf(sinf(s * 3.2f)), x = 88, y = -92 - hop * 9;
      V2 q[9];
      for (int i = 0; i < 7; i++) {
        float a = PI_ + i * (PI_ * 1.42f) / 6;
        q[i] = at(x + 13 * cosf(a), y + 13 * sinf(a));
      }
      q[7] = at(x + 1, y + 14);
      q[8] = at(x + 1, y + 19);
      path(q, 9, ease(s * 2), 2.6f * u, 235);
      dotAt(light, at(x + 1, y + 30), 3.2f * u, 5 * u, 235);
      break;
    }
    case M_DONE: {                                           // 체크가 그려지고 반짝임이 터진다
      V2 q[3] = {at(66, -92), at(80, -78), at(108, -110)};
      path(q, 3, ease(s * 2.2f - .2f), 3.2f * u, 240);
      for (int i = 0; i < 9; i++) {
        float k = s * .8f - hash(i) * .35f, a = i * TAU / 9 + hash(i + 40), out = 78 + 46 * ease(k);
        if (k > 0 && k < 1) star(at(out * cosf(a), out * sinf(a)), (3 + 7 * hash(i + 9)) * u * sinf(k * PI_), 230 * (1 - k * .5f));
      }
      if (s > 1.6f) for (int i = 0; i < 3; i++) {            // 그 뒤에는 잔잔하게
        float k = fmodf(s * .5f + i / 3.0f, 1);
        uint32_t n = (uint32_t)(s * .5f + i / 3.0f) * 3 + i;
        star(at(-96 + 192 * hash(n), -100 + 90 * hash(n + 77)), 7 * u * sinf(k * PI_), 190 * sinf(k * PI_));
      }
      break;
    }
    case M_ERROR: {                                          // 땀방울이 흘러내리고 느낌표가 깜빡인다
      float k = fmodf(s * .55f, 1), y = -52 + 62 * k * k, v = 230 * (k < .8f ? 1 : (1 - k) * 5);
      V2 d = at(-62, y);
      dotAt(light, d, 5 * u, 5 * u, v);
      stroke(light, {d.x, d.y - 11 * u}, {d.x, d.y - 3 * u}, 1.3f * u, 3 * u, v * .8f);
      float b = .55f + .45f * sinf(s * 7);
      stroke(light, at(88, -112), at(88, -92), 3.2f * u, 6 * u, 235 * b);
      dotAt(light, at(88, -79), 3.4f * u, 6 * u, 235 * b);
      break;
    }
    case M_SLEEP:                                            // Z 가 하나씩 떠오른다
      for (int i = 0; i < 3; i++) {
        float k = fmodf(s * .28f + i / 3.0f, 1), z = (5 + 8 * k) * u, v = 200 * sinf(k * PI_);
        V2 c = at(52 + 44 * k + 5 * sinf(k * 9), -48 - 62 * k);
        V2 q[4] = {{c.x - z, c.y - z}, {c.x + z, c.y - z}, {c.x - z, c.y + z}, {c.x + z, c.y + z}};
        path(q, 4, 1, (.9f + k) * u, v);
      }
      break;
    default: break;
  }
}

void faceMood(Mood m, uint32_t now) {
  if (m == mood) return;
  mood = m;
  since = now;
}

static void act(float s, float t, uint32_t now, float dt) {  // 기분마다 몸짓과 눈을 정한다
  Look w = {.05f * sinf(t * .5f), .02f * sinf(t * .9f), 0, 0, 1.6f * sinf(t * 1.3f), 0, 0, 0};
  int e = E_SLIT;
  float turn = .16f;
  uint32_t beat = (uint32_t)(t / 3.1f);
  float in = fmodf(t, 3.1f);
  bool blink = in < .13f && hash(beat) > .25f;
  switch (mood) {
    case M_SLEEP:
      e = E_SHUT; blink = false; turn = .05f;
      w.pitch = .26f + .05f * sinf(t * 1.1f); w.roll = -.12f; w.dy = 5 + 3 * sinf(t * 1.1f); w.yaw = -.12f;
      break;
    case M_IDLE: {                                           // 가끔 둘러보고, 가끔 웃는다
      float h = hash(beat / 2 + 5);
      if (h > .72f) { w.yaw = -.42f; w.gazeX = -.02f; }
      else if (h > .5f) { w.yaw = .42f; w.pitch = -.08f; }
      else if (h > .4f) { e = E_HAPPY; w.roll = .12f; }
      break;
    }
    case M_LISTEN:
      e = E_WIDE; turn = .22f; w.roll = .17f + .03f * sinf(s * 3); w.yaw = .16f; w.pitch = .04f + .05f * sinf(s * 3.1f);
      break;
    case M_THINK:
      e = E_SLIT; turn = .55f; w.yaw = .34f + .10f * sinf(s * 1.1f); w.pitch = -.22f; w.roll = -.09f + .04f * sinf(s * 1.7f); w.gazeY = .05f;
      break;
    case M_ACT:
      e = E_FOCUS; turn = .8f; w.pitch = .10f + .03f * sinf(s * 8); w.yaw = .10f * sinf(s * 2.4f); blink = false;
      break;
    case M_SPEAK:
      turn = .2f; w.mouth = .55f + .45f * fabsf(sinf(s * 3.7f) * sinf(s * 1.3f + 1)); w.pitch = .06f * sinf(s * 4.2f); w.yaw = .18f * sinf(s * 1.1f); w.roll = .05f * sinf(s * 1.9f);
      break;
    case M_ASK:
      e = E_WIDE; turn = .12f; w.roll = .20f * sinf(s * 1.6f); w.pitch = -.04f; w.dy = -3 * fabsf(sinf(s * 3.2f));
      break;
    case M_DONE: {
      e = E_HAPPY; blink = false; turn = .2f;
      float hop = s < 1.3f ? fabsf(sinf(s * 7.2f)) * (1.3f - s) : 0;
      w.dy -= 15 * hop; w.pitch = s < 1.3f ? .12f * sinf(s * 14) : .02f; w.roll = .09f * sinf(s * 2.2f);
      break;
    }
    case M_ERROR:
      e = E_SAD; turn = .07f; w.pitch = .14f; w.yaw = s < 1.5f ? .40f * sinf(s * 12) * (1.5f - s) : .06f * sinf(s * 1.5f); w.roll = -.06f;
      break;
    default: break;
  }
  float k = 1 - expf(-dt * 9), fast = 1 - expf(-dt * 22);
  float *a = &now_.yaw, *b = &w.yaw;
  for (int i = 0; i < 8; i++) a[i] += (b[i] - a[i]) * (mood == M_DONE || mood == M_ERROR || i == 7 ? fast : k);
  for (int i = 0; i < 10; i++) {
    eyeNow[i].x += (EYE[e][i].x - eyeNow[i].x) * (1 - expf(-dt * 14));
    eyeNow[i].y += (EYE[e][i].y - eyeNow[i].y) * (1 - expf(-dt * 14));
  }
  lid += ((blink ? .08f : 1) - lid) * (1 - expf(-dt * 30));
  spin += dt * turn * 1.6f;
  warmth += ((mood == M_ASK || (mood == M_DONE && s < 6) ? 1 : 0) - warmth) * (1 - expf(-dt * 6));
  alarm_ += ((mood == M_ERROR ? 1 : 0) - alarm_) * (1 - expf(-dt * 6));
  wake_ += ((mood == M_SLEEP ? .45f : 1) - wake_) * (1 - expf(-dt * 3));
}

// ── 색 입히기 ──
static void ramp(const float (*c)[3], uint8_t (*out)[3]) {   // 0 → 64 → 160 → 255 밝기의 색
  static const int stop[] = {0, 64, 160, 255};
  for (int i = 0; i < 256; i++) {
    int s = i < 64 ? 0 : i < 160 ? 1 : 2;
    float f = (float)(i - stop[s]) / (stop[s + 1] - stop[s]);
    for (int k = 0; k < 3; k++) out[i][k] = (uint8_t)(c[s][k] + (c[s + 1][k] - c[s][k]) * f);
  }
}

static uint32_t pb[256], pl[256];                            // 빨강, 초록, 파랑을 10비트씩 묶어 한 번에 더한다

static void tint() {
  static const float B[3][4][3] = {{{0, 0, 0}, {34, 46, 62}, {142, 162, 186}, {236, 244, 255}},
                                   {{0, 0, 0}, {70, 40, 8}, {214, 146, 48}, {255, 232, 176}},
                                   {{0, 0, 0}, {66, 26, 26}, {190, 96, 84}, {255, 214, 204}}};
  static const float L[3][4][3] = {{{0, 0, 0}, {0, 54, 92}, {30, 176, 255}, {226, 250, 255}},
                                   {{0, 0, 0}, {92, 46, 0}, {255, 172, 40}, {255, 250, 224}},
                                   {{0, 0, 0}, {96, 8, 4}, {255, 70, 48}, {255, 232, 224}}};
  static uint8_t b[256][3], l[256][3];
  float cb[4][3], cl[4][3];
  for (int i = 0; i < 4; i++)
    for (int k = 0; k < 3; k++) {
      cb[i][k] = B[0][i][k] + (B[1][i][k] - B[0][i][k]) * warmth;
      cb[i][k] += (B[2][i][k] - cb[i][k]) * alarm_;
      cl[i][k] = L[0][i][k] + (L[1][i][k] - L[0][i][k]) * warmth;
      cl[i][k] += (L[2][i][k] - cl[i][k]) * alarm_;
    }
  ramp(cb, b);
  ramp(cl, l);
  for (int i = 0; i < 256; i++) {
    pb[i] = b[i][0] << 20 | b[i][1] << 10 | b[i][2];
    pl[i] = l[i][0] << 20 | l[i][1] << 10 | l[i][2];
    inkBody[i] = (b[i][0] >> 3) << 11 | (b[i][1] >> 2) << 5 | b[i][2] >> 3;
    inkLight[i] = (l[i][0] >> 3) << 11 | (l[i][1] >> 2) << 5 | l[i][2] >> 3;
  }
}

static void paint(uint16_t *out) {
  const uint32_t *bw = (const uint32_t *)body, *lw = (const uint32_t *)light;
  for (int i = 0; i < N * N; i += 4, out += 4) {
    if (!(*bw | *lw)) {                                      // 빈 곳이 많아 네 점씩 건너뛴다
      ((uint32_t *)out)[0] = ((uint32_t *)out)[1] = 0;
      bw++; lw++;
      continue;
    }
    uint32_t x = *bw++, y = *lw++;
    for (int k = 0; k < 4; k++, x >>= 8, y >>= 8) {
      uint32_t c = pb[x & 255] + pl[y & 255], over = c & 0x10040100;
      c |= over - (over >> 8);                               // 255 를 넘은 색은 255 로
      out[k] = (c >> 12 & 0xF800) | (c >> 7 & 0x07E0) | (c >> 3 & 0x1F);
    }
  }
}

bool faceBegin() {
  body = room(N * N);
  light = room(N * N);
  tri = (Tri *)malloc(MAXT * sizeof(Tri));
  edge = (Edge *)malloc(MAXE * sizeof(Edge));
  facing = (uint8_t *)malloc(MAXT);
  order = (uint16_t *)malloc(MAXT * 2);
  if (!body || !light || !tri || !edge || !facing || !order) return false;
  build();
  memcpy(eyeNow, EYE[E_SHUT], sizeof eyeNow);
  return true;
}

void faceDraw(uint16_t *out, uint32_t now, float scale) {
  float dt = last ? (now - last) / 1000.0f : .03f;
  if (dt > .1f) dt = .1f;
  last = now;
  float s = (now - since) / 1000.0f, t = (now % 3600000) / 1000.0f;
  act(s, t, now, dt);
  tint();
  memset(body, 0, N * N);
  memset(light, 0, N * N);
  K = 60 * scale;
  C0 = {N / 2.0f + now_.dx * scale, N / 2.0f + now_.dy * scale};
  colour = faceStyle == F_KID;
  if (colour) {
    drawRings(wake_ * .75f, t);
    drawStage(wake_, t);
    drawOrbits(wake_, t, false);
    kidDraw(mood, s, t, dt, scale);
    drawOrbits(wake_, t, true);
    drawSigns(s, t);
    memcpy(out, body, N * N);
    memcpy(out + N * N / 2, light, N * N);
    return;
  }
  drawRings(wake_, t);
  drawOrbits(wake_, t, false);
  drawEars(wake_, false);
  drawHelmet(wake_);
  drawEars(wake_, true);
  drawMouth(wake_, t);
  drawEyes(mood == M_SLEEP ? .55f : 1);
  drawOrbits(wake_, t, true);
  drawSigns(s, t);
  paint(out);
}
