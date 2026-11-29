"""VLM 결과 연동 (예서 님 VLM/quickstart.py → VLMAnalyzer.analyze(...).to_dict()).

결과 JSON 형식이 바뀌어도 쓰도록 넓게 읽는다:
- 보호 영역: 어디에 있든 {"bbox": [x0,y0,x1,y1], "label"/"type"/"category"/"name": ...} 항목 중
  이름표가 PROTECT_WORDS에 걸리는 것 → 배치·여백 회수·사진 다듬기·최종 검사에서 건드리지 않는 요소
- 고지 원문: 키 이름에 notice/고지/disclaimer/risk가 들어간 문자열(또는 문자열 목록) → 원본 글자를 재배치할 수
  없어 글꼴로 다시 써야 할 때 OCR 대신 사용
bbox가 0~1 비율이면 이미지 크기를 곱해 픽셀로 바꾼다.
"""
import json
from pathlib import Path

PROTECT_WORDS = ("face", "person", "people", "human", "인물", "얼굴", "사람", "product", "제품", "상품", "logo", "로고",
                 "headline", "헤드라인", "title", "제목", "qr", "card", "카드", "phone", "휴대폰", "mascot", "캐릭터",
                 "character", "object", "visual", "비주얼", "graphic", "chart", "표", "table", "badge", "seal", "도장")
TEXT_KEYS = ("notice", "고지", "disclaimer", "risk", "caution", "유의")


def load(vlm_dir, ad_id):
    if not vlm_dir:
        return None
    for name in (f"{ad_id}.json", f"{ad_id}_vlm.json"):
        p = Path(vlm_dir) / name
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
    return None


def _walk(o, path=()):
    if isinstance(o, dict):
        yield path, o
        for k, v in o.items():
            yield from _walk(v, path + (str(k),))
    elif isinstance(o, list):
        for i, v in enumerate(o):
            yield from _walk(v, path + (str(i),))


def _to_px(b, W, H):
    b = [float(v) for v in b[:4]]
    if max(b) <= 1.5:                       # 0~1 비율 좌표
        b = [b[0] * W, b[1] * H, b[2] * W, b[3] * H]
    if b[2] < b[0] or b[3] < b[1]:          # [x, y, w, h] 형식
        b = [b[0], b[1], b[0] + b[2], b[1] + b[3]]
    return [int(round(v)) for v in b]


def protected_boxes(res, W, H):
    """보호할 요소 상자 (픽셀)."""
    out = []
    if not res:
        return out
    for path, d in _walk(res):
        bb = d.get("bbox") or d.get("box") or d.get("bounding_box")
        if not isinstance(bb, (list, tuple)) or len(bb) < 4:
            continue
        label = " ".join(str(d.get(k, "")) for k in ("label", "type", "category", "name", "role", "class")).lower()
        label += " " + " ".join(path).lower()
        if any(w in label for w in PROTECT_WORDS) and not any(w in label for w in TEXT_KEYS):
            try:
                out.append(_to_px(bb, W, H))
            except (TypeError, ValueError):
                pass
    return out


def notice_text(res):
    """VLM이 읽은 위험고지 원문 (없으면 None)."""
    if not res:
        return None
    best = None
    for path, d in _walk(res):
        for k, v in d.items():
            if any(w in str(k).lower() for w in TEXT_KEYS):
                if isinstance(v, str) and len(v) > 20:
                    best = v if best is None or len(v) > len(best) else best
                elif isinstance(v, list) and v and all(isinstance(x, str) for x in v):
                    j = "\n".join(v)
                    best = j if best is None or len(j) > len(best) else best
    return best
