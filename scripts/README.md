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

# 실시간 분석 로컬 서버 (`scripts/live_server.py`)

새 이미지 광고 한 장을 이 노트북에서 실제로 분석합니다(`scripts/analyze_new.py`를 실행). 표준 라이브러리만 씁니다.

```bash
.venv/bin/python scripts/live_server.py          # http://127.0.0.1:8765 (이 노트북에서만 접속)
```

| API | 내용 |
|---|---|
| `GET /api/health` | 서버·준비 상태(OCR 환경, OpenAI 키 유무), 실행 중인 작업 |
| `POST /api/analyze?media=&name=` | 요청 본문 = 이미지 파일 → `202 {id}`. 실행 중이면 `409 {busy}`, 영상이면 `400` |
| `GET /api/jobs/{id}` | 실제 단계 상태 (`data/live/jobs/{id}.json`) |
| `GET /api/reports/{id}` · `/extras` | 리포트 JSON · 상세 화면의 번호 상자·고지 줄 위치 |
| `GET /files/{경로}` | 업로드 광고(U###)의 결과 이미지만 |

한 번에 한 건만 분석합니다. 자세한 준비·한계는 레포 루트 README의 "실시간 분석"을 보세요.
