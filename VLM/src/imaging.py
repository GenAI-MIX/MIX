"""이미지 로드·축소·조각내기.

이 프로젝트 데이터는 매우 크다(영상 캡처 최대 3840px, 광고 이미지는 높이 10,000px 이상도 있음).
한 장을 통째로 줄이면 작은 위험고지 글씨가 뭉개지므로, 세로로 긴 이미지는 조각내서 읽는다.
"""
from __future__ import annotations

from pathlib import Path
from typing import List, Tuple, Union

from PIL import Image

_LANCZOS = getattr(Image, "Resampling", Image).LANCZOS
ImageLike = Union[str, Path, Image.Image]


def load_image(src: ImageLike, max_side: int = 2048) -> Image.Image:
    """RGB로 열고 긴 변이 max_side를 넘으면 비율을 유지해 줄인다."""
    img = src.convert("RGB") if isinstance(src, Image.Image) else Image.open(src).convert("RGB")
    w, h = img.size
    scale = min(1.0, max_side / max(w, h))
    if scale < 1.0:
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), _LANCZOS)
    return img


def tile_image(img: Image.Image, max_w: int = 1600, ratio: float = 1.2, overlap: float = 0.15) -> List[Image.Image]:
    """가로를 max_w 이하로 줄인 뒤, 세로로 (가로*ratio) 높이 조각으로 자른다. 조각끼리 overlap 비율만큼 겹친다."""
    w, h = img.size
    if w > max_w:
        img = img.resize((max_w, max(1, int(h * max_w / w))), _LANCZOS)
        w, h = img.size
    tile_h = int(w * ratio)
    if h <= tile_h:
        return [img]
    step = max(1, int(tile_h * (1 - overlap)))
    tiles, y = [], 0
    while True:
        y2 = min(y + tile_h, h)
        tiles.append(img.crop((0, y, w, y2)))
        if y2 >= h:
            break
        y += step
    return tiles


def prepare_images(
    src: ImageLike,
    max_side: int = 2048,
    max_tiles: int = 12,
    allow_tiling: bool = True,
    tall_ratio: float = 1.2,
) -> Tuple[List[Image.Image], bool]:
    """VLM에 넣을 이미지 목록과 '조각냈는지' 여부를 반환한다.

    세로로 긴 이미지(높이 > 가로*tall_ratio)만 조각내고, 나머지는 max_side로 줄여 한 장으로 쓴다.
    """
    full = load_image(src, max_side=10 ** 9)
    if allow_tiling and full.height > full.width * tall_ratio:
        return tile_image(full, ratio=tall_ratio)[:max_tiles], True
    return [load_image(full, max_side=max_side)], False
