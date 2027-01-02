#pragma once
#include <stdint.h>
#include "face.h"

bool pictureBegin();                                         // 올려 둔 그림 묶음이 없거나 깨졌으면 false
void pictureDraw(uint16_t *out, Mood m, float s, float t, float scale);     // s: 이 기분이 된 뒤 지난 초
