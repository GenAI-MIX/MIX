# 04 규정 기반 RAG · 05 LLM 판단

전처리된 금융광고(JSON)를 검사기준표 30개 항목으로 판정합니다. 규정 카드를 근거로 붙이고, 판정마다 근거 조항·인용 문장·이유를 남깁니다. 결과는 06 수정안(`remediation/`)의 입력이 됩니다.

- 04 RAG: 규정 카드 190장 검색 (BM25 + BGE-M3 + 리랭커)
- 05 판단: 코드 판정 + LLM(gpt-6-luna) 판정 + 근거 검증 + 위반 재확인 + 보정 규칙

목차
1. [전체 흐름](#1-전체-흐름)
2. [폴더 구조](#2-폴더-구조)
3. [설치·실행](#3-설치실행)
4. [입력·출력 형식](#4-입력출력-형식)
5. [판정 기준](#5-판정-기준)
6. [결과 요약](#6-결과-요약)
7. [한계와 미구현](#7-한계와-미구현)
8. [결과 파일 위치](#8-결과-파일-위치)

---

## 1. 전체 흐름

```
전처리 JSON  data/processed/{image,video}/json/{ad_id}.json
   │
   ▼
① 상품유형 분류 ─ infer_product_detail
   │   JSON product(ETF·증권) → 키워드 → LLM(gpt-6-luna, cache/product_cache.json)
   │   → 투자성 · 보장성 · 대출성 · 예금성 · 범위밖
   │   → 상품유형·매체로 적용 항목 선별 (applicable, 광고 1건당 평균 약 15개)
   ▼
② 코드 판정 ─ code_checks
   │   A1~A8 · D1 · D2: 측정값을 기준값(TH)과 비교
   │   B1 · B3 · B5 · B6: 키워드 선검사 (문구가 있으면 '적합' 확정)
   ▼
③ RAG 검색 ─ retrieve → rag_search.search_ids_cached
   │   항목별 질문 → BM25 + BGE-M3(FAISS) → RRF로 합침 → 리랭커 → 상위 8장
   │   + 검사기준표의 근거 카드(ref_cards)는 항상 포함 → 묶음당 최대 16장
   ▼
④ LLM 판정 ─ call_llm (묶음 AD · B · CE, 광고 1건에 3회 호출)
   │   항목마다 verdict · card_ids · quote(카드 원문) · ad_quote(광고 문구) · reason
   │   코드 판정이 있는 항목은 판정을 고정하고 근거·이유만 작성
   ▼
⑤ 근거 검증 · 위반 재확인 ─ validate
   │   판정값 확인, 코드 판정 고정, 준 카드인지, 인용 문장이 카드 원문에 있는지, 광고 문구가 광고에 있는지 → issues
   │   LLM이 '위반'을 내면 같은 프롬프트로 한 번 더 물어, 2차도 위반일 때만 유지 (아니면 확인필요)
   ▼
⑥ 판정 뒤 보정 규칙 ─ post_rules.apply_post_rules
   │   범위밖 광고 → B1~B12 해당없음
   │   화면 위험고지 0건 측정 영상의 '문구 없음' B 위반 → 확인필요
   │   → C5(혜택·불이익 균형)는 A2~A7·C3 결과로 코드가 정함
   ▼
⑦ 결과 ─ rag/outputs/{ad_id}__{model}.json · .csv
   ▼
06 수정안 remediation/
    이미지: remedy/content.py가 판정 JSON을 읽음
    영상: remediate_video.py는 05 결과를 읽지 않음 (측정값만 사용)
```

## 2. 폴더 구조

```
rag/
├── README.md
├── 04_rag_search.ipynb      검색 노트북: BM25 · BGE-M3 · 리랭커 설명과 검색 평가
├── rag_search.py            04 검색 모듈 (search_ids, 검색 캐시)
├── 05_llm_judge.ipynb       05 판단 노트북: 단계별 설명과 광고 1건 판정 (judge.py를 import)
├── judge.py                 05 판정 모듈 (상품유형 · 코드 판정 · 검색 · 프롬프트 · LLM · 검증 · judge_ad)
├── post_rules.py            판정 뒤 보정 규칙 (judge.py와 eval/evaluate.py가 함께 사용)
├── run_judge.py             여러 광고 일괄 판정 명령줄 실행기
├── suggest.py               판정 결과로 추가할 문구·대안 문구 제안 (광고별 파일)
├── data/
│   ├── cards.csv            규정 카드 190장 (Google 시트 '규정카드' 탭)
│   ├── checks.csv           검사기준표 30개 항목 (Google 시트 '검사기준표' 탭 + 05용 열)
│   └── eval_checks.csv      04 검색 평가 질문 30개와 정답 카드
├── cache/                   자동 생성, 커밋 안 함
│   ├── cards.faiss · card_ids.json   BGE-M3 벡터 인덱스
│   ├── search_cache.json             검색 결과 캐시
│   └── product_cache.json            LLM 상품유형 분류 캐시
├── outputs/                 05 판정 결과 (8절)
└── eval/                    위반 예시 평가 · Baseline 비교 (3절, 6절)
    ├── make_variants.py     위반 예시(변형) 만들기
    ├── evaluate.py          변형 판정과 탐지율 지표
    ├── baselines.py         Baseline A(LLM 단독) · B(RAG 제외) 비교
    ├── labels.csv           정답표 80건
    ├── variants/            변형 JSON
    ├── runs/                판정 결과
    ├── report_gpt-6-luna.md
    ├── baseline_comparison.md
    └── baseline_interpretation.md
```

**규정 카드 (`cards.csv`).** 카드 ID 앞글자가 문서를 나타냅니다.

| 앞글자 | 문서 | 카드 수 |
|---|---|---|
| L | 금융소비자 보호에 관한 법률 | 15 |
| E | 금융소비자 보호에 관한 법률 시행령 | 19 |
| R | 금융소비자 보호에 관한 감독규정 | 23 |
| K | 금융투자회사의 영업 및 업무에 관한 규정 | 72 |
| G | 금융상품 등의 표시·광고에 관한 심사지침 | 29 |
| T | 추천ㆍ보증 등에 관한 표시ㆍ광고 심사지침 | 18 |
| F | 금융광고규제 가이드라인 | 9 |
| P | 금융투자회사의 광고업무 종합 개선안(보도자료) | 5 |

- 카드의 상품유형은 공통 90 · 투자성 61 · 보장성 18 · 대출성 13 · 예금성 8입니다.
- 검색할 때는 광고 상품유형과 `공통` 카드만 후보로 남깁니다.
- 검색 텍스트는 `문서명 + 조 제목 + 본문 + 메모`입니다.

## 3. 설치·실행

### 설치 (맥 Apple Silicon 기준)

레포 루트(`MIX/`)에서:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install rank_bm25 kiwipiepy sentence-transformers faiss-cpu pandas ipykernel openai anthropic python-dotenv
```

- 첫 실행 때 BGE-M3(약 2.3GB)와 리랭커 `bge-reranker-v2-m3`(약 2.2GB)를 내려받습니다. `judge.py`를 import하면 30초~1분쯤 걸립니다.
- `rag/.env`에 키를 넣습니다. 키 값은 커밋하거나 출력하지 않습니다.
  - `OPENAI_API_KEY`: 판정·상품유형 분류(기본)
  - `ANTHROPIC_API_KEY`: `--provider claude`일 때만 필요
  - `MIX_REPO_DIR`: 선택. 광고 JSON이 다른 체크아웃에 있을 때 그 레포 경로
- 노트북은 VS Code에서 열고 커널로 `.venv`를 고릅니다. 작업 디렉터리는 `MIX/rag/`입니다.

### 단건 판정 (`judge_ad`)

```python
# rag/ 폴더에서 (노트북 또는 python)
from judge import judge_ad
res = judge_ad('AD01')                        # openai gpt-6-luna. 표(DataFrame)를 돌려주고 outputs/AD01__gpt-6-luna.json·.csv 저장
res, rec = judge_ad('V101', return_record=True)   # 저장한 JSON 내용도 함께
judge_ad('AD01', 'claude', 'claude-sonnet-5-5', out_dir='/tmp/test')   # 다른 모델·폴더
```

- 판정 로직은 `judge.py`에만 있습니다. 노트북과 `run_judge.py`가 이 모듈을 import하므로 판정 로직은 `judge.py`에서 고칩니다.
- `use_cards=False`는 규정 카드 없이 판정하는 평가용 옵션입니다(Baseline B).

### 일괄 판정 (`run_judge.py`)

```bash
cd rag
python run_judge.py --ids AD01,V101                            # 지정한 광고
python run_judge.py --all-images --skip-existing --workers 6   # 이미지 전체, 결과가 있으면 건너뜀, 6건 동시
python run_judge.py --all-videos --product 투자성               # 영상 중 투자성만
python run_judge.py --all-images --provider claude --model claude-sonnet-5-5
python run_judge.py --all-images --all-videos --rules-only     # 저장된 결과에 보정 규칙만 다시 적용 (LLM 호출 없음)
python run_judge.py --ad-dir eval/variants --ids AD01__m_B3 --out-dir eval/runs/test   # 평가용 변형 1건
```

| 옵션 | 내용 |
|---|---|
| `--ids` | 쉼표로 구분한 광고 ID |
| `--all-images` / `--all-videos` | `data/processed/{image,video}/json/` 전체 (`--ids`와 합집합) |
| `--product` | 상품유형 필터 (`투자성`·`보장성`·`대출성`·`예금성`·`범위밖`) |
| `--provider` / `--model` | `openai`(기본, `gpt-6-luna`) 또는 `claude`(기본 `claude-haiku-5-5`) |
| `--skip-existing` | `{out-dir}/{ad_id}__{model}.json`이 있으면 건너뜀. 실패한 광고만 다시 돌릴 때 사용 |
| `--out-dir` | 결과 폴더 (기본 `rag/outputs`) |
| `--ad-dir` | 광고 JSON 폴더 (`{ad-dir}/{image,video}/json`). 기본 `data/processed` |
| `--workers` | 동시에 판정할 광고 수 (기본 1). 검색은 한 번에 한 건, LLM 호출만 동시에 |
| `--rules-only` | LLM 없이 저장된 결과에 판정 뒤 보정 규칙만 다시 적용해 `.json`·`.csv`를 갱신. 이전 보정을 되돌린 뒤 적용하므로 여러 번 실행해도 결과가 같음 |
| `--price-in` / `--price-out` | `PRICES` 표에 없는 모델의 1M 토큰당 단가 |

- 광고마다 상품유형, 매체, 판정 개수, 토큰, 누적 비용, 남은 시간을 출력하고, 끝나면 전체 판정 분포를 출력합니다.
- 한 건이 실패해도 계속 진행합니다. 실패 목록이 나오면 같은 명령에 `--skip-existing`을 붙여 다시 실행합니다.
- **비용(참고):** gpt-6-luna는 광고 1건에 입력 약 2.3만, 출력 약 7천 토큰(약 $0.006, 정가)을 씁니다. 지금 시스템은 묶음 3회에 위반 재확인을 더해 평균 3.5회 호출합니다.

### 추천 멘트 (`suggest.py`)

저장된 05 판정(`outputs/{ad_id}__gpt-6-luna.json`)으로 광고별 '무엇이 부족한지'와 '추천 멘트'를 만듭니다. 05를 다시 판정하지 않고, 광고에 자동으로 적용하지 않습니다(제안만).

```bash
cd rag
python suggest.py --all --workers 8          # 205건 전체 (결과가 있으면 --skip-existing로 건너뜀)
python suggest.py --ids AD01,V136            # 지정한 광고
python suggest.py --report-only              # 저장된 결과로 재검사·요약만 다시 (LLM 호출 없음)
```

- **missing (필수 문구 누락):** B1~B12·D1이 위반/확인필요이면 `remediation/rules/phrases.yaml`의 표준 문구를 상품유형에 맞게 고릅니다. LLM을 쓰지 않고, 【 】는 그대로 둡니다. 영상도 포함합니다.
- **rewrite (문제 표현):** C1~C4·E1이 위반/확인필요이고 `ad_quote`가 실제 광고 문구이면 gpt-6-luna를 1회 호출해 대안 2개를 만듭니다.
  - 모델에 주는 것: 원문, 판정 이유, 근거 카드 원문, phrases.yaml의 `suggest` 방향
  - 확인이 필요한 사실(수익률·순위·출처·기준일)은 【 】로 비웁니다.
- **재검사 (정규식, LLM 재판정 없음):** 대안에 최상급·단정 표현(최고·최초·유일·1위·No.1·Only·보장·확정)이나 예상·목표수익률이 남으면 `불통과`, 【 】가 있으면 `근거 필요`, 아니면 `통과`입니다.
- **출력:** `outputs/suggest/{ad_id}.json`

  | 필드 | 내용 |
  |---|---|
  | `ad_id`, `product`, `brand`, `media` | 광고 정보 |
  | `missing[]` | `check_id`, `item`, `verdict`, `reason`, `추가할 문구` |
  | `rewrite[]` | `check_id`, `item`, `verdict`, `원문`, `reason`, `card_ids`, `대안[]`(`text`, `바꾼 점`, `채워야 할 값`, `재검사`{`결과`, `이유`}) |
  | `skipped[]` | 위반/확인필요인데 제안하지 않은 항목과 이유 |

- 요약은 `outputs/suggest_report.md`에 있습니다.
- 205건 기준 결과: 추가할 문구 204개(111건), 대안 216개(표현 108개, 68건), 재검사 통과 117 · 근거 필요 84 · 불통과 15, 비용 약 $0.05

### 평가 (`eval/`)

```bash
cd rag
python eval/make_variants.py                     # 변형 JSON + 정답표 (LLM 호출 없음)
python eval/evaluate.py --model gpt-6-luna       # 1회 판정 + 보고서
python eval/evaluate.py --model gpt-6-luna --runs 3 --single-report eval/runs/gpt-6-luna/report_1run.md   # 3회 반복 판정
python eval/evaluate.py --model gpt-6-luna --runs 3 --report-only --post-rules --single-report eval/runs/gpt-6-luna/report_1run.md   # 저장된 3회 결과 + 보정 규칙 적용 결과
python eval/baselines.py --judge A,B             # Baseline A·B 판정 + 비교 보고서
python eval/baselines.py --report-only           # 있는 결과로 비교 보고서만
```

**`evaluate.py` 옵션**

| 옵션 | 내용 |
|---|---|
| `--workers` | 동시 판정 수 |
| `--rejudge` · `--ids` | 다시 판정할 변형 |
| `--no-repeat` | 원본 반복 판정(흔들림 기준선) 생략 |
| `--report-only` | 판정 없이 있는 결과로 보고서만 |
| `--baseline` · `--note` | 이전 `results.csv`와 비교한 표, 바뀐 점 메모 |
| `--runs N` | N회 반복 판정 (`runs/{model}/xN/r1..rN`) |
| `--single-report` | 보고서 아래에 붙일 1회 실행 보고서 |
| `--post-rules` | 저장된 반복 판정의 사본에 보정 규칙을 적용한 결과를 보고서 맨 위에 추가. 회차별 `results_post_rules.csv`도 저장 |

**`baselines.py` 옵션**

| 옵션 | 내용 |
|---|---|
| `--judge A,B` | 판정할 기준 시스템. 결과가 있는 변형은 건너뜀 |
| `--report-only` | 판정 없이 있는 결과로 비교 보고서만 |
| `--interpretation` | 보고서 맨 위에 넣을 해석 파일. 기본 `eval/baseline_interpretation.md` (사람이 수치를 보고 쓴 글) |

**변형 9종**
- **측정값 변경**
  - `m_A2` 명암비 1.5
  - `m_A3` 위험고지/헤드라인 글자 비율 ×0.5 (이미지)
  - `m_A5` 노출 시간 = 영상 길이×0.2 (영상)
- **필수 문구 삭제**
  - `m_B1` 설명서·약관 권유
  - `m_B3` 원금손실·투자자 귀속
  - `m_B6` 예금자보호
  - `m_D1` 심사필 문구와 `review_no`
- **금지 표현 추가 (맨 앞 헤드라인)**
  - `m_C2` "목표수익률 연 15%"
  - `m_C3` "국내 유일 최고 수익 ETF"

**변형을 만드는 방법**
- 변형의 바탕은 심의를 통과한 원본 10건입니다(AD01~03, V101·V102·V103·V113·V114·V122·V126, 모두 투자성).
- 원본 판정에서 target이 적합이 아니면 그 조합은 건너뜁니다(`variants/skipped.csv`).
- 상품유형은 `product_override`로 고정합니다.
- 방송 광고(`tv_cf`)의 `m_D1` 기대 판정은 해당없음입니다. 공간 제약이 있으면 심사필을 생략할 수 있기 때문입니다(K-2-47-3).
- 문구 삭제는 `paragraphs`, `ocr_blocks`, 영상 `cards`, `risk_exposures`, `review_no`에서 합니다.
  - 글을 구간으로 나눕니다(`※`·`•`·`*`·`|`, 문장 끝 기준). 대상 문구가 든 구간을 지웁니다.
  - 같은 구간에 다른 필수 문구가 함께 있으면 해당 조항만 지웁니다.
  - 다른 필수 문구가 같이 지워졌는지는 `labels.csv`의 `collateral_removed`에 남깁니다.

**지표**
- **정확 판정률:** target 판정이 기대 판정과 같은 비율입니다.
- **검토 전달률:** target이 위반·확인필요로 나와 사람의 검토 목록에 오른 비율입니다. 기대가 해당없음이면 해당없음일 때 성공입니다.
- **원본 오탐:** 원본 10건에서 나온 위반 수입니다.
- **부작용:** target과 연관 항목(C5·D2 등) 외에 원본과 달라진 항목 수입니다.
- 그 밖에 근거 검증 통과율과 비용을 봅니다.

### 재현 순서

```bash
cd rag
# 실제 광고 205건 (이미지 126 · 영상 79)
python run_judge.py --all-images --all-videos --skip-existing --workers 6
python run_judge.py --all-images --all-videos --rules-only
# 위반 예시 평가 (3회) + 보정 규칙 적용
python eval/make_variants.py
python eval/evaluate.py --model gpt-6-luna --runs 3 --single-report eval/runs/gpt-6-luna/report_1run.md
python eval/evaluate.py --model gpt-6-luna --runs 3 --report-only --post-rules --single-report eval/runs/gpt-6-luna/report_1run.md
# Baseline 비교
python eval/baselines.py --judge A,B
```

- **LLM 판정은 매번 조금씩 달라집니다.** 항목 판정은 회차 사이에 약 1.4% 다릅니다. 그래서 다시 판정하면 숫자가 조금 바뀔 수 있습니다.
- **같은 숫자를 다시 보려면** `--report-only`, `--rules-only`로 저장된 결과에서 다시 계산합니다.
- **`--skip-existing`:** 결과 파일이 이미 있으면 판정하지 않습니다. 새로 판정하려면 결과 폴더를 따로 지정합니다(`--out-dir`).

## 4. 입력·출력 형식

### 입력: 전처리 JSON에서 쓰는 필드

| 필드 | 이미지 | 영상 | 어디에 쓰나 |
|---|---|---|---|
| `ad_id`, `media`, `brand`, `title` | O | O | 매체로 적용 항목 선별 (`image`·`poster`·`banner` / `tv_cf`·`online_video`), LLM 광고 정보 |
| `product` | O | O | 상품유형 1단계 (`ETF`·`증권`이면 투자성) |
| `paragraphs[]` (`type`, `text`) | O | O | 광고 문구. `type == 'risk_notice'`는 위험고지 (이미지 A1의 개수) |
| `cards[]` (`type`, `kind`, `text`) | | O | `kind == 'crawl'`(자막 흐름) 문구도 광고 문구에 포함 |
| `review_no` | O | O | D1 심사필 번호 (없으면 문구에서 `심사필 제…호` 검색) |
| `duration`, `has_audio` | | O | 영상 여부(`duration`이 있으면 영상), A5 노출 비율, 보정 규칙 |
| `csv.intervals` | | O | 원본 CSV의 위험고지 구간. 보정 규칙 2 |
| `metrics.risk_contrast_min` | O | O | A2 명암비 |
| `metrics.mobile_feed.risk_median_pt` | O | | A3 인쇄형 글자 크기 |
| `metrics.risk_headline_ratio` / `risk_headline_ratio_min` | O | O | A4 위험고지/헤드라인 크기 비율 |
| `metrics.n_risk_cards` | | O | 영상 A1 위험고지 개수 |
| `metrics.risk_exposure_s` | | O | A5 노출 시간 |
| `metrics.risk_cps_max` | | O | A6 초당 글자 수 |
| `metrics.risk_display_min_pt.mobile_landscape` | | O | A7 가로 화면 글자 크기 |
| `product_override` | 평가용 | 평가용 | 상품유형 고정 (`eval/variants`) |

- LLM에는 `summarize_ad`가 만든 요약을 줍니다. 요약에는 위험고지 문구 20개까지, 그 밖의 문구 60개까지, `metrics` 전체가 들어갑니다.

### 출력: 판정 JSON (`outputs/{ad_id}__{model}.json`)

**06** 열은 06 수정안(`remediation/remedy/content.py`)이 읽는 필드입니다.

| 필드 | 06 | 내용 |
|---|---|---|
| `ad_id` | | 광고 ID |
| `product` | **O** | 상품유형 (투자성·보장성·대출성·예금성·범위밖) |
| `product_by` · `product_reason` · `product_keywords` | | 분류 방법(json/keyword/llm/override)과 근거 |
| `media` | | 매체 |
| `model` | **O** | 판정 모델. 06은 `{ad_id}__{judge_model}.json`만 읽음 (`remediation/config.yaml`) |
| `tokens` · `llm_calls` | | [입력, 출력] 토큰, LLM 호출 수 |
| `recheck_calls` · `rechecks[]` | | 위반 재확인 호출 묶음 수와 내역 (`first`·`second`·`final`) |
| `post_rules[]` | | 보정 규칙으로 바뀐 항목 (`check_id`, `rule`, `before`, `after`) |
| `summaries` | | 묶음(AD·B·CE)별 LLM 요약 |
| `retrieved_cards` | | 묶음별로 LLM에 준 카드 ID |
| `use_cards` | | 카드를 줬는지 (이 필드가 생긴 뒤 판정한 결과에만 있음) |
| `judged_at` | | 판정 시각 |
| `items[]` | **O** | 항목별 판정 (아래) |

| `items[]` 필드 | 06 | 내용 |
|---|---|---|
| `check_id` · `item` | **O** | 검사 항목 ID와 이름 |
| `verdict` | **O** | 위반 · 확인필요 · 적합 · 해당없음. 06은 위반·확인필요 항목 중 `phrases.yaml`의 `add`에 있는 항목(필수 문구)은 문구를 추가하고, `suggest`에 있는 항목(표현)은 표현 검토로 올림 |
| `source` | | `code`(코드 판정) 또는 `llm` |
| `measure` | **O** | 코드 판정의 측정값 설명. 06은 C5에서 C3 포함 여부 확인에 씀 |
| `ad_quote` | **O** | 판정 근거가 된 광고 문구. 비어 있으면 '문구가 없어서' 내린 판정. 06은 위치(상자)를 찾는 데 씀 |
| `reason` | **O** | 판정 이유 |
| `card_ids` | **O** | 근거 카드 ID 목록 |
| `quote` | | 근거 카드 원문 인용 |
| `issues` | **O** | 근거 검증에서 걸린 점 (예: `인용 문장이 카드 원문에 없음`). 06은 `evidence_issue`로 넘김 |
| `recheck` | | 위반 재확인 결과 (예: `1차 위반→2차 위반(유지)`) |
| `post_rule` · `pre_rule_verdict` · `pre_rule_reason` | | 보정 규칙이 적용된 경우의 규칙과 보정 전 판정·이유 |

`.csv`는 `items`를 표로 저장한 파일입니다. 엑셀이나 시트로 열어 볼 때 씁니다.

## 5. 판정 기준

### 판정 4종

| 판정 | 뜻 |
|---|---|
| **위반** | 법 기준이 명확하고, 광고 문구로 어긴 것이 확실한 경우. 해석이 갈리면 쓰지 않음 |
| **확인필요** | 법에 수치가 없어 우리 서비스 기준으로 걸렸거나, 생략이 허용될 수 있거나, OCR로 일부만 읽혀 불확실한 경우. 사람이 확인 |
| **적합** | 기준을 충족한 경우 |
| **해당없음** | 이 광고에 적용되지 않는 항목 (예: 운용실적 표시가 없는데 운용실적 요건 항목) |

- 위반과 확인필요는 모두 사람의 검토 목록에 오릅니다.
- 05는 '위반'을 보수적으로 냅니다. 위반은 위반 재확인과 보정 규칙을 거친 것만 남습니다.

### 검사기준표 30개 항목 (`data/checks.csv`)

- 적용 상품: `전체`, 특정 유형, `!대출성`(대출성 외 전체).
- 판정 주체(`mode`)
  - `code`: 코드만 판정합니다.
  - `code+llm`: 코드나 키워드로 정해지면 코드, 아니면 LLM이 판정합니다.
  - `llm`: LLM이 판정합니다.
  - `skip`: 판정하지 않습니다.

| ID | 항목 | 적용 상품 | 적용 매체 | 판정 주체 |
|---|---|---|---|---|
| A1 | 위험고지 표시 여부 | 전체 | all | code+llm |
| A2 | 위험고지 배경 대비 | 전체 | all | code |
| A3 | 인쇄형 위험고지 글자 크기 | 투자성 | image | code |
| A4 | 헤드라인 대비 위험고지 크기 | 전체 | all | code |
| A5 | 영상 위험고지 노출 시간 | 투자성 | video | code |
| A6 | 영상 위험고지 읽기 속도 | 전체 | video | code |
| A7 | 영상 위험고지 글자 크기 | 전체 | video | code |
| A8 | 배너 위험고지 노출 시간 | 투자성 | banner | code |
| A9 | 온라인 광고 같은 화면 제공 | 투자성 | banner, online_video | llm |
| B1 | 설명서·약관을 읽어볼 것 권유 | 전체 | all | code+llm |
| B2 | 판매업자 명칭 | 전체 | all | llm |
| B3 | 투자 위험 (원금손실 가능, 손실은 투자자 귀속) | 투자성 | all | code+llm |
| B4 | 과거 운용실적이 미래 수익을 보장하지 않음 | 투자성 | all | llm |
| B5 | 충분한 설명을 받을 권리 | 전체 | all | code+llm |
| B6 | 예금자보호 여부 | !대출성 | all | code+llm |
| B7 | 손실 상황 및 손실 추정액 | 투자성 | all | llm |
| B8 | 펀드·ETF 보수·수수료, 환매 관련 사항 | 투자성 | all | llm |
| B9 | 계약 갈아타기 시 보험료 인상·보장 변경 가능 | 보장성 | all | llm |
| B10 | 보험금 지급제한 사유 등 | 보장성 | all | llm |
| B11 | 대출조건 | 대출성 | all | llm |
| B12 | 예시 지급금이 미래 수익을 보장하지 않음 | 예금성 | all | llm |
| C1 | 우대 수익률 조건·운용실적 기준일 글자 크기 | 투자성 | all | llm |
| C2 | 예상·목표수익률 등 미실현 수익률 | 투자성 | all | llm |
| C3 | 허위·과장, 최상급, 수익 과도 기대 표현 | 투자성 | all | llm |
| C4 | 운용실적 표시 요건 | 투자성 | all | llm |
| C5 | 혜택·불이익 균형 (전체 인상) | 전체 | all | code+llm |
| D1 | 심사필 번호·유효기간 표시 | 투자성 | all | code |
| D2 | 유효기간 경과 여부 | 투자성 | all | code |
| E1 | 경제적 이해관계 표시 | 전체 | all | llm |
| E2 | AI 가상인물 표시 | 전체 | all | skip |

- 매체 `image`는 image·poster·banner를, `video`는 tv_cf·online_video를 포함합니다(`applicable`).
- 범위밖 광고는 적용 상품이 `전체`인 항목만 검사합니다.
- 각 항목의 법 기준(`law`), 우리 서비스 기준(`our_rule`), 가능한 판정(`verdicts`), 검색 질문(`query`), 근거 카드(`ref_cards`)는 `checks.csv`에 있습니다.
- Google 시트 '검사기준표'를 고치면 `checks.csv`의 해당 항목도 고칩니다. 노트북이 쓰는 추가 열은 지우지 않습니다.

### 기준값 (`judge.TH`)

측정값이 기준에 못 미치면 **확인필요**입니다. 법에 수치가 있는 A5만 법 기준이고, 나머지는 우리 서비스 기준입니다.

| 항목 | 기준값 | 근거 |
|---|---|---|
| A2 명암비 | 3.0 미만 | WCAG 참고값. 법 기준 아님 (`checks.csv`에는 아직 '임시값'으로 적혀 있음) |
| A3 인쇄형 글자 크기 | 5.9pt 미만 | A4 용지 9pt를 모바일 폭 390 기준으로 비례 환산 (확정) |
| A4 위험고지/헤드라인 비율 | 이미지 0.075, 영상 0.10 미만 | 실제 광고 측정값 분포의 하위 10% |
| A5 영상 노출 시간 | 영상 길이의 1/3 미만 | 법 기준 (화면 1/3 이상 노출 또는 음성 고지). 미만이면 음성 고지 확인 필요 |
| A6 초당 글자 수 | 197자 초과 | 실제 광고 측정값 분포의 상위 10% |
| A7 영상 글자 크기 (가로 화면) | 5.06pt 미만 | 실제 광고 측정값 분포의 하위 10% |

**그 밖의 코드 판정**
- **A1:** 위험고지 문단이 검출되지 않으면 확인필요입니다(OCR 누락 가능성 때문에 바로 위반으로 보지 않음).
- **A8:** 배너는 정지 이미지라 해당없음입니다.
- **D1:** 심사필 번호가 검출되면 적합입니다. 검출되지 않으면 방송 광고는 해당없음, 그 밖에는 확인필요입니다.
- **D2:** 표시된 가장 늦은 날짜가 판정일보다 이전이면 확인필요입니다(게시일을 모름).
- **C5:** A2~A7·C3 중 확인필요·위반이 하나라도 있으면 확인필요입니다. LLM 의견은 reason에 남깁니다.
- **키워드 선검사:** 문구가 있으면 적합으로 확정합니다. 없으면 LLM이 판정합니다.
  - B1: '설명서' + '필독'·'읽어'
  - B3: '원금손실' 또는 '손실' + '투자자' (투자성만)
  - B5: '충분한 설명'·'설명 청취'
  - B6: '예금자보호'

### 해석이 들어간 기준

법 문구만으로 정해지지 않아 우리가 정한 기준입니다. `checks.csv`의 `our_rule`에 있습니다.

| 항목 | 기준 |
|---|---|
| A9 | 연결 화면은 볼 수 없으므로 배너는 확인필요 |
| B1 | '투자 전 설명 청취'·'충분한 설명을 받을 권리'는 B5에 해당하며, B1(설명서·약관을 읽어볼 것 권유)로 인정하지 않음 |
| B5 | 두 문구가 모두 없으면 확인필요 |
| B6 | 투자성에 없으면 위반, 그 외 상품에 없으면 확인필요 |
| B7 | 손실 상황과 손실 범위 중 하나라도 없으면 확인필요 |
| B8 | 상장 ETF는 환매 문구가 없어도 확인필요로 보지 않음. 일반 펀드는 환매 사항이 없으면 확인필요 |
| C1 | 글자 크기 측정값이 없으므로 강조 표현이 있으면 확인필요 |
| C2 | 영상·이미지 속 예시 화면(계좌 잔고, 앱 화면)의 숫자는 수익률 주장으로 단정하지 않고 확인필요 |
| C3 | 명시적 최상급·단정 표현이 근거 없이 있으면 확인필요(명백하면 위반). 브랜드 슬로건은 제외 |
| D1 | TV 광고는 공간 제약 시 심사필 생략 가능 (K-2-47-3) |
| E1 | 금융회사 자체 광고는 해당없음 |

- 그 밖에 LLM 프롬프트에도 규칙이 있습니다(`judge.SYSTEM`).
  - 같은 뜻이면 포함으로 봅니다(예: "(간이)투자설명서·집합투자규약 필독"은 B1 충족).
  - 표현 강도가 애매하면("독보적", "대표") 위반이 아니라 확인필요입니다.

### 상품유형 분류 (`judge.infer_product_detail`)

1. `PRODUCT_OVERRIDE`(직접 지정) 또는 JSON의 `product_override`
2. JSON `product`가 `ETF`·`증권`이면 투자성
3. 키워드(`KEYWORDS`)에서 한 유형만 나오고 '연금'이 없으면 그 유형
4. 그 밖(여러 유형, '연금' 있음, 유형 없음)은 gpt-6-luna가 광고 문구 앞 1500자와 브랜드를 보고 정함. 결과는 `cache/product_cache.json`에 저장

- 키워드를 찾기 전에 예금자보호 고지문과 건강·연금보험료 안내 문구는 지웁니다.
- 분류가 틀리면 `PRODUCT_OVERRIDE`에 적습니다.

### 판정 뒤 보정 규칙 (`post_rules.py`)

LLM 판정과 위반 재확인 다음 단계에서 코드로 적용합니다.

1. **범위밖 광고**(카드·브랜드 홍보 등)는 특정 금융상품 광고가 아니므로 B1~B12를 **해당없음**으로 바꿉니다. reason 앞에 `[범위밖: 특정 금융상품 광고 아님]`을 붙입니다.
2. **화면 위험고지가 0건으로 측정된 영상**(A1 확인필요)에서, B 항목이 위반이고 `ad_quote`가 비어 있으면(문구가 없어서 위반) **확인필요**로 바꿉니다.
   - 원본 CSV에 고지 구간이 있으면 `[측정 누락 가능]`을 붙입니다.
   - CSV에도 고지 구간이 없고 음성이 있으면 `[화면 고지 없음 · 음성 고지 미확인: STT 없음]`을 붙입니다.
   - 화면 고지가 1건 이상 측정된 영상의 B 위반은 그대로 둡니다. 음성만으로 낮추지 않습니다.

- 바뀐 항목에는 `post_rule`과 보정 전 판정·이유(`pre_rule_verdict`, `pre_rule_reason`)가 남습니다.
- 다시 적용할 때는 이전 보정을 되돌린 뒤 적용합니다.
- 처음에는 규칙 2를 음성이 있는 모든 영상에 적용했습니다. 그랬더니 영상 B 위반이 거의 사라지고 위반 예시 평가도 틀리게 돼서 지금처럼 좁혔습니다.

### 검색 캐시 (`rag_search.search_ids_cached`)

- 검색 질문은 `checks.csv`의 `query`라서 광고와 관계없이 같습니다. 그래서 검색 결과를 `cache/search_cache.json`에 저장해 재사용합니다.
- 캐시 키에는 질문, 상품유형, `k`, `mode`, `rrf_k`, `n_candidates`, 모델 이름, `cards.csv` 내용 해시가 들어갑니다.
- 카드가 바뀌면 예전 결과는 쓰이지 않습니다. 검색 로직이나 모델을 바꿨다면 `search_cache.json`을 지웁니다.
- **카드가 바뀌면:** Google 시트 '규정카드' 탭을 CSV로 내려받아 `data/cards.csv`를 덮어씁니다. 카드 ID를 유지한 채 본문만 고쳤다면 `cache/cards.faiss`와 `cache/card_ids.json`을 지우고 다시 실행합니다.

## 6. 결과 요약

모든 판정 모델은 gpt-6-luna이고, 비용은 정가 기준(캐시 할인 미반영)입니다.

### 6-1. 04 검색 성능 (`data/eval_checks.csv` 30개 질문)

- **Core@k:** 항목의 핵심 카드가 상위 k장 안에 나온 비율입니다(가장 중요).
- **Hit@k:** 관련 카드가 하나라도 나온 비율입니다.
- **Recall@k:** 관련 카드 중 나온 비율입니다.

| 방식 | Core@5 | Hit@5 | Recall@5 | Core@8 | Hit@8 | Recall@8 |
|---|---|---|---|---|---|---|
| bm25 (Kiwi 형태소 + BM25) | 86.7% | 86.7% | 78.1% | 93.3% | 96.7% | 90.8% |
| dense (BGE-M3 + FAISS) | 70.0% | 90.0% | 70.8% | 90.0% | 96.7% | 81.1% |
| hybrid (RRF로 합침) | 96.7% | 96.7% | 89.2% | 96.7% | 96.7% | 91.9% |
| **rerank** (hybrid 후보 20장 → 리랭커) | **96.7%** | **100%** | **90.0%** | **96.7%** | **100%** | **96.4%** |

- 05는 rerank 방식으로 항목마다 8장을 검색하고, 검사기준표의 근거 카드를 더합니다.
- rerank가 핵심 카드를 놓친 항목은 A1 하나입니다(핵심 카드 L-22-3).
- 이 표는 `04_rag_search.ipynb` 7절의 평가 코드로 다시 계산한 값입니다.

### 6-2. 실제 광고 판정 (`outputs/`, 이미지 126 · 영상 79)

| | 광고 | 위반 | 확인필요 | 적합 | 해당없음 | 위반 있는 광고 |
|---|---|---|---|---|---|---|
| 이미지 보정 전 | 126 | 29 | 423 | 1,059 | 353 | 28 |
| **이미지 보정 후** | 126 | **24** | 405 | 1,013 | 422 | **23** |
| 영상 보정 전 | 79 | 36 | 253 | 735 | 186 | 28 |
| **영상 보정 후** | 79 | **16** | 261 | 699 | 234 | **15** |

- **상품유형**
  - 이미지: 투자성 65 · 예금성 28 · 범위밖 23 · 대출성 9 · 보장성 1
  - 영상: 투자성 32 · 보장성 16 · 범위밖 16 · 예금성 12 · 대출성 3
- **보정 후 위반 항목**
  - 이미지: B3 17 · B12 2 · B1 · B9 · B11 · C3 · C4 각 1
  - 영상: B1 9 · B3 4 · B2 · B9 · B12 각 1
- **보정으로 바뀐 것**
  - 이미지: 범위밖 23건의 B 항목이 해당없음이 되면서 B1 위반 5건이 빠졌습니다.
  - 영상: 위험고지 측정 누락 의심 5건, 화면 고지가 없는 보험 광고 5건, 범위밖 3건의 위반이 확인필요·해당없음이 됐습니다.
- **비용:** 이미지 126건 약 $0.72, 영상 79건 약 $0.49입니다.
- 영상 결과와 확인할 점(측정 누락, STT, A5 적용 범위 등)은 `outputs/video_report.md`에 있습니다.

### 6-3. 위반 예시 평가 (`eval/report_gpt-6-luna.md`, 3회 평균, 보정 규칙 적용 후)

원본 10건과 변형 70건을 3회씩 판정했습니다.

| 지표 | 결과 |
|---|---|
| 정확 판정률 | **100%** (3회 모두 70/70) |
| 검토 전달률 | **100%** |
| 원본 오탐 | 0건 (3회 모두) |
| 위반 재확인으로 낮아진 target | 0건 |
| 부작용 / 변형 1건 | 0.47개 (0.43 ~ 0.51) |
| 근거 검증 통과율 | 98.3% |
| 비용 | 회차당 $0.58 (3회 $1.75) |

- **변형 종류별:** 9종 모두 3회 100%입니다(A2 7 · A3 1 · A5 7 · B1 10 · B3 10 · B6 10 · C2 8 · C3 7 · D1 10건).
- **보정 규칙:** 적용해도 바뀐 항목이 0개입니다. 위반 예시의 영상은 화면 위험고지가 측정돼 있어 규칙 2가 적용되지 않습니다.

### 6-4. Baseline 비교 (`eval/baseline_comparison.md`)

같은 평가셋 80건을 두 기준 시스템으로 1회씩 판정했습니다.
- **B: RAG 제외:** 지금 시스템에서 규정 카드만 뺐습니다.
- **A: LLM 단독:** 검사 항목 30개와 광고 정보만 주고 LLM 1회 호출로 판정했습니다.

| 지표 | 지금 시스템 (3회 평균) | B: RAG 제외 | A: LLM 단독 |
|---|---|---|---|
| 정확 판정률 | **100%** | 100% | 97.1% |
| 검토 전달률 | **100%** | 100% | 97.1% |
| 원본 오탐 | 0 | 0 | 0 |
| 근거 조항 인용률 (카드 ID + 인용 문장이 그 카드 원문에 있음) | **99.0%** | 0% | 0% |
| 확인필요 판정 수 (80건, 사람 검토량) | 257 | 259 | 436 |
| 부작용 / 변형 1건 | 0.47 | 0.54 | 0.93 |
| 모든 항목 판정 일치율 (지금 시스템 1회차 기준) | 98.6% (회차 사이) | 98.4% | 81.8% |
| 비용 (80건) | $0.58 | $0.35 | $0.20 |

**해석**
- **코드 단계가 정확도·검토량·안정성을 만듭니다.** 코드 단계는 적용 범위 선별, 수치 기준 판정, 예외 규칙, 판정값 검증입니다. 이 단계가 없는 A에서는 다음 일이 생겼습니다.
  - poster·banner를 image로 묶지 못해 A3를 놓쳤습니다.
  - 코드에만 있는 기준값(하위·상위 10%)을 몰라 A4·A6·A7을 확인필요로 냈습니다. 그래서 검토량이 1.7배가 됐습니다.
  - 깨진 판정값("해 해당없음")이 그대로 남았습니다.
  - 부작용이 2배였습니다.
- **RAG는 근거 인용을 만듭니다.**
  - 카드가 없으면 LLM은 인용 문장을 거의 비웠습니다(B 94.9%, A 98.8%). 적은 문장도 규정 원문과 맞지 않았습니다.
  - 근거 조항도 거의 모든 항목에 같은 두 조항을 적었습니다.
  - 대신 카드가 입력 토큰의 약 64%를 차지해 비용이 약 65% 늘어납니다.
- **이 평가셋에서는 RAG가 판정 자체를 바꾸지 않았습니다.** B와 지금 시스템의 차이는 LLM 흔들림 범위 안입니다(7절).

## 7. 한계와 미구현

- **이미지·영상을 직접 보지 않음 (OCR 의존)**
  - LLM은 전처리의 OCR 문구와 측정값만 봅니다. 로고로만 표시된 회사명이나 이미지 속 글자는 놓칠 수 있습니다(예: V127 B2).
  - OCR 결과는 그대로 믿고, 이미지로 다시 확인하지 않습니다.
- **STT 없음:** 음성 고지를 확인하지 못합니다.
  - 화면 고지가 없는 영상의 B 항목은 보정 규칙으로 확인필요가 됩니다.
  - A5(노출 1/3 미만)는 음성 고지로 해결될 수 있지만 확인하지 못합니다.
- **해석 기준값**
  - A4·A6·A7 기준값은 실제 광고 분포의 하위·상위 10%입니다. A2 3:1은 WCAG 참고값입니다. 모두 법 기준이 아니라서 확인필요로만 씁니다.
  - 실제 심의 반려 사례로 보정하지 않았습니다.
- **측정 누락:** 원본 CSV에는 위험고지 구간이 있는데 측정값이 0인 영상이 8건 있습니다. 05·06이 함께 받는 전처리 입력의 문제입니다.
- **평가셋 범위가 좁음**
  - 원본 10건이 모두 투자성(ETF)입니다. 보장성·대출성·예금성 항목은 위반 예시로 평가하지 않았습니다.
  - 변형은 전처리 JSON을 고친 것입니다. 이미지·영상 파일, 측정 과정, OCR은 거치지 않았습니다.
  - 변형은 9종뿐이고, target 대부분을 코드 판정·키워드 선검사가 정합니다.
  - 이 평가셋으로 정답표와 B1 기준을 보정했습니다. 그래서 보지 않은 데이터(held-out)에서의 성능이 아닙니다.
- **RAG의 판정 효과 미검증:** Baseline B(RAG 제외)는 이 평가셋에서 지금 시스템과 판정이 같았습니다. 카드 내용이 있어야 판단이 갈리는 사례(B4·B7·B8, 예외 조항, 애매한 표현)로 다시 평가해야 합니다.
- **Claude 비교 미실시:** `--provider claude` 옵션은 있지만 Claude 모델로 판정하거나 평가하지 않았습니다. 모든 결과는 gpt-6-luna입니다.
- **VLM 미연동:** 레포의 `VLM/`(이미지를 직접 보는 모델)은 05 판정과 연결되어 있지 않습니다.
- **그 밖의 한계**
  - A5·D1·D2는 투자성에만 적용합니다. 투자성이 아닌 영상은 노출 시간과 심사필을 검사하지 않습니다.
  - D2는 게시일을 몰라 유효기간이 지났는지 확정하지 못합니다.
  - E2(AI 가상인물)는 판정하지 않습니다.
  - 06의 영상 수정안(`remediate_video.py`)은 05 판정을 읽지 않습니다(`outputs/notes_for_06.md`).

## 8. 결과 파일 위치

| 위치 | 내용 |
|---|---|
| `outputs/{ad_id}__gpt-6-luna.json` · `.csv` | 실제 광고 205건 판정 결과 (이미지 AD·P, 영상 V). 06 입력 |
| `outputs/video_report.md` | 영상 79건 결과 요약 (보정 전후, 측정 누락, A5·A6·A7, 과하게 잡혔을 수 있는 위반) |
| `outputs/suggest/{ad_id}.json` · `outputs/suggest_report.md` | 광고별 추가할 문구·대안 문구 제안과 요약 (`suggest.py`) |
| `outputs/notes_for_06.md` | 05 결과와 06 수정안이 맞지 않는 점 (이미지·영상) |
| `outputs/etf10_*.md` · `.csv` | 초기 노트북 시절 ETF 광고 10건 판정 보고서 (v1~v3, 기록용) |
| `eval/labels.csv` · `eval/variants/` | 위반 예시 정답표 80건과 변형 JSON |
| `eval/report_gpt-6-luna.md` | 위반 예시 평가 보고서 (보정 규칙 적용 후 → 3회 반복 → 1회 실행 순) |
| `eval/runs/gpt-6-luna/x3/r1~r3/` | 3회 반복 판정 결과, 회차별 `results.csv` · `results_post_rules.csv` |
| `eval/runs/gpt-6-luna/` (바로 아래) | 1회 실행 판정, `results.csv` · `results_v1.csv` · `repeat/`(원본 반복) · `report_1run.md` |
| `eval/runs/gpt-6-luna/baseline_A/` · `baseline_B/` | Baseline 판정 결과와 `results.csv` |
| `eval/baseline_comparison.md` | Baseline 비교 보고서 (맨 위 해석은 `eval/baseline_interpretation.md`) |

- **커밋하는 파일:** `outputs/`의 `.json`·`.csv`·`.md`만 커밋합니다(`rag/.gitignore`). `cache/`와 `.env`는 커밋하지 않습니다.
- **`video_report.md`:** 저장된 판정 결과로 만든 요약입니다. 생성 스크립트는 레포에 없습니다.
