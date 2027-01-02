# -*- coding: utf-8 -*-
"""보드 얼굴 묶음을 만든다. 기본 얼굴은 직접 디자인한 벤자민 루시(lucy 폴더)다.

  python facepack.py lucy lucy.bin
  python -m esptool --port COM3 write-flash 0xC90000 lucy.bin

폴더에는 바탕이 검은 280×280 PNG 를 넣는다. 이름은 기분이다(아홉 개 모두 필요):
  sleep idle listen think act speak ask done error
  <기분>_half.png, _shut.png   눈을 반쯤, 다 감은 얼굴(done_shut 은 윙크)     없어도 된다
  <기분>_mid.png, _open.png    입을 반쯤, 크게 벌린 얼굴                     없어도 된다
  <기분>_prop.png              물음표, 별처럼 얼굴과 따로 움직일 소품         없어도 된다

눈과 입은 기본 얼굴과 다른 부분만 잘라 담는다. 남의 캐릭터 그림을 저장소에 올리지 않는다. Pillow 가 필요하다."""
import struct
import sys
from pathlib import Path

MOODS = ["sleep", "idle", "listen", "think", "act", "speak", "ask", "done", "error"]
KINDS = ["", "_half", "_shut", "_mid", "_open", "_prop"]
SIDE, ROOM = 280, 0x360000


def checksum(data):
    h = 2166136261
    for b in data:
        h = (h ^ b) * 16777619 & 0xFFFFFFFF
    return h


def rgb565(image):
    """검정(0)은 비어 있는 곳으로 쓴다"""
    out = bytearray()
    raw = image.convert("RGB").tobytes()
    for i in range(0, len(raw), 3):
        out += struct.pack("<H", (raw[i] >> 3) << 11 | (raw[i + 1] >> 2) << 5 | raw[i + 2] >> 3)
    return bytes(out)


def build(folder):
    from PIL import Image, ImageChops
    found = []
    for m, mood in enumerate(MOODS):
        for k, kind in enumerate(KINDS):
            path = Path(folder) / f"{mood}{kind}.png"
            if not path.exists():
                if not kind:
                    raise SystemExit(f"{path.name} 이 없습니다.")
                continue
            image = Image.open(path)
            if image.size != (SIDE, SIDE):
                raise SystemExit(f"{path.name}: {SIDE}×{SIDE} 그림이어야 합니다.")
            image = Image.alpha_composite(Image.new("RGBA", image.size, "black"), image.convert("RGBA")).convert("RGB")
            if not kind:
                head = image
            part = kind in ("_half", "_shut", "_mid", "_open")
            seen = ImageChops.difference(image, head) if part else image
            box = seen.convert("L").point(lambda v: 255 if v > (12 if part else 8) else 0).getbbox()
            if not box:
                raise SystemExit(f"{path.name}: 빈 그림입니다.")
            box = (max(0, box[0] - 2), max(0, box[1] - 2), min(SIDE, box[2] + 2), min(SIDE, box[3] + 2))
            found.append((m, k, box, rgb565(image.crop(box))))
    at, table, pixels = 16 + 16 * len(found), b"", b""
    for m, k, (x0, y0, x1, y1), data in found:
        table += struct.pack("<BBhhhhHI", m, k, x0 - SIDE // 2, y0 - SIDE // 2, x1 - x0, y1 - y0, 0, at + len(pixels))
        pixels += data
    rest = struct.pack("<HH", len(found), 0) + table + pixels
    if 12 + len(rest) > ROOM:
        raise SystemExit("그림이 너무 큽니다.")
    return b"BFP1" + struct.pack("<II", 12 + len(rest), checksum(rest)) + rest


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    pack = build(sys.argv[1])
    Path(sys.argv[2]).write_bytes(pack)
    print(f"{len(pack):,} 바이트")
