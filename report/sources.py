"""리포트 입력 읽기. 다른 파트의 결과 파일은 읽기만 하고 고치지 않는다.

| 파트 | 파일 | 쓰는 내용 |
|---|---|---|
| 05 판정 | rag/outputs/{id}__{model}.json | 항목별 판정·이유·근거 카드·광고 문구·근거 검증 |
| 05 제안 | rag/outputs/suggest/{id}.json | 추가할 문구, 표현 대안 |
| 05 기준 | rag/data/checks.csv, cards.csv | 항목 이름·영역, 근거 조항 |
| 06 수정안 | data/processed/remediation/web/ads/{id}.json | 판형별 결정·쉬운 설명·수정 전후 수치·디자이너 브리프 |
| VLM | VLM/outputs/ad_NN.json, video_NNN.json | 핵심 카피·고지 문구 (참고용) |
| 전처리 | data/processed/{image,video}/json/{id}.json | 원본 이미지 경로·크기 |
"""
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PATHS = {
    "judge": ROOT / "rag" / "outputs",
    "suggest": ROOT / "rag" / "outputs" / "suggest",
    "checks": ROOT / "rag" / "data" / "checks.csv",
    "cards": ROOT / "rag" / "data" / "cards.csv",
    "web": ROOT / "data" / "processed" / "remediation" / "web",
    "vlm": ROOT / "VLM" / "outputs",
    "prep_image": ROOT / "data" / "processed" / "image" / "json",
    "prep_video": ROOT / "data" / "processed" / "video" / "json",
}


def _json(p):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _csv(p):
    with open(p, encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def rel(p):
    """레포 기준 상대 경로 (프론트에서 쓰기 쉽게). 없으면 None."""
    if not p:
        return None
    p = Path(p)
    p = p if p.is_absolute() else ROOT / p
    return str(p.relative_to(ROOT)) if p.exists() else None


class Sources:
    def __init__(self, judge_model="gpt-6-luna", paths=None):
        self.paths = {**PATHS, **(paths or {})}
        self.judge_model = judge_model
        self.checks = {r["check_id"]: r for r in _csv(self.paths["checks"])}
        self.cards = {r["id"]: r for r in _csv(self.paths["cards"])}
        self.web_index = _json(self.paths["web"] / "index.json") or {"ads": [], "profiles": {}}

    # ---------- 광고 목록 ----------
    def all_ids(self):
        """06 웹 목록 + 05 판정 목록의 합집합 (순서: 06 목록 순, 그다음 05에만 있는 것)."""
        ids = [a["id"] for a in self.web_index.get("ads", [])]
        seen = set(ids)
        for p in sorted(self.paths["judge"].glob(f"*__{self.judge_model}.json")):
            i = p.name.split("__")[0]
            if i not in seen:
                ids.append(i)
                seen.add(i)
        return ids

    # ---------- 파트별 ----------
    def judge(self, ad_id):
        return _json(self.paths["judge"] / f"{ad_id}__{self.judge_model}.json")

    def suggest(self, ad_id):
        return _json(self.paths["suggest"] / f"{ad_id}.json")

    def remediation(self, ad_id):
        return _json(self.paths["web"] / "ads" / f"{ad_id}.json")

    def prep(self, ad_id):
        return _json(self.paths["prep_image"] / f"{ad_id}.json") or _json(self.paths["prep_video"] / f"{ad_id}.json")

    def vlm(self, ad_id):
        """AD01 ↔ ad_01.json, VC003 ↔ video_003.json. 그 밖(P·V)은 VLM 결과 없음."""
        m = re.fullmatch(r"AD(\d+)", ad_id)
        if m:
            return _json(self.paths["vlm"] / f"ad_{int(m.group(1)):02d}.json")
        m = re.fullmatch(r"VC(\d+)", ad_id)
        if m:
            return _json(self.paths["vlm"] / f"video_{int(m.group(1)):03d}.json")
        return None
