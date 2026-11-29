"""평가 로직.

A. 영상 캡처: 심의번호 일치율 (정답: CSV)  — 간이 평가(숫자열 포함 여부)
B. 광고 문구: 역할 분류(규칙 기반 vs VLM)와 Claim–Disclosure 연결 정확도 (정답: 직접 라벨링)
C. (선택) visual_relation vs 팀의 크기 균형 측정값
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from statistics import median
from typing import Any, Dict, List, Optional, Union

import pandas as pd

from ..batch import pred_path
from ..schema import CLAIM_ROLES, DISC_ROLES

# ---------------------------------------------------------------- A. 영상 캡처 심의번호
NUM_PAT = re.compile(r"\d[\d\-–]{3,}\d")


def digits(s: Any) -> str:
    return re.sub(r"\D", "", "" if s is None else str(s))


def number_candidates(judgment: Dict[str, Any]) -> List[str]:
    texts = [d["text"] for d in judgment.get("disclosures", [])] + [c["text"] for c in judgment.get("claims", [])]
    return [digits(m) for t in texts for m in NUM_PAT.findall(t)]


def number_hit(judgment: Dict[str, Any], gt_text: Any) -> Optional[bool]:
    """정답에 번호(숫자 4자리 이상)가 없으면 None(평가 제외). 있으면 예측 번호 중 하나라도 겹치면 True."""
    gt = digits(gt_text)
    if len(gt) < 4:
        return None
    return any(len(c) >= 4 and (c in gt or gt in c) for c in number_candidates(judgment))


def evaluate_video_numbers(videos: pd.DataFrame, pred_dir: Union[str, Path]) -> pd.DataFrame:
    rows = []
    for _, r in videos.iterrows():
        p = pred_path(pred_dir, "video", r["번호"])
        if not p.exists():
            continue
        rec = json.loads(p.read_text(encoding="utf-8"))
        ok = bool(rec.get("ok"))
        rows.append({
            "번호": int(r["번호"]), "ok": ok,
            "n_disclosures": len(rec["judgment"]["disclosures"]) if ok else None,
            "number_hit": number_hit(rec["judgment"], r["gt_notice"]) if ok else None,
            "gt": r["gt_notice"],
        })
    return pd.DataFrame(rows, columns=["번호", "ok", "n_disclosures", "number_hit", "gt"])


def summarize_video_eval(ev: pd.DataFrame) -> Dict[str, Any]:
    if ev.empty:
        return {"n": 0}
    judged = ev[ev["number_hit"].notna()]
    return {
        "n": len(ev),
        "format_success_rate": float(ev["ok"].mean()),
        "number_judged": len(judged),
        "number_hits": int(judged["number_hit"].sum()) if len(judged) else 0,
        "number_accuracy": float(judged["number_hit"].mean()) if len(judged) else None,
        "found_any_disclosure_rate": float((ev["n_disclosures"].fillna(0) > 0).mean()),
    }


# ---------------------------------------------------------------- B. 역할 분류 / 연결
RULES = [  # 텍스트만 보는 키워드 규칙 기준선. 위치·크기를 못 보므로 headline은 구분할 수 없다.
    ("review_number", r"심의필|심사필|준법감시인|심의번호"),
    ("investment_risk", r"원금.{0,6}손실|투자.{0,4}위험|손실.{0,4}(가능|발생)|투자.{0,6}책임"),
    ("guarantee", r"예금자\s*보호|보호\s*한도|보장"),
    ("fee", r"수수료|보수|비용"),
    ("restriction", r"조건|제한|유의|다만|단,|면책|해지"),
    ("enrollment_cta", r"가입|신청|상담|문의|바로가기"),
    ("benefit", r"수익|혜택|최대|%|할인|환급|이자|금리"),
]


def rule_role(text: str) -> str:
    for role, pat in RULES:
        if re.search(pat, text or ""):
            return role
    return "other"


def build_label_sheet(pred_dir: Union[str, Path], sheet_path: Union[str, Path],
                      predictions_path: Union[str, Path], overwrite: bool = False) -> Dict[str, Any]:
    """직접 라벨링할 시트(예측값 없음)와 예측 파일을 따로 만든다. 시트가 이미 있으면 덮어쓰지 않는다."""
    label_rows, pred_rows = [], []
    for p in sorted(Path(pred_dir).glob("ad_*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        if not rec.get("ok"):
            continue
        j = rec["judgment"]
        cands = " | ".join(f"{d['id']}: {d['text'][:40]}" for d in j["disclosures"])
        for k, c in enumerate(j["claims"], 1):
            iid = f"C{k}"
            label_rows.append({"ad_id": rec["id"], "item_id": iid, "kind": "claim", "text": c["text"],
                               "disclosure_candidates": cands, "gold_role": "", "gold_link": ""})
            pred_rows.append({"ad_id": rec["id"], "item_id": iid, "kind": "claim", "pred_role": c["role"],
                              "pred_link": c["related_disclosure_id"] or "", "rule_role": rule_role(c["text"])})
        for d in j["disclosures"]:
            label_rows.append({"ad_id": rec["id"], "item_id": d["id"], "kind": "disclosure", "text": d["text"],
                               "disclosure_candidates": "", "gold_role": "", "gold_link": ""})
            pred_rows.append({"ad_id": rec["id"], "item_id": d["id"], "kind": "disclosure", "pred_role": d["role"],
                              "pred_link": "", "rule_role": rule_role(d["text"])})
    sheet_path, predictions_path = Path(sheet_path), Path(predictions_path)
    created = False
    if overwrite or not sheet_path.exists():
        pd.DataFrame(label_rows).to_csv(sheet_path, index=False, encoding="utf-8-sig")
        created = True
    pd.DataFrame(pred_rows).to_csv(predictions_path, index=False, encoding="utf-8-sig")
    return {"sheet_created": created, "n_items": len(label_rows),
            "claim_roles": list(CLAIM_ROLES), "disclosure_roles": list(DISC_ROLES)}


def evaluate_roles(sheet_path: Union[str, Path], predictions_path: Union[str, Path]) -> Dict[str, Any]:
    from sklearn.metrics import classification_report, f1_score

    gold = pd.read_csv(sheet_path, encoding="utf-8-sig", dtype=str).fillna("")
    pred = pd.read_csv(predictions_path, encoding="utf-8-sig", dtype=str).fillna("")
    df = gold.merge(pred, on=["ad_id", "item_id", "kind"])
    df = df[df["gold_role"].str.strip() != ""]
    if df.empty:
        return {"n_items": 0}
    labels = sorted(set(df["gold_role"]))  # 정답에 나온 역할만 평균에 포함 (그 외 역할로 예측한 건 오답으로 반영됨)
    out: Dict[str, Any] = {"n_items": len(df), "n_ads": df["ad_id"].nunique()}
    for name, col in (("rule", "rule_role"), ("vlm", "pred_role")):
        out[name] = {
            "accuracy": float((df["gold_role"] == df[col]).mean()),
            "macro_f1": float(f1_score(df["gold_role"], df[col], labels=labels, average="macro", zero_division=0)),
            "other_ratio": float((df[col] == "other").mean()),
        }
    out["vlm_report"] = classification_report(df["gold_role"], df["pred_role"], labels=labels, zero_division=0)
    cl = df[(df["kind"] == "claim") & (df["gold_link"].str.strip() != "")]
    out["link_accuracy"] = (float((cl["gold_link"].str.strip() == cl["pred_link"].str.strip()).mean())
                            if len(cl) else None)
    out["n_link_items"] = len(cl)
    out["wrong"] = df[df["gold_role"] != df["pred_role"]][
        ["ad_id", "item_id", "text", "gold_role", "pred_role", "rule_role"]]
    return out


# ---------------------------------------------------------------- C. visual_relation vs 측정값
RATIO_THR = 6.7  # 헤드라인÷고지 글자 높이 (검토 권장 6.7배 초과)


def measured_prominent(judgment: Dict[str, Any], blocks: List[Dict], thr: float = RATIO_THR) -> Optional[bool]:
    """OCR 블록의 글자 높이(h_px)와 VLM의 block_ids로 '혜택이 고지보다 눈에 띄는가'를 계산한다."""
    by_id = {b.get("id", i): b for i, b in enumerate(blocks)}   # block_ids는 블록의 id 기준

    def heights(ids):
        return [by_id[i]["h_px"] for i in ids if i in by_id and by_id[i].get("h_px")]

    big = [h for c in judgment["claims"] if c["role"] in ("headline", "benefit") for h in heights(c["block_ids"])]
    small = [h for d in judgment["disclosures"] for h in heights(d["block_ids"])]
    if not big or not small:
        return None
    return max(big) / median(small) > thr


def evaluate_prominence(out_dir: Union[str, Path], thr: float = RATIO_THR) -> Dict[str, Any]:
    """run-json 결과(out_dir/*.json)에서 VLM의 benefit_is_more_prominent 와 측정값(h_px 비율)의 일치율을 계산한다.

    이미지는 광고 1건이 1행, 영상은 장면(screen)마다 1행이다(블록 id가 장면 안에서만 유일하므로).
    """
    from ..ocr_io import record_kind, screen_blocks

    rows = []

    def add(name, j, blocks):
        if not j or not blocks:
            return
        vlm = (j.get("visual_relation") or {}).get("benefit_is_more_prominent")
        measured = measured_prominent(j, blocks, thr)
        if vlm is None or measured is None:
            return
        rows.append({"ad_id": name, "vlm": vlm, "measured": measured, "agree": vlm == measured})

    for p in sorted(Path(out_dir).glob("*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        name = rec.get("ad_id", p.stem)
        if record_kind(rec) == "video":
            for s in rec["screens"]:
                add(f"{name}#s{s['id']}", s.get("vlm_judgment"), screen_blocks(rec, s["id"]))
        else:
            add(name, rec.get("vlm_judgment"), rec.get("ocr_blocks"))
    df = pd.DataFrame(rows, columns=["ad_id", "vlm", "measured", "agree"])
    return {"n_compared": len(df), "agreement": float(df["agree"].mean()) if len(df) else None, "details": df}
