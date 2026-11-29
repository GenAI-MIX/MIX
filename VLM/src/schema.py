"""합의 출력 구조 (product_type / claims / disclosures / visual_relation).

역할 값 목록(CLAIM_ROLES, DISC_ROLES)은 팀과 확정 후 이 파일만 고치면 된다.
`block_ids`, `suspicions`, `visual_relation.disclosure_legibility/evidence`는 합의 구조에 없는 **선택 확장**이다
(없어도 기존 소비자가 깨지지 않도록 모두 기본값이 있다).

설계 원칙: VLM은 규정 위반 여부를 **확정하지 않는다**. 의심되는 부분(suspicions)과 판단 근거(evidence)만 제공하고,
최종 위반 판단은 규정 검토 모듈이 한다.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional

PRODUCT_TYPES = ("investment", "insurance", "loan", "card", "other")
CLAIM_ROLES = ("benefit", "headline", "enrollment_cta", "other") # 임의 추가
DISC_ROLES = ("investment_risk", "restriction", "fee", "guarantee", "review_number", "other") # 임의 추가
LEGIBILITY = ("readable", "hard_to_read", "not_assessable")  # 위험고지가 시각적으로 잘 읽히는지 (VLM의 시각적 판단)
SUSPICION_TYPES = ("emphasis_imbalance", "hard_to_read_disclosure", "missing_disclosure", "misleading_expression", "other")
# 조각(세로로 자른 일부 이미지)만 봐서는 판단할 수 없는 의심 유형 — 병합 시 버린다
WHOLE_IMAGE_ONLY_SUSPICIONS = ("emphasis_imbalance", "hard_to_read_disclosure", "missing_disclosure")


def _norm(text: Optional[str]) -> str:
    return re.sub(r"\s+", "", text or "")


def _ints(value: Any) -> List[int]:
    if not isinstance(value, (list, tuple)):
        return []
    return [v for v in value if isinstance(v, int) and not isinstance(v, bool)]


def _next_id(used: set) -> str:
    n = 1
    while f"D{n}" in used:
        n += 1
    return f"D{n}"


@dataclass
class Claim:
    text: str
    role: str = "other"
    related_disclosure_id: Optional[str] = None
    block_ids: List[int] = field(default_factory=list)


@dataclass
class Disclosure:
    id: str
    text: str
    role: str = "other"
    block_ids: List[int] = field(default_factory=list)


@dataclass
class VisualRelation:
    benefit_is_more_prominent: Optional[bool] = None
    possible_misleading_impression: Optional[str] = None
    disclosure_legibility: Optional[str] = None  # LEGIBILITY 중 하나 (선택 확장)
    evidence: Optional[str] = None               # 위 판단의 시각적 근거 한 줄 (선택 확장)


@dataclass
class Suspicion:
    """의심되는 부분 + 근거. '위반'이 아니라 '검토가 필요한 지점'이다 (최종 판단은 규정 검토 모듈)."""
    type: str = "other"
    target_text: str = ""   # 의심되는 문구(이미지에 적힌 그대로), 없으면 빈 문자열
    evidence: str = ""      # 왜 의심되는지 시각적/문맥적 근거


@dataclass
class AdJudgment:
    product_type: str = "other"
    claims: List[Claim] = field(default_factory=list)
    disclosures: List[Disclosure] = field(default_factory=list)
    visual_relation: Optional[VisualRelation] = None
    suspicions: List[Suspicion] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Dict[str, Any]) -> "AdJudgment":
        """모델이 낸 JSON을 관대하게 파싱하고 보정한다.

        - 정해진 값 밖의 역할/상품유형 → "other"
        - 없는 고지 id를 가리키는 연결 → None
        - 고지 id가 없거나 중복 → D1, D2 ... 새로 부여
        - 텍스트가 빈 항목은 버림
        """
        if not isinstance(d, dict):
            raise ValueError("judgment must be a JSON object")

        product_type = d.get("product_type")
        if product_type not in PRODUCT_TYPES:
            product_type = "other"

        disclosures: List[Disclosure] = []
        used: set = set()
        for raw in d.get("disclosures") or []:
            if not isinstance(raw, dict):
                continue
            text = str(raw.get("text") or "").strip()
            if not text:
                continue
            did = str(raw.get("id") or "").strip()
            if not did or did in used:
                did = _next_id(used)
            used.add(did)
            role = raw.get("role") if raw.get("role") in DISC_ROLES else "other"
            disclosures.append(Disclosure(id=did, text=text, role=role, block_ids=_ints(raw.get("block_ids"))))

        claims: List[Claim] = []
        for raw in d.get("claims") or []:
            if not isinstance(raw, dict):
                continue
            text = str(raw.get("text") or "").strip()
            if not text:
                continue
            rid = raw.get("related_disclosure_id")
            rid = str(rid).strip() if rid is not None else None
            if rid not in used:
                rid = None
            role = raw.get("role") if raw.get("role") in CLAIM_ROLES else "other"
            claims.append(Claim(text=text, role=role, related_disclosure_id=rid, block_ids=_ints(raw.get("block_ids"))))

        visual = None
        vr = d.get("visual_relation")
        if isinstance(vr, dict):
            prominent = vr.get("benefit_is_more_prominent")
            misleading = vr.get("possible_misleading_impression")
            legib = vr.get("disclosure_legibility")
            ev = vr.get("evidence")
            visual = VisualRelation(
                benefit_is_more_prominent=prominent if isinstance(prominent, bool) else None,
                possible_misleading_impression=str(misleading) if misleading else None,
                disclosure_legibility=legib if legib in LEGIBILITY else None,
                evidence=str(ev).strip() or None if ev else None,
            )

        suspicions: List[Suspicion] = []
        for raw in d.get("suspicions") or []:
            if not isinstance(raw, dict):
                continue
            evidence = str(raw.get("evidence") or "").strip()
            target = str(raw.get("target_text") or "").strip()
            if not evidence and not target:
                continue  # 근거도 대상도 없는 항목은 버림
            stype = raw.get("type") if raw.get("type") in SUSPICION_TYPES else "other"
            suspicions.append(Suspicion(type=stype, target_text=target, evidence=evidence))
        return cls(product_type=product_type, claims=claims, disclosures=disclosures,
                   visual_relation=visual, suspicions=suspicions)


def merge_judgments(parts: List[AdJudgment]) -> AdJudgment:
    """세로로 잘라 읽은 조각별 판정을 하나로 합친다.

    고지 id는 전역으로 다시 부여하고, 같은 문구(공백 무시)는 한 번만 남기며, 주장의 연결 id를 다시 매핑한다.
    조각만으로는 화면 전체의 강조 관계를 알 수 없으므로 visual_relation은 None으로 두고,
    화면 전체를 봐야 하는 의심 유형(WHOLE_IMAGE_ONLY_SUSPICIONS)은 버린다. 나머지 의심은 중복 제거 후 합친다.
    """
    if not parts:
        return AdJudgment()
    counts = Counter(p.product_type for p in parts if p.product_type != "other")
    merged = AdJudgment(product_type=counts.most_common(1)[0][0] if counts else "other")

    seen_disc: Dict[str, str] = {}
    seen_claim: set = set()
    for part in parts:
        id_map: Dict[str, str] = {}
        for d in part.disclosures:
            key = _norm(d.text)
            if key in seen_disc:
                id_map[d.id] = seen_disc[key]
                continue
            new_id = f"D{len(merged.disclosures) + 1}"
            seen_disc[key] = new_id
            id_map[d.id] = new_id
            merged.disclosures.append(Disclosure(id=new_id, text=d.text, role=d.role, block_ids=list(d.block_ids)))
        for c in part.claims:
            key = _norm(c.text)
            if key in seen_claim:
                continue
            seen_claim.add(key)
            merged.claims.append(Claim(
                text=c.text, role=c.role, block_ids=list(c.block_ids),
                related_disclosure_id=id_map.get(c.related_disclosure_id) if c.related_disclosure_id else None,
            ))
    seen_susp: set = set()
    for part in parts:
        for sp in part.suspicions:
            if sp.type in WHOLE_IMAGE_ONLY_SUSPICIONS:
                continue
            key = (sp.type, _norm(sp.target_text), _norm(sp.evidence))
            if key in seen_susp:
                continue
            seen_susp.add(key)
            merged.suspicions.append(Suspicion(type=sp.type, target_text=sp.target_text, evidence=sp.evidence))
    return merged
