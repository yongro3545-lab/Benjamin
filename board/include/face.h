#pragma once
#include <stdint.h>

#define FACE_N 280             // 얼굴을 그리는 정사각형 한 변

enum Mood : uint8_t { M_SLEEP, M_IDLE, M_LISTEN, M_THINK, M_ACT, M_SPEAK, M_ASK, M_DONE, M_ERROR, M_COUNT };

enum FaceStyle : uint8_t { F_PICTURE, F_HELMET };            // 벤자민 루시(그림이 없으면 헬멧) 또는 홀로그램 헬멧
extern FaceStyle faceStyle;

bool faceBegin();                                            // 메모리가 모자라면 false
void faceMood(Mood m, uint32_t now);
void faceDraw(uint16_t *out, uint32_t now, float scale);     // FACE_N × FACE_N, RGB565
extern int faceFast;
