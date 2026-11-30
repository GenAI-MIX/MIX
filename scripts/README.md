> 시연: `./demo.sh` (레포 루트에서. 실시간 분석 서버와 웹 개발 서버를 켜고 점검 시작 화면을 엽니다. Ctrl+C로 둘 다 종료)

# 파이프라인 일괄 실행 (`scripts/run_pipeline.py`)

05 판정부터 웹 화면까지를 명령 하나로 이어 실행합니다. 각 모듈의 기존 명령을 그대로 부르고, 모듈 코드는 고치지 않습니다.

## 단계

```
[사전 실행 · 이 스크립트 밖]
  전처리 (PaddleOCR·측정)  →  data/processed/{image,video,video_caps}/json
  VLM (GPU)                →  VLM/outputs
                │
                ▼
[run_pipeline.py]
  judge      05 판정 + 문구 제안       rag/run_judge.py --ids · rag/suggest.py --ids
     ▼
  remediate  06 수정안                 remediation/remediate.py (이미지) · remediate_video.py (영상)
                                       · remediate.py --profiles video_screen + remediate_caps.py (기존 영상 캡처)
                                       → export_web.py (수정 완성본 원본 fixed/가 모두 있을 때만)
     ▼
  report     리포트 통합               report/build_report.py --all
     ▼
  sync       웹 데이터 동기화          web/scripts/sync_data.py
     ▼
  build      웹 빌드                   web/ npm run build
```

## 단계별 입력·출력

| 단계 | 입력 | 출력 |
|---|---|---|
| judge | `data/processed/{image,video}/json`, `rag/data/` | `rag/outputs/{id}__gpt-6-luna.json·.csv`, `rag/outputs/suggest/{id}.json`, `rag/outputs/suggest_report.md` |
| remediate | 전처리 JSON, `rag/outputs/` | `data/processed/remediation/{판형}/json·viz·fixed`, `video/`, `video_caps/`, (export_web) `web/` |
| report | `rag/outputs/`, `data/processed/remediation/web/`, `VLM/outputs/`, 전처리 JSON | `data/processed/report/` (index.json, summary.json, ads/) |
| sync | `data/processed/report/`, 이미지·영상 | `web/public/data/` (git 제외) |
| build | `web/` | `web/dist/` (git 제외) |

## 사용 예

레포 루트에서, 모듈과 같은 가상환경의 파이썬으로 실행합니다. 각 모듈도 이 파이썬으로 실행됩니다.

```bash
# 1) 기본 (안전 모드): 공용 판정·수정안은 다시 쓰지 않고 리포트·웹만 새로 만듦
.venv/bin/python scripts/run_pipeline.py

# 2) 지정한 광고만 05 판정·06 수정안을 다시 하고 리포트·웹까지
.venv/bin/python scripts/run_pipeline.py --ids AD01,AD45

# 3) 실행할 명령만 확인
.venv/bin/python scripts/run_pipeline.py --ids AD01,V102,VC042 --dry-run
```

| 옵션 | 내용 |
|---|---|
| `--ids` | 쉼표로 구분한 광고 ID. 이 광고만 judge·remediate를 다시 실행. 이미지(AD·P)·영상(V)·기존 영상 캡처(VC)를 알아서 나눔 |
| `--stages` | 실행할 단계 (`judge,remediate,report,sync,build`). 기본은 `--ids`가 있으면 전부, 없으면 `report,sync,build` |
| `--dry-run` | 명령만 출력. 키·ffmpeg가 없으면 실제 실행 때 멈출 곳을 경고로 보여 줌 |

각 단계의 시작·끝 시각, 성공·실패, 처리 건수를 출력합니다. 실패하면 그 단계에서 멈추고 이유와 마지막 출력을 보여 줍니다.

## 공용 결과 보호

05·06·리포트는 팀이 함께 쓰는 폴더에 결과를 씁니다. 그래서 다음 규칙을 둡니다.

- **`--ids` 없이는 judge·remediate를 실행하지 않습니다.** 전체 재판정·재수정으로 커밋된 결과를 한꺼번에 덮어쓰지 않게 하기 위해서입니다.
- **`--ids`로 실행해도 그 광고의 파일만 바뀝니다.** `remediate.py`·`remediate_video.py`의 요약 CSV는 `--all`일 때만 다시 쓰입니다. 다만 아래 두 파일은 전체를 다시 계산합니다.
  - `rag/suggest.py`는 끝에 `rag/outputs/suggest_report.md`(전체 요약)를 다시 씁니다.
  - `remediate_caps.py`(기존 영상 캡처 타임라인)에는 `--ids`가 없어 모든 VC 결과를 다시 계산합니다. 입력이 같으면 내용은 같습니다.
- **수정 완성본 원본(`fixed/`)이 다 없으면 `export_web.py`는 건너뛰고 경고만 냅니다.**
  - `fixed/`는 git에 없고 `remediate.py`를 실행해야 생깁니다.
  - `export_web.py`는 광고 전체의 웹 데이터를 다시 쓰므로, 원본이 없는 상태로 돌리면 수정 후 이미지가 빠집니다.
  - 건너뛰면 리포트는 기존 웹 데이터로 만들어져서, 이번 06 결과는 화면에 반영되지 않습니다. 반영하려면 `remediate.py --all`로 `fixed/`를 모두 만든 환경에서 실행하세요.
- **05는 OpenAI 키(`rag/.env`의 `OPENAI_API_KEY`)가 필요합니다.** 없으면 judge 단계 전에 멈춥니다. 키 값은 출력하지 않습니다.
- **영상 수정안은 `ffmpeg`가 필요합니다.** 없으면 remediate 단계 전에 멈춥니다.
- **결과를 커밋하기 전에는 `git diff --stat`로 바뀐 파일을 확인하세요.** 결과를 남기지 않으려면 `git restore rag/outputs data/processed/remediation`로 되돌립니다.

## 한계

- 전처리(PaddleOCR·측정)와 VLM은 포함하지 않습니다. 환경(GPU 등)이 달라 미리 실행해 둔 결과를 입력으로 씁니다.
- 새 광고 파일을 처음부터 처리하는 기능이 아닙니다. 이미 전처리 JSON이 있는 광고만 다시 판정·수정할 수 있습니다.
- 기존 영상 캡처(VC)는 05 판정 대상이 아니라 judge 단계에서 건너뜁니다.
- 05 판정은 LLM이라 다시 실행하면 일부 항목 판정이 달라질 수 있습니다. 예를 들어 AD45를 다시 판정했을 때 C2가 확인필요에서 적합으로 바뀌었습니다.

# 실시간 분석 (새 이미지 광고 한 장, 이 노트북에서만)

새 이미지 광고를 올리면 이 노트북에서 실제로 전처리·OCR → 05 판정·문구 제안 → 06 수정안 → 리포트를 실행하고, 웹의 기존 상세 화면으로 결과를 보여 줍니다.

| 파일 | 역할 |
|---|---|
| `scripts/analyze_new.py` | 한 장 전 단계 실행 (명령줄에서도 씀). 단계별 상태·시간을 `data/live/jobs/{ID}.json`에 기록 |
| `scripts/live/ocr_one.py` | 전처리·OCR 1건 (OCR 환경에서 실행) |
| `scripts/live/web_view.py` | 06 웹 데이터 1건 (`export_web.py`의 `image_view`) |
| `scripts/live_server.py` | 로컬 분석 서버 (127.0.0.1:8765) |
| `web/src/pages/LiveAnalyze.tsx` | 점검 시작 화면의 실시간 분석 패널 |

## 준비

두 파이썬 환경과 OpenAI 키가 필요합니다.

1. **레포 `.venv` (05·06·리포트·서버):** 지금 쓰는 환경 그대로입니다.
2. **OCR 환경 (전처리·OCR):** `requirements.txt`의 paddleocr 3.7.0·paddlepaddle 3.3.1 등. numpy 2.3.5·pillow 13.0.0이 Python 3.11 이상 전용이라 별도 환경(Python 3.12)에 설치합니다.
   ```bash
   uv venv -p 3.12 ~/.venvs/mix-ocr
   VIRTUAL_ENV=~/.venvs/mix-ocr uv pip install -r requirements.txt     # 내려받기 약 225MB, 설치 후 약 850MB
   ```
   다른 곳에 만들었다면 `MIX_OCR_PYTHON=<그 환경의 python>`으로 지정합니다 (기본 `~/.venvs/mix-ocr/bin/python`).
   처음 OCR할 때 모델 2개(약 18MB)를 `~/.paddlex`에 내려받습니다.
3. **OpenAI 키:** `rag/.env`의 `OPENAI_API_KEY`. 05 판정·문구 제안에 씁니다. 키 값은 어디에도 출력하지 않습니다.

## 실행

```bash
# 화면에서: 서버를 켜고 브라우저로 엽니다
cd web && npm run build && cd ..                    # 처음 한 번 (서버가 web/dist를 같이 제공)
.venv/bin/python scripts/live_server.py             # http://127.0.0.1:8765 열기
#   또는 web/에서 npm run dev → http://localhost:5173 (서버는 켜 둔 채로)

# 명령줄에서: 한 장만
.venv/bin/python scripts/analyze_new.py 광고.png --media poster
```

점검 시작 화면에 미리 분석한 원본이 아닌 이미지를 올리면 다음처럼 동작합니다.
- **서버가 켜져 있으면:** "이 노트북에서 실제로 분석하기 (약 2분)" 버튼이 나옵니다.
  - 광고 매체를 고를 수 있습니다. 포스터·지면은 A4 인쇄 기준이고, 지정하지 않으면 모바일 화면 기준으로 리포트를 만듭니다.
  - 진행 중에는 서버가 기록한 실제 단계 상태와 실제로 지난 시간만 보여 줍니다.
  - 끝나면 그 광고(U001 …) 상세로 이동합니다. 상세 상단에 "이 노트북에서 실시간 분석한 결과" 배지가 붙습니다.
  - 실패하면 어느 단계에서 왜 실패했는지와 마지막 출력을 보여 줍니다.
- **서버가 꺼져 있으면:** 서버 실행 명령을 안내합니다.
- **배포 사이트에서는:** 로컬 서버를 찾지 않고 "실시간 분석 미지원(배포 사이트)"라고 안내합니다. 지금처럼 샘플만 볼 수 있습니다.

| API | 내용 |
|---|---|
| `GET /api/health` | 서버·준비 상태(OCR 환경, OpenAI 키 유무), 실행 중인 작업 |
| `POST /api/analyze?media=&name=` | 요청 본문 = 이미지 파일 → `202 {id}`. 실행 중이면 `409 {busy}`, 영상이면 `400` |
| `GET /api/jobs/{id}` | 실제 단계 상태 (`data/live/jobs/{id}.json`) |
| `GET /api/reports/{id}` · `/extras` | 리포트 JSON · 상세 화면의 번호 상자·고지 줄 위치 (`sync_data.py`와 같은 계산) |
| `GET /files/{경로}` | 업로드 광고(U###)의 결과 이미지만. 그 밖의 경로는 404 |

## 단계와 걸린 시간 (맥 arm64, CPU)

| 단계 | 실행하는 것 | 시간 |
|---|---|---|
| 등록 | 업로드 ID(U001, U002 …) 부여, `data/live/raw/`에 원본 복사 | 0초 |
| 전처리·OCR | `preprocessing/image`의 `Pipeline.process` (3패스 OCR·분류·측정) | 약 22~23초 (모델 로딩 1초 포함) |
| 판정·문구 제안 | `rag/run_judge.py --ids`, `rag/suggest.py`의 `suggest_ad` | 약 75~100초 (OpenAI 호출) |
| 수정안 | `remediation/remediate.py --ids --profiles A4,mobile`, `export_web.py`의 `image_view` | 1~2초 |
| 리포트 | `report/build_report.py --ids --out data/live/report` | 1초 미만 |

한 장에 약 1분 40초~2분 걸립니다. 시험한 세 장(664×954 ~ 1108×1566)은 98~122초였습니다. 아주 긴 상세페이지는 OCR할 조각이 많아 더 걸립니다.

## 커밋된 결과를 바꾸지 않는 방법

- **업로드 ID:** 기존 광고와 겹치지 않게 U001, U002 …를 씁니다. 결과 파일은 `.gitignore`(rag/outputs는 `rag/.gitignore`)로 제외되어, 분석을 몇 번 해도 `git status`에 커밋 파일 변경이 생기지 않습니다.
- **전처리 CSV:** `preprocess.py`는 실행할 때마다 원본 폴더 전체를 훑어 `data/meta/image_ads.csv`·`summary.csv`·`duplicates.csv`(커밋 파일)를 다시 씁니다(내용 + 줄바꿈 LF→CRLF). 다음 단계(05·06·리포트)는 광고별 JSON만 읽어 이 CSV 행이 필요 없습니다. 그래서 `preprocess.py` 대신 같은 모듈의 `Pipeline.process`를 광고 하나에 대해 부릅니다. 설정·계산식은 `config.yaml` 그대로이고, CSV는 아예 쓰지 않습니다. 매체·회사·상품은 CSV 대신 명령 인자(`--media` 등)로 받습니다.
- **문구 제안 요약:** `suggest.py`의 main은 끝에 전체 요약(`rag/outputs/suggest_report.md`)을 다시 써서, 광고 1건 함수 `suggest_ad`만 부릅니다.
- **06 웹 데이터:** `export_web.py` 전체 실행은 285건 전체를 다시 쓰고 git에 없는 `fixed/` 원본이 없으면 결과가 빠져서, `image_view`를 광고 하나에 대해서만 부릅니다.
- **리포트:** `build_report.py --ids`는 출력 폴더의 `index.json`·`summary.json`을 그 광고만으로 다시 써서, 공용 리포트 폴더가 아닌 `data/live/report/`에 씁니다.

## 한계

- **이미지만:** 영상은 "영상 실시간 분석은 지원하지 않습니다"라고 안내합니다.
- **VLM 없음:** AI 이미지 인식(VLM)은 GPU가 필요해 실행하지 않습니다. 리포트에 AI 이미지 인식 결과가 없고, 상세 화면 배지에 그렇게 표시합니다.
- **로컬만:** 서버는 127.0.0.1에서만 받습니다. 배포 사이트에서는 실시간 분석을 하지 않습니다.
- **한 번에 1건:** 실행 중에 다른 분석을 요청하면 기다리라고 안내하고, 그 작업의 진행 상황을 보여 줍니다. 명령줄 실행도 같은 잠금을 씁니다.
- **메타 정보:** 업로드 광고는 회사·상품 정보가 없습니다(상품 유형은 05가 추정). 매체를 지정하지 않으면 모바일 기준으로 리포트를 만들어, 같은 원본이라도 매체가 등록된 기존 광고와 조치가 다를 수 있습니다. 예를 들어 AD01 원본을 U001로 분석하면 05 판정 20항목은 같지만, 매체가 없어 모바일 기준 조치(디자이너 검토)가 나옵니다. A4 기준으로 만들면 AD01과 같습니다.
- **05 판정은 LLM이라** 같은 광고도 다시 판정하면 일부 항목이 달라질 수 있습니다.
- **업로드 결과 지우기:** `data/live/`와 각 폴더의 `U###` 파일입니다(모두 git 제외). 목록을 먼저 확인한 뒤 지우세요.
  ```bash
  git ls-files -oi --exclude-standard | grep -E '(^|/)U[0-9]{3}' ; ls data/live      # 확인
  ```

## 캡처

| 진행 중 | 완료 후 상세 첫 화면 |
|---|---|
| ![진행 중](../web/screenshots/7_live_progress.png) | ![상세](../web/screenshots/8_live_detail_U003.png) |
