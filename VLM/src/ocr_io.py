"""JSON 읽기 어댑터.

실제 형식 1 — 이미지 광고 (저장소 data/processed 의 AD01.json 기준):
  {"ad_id": "AD01", "image": "data/raw/images/.../xxx.png", "size": [w, h],
   "ocr_blocks": [{"id": 0, "text": "...", "bbox": [x1, y1, x2, y2], "conf": 0.99,
                   "type": "headline", "h_px": 8.0, "contrast": 7.7}, ...],
   "paragraphs": [...], "metrics": {...}, "crops": [...], "vlm_judgment": null, "label": null}

실제 형식 2 — 영상 광고 (V102.json 기준): `video`(원본 mp4), `screens`[{id, t_start, t_end, rep_t, card_ids, frame, ...}],
  `cards`, `risk_exposures`, `ocr_blocks`[{screen_id, id, text, ...}], `review_no`, `csv`.
  ⚠ 영상에서는 블록 `id`가 **장면(screen)마다 0부터 다시 시작**한다 → 장면 단위로 분석하고 (screen_id, id)로 구분한다.

- 이미지 파일명과 JSON 파일명이 다르므로, 이미지는 JSON 안의 `image` 경로(영상은 `screens[].frame`)로 찾는다.
- 블록의 `id`가 있으면 그것을 block_ids의 기준으로 쓴다(없으면 리스트 인덱스).
- 형식이 바뀌면 이 파일만 고치면 된다. 블록 순서는 바꾸지 않는다.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Union


def normalize_blocks(data: Any) -> Optional[List[Dict]]:
    """JSON 레코드(dict) 또는 블록 리스트 → 블록 리스트. 각 블록에 id가 없으면 인덱스를 id로 채운다."""
    blocks = data.get("ocr_blocks") if isinstance(data, dict) else data
    if not isinstance(blocks, list) or not blocks:
        return None
    out = []
    for i, b in enumerate(blocks):
        b = dict(b) if isinstance(b, dict) else {"text": str(b)}
        b.setdefault("id", i)
        out.append(b)
    return out


def load_ocr_json(path: Union[str, Path]) -> Optional[Dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_ocr_blocks(path: Union[str, Path]) -> Optional[List[Dict]]:
    rec = load_ocr_json(path)
    return normalize_blocks(rec) if rec else None


def record_kind(record: Dict[str, Any]) -> str:
    """JSON 레코드가 영상(장면 목록이 있음)인지 이미지인지 구분한다."""
    return "video" if isinstance(record.get("screens"), list) and record.get("screens") else "image"


def resolve_path(rel: Any, repo_root: Union[str, Path] = ".",
                 search_root: Optional[Union[str, Path]] = None) -> Optional[Path]:
    """JSON 안의 상대경로를 실제 파일로 해석한다.

    1) repo_root 기준 상대경로(또는 절대경로) 2) 실패하면 search_root 아래에서 파일명으로 검색.
    """
    if not rel:
        return None
    p = Path(str(rel).replace("\\", "/"))
    cand = p if p.is_absolute() else Path(repo_root) / p
    if cand.exists():
        return cand
    if search_root:
        for c in Path(search_root).rglob("*"):   # glob 패턴 대신 이름 비교 (파일명에 [ ] ( ) 가 있어서)
            if c.is_file() and c.name == p.name:
                return c
    return None


def resolve_image_path(record: Dict[str, Any], repo_root: Union[str, Path] = ".",
                       image_root: Optional[Union[str, Path]] = None) -> Optional[Path]:
    """이미지 광고 레코드의 `image` 경로를 실제 파일로 해석한다."""
    return resolve_path(record.get("image"), repo_root, image_root)


def screen_blocks(record: Dict[str, Any], screen_id: int) -> Optional[List[Dict]]:
    """영상 레코드에서 한 장면의 OCR 블록만 꺼낸다 (블록 id는 그 장면 안에서만 유일)."""
    blocks = [b for b in record.get("ocr_blocks", []) if isinstance(b, dict) and b.get("screen_id") == screen_id]
    return normalize_blocks(blocks) if blocks else None


def select_screens(record: Dict[str, Any], max_screens: int = 0) -> List[Dict[str, Any]]:
    """분석할 장면 목록. 위험고지 노출 구간의 대표 장면을 먼저, 나머지는 id 순서로. max_screens=0이면 전부.

    장면마다 VLM을 한 번씩 호출하므로(비용), 시간이 없으면 max_screens로 줄인다.
    """
    screens = [s for s in record.get("screens", []) if isinstance(s, dict) and "id" in s]
    by_id = {s["id"]: s for s in screens}
    card_screen = {c.get("id"): c.get("screen_id") for c in record.get("cards", []) if isinstance(c, dict)}
    order: List[int] = []
    for ex in record.get("risk_exposures", []):
        sid = card_screen.get(ex.get("text_card_id"))
        if sid in by_id and sid not in order:
            order.append(sid)
    order += [s["id"] for s in screens if s["id"] not in order]
    chosen = [by_id[i] for i in order]
    return chosen[:max_screens] if max_screens else chosen
