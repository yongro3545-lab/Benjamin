#pragma once
// face.cpp 와 kid.cpp 가 함께 쓰는 그리기 도구. 좌표는 그림의 점(0~FACE_N)이다
#include <math.h>
#include <stdint.h>
#include "face.h"

struct V2 { float x, y; };
extern uint8_t *body, *light;                                // 밝기 두 장. 색칠 모드에서는 위아래 반씩 나눠 색 한 장으로 쓴다
static inline uint16_t *rowOf(int y) {
  return y < FACE_N / 2 ? (uint16_t *)body + y * FACE_N : (uint16_t *)light + (y - FACE_N / 2) * FACE_N;
}
float hash(uint32_t n);
float ease(float x);
void stroke(uint8_t *p, V2 a, V2 b, float half, float glow, float v);      // 빛으로 긋는 선
void kidDraw(Mood m, float s, float t, float dt, float scale);             // s: 이 기분이 된 뒤 지난 초
