#pragma once
#include <Arduino.h>

#define FW_VERSION "1.4.0"

// 보드에 고정된 배선. 화면의 CS 만 V1(9)과 V1.1(46)이 달라 켤 때 알아낸다
#define PIN_LCD_CLK 10
#define PIN_LCD_D0  11
#define PIN_LCD_D1  12
#define PIN_LCD_D2  13
#define PIN_LCD_D3  14
#define PIN_LCD_RST 21
#define PIN_I2C_SDA 47
#define PIN_I2C_SCL 48
#define PIN_BOOT    0
#define ADDR_TOUCH  0x38
#define ADDR_IMU    0x6B
#define LCD_W 280
#define LCD_H 456
#define LCD_COL_OFFSET 20

struct Shown {                 // PC 가 보낸, 지금 보여 줄 모든 것
  char status[12] = "idle", title[128] = "", text[768] = "", id[24] = "", date[48] = "";
};

int findLcdCs();               // 9 또는 46
void uiBegin(int cs);
void uiShow(const Shown &s);
void uiClock(const char *clock, const char *date);
void uiLink(bool online);
void uiLoop();
int uiSpeed(int *ms);
void uiWake();
void uiPress(const char *action);
void saveStyle(int style);
void sendEvent(const char *action, const char *id);
