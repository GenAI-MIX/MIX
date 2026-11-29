"""VLM 프롬프트. 출력 구조/역할 값은 schema.py와 항상 같이 바꾼다."""
from __future__ import annotations

from typing import Dict, List, Optional

from .schema import CLAIM_ROLES, DISC_ROLES, LEGIBILITY, PRODUCT_TYPES, SUSPICION_TYPES

# 형식만 보여주는 자리표시자 예시. 실제 문구처럼 보이면 모델이 그대로 베끼는 문제가 있어(실측) 꺾쇠 자리표시자를 쓴다.
EXAMPLE_JSON = """{
  "product_type": "<product_type 중 하나>",
  "claims": [
    {"text": "<이미지에 실제로 적힌 주장 문구>", "role": "<claims role 중 하나>", "related_disclosure_id": "D1 또는 null", "block_ids": []}
  ],
  "disclosures": [
    {"id": "D1", "text": "<이미지에 실제로 적힌 고지 문구>", "role": "<disclosures role 중 하나>", "block_ids": []}
  ],
  "visual_relation": {"benefit_is_more_prominent": true, "possible_misleading_impression": null,
                      "disclosure_legibility": "<readable / hard_to_read / not_assessable 중 하나>", "evidence": "<시각적 근거 한 줄>"},
  "suspicions": [
    {"type": "<suspicion type 중 하나>", "target_text": "<의심되는 문구 또는 빈 문자열>", "evidence": "<왜 의심되는지 근거>"}
  ]
}"""

RETRY_HINT = "\n\n이전 답변은 JSON 형식이 아니었습니다. 설명 없이 위 형식의 JSON 객체 하나만 출력하세요."


def build_prompt(blocks: Optional[List[Dict]] = None, whole_image: bool = True, hint: Optional[str] = None) -> str:
    p = ('당신은 금융 광고를 분석하는 도우미입니다. 광고 이미지에서 "혜택/주장(claims)"과 "고지/제한조건(disclosures)"을 '
         '구분하고, 어떤 주장에 어떤 고지가 대응하는지 연결하세요.\n\n')
    if blocks:
        lines = [f"[{b.get('id', i)}] {str(b.get('text', ''))!r}" for i, b in enumerate(blocks)]
        p += ("## OCR이 인식한 텍스트 블록 ([번호] 텍스트)\n" + "\n".join(lines) +
              "\n\n문구는 위 블록 텍스트를 바탕으로 쓰고, 해당 블록의 [번호]를 block_ids에 넣으세요. "
              "OCR 텍스트는 띄어쓰기가 빠지거나 오타가 있을 수 있으니, 이미지에서 확인되는 경우에만 바로잡고 "
              "확실하지 않으면 OCR 텍스트를 그대로 쓰세요. "
              "끊긴 블록은 한 문장으로 합쳐도 됩니다(합친 블록 번호를 모두 기입). "
              "표의 숫자처럼 광고 문구가 아닌 블록은 무시해도 됩니다. "
              "블록에 없는 글자가 이미지에 확실히 보이면 block_ids를 빈 리스트로 두고 추가하세요.\n\n")
    else:
        p += ("이미지에서 글자를 직접 읽으세요. 보이지 않는 글자를 추측하지 말고, 너무 작아 읽을 수 없는 글씨는 건너뛰세요. "
              "block_ids는 빈 리스트로 두세요.\n\n")
    p += ("## 필드 설명\n"
          f"- product_type: {' / '.join(PRODUCT_TYPES)}\n"
          f"- claims[].role: {' / '.join(CLAIM_ROLES)}  (benefit=수익·혜택 표현, headline=헤드라인 카피, enrollment_cta=가입 유도)\n"
          f"- disclosures[].role: {' / '.join(DISC_ROLES)}  "
          "(investment_risk=원금손실·투자위험, restriction=제한조건·유의사항, fee=수수료·비용, "
          "guarantee=예금자보호·보장 관련, review_number=심의필 번호)\n"
          "- claims[].related_disclosure_id: 그 주장에 대응하는 고지의 id. 대응하는 고지가 없으면 null\n"
          "- disclosures[].id: D1, D2, ... (이미지 안에서 유일)\n")
    if whole_image:
        p += ("- visual_relation: 혜택 문구가 고지보다 훨씬 눈에 띄는지(benefit_is_more_prominent), "
              "오인 소지(possible_misleading_impression, 없으면 null), "
              f"위험고지가 시각적으로 잘 읽히는지(disclosure_legibility: {' / '.join(LEGIBILITY)}, 고지가 없거나 판단 불가면 not_assessable), "
              "그 판단의 시각적 근거 한 줄(evidence)\n"
              f"- suspicions[].type: {' / '.join(SUSPICION_TYPES)}\n")
    else:
        p += ("- visual_relation: 이 이미지는 광고의 일부 조각이므로 반드시 null\n"
              "- suspicions[].type: misleading_expression / other 만 사용 (조각만으로는 강조·가독성·고지 누락을 판단할 수 없음)\n")
    p += ("- suspicions: **규정 위반 여부를 판정하지 마세요.** 검토가 필요해 보이는 지점만 target_text(이미지에 적힌 그대로)와 "
          "evidence(근거)로 적고, 의심 지점이 없으면 빈 리스트로 두세요. 최종 위반 판단은 별도의 규정 검토 모듈이 합니다.\n")
    if hint:
        p += f"\n## 참고\n{hint}\n"
    p += ("\n반드시 아래 JSON 형식으로만 답하세요(설명, 코드블록 금지). 이미지에 적혀 있지 않은 문구는 절대 만들어 쓰지 말고, 해당 항목이 없으면 빈 리스트로 두세요. 아래는 형식 예시일 뿐이며 <> 안은 실제 내용으로 바꿔 쓰세요.\n"
          + EXAMPLE_JSON)
    return p


VIDEO_HINT = ("이 이미지는 영상 광고의 한 장면(프레임)입니다. 화면 하단에 흐르는 자막은 문장이 중간에서 잘려 있을 수 있으니 "
              "보이는 부분만 사용하고, 잘린 부분을 추측해서 채우지 마세요.")
