# -*- coding: utf-8 -*-
"""보드 얼굴 묶음을 만든다. 기본 얼굴은 직접 디자인한 벤자민 루시(lucy 폴더)다.

  python facepack.py lucy lucy.bin
  python -m esptool --port COM3 write-flash 0xC90000 lucy.bin

폴더에는 바탕이 검은 280×280 PNG 를 넣는다. 이름은 기분이다(아홉 개 모두 필요):
  sleep idle listen think act speak ask done error
  <기분>_half.png, _shut.png   눈을 반쯤, 다 감은 얼굴(done_shut 은 윙크)     없어도 된다
  <기분>_mid.png, _open.png    입을 반쯤, 크게 벌린 얼굴                     없어도 된다
  <기분>_prop.png              물음표, 별처럼 얼굴과 따로 움직일 소품         없어도 된다

그림을 손대지 않고 그대로 보여 주려면 `--as-is` 를 붙인다. 이때는 <기분>.png 나 움직이는 <기분>.gif(10분의 1초에 한 장)를
그대로 재생하고, 상태는 그림 바깥의 테두리 빛으로 알린다.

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


def clip(path):
    """GIF 한 편: 색 256개와 장면들"""
    from PIL import Image
    gif = Image.open(path)
    w, h, n = gif.size[0] & ~1, gif.size[1] & ~1, gif.n_frames
    sheet = Image.new("RGB", (w, h * n))
    for i in range(n):
        gif.seek(i)
        sheet.paste(gif.convert("RGB").crop((0, 0, w, h)), (0, h * i))
    few = sheet.quantize(256, dither=Image.Dither.NONE)
    colours = Image.new("RGB", (256, 1))
    colours.putdata([tuple(c) for c in zip(*[iter((few.getpalette() + [0] * 768)[:768])] * 3)])
    return w, h, n, rgb565(colours) + few.tobytes()


def build(folder, as_is=False):
    from PIL import Image, ImageChops
    found = []
    for m, mood in enumerate(MOODS):
        gif = Path(folder) / f"{mood}.gif"
        if as_is and gif.exists():
            w, h, n, data = clip(gif)
            found.append((m, len(KINDS), (SIDE // 2 - w // 2, SIDE // 2 - h // 2, SIDE // 2 + w // 2, SIDE // 2 + h // 2), data, n))
            continue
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
            found.append((m, k, box, rgb565(image.crop(box)), 0))
    at, table, pixels = 16 + 16 * len(found), b"", b""
    for m, k, (x0, y0, x1, y1), data, frames in found:
        table += struct.pack("<BBhhhhHI", m, k, x0 - SIDE // 2, y0 - SIDE // 2, x1 - x0, y1 - y0, frames, at + len(pixels))
        pixels += data
    rest = struct.pack("<HH", len(found), as_is) + table + pixels
    if 12 + len(rest) > ROOM:
        raise SystemExit("그림이 너무 큽니다.")
    return b"BFP1" + struct.pack("<II", 12 + len(rest), checksum(rest)) + rest


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--as-is"]
    if len(args) != 2:
        raise SystemExit(__doc__)
    pack = build(args[0], "--as-is" in sys.argv)
    Path(args[1]).write_bytes(pack)
    print(f"{len(pack):,} 바이트")
