# -*- coding: utf-8 -*-
"""음성·손 인식 모델을 공식 배포처에서 받아 models 폴더에 넣는다. 이미 있으면 건너뛴다.

python get_models.py [ear] [voice] [hand] [precise]   (생략하면 precise 를 뺀 모두)"""
import shutil
import sys
import tarfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent / "models"
K2 = "https://github.com/k2-fsa/sherpa-onnx/releases/download/"
FILES = [("hand_landmarker.task", "https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task"),
         ("ear/silero_vad.onnx", K2 + "asr-models/silero_vad.onnx")]
PACKS = [("ear", K2 + "asr-models/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-int8-2024-07-17.tar.bz2", {"model.int8.onnx", "tokens.txt", "LICENSE"}),
         ("voice", K2 + "tts-models/sherpa-onnx-supertonic-3-tts-int8-2026-05-11.tar.bz2",
          {"duration_predictor.int8.onnx", "text_encoder.int8.onnx", "vector_estimator.int8.onnx", "vocoder.int8.onnx", "tts.json", "unicode_indexer.bin", "voice.bin", "LICENSE"}),
         ("precise", K2 + "asr-models/sherpa-onnx-qwen3-asr-0.6B-int8-2026-03-25.tar.bz2",
          {"conv_frontend.onnx", "encoder.int8.onnx", "decoder.int8.onnx", "tokenizer/vocab.json", "tokenizer/merges.txt", "tokenizer/tokenizer_config.json"})]


def fetch(url, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    print("download", url.rsplit("/", 1)[1], flush=True)
    with urllib.request.urlopen(url, timeout=60) as r, open(part, "wb") as f:
        total, got, shown = int(r.headers.get("Content-Length") or 0), 0, -1
        while block := r.read(1 << 20):
            f.write(block)
            got += len(block)
            if total and got * 100 // total != shown:
                shown = got * 100 // total
                print(f"PROGRESS {shown}", flush=True)
    part.replace(path)


want_groups = set(sys.argv[1:]) or {"ear", "voice", "hand"}
FILES = [f for f in FILES if (f[0].split("/")[0] if "/" in f[0] else "hand") in want_groups]
PACKS = [p for p in PACKS if p[0] in want_groups]
failed = 0
for name, url in FILES:
    try:
        if not (ROOT / name).exists():
            fetch(url, ROOT / name)
    except OSError as e:
        failed, _ = 1, print("FAILED", name, e)
for folder, url, want in PACKS:
    out = ROOT / folder
    out.mkdir(parents=True, exist_ok=True)
    if all((out / n).exists() for n in want):
        continue
    pack = ROOT / (folder + ".tar.bz2")
    try:
        fetch(url, pack)
        with tarfile.open(pack) as t:
            for m in t:
                n = Path(m.name).name
                n = "tokenizer/" + n if "/tokenizer/" in m.name else n
                if m.isfile() and n in want:           # 필요한 파일만 이름으로 꺼낸다
                    (out / n).parent.mkdir(exist_ok=True)
                    with t.extractfile(m) as src, open(out / n, "wb") as dst:
                        shutil.copyfileobj(src, dst)
    except (OSError, tarfile.TarError) as e:
        failed, _ = 1, print("FAILED", folder, e)
    pack.unlink(missing_ok=True)
print("models ready" if not failed else "some models are missing")
sys.exit(failed)
