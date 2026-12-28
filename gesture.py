# -*- coding: utf-8 -*-
"""손동작 해석(GestureEngine)과 카메라 처리(HandCamera). 영상은 저장하거나 전송하지 않는다."""
import math
import threading
import time
from pathlib import Path

TAP_SEC, DOUBLE_SEC, ARM_SEC, FIST_SEC = 0.40, 0.75, 0.8, 0.8
MARGIN = 0.18          # 카메라 화면 가장자리는 쓰지 않아 팔을 크게 뻗지 않아도 된다


def dist(a, b):
    return math.hypot(a[0] - b[0], a[1] - b[1])


class OneEuro:
    """천천히 움직일 때는 떨림을 줄이고 빠를 때는 지연을 줄이는 필터"""
    def __init__(self, min_cutoff=1.4, beta=6.0):
        self.min_cutoff, self.beta, self.x, self.dx, self.t = min_cutoff, beta, None, 0.0, 0.0

    def __call__(self, x, t):
        if self.x is None or t <= self.t:
            self.x, self.t = x, t
            return x
        dt = t - self.t
        alpha = lambda cutoff: 1 / (1 + 1 / (2 * math.pi * cutoff * dt))
        self.dx += alpha(1.0) * ((x - self.x) / dt - self.dx)
        self.x += alpha(self.min_cutoff + self.beta * abs(self.dx)) * (x - self.x)
        self.t = t
        return self.x


def shape(hand):
    """손 모양: (집은 정도, 편 손가락 수, 주먹 여부). hand 는 (x, y) 21개"""
    wrist, palm = hand[0], max(dist(hand[0], hand[9]), 1e-6)
    extended = sum(dist(hand[tip], wrist) > 1.12 * dist(hand[pip], wrist) for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)))
    fist = all(dist(hand[tip], wrist) < 0.95 * dist(hand[pip], wrist) for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18)))
    return dist(hand[4], hand[8]) / palm, extended, fist


def pointing(hand):
    """검지만 편 모양"""
    out = [dist(hand[tip], hand[0]) / max(dist(hand[pip], hand[0]), 1e-6) for tip, pip in ((8, 6), (12, 10), (16, 14), (20, 18))]
    return out[0] > 1.12 and all(v < 1.02 for v in out[1:])


class GestureEngine:
    """손 좌표 → 사건 목록. 손바닥을 펴서 켜고, 주먹으로 끈다."""

    def __init__(self):
        self.armed = False
        self.reset()

    def reset(self):
        self.fx, self.fy = OneEuro(), OneEuro()
        self.pinched = self.grabbing = False
        self.pinch_at = self.palm_at = self.fist_at = None
        self.last_tap, self.last_seen, self.pos, self.span = -9.0, None, None, None

    def update(self, hands, now):
        ev = []
        if not hands:
            if self.last_seen is not None and now - self.last_seen > 0.4:
                if self.grabbing:
                    ev.append(("release",))
                self.pinched = self.grabbing = False
                self.span = None
                if now - self.last_seen > 3:
                    if self.armed:
                        ev.append(("disarm",))
                    self.armed = False
                    self.reset()
            return ev
        self.last_seen = now
        hand = hands[0]
        ratio, extended, fist = shape(hand)

        if not self.armed:
            self.palm_at = (self.palm_at or now) if extended == 4 and ratio > 0.6 else None
            if self.palm_at:
                ev.append(("arming", min(1.0, (now - self.palm_at) / ARM_SEC)))
                if now - self.palm_at >= ARM_SEC:
                    self.armed, self.palm_at = True, None
                    ev.append(("arm",))
            return ev

        self.fist_at = (self.fist_at or now) if fist and not self.grabbing else None
        if self.fist_at and now - self.fist_at >= FIST_SEC:
            self.armed = False
            self.reset()
            return ev + [("disarm",)]

        # 두 손으로 집고 벌리기: 크기 조절
        if len(hands) > 1 and shape(hands[1])[0] < 0.4 and ratio < 0.4 and not fist:
            span = dist(hand[5], hands[1][5])
            if self.span:
                ev.append(("zoom", span / self.span))
            self.span, self.pinched, self.pinch_at = span, True, None
            return ev
        self.span = None

        # 집게손가락 뿌리를 기준으로 삼아 손가락을 집어도 커서가 튀지 않는다
        scale = lambda v: min(1.0, max(0.0, (v - MARGIN) / (1 - 2 * MARGIN)))
        x, y = self.fx(scale(hand[5][0]), now), self.fy(scale(hand[5][1]), now)
        was = self.pinched
        self.pinched = not fist and (ratio < 0.45 if was else ratio < 0.28)
        if self.pinched and not was:
            self.pinch_at = now
        if not self.pinched and was:
            if self.grabbing:
                ev.append(("release",))
            elif self.pinch_at and now - self.pinch_at <= TAP_SEC:
                double = now - self.last_tap <= DOUBLE_SEC
                ev.append(("double",) if double else ("tap",))
                self.last_tap = -9.0 if double else now
            self.grabbing, self.pinch_at = False, None
        if self.pinched and self.pinch_at and not self.grabbing and now - self.pinch_at > TAP_SEC:
            self.grabbing = True
            ev.append(("grab",))
        near = ratio < 0.5 and not self.grabbing        # 집으려는 순간에는 커서를 고정
        if self.pos is None or not near:
            self.pos = (x, y)
        if not self.pinched and pointing(hand):
            ev.append(("point",))
        ev.append(("move", self.pos[0], self.pos[1]))
        return ev


class HandCamera(threading.Thread):
    """카메라 → 손 관절 21개 → 사건. emit(events, hands, armed) / fail(message)"""

    def __init__(self, model, index, emit, fail):
        super().__init__(daemon=True)
        self.model, self.index, self.emit, self.fail = Path(model), index, emit, fail
        self.running = True

    def stop(self):
        self.running = False

    def run(self):
        cap = None
        try:
            if not self.model.exists():
                raise RuntimeError("손 인식 모델이 없습니다. setup.bat 을 먼저 실행해 주세요.")
            try:
                import cv2
                import mediapipe as mp
                from mediapipe.tasks.python import BaseOptions, vision
            except ImportError as e:
                raise RuntimeError(f"손 인식 도구가 설치되지 않았습니다. setup.bat 을 실행해 주세요. ({e.name})") from None
            import sys
            cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY)
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
            if not cap.isOpened():
                raise RuntimeError("카메라를 열지 못했습니다. 다른 프로그램이 쓰고 있는지, Windows 카메라 권한이 켜져 있는지 확인해 주세요.")
            # 한글 경로에서도 열리도록 모델은 내용으로 전달한다
            options = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_buffer=self.model.read_bytes()),
                running_mode=vision.RunningMode.VIDEO, num_hands=2,
                min_hand_detection_confidence=0.6, min_tracking_confidence=0.6)
            engine, start, last_ms, misses = GestureEngine(), time.monotonic(), -1, 0
            with vision.HandLandmarker.create_from_options(options) as detector:
                while self.running:
                    ok, frame = cap.read()
                    if not ok:
                        misses += 1
                        if misses > 60:
                            raise RuntimeError("카메라 영상이 끊겼습니다.")
                        time.sleep(0.03)
                        continue
                    misses = 0
                    rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)
                    now = time.monotonic()
                    last_ms = max(last_ms + 1, int((now - start) * 1000))
                    found = detector.detect_for_video(mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), last_ms)
                    ratio = rgb.shape[1] / rgb.shape[0]
                    hands = [[(p.x, p.y) for p in h] for h in found.hand_landmarks]
                    # 거리 계산은 화면 비율을 바로잡은 좌표로 하고, 위치는 0~1 로 되돌린다
                    events = engine.update([[(x, (y - 0.5) / ratio + 0.5) for x, y in h] for h in hands], now)
                    events = [("move", e[1], min(1.0, max(0.0, (e[2] - 0.5) * ratio + 0.5))) if e[0] == "move" else e for e in events]
                    if self.running:
                        self.emit(events, hands, engine.armed)
        except Exception as e:
            if self.running:
                self.fail(str(e))
        finally:
            if cap is not None:
                cap.release()
