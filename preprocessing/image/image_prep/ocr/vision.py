"""macOS Vision OCR 엔진 (PaddleOCR 휠이 없는 Python 버전에서 쓰는 대체 엔진).
vision_ocr.swift를 처음 한 번 swiftc로 컴파일해 캐시 폴더에 두고, 이미지마다 실행해 줄 단위 결과를 받는다."""
import json
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image

from .base import OCRBlock, OCREngine

SRC = Path(__file__).with_name("vision_ocr.swift")
BIN = Path(tempfile.gettempdir()) / "mix_vision_ocr"


def _binary():
    if not BIN.exists() or BIN.stat().st_mtime < SRC.stat().st_mtime:
        subprocess.run(["swiftc", "-O", str(SRC), "-o", str(BIN)], check=True)
    return BIN


class VisionOCREngine(OCREngine):
    name = "vision"

    def __init__(self, **_):
        self.bin = _binary()

    def recognize(self, image_rgb: np.ndarray) -> list[OCRBlock]:
        with tempfile.NamedTemporaryFile(suffix=".png") as f:
            Image.fromarray(image_rgb).save(f.name)
            out = subprocess.run([str(self.bin), f.name], capture_output=True, text=True, check=True).stdout
        blocks = []
        for line in out.splitlines():
            d = json.loads(line)
            blocks.append(OCRBlock(text=d["text"], quad=d["quad"], confidence=float(d["conf"])))
        return blocks
