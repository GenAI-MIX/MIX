# 06 수정안 생성 · 시각화 (이미지·영상 광고)

> 핵심: 고지 글자를 다시 타이핑하지 않고 **원본 글자 이미지를 키워 재배치** (글꼴·강조색·기호·철자 그대로). 완성본은 요소 겹침·띠 밖 넘침을 최종 검사해 통과한 것만 내보내고, **A(그대로 사용)/B(확인 사유 있음)** 등급을 붙인다.

위험고지 표시가 기준에 못 미치는 광고만, **원본 디자인의 결을 지키면서** 고친 수정안을 만든다.
설계 원칙과 상황별 처방은 [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md) 참고.

- 기준을 이미 통과한 광고는 고치지 않음 → **원본 유지**
- 광고 **규격(px)·영상 길이는 그대로**. 필요한 공간은 광고 안에서 찾음
- 광고마다 **상황(매체·고지 컨테이너·배경)을 먼저 분류**하고, 상황에 맞는 디자인 방법을 조합해 여러 후보안을 만듦
- 고친 뒤 **전처리와 같은 계산식**(`preprocessing/image/image_prep/metrics.py`)으로 다시 재서 통과한 안 중 원본을 가장 덜 바꾸는 안을 추천
- 어떤 안으로도 안 되면 억지로 맞추지 않고 **디자이너 브리프**(필요한 공간·안 된 이유)를 남김
- 05 LLM 판정 결과가 있으면 필수 문구 추가(B·D1)와 표현 위치 표시(C·E)도 함께 함

## 폴더 구성

```
remediation/
├─ README.md
├─ DESIGN_SYSTEM.md        ← 상황 진단 축, 디자인 방법, 상황별 처방, 판형 기준, 영상 체계
├─ config.yaml             ← 기준값(05와 동일)·판형 프로필·단계 한도·글꼴 라이브러리
├─ remediate.py            ← 실행 (이미지, 판형별)
├─ remediate_video.py      ← 실행 (영상)
├─ export_summary.py       ← 리포트 요약용 통합 결과 파일 (report_input.json)
├─ rules/phrases.yaml      ← ① 내용: 항목별 추가 문구(B·D1)·표현 수정 방향(C·E)
├─ fonts/                  ← 글꼴 11종 (모두 OFL, OFL.txt) — 개발 환경과 상관없이 같은 결과
├─ report/                 ← 팀 내부 확인용 PDF와 생성 스크립트
└─ remedy/
   ├─ situation.py  ← 상황 분류 (매체·컨테이너·배경·고지 구조)
   ├─ diagnose.py   ← A2·A3·A4 판정 (판형 단위로 변환), 고칠 문단·목표 크기
   ├─ color.py      ← WCAG 명암비, LAB, 색상 유지 명도 조정, 광고 팔레트·글자색 고르기
   ├─ render.py     ← 글꼴 라이브러리, 재조판, 상황별 대비 처리, 공간 확보(여백 회수·사진 다듬기·비주얼 축소)
   ├─ content.py    ← 05 판정 결과 읽기 (문구 추가·표현 표시)
   ├─ measure.py    ← 전처리 측정 함수 재사용
   ├─ verify.py     ← 재측정·재판정
   ├─ video.py      ← 영상: 타임라인 계획, 고지 자막 자리·글자색, 엔드 카드 당기기
   └─ viz.py        ← 후보안 비교 패널
```

## 판정 기준

| 항목 | 지표 | 기준 |
|---|---|---|
| A2 명암비 | 위험고지 최소 WCAG 명암비 | ≥ 3.0 |
| A3 글자 크기 | 위험고지 글자 높이 중앙값 (판형별) | 모바일 5.9pt(390pt 폭) / 인쇄 9pt·신문 10pt → 실제 글자 높이 2.13mm·2.36mm |
| A4 헤드라인 대비 | 위험고지/헤드라인 높이비 | ≥ 0.075 (영상 0.10) |
| 영상 A5·A6·A7 | 노출 비율·초당 글자 수·가로 화면 글자 | ≥ 1/3 · ≤ 197 · ≥ 5.06pt |

### 판형 프로필

같은 이미지라도 출력 판형에 따라 실제 글자 크기가 달라서, **모바일·B5·A4·B4·A3·신문 전면·A2** 7개 판형마다 따로 판정하고 수정안을 만든다 (`config.yaml profiles`).
인쇄 글자 높이 = 기준 pt × 25.4/72 × 0.67 (한글 실제 글자 높이 / 글꼴 크기, 실측).

## 이미지: 후보안

| 후보 | 방법 |
|---|---|
| 대비 처리 | 상황별 — 단색: 글자 명도 / 띠·박스: 글자·띠 중 덜 바뀌는 쪽 / 사진: 아래쪽 톤 페이드. 그린 뒤 같은 식으로 재서 모자라면 한 단계씩 더 |
| A 줄 간격 | 고지 영역 안에서 줄 간격만 정리 (글자 높이의 1.25배까지) |
| B 여백 회수 | A + 위아래와 거의 같은 '평평한 배경 줄'을 여러 곳에서 조금씩 회수 |
| T 사진 다듬기 | A + 고지 바로 위 사진의 아래쪽을 조금 잘라냄 (높이의 6%까지, 글자 없는 줄만) |
| C 비주얼 축소 | A + 고지 위쪽 내용을 같은 비율로 축소 (90%까지), 테두리는 세로로만 |
| D 조합 | B → T → C를 나눠 씀 (축소 86%까지) |
| H 높이 확장 | 상세페이지(폭만 고정)는 높이를 늘림 |

추천 순서: H → A → B → T → C → D (통과한 것 중 원본을 덜 건드리는 순).

### 글꼴

`fonts/`의 11종(Pretendard, Noto Sans KR, IBM Plex Sans KR, Gothic A1, 나눔고딕, 고운돋움, Noto Serif KR, 나눔명조, 고운바탕, 나눔손글씨 펜, 도현)을 **디자인 컨셉별로** 두고,
광고마다 가장 긴 위험고지 줄의 **글자 폭 비율(자간 ±6% 허용)·획 굵기·세로 획 분포**가 가장 비슷한 글꼴·굵기 하나를 골라 그 광고 전체에 씀.
고지문은 가독성이 우선이라 명조·손글씨·제목용은 확실히 더 비슷할 때만 고르고, 원본 글자가 아주 작으면(20px 안팎) 고딕 안에서만 고름.

## 영상

영상 자체를 다시 만들지 않고, **위험고지가 나온 화면의 수정 전/후 이미지 + 타임라인(자막 시간대 전/후)**을 만든다 (`--render`를 주면 수정 mp4도 생성).

| 항목 | 처방 |
|---|---|
| A5 노출·A6 속도 | ① 고지 자리가 빈 장면에 같은 자막을 이어서 표시 (그 장면에서 빈 자리로 옮기기 포함) ② 앞 컷 끝을 다듬고 엔드 카드를 일찍 시작 (음성·길이 그대로) |
| A7 크기·A4 대비 | 원래 단·기준선 → 아래 안전선 → 위 안전선 순으로 실제로 비어 있는 폭을 재서 그 폭에 맞춰 다시 씀 |
| A2 명암비 | 박스 없이 글자색으로 — 원래 색 → 광고에 쓰인 색 → 원래 색의 명도 조정. 마지막 수단으로만 글자 바로 뒤 국소 톤다운 |
| 원래 작은 글자 | 정지 화면은 지운 배경 위에 다시 쓰고, 움직이는 화면은 그 자리만 블러 (헤드라인 등 다른 글자와 겹치는 쪽은 제외) |
| 흐르는 자막 | 같은 띠 자리에 고정 자막으로 다시 씀 |

## 실행

```bash
cd remediation
python remediate.py --all                         # 이미지 전체 × 판형 7개
python remediate.py --ids P021 --profiles A4,A3    # 일부
python remediate_video.py --all                   # 영상 전체 (ffmpeg 필요)
python export_summary.py                          # 리포트 요약용 report_input.json
python report/make_report.py                      # 팀 내부 확인용 PDF
python remediate.py --all --judge-dir none        # 05 판정 없이 ② 표시 방법만
```

필요 패키지: `numpy`, `pillow`, `pyyaml` (requirements.txt에 있음), 영상은 `ffmpeg`.

## 출력 (`data/processed/remediation/`)

| 경로 | 내용 |
|---|---|
| `<판형>/json/{ad_id}.json` | 상황·글꼴·결정·판정 전/후·후보안별 통과 여부/불가 이유/지표·추천안·디자이너 브리프·① 내용 |
| `<판형>/viz/{ad_id}.jpg` | 비교 패널 (git에는 A4·모바일만) |
| `<판형>/fixed/` | 추천안·후보안 원본 크기 이미지 (용량이 커서 git 제외, 실행하면 생성) |
| `<판형>/summary.csv`, `profiles_summary.csv` | 판형별 요약, 광고 × 판형 결정표 |
| `video/json`, `video/viz`, `video/frames` | 영상 결과, 비교 패널, 고지 화면 수정 전/후 이미지 |
| `report_input.json` | **리포트 요약용 통합 파일** (아래) |

## 웹 연동 (`web/`)

`python export_web.py` → `data/processed/remediation/web/`. 화면은 이 파일들만 읽으면 된다 (리포트 요약은 `report_input.json`).

| 파일 | 내용 |
|---|---|
| `index.json` | 광고 목록: `id`, `kind`(image/video), `brand`, `thumb`, `decision`, `grade` |
| `ads/{id}.json` | 광고 상세 (아래) |
| `img/{id}/...` | 웹용 JPEG (긴 변 1600px). git에는 안 올림 — 실행하면 생성 |

**이미지 광고** `ads/P021.json`

```jsonc
{
  "id": "P021", "kind": "image", "size": [2159, 2965],
  "original": {"src": ".../img/P021/original.jpg", "w": 1165, "h": 1600, "scale": 0.5396},  // scale: 원본 좌표 × scale = 웹 이미지 좌표
  "notices": [{"id": 13, "box": [x0, y0, x1, y1], "text": "..."}],                      // 원본 좌표
  "profiles": {
    "A4": {
      "label": "A4 인쇄", "decision": "수정안", "summary": "위험고지만 고친 완성본을 만들었습니다.",
      "grade": "A",                         // A: 그대로 써도 됨 / B: 완성본이지만 확인할 것 있음
      "grade_reasons": [],                  // B일 때 사유 (쉬운 문장)
      "checks": [{"id": "A2", "label": "명암비", "help": "...", "before": 2.54, "after": 3.4, "threshold": 3.0,
                  "pass_before": false, "pass_after": true}],
      "problems": [{"check": "A2", "label": "명암비", "text": "명암비 2.54 (기준 3.0 이상)", "boxes": [[...]]}],  // 원본 위 표시
      "result": {"src": ".../A4_result.jpg", "w": ..., "h": ..., "scale": ..., "changed_boxes": [[...]]},     // 완성본 위 표시
      "method": {"name": "A", "label": "...", "explain": "고지 영역 안에서 줄 간격만 정리했습니다."},
      "alternatives": [{"name": "C", "label": "...", "passed": true, "recommended": false, "image": {...}, "why_not": [], "explain": "..."}],
      "added_text": [{"check": "B3", "text": "...", "needs_input": false, "evidence_check": false}],
      "designer_brief": null
    }
  }
}
```

**영상 광고** `ads/V110.json`

```jsonc
{
  "id": "V110", "kind": "video", "duration": 15.0, "size": [1920, 1080],
  "decision": "수정안", "summary": "...", "grade": "A", "grade_reasons": [],
  "checks": [...],
  "timeline": {
    "duration": 15.0, "required_seconds": 5.0,          // A5 기준선 (영상 길이의 1/3)
    "before": [{"start": 10.4, "end": 13.0, "kind": "original", "label": "원래 고지"}],
    "after":  [{"start": 5.1, "end": 7.0, "kind": "moved", "label": "같은 자막을 빈 자리로 옮겨 표시"}, ...],
    "after_applied": true                               // false면 제안 타임라인 (디자이너 검토)
  },
  "keyframes": [{"t": 11.9, "segment_kind": "original", "label": "11.9초 · 원래 구간",
                 "before": {"src": "...", "w": ..., "h": ..., "scale": ...}, "after": {...}, "boxes": [[...]]}],
  "edit_steps": ["자막 9: ..."], "why_not": []
}
```

화면 동작 예: 타임라인 구간 클릭 → 같은 `segment_kind`의 `keyframes` 전/후 표시, 결과 이미지 위에 `changed_boxes`(초록), 원본 위에 `problems[].boxes`(빨강·주황) 표시.

## 리포트 연동 (`report_input.json`)

서비스 결과 화면의 리포트 요약은 이 파일 하나만 읽으면 되도록 모아 둠 (`python export_summary.py`).

```jsonc
{
  "generated_at": "...",
  "thresholds": {"contrast": 3.0, "ratio_image": 0.075, ...},
  "profiles": {"mobile": "모바일 피드", "A4": "A4 인쇄", ...},
  "images": [{
    "ad_id": "P021", "kind": "image", "situation": "세로 · 브랜드 푸터 패널 · 단색 배경",
    "content_add": [...], "content_flag": [...],             // ① 내용 (05 판정이 있을 때)
    "profiles": {
      "A4": {
        "label": "A4 인쇄", "decision": "수정안",              // 원본 유지 / 수정안 / 디자이너 검토 / 고지 없음 ...
        "checks_before": [{"id": "A2", "name": "명암비", "value": 2.54, "threshold": 3.0, "ok": false}, ...],
        "checks_after":  [...],
        "recommended": {"name": "A", "label": "A안 · 고지 영역 안에서 줄 간격 정리", "changed_pct": 3.1,
                        "size_factor": 1.25, "rows_removed": null, "rows_trimmed": null, "visual_scale": null,
                        "contrast_treatment": "띠·박스 색 명도 조정 ..."},
        "candidates": [{"name": "B", "label": "...", "passed": false, "why_not": ["평평한 배경 줄이 ..."]}, ...],
        "designer_brief": null,
        "panel_image": "data/processed/remediation/A4/viz/P021.jpg",
        "fixed_image": "data/processed/remediation/A4/fixed/P021.png"
      }, ...
    }
  }],
  "videos": [{
    "ad_id": "V110", "kind": "video", "brand": "...", "duration": 15.0, "decision": "수정안",
    "checks_before": [...], "checks_after": [...],
    "timeline": {"before": [[10.4, 13.0]], "after": [[10.4, 13.0], [5.1, 7.0]], "end_card_hold": null},
    "frames": [{"card": 9, "where": "원래 구간", "t": 11.9, "before": "...jpg", "after": "...jpg"}],
    "edit_sheet": ["자막 9: ..."], "why_not": [], "panel_image": "..."
  }]
}
```

## VLM 결과 연동 (예서 님)

`config.yaml`의 `vlm_dir`(기본 `../VLM/outputs`)에서 `ad_NN.json`(↔ `ADNN`), `video_NNN.json`(↔ 기존 영상 캡처 `VCNNN`)을 읽음 (`remedy/vlm.py`).
VLM 결과의 `block_ids`는 우리 OCR 블록 번호와 맞지 않아(`ocr_mode: false`) **문구를 맞춰** 우리 OCR 블록에 연결함.

| 쓰는 곳 | 내용 |
|---|---|
| 핵심 문구 보호 | `claims`(헤드라인·혜택·가입 유도) 문구의 OCR 블록 → 늘릴 줄·배치·최종 검사에서 건드리지 않는 요소 |
| 고지 문구 | `disclosures` 중 우리 고지 문단과 80% 이상 같은 문구 → 원본 글자 재배치가 안 될 때 OCR 대신 (OCR 오탈자 보정). 원문 입력 `inputs/notice_text`가 있으면 그게 우선 |
| 고지 누락 의심 | 위험고지·보수·보장 역할인데 이미지의 고지 블록 어디와도 안 맞는 VLM 고지 → `vlm.unmatched_risk`에 검토용으로만 기록 (VLM이 지어낸 문구일 수 있어 자동 수정 안 함) |
| 상품 유형 | 기존 영상 캡처의 A5(노출 시간, 투자성만) 적용 여부를 `product_type`으로 판단 |

수정안 JSON의 `vlm`(used, product_type, protected_claim_blocks, notice_text_from_vlm, unmatched_risk, suspicions)으로 반영 내용 확인.
VLM 결과가 없는 광고(P001~P100, 영상 101~180)는 건너뜀. AD10~AD33(보험 안내장)은 VLM 결과는 있지만 이미지 세트에서 제외된 광고.

## 기존 영상 1~100 (유튜브 원본 없음 · 캡처 + CSV)

VLM이 분석한 기존 영상은 mp4가 없고 고지 화면 캡처 80장과 CSV(길이·노출 구간)만 있음 → `data/raw/video_caps/`.

```bash
cd preprocessing/image && ../../.venv/bin/python preprocess.py --config config_video_caps.yaml   # macOS Vision OCR
cd ../../remediation
../.venv/bin/python remediate.py --ad-json data/processed/video_caps/json --all --profiles video_screen \
    --out ../data/processed/remediation/video_caps --judge-dir none
../.venv/bin/python remediate_caps.py
```

- 고지 화면: 이미지와 같은 방식으로 고침 (판형 `video_screen`: 폰 가로 844pt 기준 A7 5.06pt, A4 헤드라인 대비 0.10)
- 타임라인: CSV 노출 구간으로 A5·A6 판정 → 영상 수정과 같은 `plan_timeline`으로 고지 구간 연장 계획
- 결과: `data/processed/remediation/video_caps/video_screen/json/VC###.json` (`decision`, `decision_screen`, `timeline`, `video_meta`), 리포트 `report_input.json`의 `video_captures`, 웹 `kind: "video_capture"`
- PaddleOCR 휠이 없는 Python(3.15)이라 OCR은 macOS Vision (`image_prep/ocr/vision.py`, 원본 CSV 분석과 같은 엔진)

## 05 판정 연동

`config.yaml`의 `judge_dir`(기본 `../rag/outputs`)와 `judge_model`(기본 `gpt-6-luna`)로 `{ad_id}__{judge_model}.json`만 읽는다.

| 항목 | 처리 |
|---|---|
| B1~B12·D1 위반/확인필요 | `rules/phrases.yaml` 표준 문구를 본 고지 문단에 추가 (상품유형 `product`에 맞는 것만, 비슷한 문장이 이미 있으면 생략) |
| C1~C4·E 위반/확인필요 | 카피는 바꾸지 않고 `ad_quote` 위치를 주황 상자로 표시 + 고칠 방향 제안 |
| C5 (혜택·불이익 균형) | 05에서 코드로 정하는 항목. `measure`에 **C3가 있을 때만** 표현 검토로 올림 — 원인이 A 항목(표시 방법)뿐이면 ② 표시 수정이 이미 고치므로 뺌 |
| `ad_quote` 찾기 | ` / `로 나뉜 문구는 조각마다, 여러 OCR 블록에 걸친 문구는 이어진 블록을 합쳐서 찾음. 측정값을 옮긴 인용(예: `"risk_headline_ratio": 0.173`)은 위치 표시 안 함 |
| `issues`(05 근거 검증 실패) | 추가·표시는 하되 **'근거 확인 필요'**로 따로 표시 (`content_add[].evidence_issue`, `content_flag[].evidence_issue`) |

## 한계

- 다시 쓰는 문구는 OCR 결과라 저해상도(예: 640×480 영상)에서는 오타가 그대로 나옴 → 원문 문구를 입력으로 받는 단계가 필요
- 얼굴 위치는 따로 찾지 않음 (글자 블록만 보호). 인물 위 배치는 패널로 확인 필요
- 로고·QR 재배치, 다단 전환, 흩어진 각주 통합은 아직 미구현 (DESIGN_SYSTEM.md 8장)
- 표준 문구(`rules/phrases.yaml`)는 준법 검토 전 초안
