# 리포트 생성 (프론트 화면용 JSON)

05 판정(RAG·LLM), 05 문구 제안, 06 수정안, VLM 결과를 광고 1건당 **리포트 JSON 1개**로 합친다.
프론트는 이 JSON만 읽어서 보여주면 되고, 판단 규칙(어떤 조치가 필수인지, 어떤 판형 기준인지 등)은 모두 여기서 정한다.

```bash
python report/build_report.py --all                  # 전체 285건
python report/build_report.py --ids AD01,P021,V110   # 일부
python report/build_report.py --all --profile A4     # 이미지 기준 판형 지정
```

- 표준 라이브러리만 사용 (설치 불필요). 다른 파트의 결과 파일은 **읽기만** 한다.
- 입력이 바뀌면(05 재판정, 06 재실행) 다시 실행하면 된다. 06의 `export_web.py`가 먼저 돌아 있어야 한다.

## 입력

| 파트 | 파일 | 쓰는 내용 |
|---|---|---|
| 05 판정 | `rag/outputs/{id}__gpt-6-luna.json` | 항목별 판정·이유·근거 카드·광고 문구·근거 검증 |
| 05 제안 | `rag/outputs/suggest/{id}.json` | 추가할 문구, 표현 대안 + 재검사 |
| 05 기준 | `rag/data/checks.csv`, `cards.csv` | 항목 이름·영역·법 기준, 근거 조항 원문 |
| 06 수정안 | `data/processed/remediation/web/ads/{id}.json` | 판형별 결정·쉬운 설명·수정 전후 수치·디자이너 브리프·이미지 경로 |
| VLM | `VLM/outputs/ad_NN.json`, `video_NNN.json` | 핵심 카피·고지 문구 (AD01~AD50, 기존 영상 일부만) |
| 전처리 | `data/processed/{image,video}/json/{id}.json` | 원본 이미지 경로·크기 |

## 출력 (`data/processed/report/`)

| 파일 | 화면 |
|---|---|
| `index.json` | 광고 목록 화면 (상태 배지·한 줄 결론·조치 수) |
| `ads/{id}.json` | 광고 상세 리포트 화면 |
| `summary.json` | 전체 현황 화면 (상태·결정 분포, 자주 걸린 항목) |

이미지 경로(`src`)는 레포 루트 기준 상대 경로다. `data/processed/remediation/web/img/`는 git에 없으므로 06 `export_web.py`를 실행해야 생긴다.

## `ads/{id}.json` 구조

```jsonc
{
  "schema_version": "1.0",
  "id": "AD01",
  "kind": "image",                     // image | video | video_capture(기존 영상 캡처)
  "ad": { "brand", "title", "link", "product", "product_by", "product_reason",
          "media", "size", "duration", "original_image", "thumb": {src,w,h} },

  // ① 맨 위 요약
  "overall": {
    "status": "fix",                   // fix(수정 필요) | review(확인 필요) | pass(통과) | unknown(결과 없음)
    "status_label": "수정 필요",
    "headline": "반드시 고쳐야 할 사항 1건, 확인할 사항 3건이 있습니다.",
    "summary": ["표시 방법: …", "항목 판정: 20개 항목 중 위반 0 · 확인필요 3 · …"],
    "action_counts": { "필수": 1, "디자이너": 0, "확인": 3 }
  },

  // ② 해야 할 일 (우선순위 순)
  "actions": [{
    "id": 1, "priority": "필수",         // 필수 | 디자이너 | 확인
    "rank": 1,
    "type": "replace_display",         // replace_display | designer | add_notice | add_text | rewrite | review
    "area": "표시 방법",
    "verb": "위험고지 교체", "target": "수정안 적용 (A4 인쇄 기준)",
    "title": "위험고지 교체 · 수정안 적용 (A4 인쇄 기준)",
    "detail": "배경 여백을 조금씩 모아 고지 공간을 만들었습니다.",
    "source": "06",                    // 05 | 06
    "check_ids": ["A3"],
    "needs_input": true,               // 【 】 값을 채워야 함
    "evidence_issue": null,            // 05 근거 검증 실패 사유 (있으면 '근거 확인 필요' 배지)
    "section": "display_fix"           // 자세히 보기로 이동할 섹션: checks | display_fix | text_fix
  }],

  // ③ 항목별 판정 (05)
  "checks": {
    "counts": { "위반": 0, "확인필요": 3, "적합": 13, "해당없음": 4 },
    "areas": [{                        // 표시 방법 → 필수 내용 → 금지 표현 → 심의 표시 → 추천·보증
      "area": "금지 표현", "counts": {…},
      "items": [{
        "check_id": "C3", "item": "허위·과장, 최상급, 수익 과도 기대 표현",
        "verdict": "확인필요",           // 리포트 기준 판정 (위반 | 확인필요 | 적합 | 해당없음)
        "verdict_05": "확인필요",        // 05 원래 판정
        "basis": "AI 판단",             // 측정 | AI 판단
        "reason": "…", "measure": "…",
        "ad_quote": "광고에서 문제가 된 문구",
        "quote": "근거 조항에서 인용한 문장",
        "evidence": [{ "card_id", "citation": "금융소비자 보호에 관한 법률 시행령 제18조 ①",
                       "doc", "doc_type", "article", "article_title", "clause",
                       "text": "조항 원문", "url", "quoted": true }],
        "law": "법 기준 요약", "rule": "우리 판정 규칙",
        "evidence_issue": null, "recheck": null,
        "profile_value": { "value": 3.0, "threshold": 2.13, "label": "글자 크기" },   // 이미지 A2~A4만
        "handled_by": null,             // "display_fix"면 표시 방법 수정안에서 다룸 (조치 목록에 따로 안 올림)
        "notes": ["화면에 보여줄 보충 설명"]
      }]
    }],
    "not_applicable": [{ "check_id", "item", "area" }]   // 상품 유형·매체상 검사 대상이 아닌 항목
  },

  // ④ 표시 방법 수정안 (06)
  "display_fix": {
    // 이미지·영상 캡처
    "kind": "image", "profile": "A4", "profile_label": "A4 인쇄",
    "original_image": {src,w,h},
    "profiles": { "A4": {
        "label", "decision", "summary", "grade", "grade_reasons", "needs_input",
        "has_result": true,             // false면 완성본 없음 → after 값은 null
        "checks": [{ "id", "label", "help", "threshold", "op", "before", "after", "pass_before", "pass_after" }],
        "problems": [{ "check", "label", "text" }],
        "method": { "name", "label", "explain" },
        "alternatives": [{ "name", "label", "passed", "recommended", "explain", "why_not", "image" }],
        "added_text": [...], "designer_brief": {summary, todo, space, why_not_auto, ideas, keep},
        "result_image": {src,w,h} } , "mobile": {…} },
    "matrix": [{ "profile", "label", "decision", "grade" }],
    // 영상 캡처만: "decision", "timeline": {before, after, notes, checks_before, checks_after}

    // 영상(kind: video)은 판형 없이 한 덩어리:
    // decision, summary, grade, checks, timeline{duration, required_seconds, before, after, after_applied},
    // keyframes[{t, label, segment_kind, before, after}], edit_steps, why_not
  },

  // ⑤ 문구 수정 제안 (05 suggest)
  "text_fix": {
    "add": [{ "check_id", "item", "verdict", "text", "needs_input", "reason", "evidence_issue" }],
    "rewrite": [{ "check_id", "item", "verdict", "original", "reason", "card_ids", "evidence_issue",
                  "alternatives": [{ "text", "changed", "fill": ["채울 값"], "recheck": "통과|근거 필요|불통과", "recheck_reason" }] }],
    "skipped": [{ "check_id", "reason" }]
  },

  "ai_opinion": [{ "group": "AD", "label": "표시 방법·심의 표시", "text": "05 LLM 종합 의견" }],
  "vlm": { "product_type", "claims": [{text, role}], "disclosures": [{text, role}], "warnings", "note" },  // 없으면 null
  "meta": { "judge_model", "judged_at", "suggest_created_at", "profile", "warnings": [], "disclaimer" }
}
```

없는 파트는 `null` 또는 빈 배열이다. 예를 들어 기존 영상 캡처(VC)에는 05 판정이 없어서 `checks.areas`가 비어 있고, `meta.warnings`에 사유가 적힌다.

## 판단 규칙 (`compose.py`)

| 규칙 | 내용 |
|---|---|
| 기준 판형 | `--profile`로 지정하지 않으면 포스터는 A4 인쇄, 그 밖의 이미지는 모바일 피드, 영상 캡처는 영상 고지 화면 |
| A2~A4 판정 맞추기 | 이미지의 A2·A3·A4는 기준 판형의 06 측정값으로 판정. 05(모바일 기준)와 다르면 `verdict_05`와 `notes`에 남김 |
| 완성본 없으면 수정 후 값 숨김 | 06에 완성본이 없으면(디자이너 검토 등) `after`·`pass_after`를 `null`로 |
| 중복 조치 제거 | 표시 방법 항목(A)과 원인이 A뿐인 C5, '고지 없음'일 때 A1은 `handled_by: "display_fix"` → 표시 방법 조치 하나로 |
| 근거 검증 실패 | 05 `issues`가 있으면 위반이어도 우선순위를 `확인`으로 낮추고 `evidence_issue`에 사유 |
| 우선순위 | 05 위반 → 필수 · 06 수정안/고지 없음 → 필수 · 06 디자이너 검토 → 디자이너 · 05 확인필요, 06 B등급 → 확인 |
| 전체 상태 | 필수가 있으면 수정 필요 · 디자이너/확인만 있으면 확인 필요 · 없으면 통과 |

## 파일

```
report/
├─ README.md
├─ build_report.py   ← 실행 (ads/·index.json·summary.json)
├─ sources.py        ← 입력 파일 읽기, ID 맞추기 (AD01 ↔ ad_01, VC003 ↔ video_003)
├─ compose.py        ← 광고 1건 리포트 만들기 (판단 규칙)
└─ legal.py          ← 규정 카드 ID → 근거 조항
```

## 한계

- P 광고(P001~P100)는 어느 파트에도 브랜드 정보가 없어 `brand`가 `null`
- 06 웹 결과에는 모바일 피드·A4 인쇄 두 판형만 있음 (다른 판형은 06 `report_input.json`에만 있음)
- 기준 판형을 사용자가 고르는 화면을 만들면 `display_fix.profiles`에 두 판형이 모두 들어 있으니 프론트에서 바꿔 보여줄 수 있음. 단 `overall`·`actions`는 기준 판형으로 계산된 값이므로, 판형을 바꿔 계산하려면 `--profile`로 다시 만들어야 함
