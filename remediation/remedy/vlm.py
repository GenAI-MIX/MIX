"""VLM 결과 연동 (예서 님 VLM/outputs/ad_NN.json).

형식: {"id", "kind": "ad", "file", "ok", "judgment": {"product_type", "claims": [{text, role, block_ids}],
       "disclosures": [{id, text, role, block_ids}], "visual_relation", "suspicions"}}
- 파일 이름 ad_NN ↔ 우리 광고 ADNN (P*** 광고와 영상은 VLM 결과 없음).
- VLM 결과의 block_ids는 우리 OCR 블록 번호와 맞지 않음(ocr_mode=false) → **문구를 맞춰** 우리 OCR 블록에 연결.
- 쓰는 곳
  ① 핵심 문구 보호: claims(헤드라인·혜택·가입 유도)에 해당하는 OCR 블록 → 늘릴 줄·배치·최종 검사에서 건드리지 않는 요소
  ② 고지 문구: disclosures 중 우리 고지 블록과 문구가 잘 맞는 것 → 원본 글자를 재배치할 수 없을 때 OCR 대신
     (VLM이 OCR 오탈자를 바로잡은 문구; 맞춤 정도가 낮으면 쓰지 않음 — VLM이 지어낸 문구 방지)
  ③ 고지 누락 의심: 위험고지 역할인데 이미지의 어떤 고지 블록과도 맞지 않는 VLM 고지 → 검토용으로 기록만
"""
import json
import re
from difflib import SequenceMatcher
from pathlib import Path


def load(vlm_dir, ad_id):
    if not vlm_dir:
        return None
    d = Path(vlm_dir)
    names = [f"{ad_id}.json", f"{ad_id}_vlm.json"]
    m = re.fullmatch(r"AD(\d+)", str(ad_id))
    if m:
        names.append(f"ad_{int(m.group(1)):02d}.json")
    m = re.fullmatch(r"VC(\d+)", str(ad_id))           # 기존 영상 1~100 고지 화면 캡처
    if m:
        names.append(f"video_{int(m.group(1)):03d}.json")
    for name in names:
        p = d / name
        if p.exists():
            res = json.loads(p.read_text(encoding="utf-8"))
            return res if res.get("ok", True) and res.get("judgment") is not None else None
    return None


def _norm(t):
    return re.sub(r"[\s·.,()\[\]【】\"'“”‘’※■*~\-]", "", t or "")


def match_blocks(text, blocks, thr=0.72):
    """VLM 문구 하나 → 그 문구를 이루는 OCR 블록들. 블록 문구가 VLM 문구 안에 들어 있거나(조각) 거의 같으면 연결."""
    nt = _norm(text)
    out = []
    for b in blocks:
        nb = _norm(b["text"])
        if len(nb) < 3:
            continue
        if (len(nb) >= 5 and nb in nt) or (len(nt) >= 5 and nt in nb) or SequenceMatcher(None, nb, nt).ratio() >= thr:
            out.append(b["id"])
    return out


def claims_blocks(res, blocks):
    """헤드라인·혜택·가입 유도 문구의 OCR 블록 id (보호 대상)."""
    if not res:
        return set()
    ids = set()
    for c in (res.get("judgment") or {}).get("claims") or []:
        ids.update(match_blocks(c.get("text", ""), blocks))
    return ids


def disclosure_text_for(res, target_blocks, thr=0.8):
    """고지 문단(우리 OCR 블록들)에 맞는 VLM 고지 문구. 문단 전체 문구와 충분히 같을 때만."""
    if not res:
        return None
    ocr = " ".join(b["text"] for b in target_blocks)
    best, score = None, 0.0
    discs = (res.get("judgment") or {}).get("disclosures") or []
    # VLM은 한 문단을 여러 고지로 나누기도 함 → 문단 안에 들어오는 고지들을 이어 붙여서도 비교
    inside = [d["text"] for d in discs if _norm(d["text"]) and SequenceMatcher(None, _norm(d["text"]), _norm(ocr)).find_longest_match(
        0, len(_norm(d["text"])), 0, len(_norm(ocr))).size >= 0.7 * len(_norm(d["text"]))]
    for cand in [d["text"] for d in discs] + ([" ".join(inside)] if len(inside) > 1 else []):
        s = SequenceMatcher(None, _norm(cand), _norm(ocr)).ratio()
        if s > score:
            best, score = cand, s
    return (best, round(score, 2)) if best and score >= thr else (None, round(score, 2))


def unmatched_risk(res, notice_blocks):
    """VLM이 위험고지로 본 문구 중 이미지의 고지 블록 어디와도 맞지 않는 것 (누락·오인식 의심, 검토용)."""
    if not res:
        return []
    out = []
    for d in (res.get("judgment") or {}).get("disclosures") or []:
        if d.get("role") not in ("investment_risk", "guarantee", "fee"):
            continue
        if not match_blocks(d.get("text", ""), notice_blocks, thr=0.6):
            out.append({"role": d.get("role"), "text": d.get("text")})
    return out


def product_type(res):
    return (res.get("judgment") or {}).get("product_type") if res else None


def summary(res):
    if not res:
        return {"used": False}
    j = res.get("judgment") or {}
    vr = j.get("visual_relation") or {}
    return {"used": True, "product_type": j.get("product_type"), "claims": len(j.get("claims") or []),
            "disclosures": len(j.get("disclosures") or []),
            "benefit_more_prominent": vr.get("benefit_is_more_prominent"),
            "suspicions": [{"type": s.get("type"), "text": s.get("target_text"), "evidence": s.get("evidence")}
                           for s in (j.get("suspicions") or [])]}
