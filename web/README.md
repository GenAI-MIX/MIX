# clearline 웹 (리포트 뷰어)

> 읽히는 고지가 신뢰를 만듭니다.

`report/build_report.py`가 만든 리포트 JSON(`data/processed/report/`)을 읽어 보여 주는 정적 웹앱입니다.
- Vite + React + TypeScript로 만들었고, 서버와 API 키가 필요 없습니다.
- 라우팅은 HashRouter(`#/ads/AD01`)라 정적 호스팅 어디에 올려도 됩니다.
- JSON 구조는 `report/README.md`를 따릅니다.

## 사전 분석 결과 조회 · 실시간 분석(이 노트북에서만)

**배포 사이트는 광고를 실시간으로 분석하지 않습니다.** 미리 분석해 둔 결과(리포트 JSON)를 찾아 보여 주는 시연용 조회 화면입니다.

- **업로드:** 점검 시작 화면에 파일을 올리면 브라우저 안에서 SHA-256 지문을 계산해 `public/data/hashes.json`과 비교합니다.
  - 미리 분석한 광고의 **원본 파일과 똑같은 파일**이면 그 광고의 결과로 이동합니다.
  - 그 밖의 파일은 배포 사이트에서 "실시간 분석 미지원(배포 사이트)" 안내를 보여 주고 샘플 광고를 권합니다.
- **실시간 분석 (localhost에서 연 화면만):** 로컬 분석 서버(`scripts/live_server.py`)가 켜져 있으면 "이 노트북에서 실제로 분석하기 (약 2분)" 버튼이 나옵니다.
  - 누르면 파일을 이 노트북의 서버(127.0.0.1:8765)로 보내 전처리·OCR → 판정 → 수정안 → 리포트를 실제로 실행합니다. 결과는 U001 같은 ID로 기존 상세 화면에 보여 줍니다.
  - 준비·실행·한계는 [`scripts/README.md`의 "실시간 분석"](../scripts/README.md#실시간-분석-새-이미지-광고-한-장-이-노트북에서만)을 보세요.
- **파일 전송:** 지문 비교만 할 때는 파일을 어디로도 보내지 않습니다. 실시간 분석을 누를 때만 이 노트북의 로컬 서버로 보냅니다.
- **가짜 진행 표시 없음:** 분석하는 것처럼 보이는 연출은 두지 않습니다. 실시간 분석의 진행 표시는 서버가 기록한 실제 단계 상태와 실제로 지난 시간만 보여 줍니다.
- **점검 단계:** 점검 시작 화면 아래의 업로드 → 분석 → 측정 → 근거 → 수정 5단계는 정적인 설명입니다.

## 실행

레포 루트(`MIX/`)에서:

```bash
python report/build_report.py --all       # 1) 리포트 JSON 만들기 → data/processed/report/
python web/scripts/sync_data.py           # 2) JSON·이미지·데모 영상·로고를 web/public/ 아래로 복사
cd web
npm install                               # 처음 한 번
npm run dev                               # 3) 개발 서버 (http://localhost:5173)
npm run build                             # 또는 정적 빌드 → web/dist/
npm run preview                           # 빌드 결과 미리보기 (http://localhost:4173)
```

- `web/dist/`를 그대로 정적 호스팅에 올리면 됩니다. 경로는 상대 경로(`base: './'`)입니다.
- 06 이미지 폴더(`data/processed/remediation/web/img/`)를 받으면 1) → 2)를 다시 실행하세요. 화면에 바로 반영됩니다. `npm run build`로 배포했다면 다시 빌드해야 합니다.

## 배포 (Cloudflare Pages · Direct Upload)

빌드한 `web/dist/`를 Wrangler로 Cloudflare Pages에 바로 올립니다. 서버나 API 키가 필요 없는 정적 사이트이고, HashRouter라 새로 고침해도 화면이 깨지지 않습니다.
Wrangler는 `web/package.json`의 devDependency(4.162.0 고정)라 `npm install`로 함께 설치됩니다.

**처음 한 번**

```bash
cd web
npm install
npx wrangler login          # 브라우저가 열리면 Cloudflare 계정으로 로그인
```

**배포할 때마다** (레포 루트에서)

```bash
python report/build_report.py --all       # 1) 리포트 JSON
python web/scripts/sync_data.py           # 2) JSON·이미지·영상을 web/public/로 복사
cd web && npm run deploy                  # 3) 빌드 후 wrangler pages deploy dist --project-name clearline
```

- **주소:** 배포가 끝나면 `https://clearline.pages.dev` 형식의 주소가 나옵니다. 배포할 때마다 `https://{배포 ID}.clearline.pages.dev` 주소도 따로 생깁니다.
- **프로젝트 이름:** Pages 프로젝트 이름(`clearline`)은 `*.pages.dev` 주소가 되므로 전체에서 하나만 쓸 수 있습니다.
  - 이미 다른 계정이 쓰고 있으면 다른 이름을 써야 합니다.
  - 이름을 바꾸려면 `package.json`의 `deploy` 스크립트에서 `--project-name`을 바꿉니다.
- **처음 배포할 때 묻는 것:** 프로젝트가 없으면 만들지 묻고, 프로덕션 브랜치 이름도 묻습니다.
  - 지금 배포하는 git 브랜치가 프로덕션 브랜치와 다르면, 그 배포는 미리보기(`https://{브랜치}.clearline.pages.dev`)로 올라갑니다.
  - `clearline.pages.dev`에 바로 올리려면 프로덕션 브랜치를 배포하는 브랜치 이름으로 정하거나, `npx wrangler pages deploy dist --project-name clearline --branch {프로덕션 브랜치}`로 올립니다.
- **git 경고:** 커밋 안 된 파일이 있으면 Wrangler가 경고합니다(예: `data/processed/report/`). 배포에는 지장이 없습니다.
- **제한:** Direct Upload는 파일 하나 25MiB, 파일 수 20,000개까지입니다.
  - 지금 `dist`는 673개, 251MiB이고, 가장 큰 파일은 데모 영상 14.9MiB입니다.
  - 데모 영상을 더 넣을 때는 파일 크기를 확인하세요.

**배포 전에 로컬에서 미리 보기**

```bash
cd web
npm run build && npx vite preview         # http://localhost:4173
```

## 데이터 복사 (`scripts/sync_data.py`)

JSON의 `src`는 레포 루트 기준 상대 경로입니다. 스크립트는 파일을 `web/public/` 아래 **같은 상대 경로**로 복사하므로, JSON을 고치지 않고 그대로 씁니다.

| 복사하는 것 | 위치 |
|---|---|
| 리포트 JSON (`index.json`, `summary.json`, `ads/{id}.json`) | `public/data/processed/report/` |
| JSON 안의 모든 `"src"` 이미지 | `public/{src}` |
| 이미지 광고 원본 (`ad.original_image`, data/raw) — 06 원본(`web/img/{id}/original.jpg`)이 없을 때만 | `public/{original_image}` |
| 데모 영상 `data/processed/remediation/demo/{ID}_원본.mp4` · `{ID}_수정안.mp4` | 같은 경로 |
| 로고 `brand/*.png` | `public/brand/` |
| 고지 줄 위치 (06 `data/processed/remediation/web/ads/{id}.json`의 `notices[].box`, `size`) | `public/data/notices.json` |
| 원본 파일 지문 SHA-256 → 광고 ID (이미지 원본·데모 영상 원본·영상 광고 원본·기존 영상 캡처) | `public/data/hashes.json` |
| 문제 위치 상자: 판형별 check_id → 상자 목록과 고지 줄 상자 (06 `problems[].boxes`, `notices`) | `public/data/markers.json` |
| 점검 시작 화면의 샘플 광고 목록과 원본 파일 (`SAMPLES`, 고른 이유를 데이터로 확인) | `public/data/samples.json`, `public/data/samples/` |

- 이미지 광고 원본은 수정 후 이미지나 06 원본이 아직 없을 때 대신 보여 주려고 복사합니다.
- 고지 줄 좌표는 리포트 JSON에 없어서 06 export에서 읽기만 합니다. 상세 화면 왼쪽에서 수정 전 원본 위에 고지 줄 위치를 표시할 때 씁니다.
- 썸네일이 없는 광고(일반 영상 V)는 대체 썸네일을 미리 정해 `public/data/thumbs.json`에 적습니다. 목록이 상세 JSON을 하나씩 불러오지 않아도 됩니다.
  - 순서: `thumb` → 상세 `display_fix.keyframes[0].before`(06 장면) → `data/processed/video/frames/{id}_s00.png` → 회색 자리표시
  - 프레임 PNG(1920px)는 긴 변 640px JPEG로 줄여 `public/data/thumbs/{id}.jpg`에 저장합니다(Pillow, 없으면 macOS `sips`).
- 실제로 복사된 파일 목록은 `public/data/assets.json`에 적힙니다. 화면은 이 목록에 없는 이미지를 요청하지 않습니다.
- 목록에 없는 예전 복사본은 `web/public/data/` 아래에서 지웁니다(예: 06 원본이 생겨 필요 없어진 data/raw 원본).
- `web/public/data/`와 `web/public/brand/`는 복사본이라 커밋하지 않습니다(`web/.gitignore`).
- 배포 용량(`web/public`)은 약 225MB입니다(데모 영상 130MB, 06 이미지 82MB).

## 이미지가 없을 때

| 상황 | 화면 |
|---|---|
| 썸네일이 없음 | 대체 썸네일(`thumbs.json`), 그것도 없으면 회색 자리표시 ("썸네일 없음") |
| 수정 후 이미지가 없음 (완성본이 있어야 하는데 파일이 없음) | 원본 이미지 + "완성본 준비 중" |
| 완성본이 원래 없음 (`has_result: false`, 디자이너 검토 등) | 원본 이미지 + "완성본 없음 · {결정}" |
| 원본도 없음 | 회색 자리표시 |

## 화면 (데스크톱 우선, 최대 폭 1280px)

상단 고정 헤더: 로고 · 메뉴(점검 시작 · 전체 결과) · 슬로건과 리포트 기준일. 화면 어디에서나 서비스 이름은 clearline입니다.

| 경로 | 데이터 | 내용 |
|---|---|---|
| `#/` 점검 시작 | `hashes.json`, `samples.json` | 로고·슬로건, 파일 끌어놓기/선택(지문으로 결과 찾기)과 정직성 안내, 샘플 광고 7개(결과 보기·원본 내려받기), 점검 단계 5개 |
| `#/results` 전체 결과 · 현황 | `summary.json` | 상태 수치 카드, 종류별 현황, 해야 할 일, 자주 걸린 항목 |
| `#/ads` 전체 결과 · 광고 목록 | `index.json` | 표(또는 카드), 필터·검색 |
| `#/ads/{id}` 광고 상세 | `ads/{id}.json`, `markers.json` | 첫 화면은 리포트 초안 구성, 아래 '자세히 보기'에 기존 섹션 |

**샘플 광고 7개**

| ID | 고른 이유 |
|---|---|
| AD01 | 수정 완성본 (A4 인쇄 기준 위험고지를 고친 완성본) |
| AD45 | 위반 있음 (필수 문구 B3 원금손실 위반) |
| P001 | 디자이너 검토 (자동으로 고칠 자리가 없음) |
| AD04 | 판형별 결과 다름 (A4 수정안 · 모바일 디자이너 검토) |
| V102, V110 | 데모 영상 (수정 영상 있음) |
| VC042 | 기존 영상 캡처 (고지 화면과 노출 시간을 함께 고침) |

**광고 상세 첫 화면 (스크롤 전)**
- **왼쪽:** 광고(기본 '수정 전' 원본)와 ①②③ 번호 상자, 판형 탭, 수정 전/후 전환. 영상은 대표 장면과 위험고지 노출 구간 시간(예: `00:00–00:14`).
  - 번호 상자는 수정 필요(필수) = 잉크 실선, 확인·디자이너 검토 = 흑연 점선이고, 강조할 때만 라임입니다.
- **오른쪽:** '사전 점검 결과'와 조치 수(필수·디자이너·확인), 우선순위 상위 최대 5개 조치의 번호 문제 카드.
  - 카드마다 한 줄 이유, 우선순위, 위치, '근거 조항 보기'(조항 이름과 원문)가 있습니다.
  - 카드에 마우스를 올리거나 초점을 두면 광고 위 같은 번호 상자를 강조합니다. 누르면 강조가 고정됩니다.
- **번호 상자 위치:** `action.check_ids` 중 그 판형에 상자가 있는 첫 항목의 상자입니다. 표시 방법 조치는 상자가 없으면 고지 줄 상자를 씁니다. 상자가 없으면 카드에 '위치 표시 없음'이라고 적습니다.
- **[수정안 보기]:** 완성본이 있으면 확대 보기에서 수정 전/후를 나란히 보여 줍니다. 없으면 '자세히 보기'의 표시 방법 수정안으로 이동합니다.
- **[리포트 내보내기]:** 인쇄 창을 엽니다. 'PDF로 저장'을 고르면 됩니다. 인쇄할 때는 접힌 곳을 모두 펼치고, 메뉴·버튼은 빼며, 배지·상자 색은 유지합니다(브라우저 인쇄 Ctrl+P도 같음).
- **자세히 보기 (기본은 접힘):** 해야 할 일 전체, 항목별 판정, 표시 방법 수정안(영상은 데모 영상·장면 비교 포함), 문구 수정 제안.

**화면용 표현 (`src/utils/terms.ts`).** 원본 JSON은 그대로 두고, 화면에 보일 때만 내부 표현을 바꿉니다. 근거 조항 원문·광고 문구 인용·경로·ID·모델 이름은 바꾸지 않습니다.

| 원래 표현 | 화면 표현 |
|---|---|
| LLM 종합 의견 · LLM 판정 · LLM 답변 · LLM | AI 종합 의견 · AI 판단 · AI 답변 · AI |
| 05 표시: | 참고: |
| 05 항목 판정 · 05 판정 · (05· · (05: | 항목별 판정 · 항목별 판정 · (항목별 판정· · (항목별 판정: |
| 06 수정안 · 06 측정 | 표시 방법 수정안 · 표시 방법 측정 |
| (inputs/notice_text) | (지움) |
| (VLM) · VLM | (AI 이미지 인식) · AI 이미지 인식 |
| STT 없음 | 음성 인식 결과 없음 |
| OCR | 글자 인식 |
| 화면 문구 '05 원래 판정' | 모바일 피드 기준 원래 판정 |
- 1024px보다 좁으면 1열로 쌓입니다(모바일 최적화는 하지 않음).

## 디자인 (흰 배경)

- **토큰:** 색·간격·글자 크기·모양 토큰은 `src/styles/tokens.css` 한 파일에 있습니다. 화면 코드는 브랜드 4색이 아니라 역할 토큰(`--bg`, `--surface`, `--text`, `--text-muted`, `--accent` 등)만 씁니다.
- **브랜드 색과 역할:**
  - 배경은 흰색입니다.
  - 카드·구역은 종이 `#E6E3DC`를 흰색과 섞은 밝은 단계(`--surface` `#F8F7F4`)로 씁니다. 종이색 그대로는 배지·칩·탭 바탕처럼 작은 면에만 씁니다.
  - 본문·주요 버튼·선택된 탭·활성 메뉴는 잉크 `#141518`, 보조 글자는 흑연 `#6B6E74`입니다.
- **라임 `#D4F25A`:** 고쳐야 할 고지 줄, 수정 후 값·이미지·타임라인, '필수', 【 】에만 씁니다. 흰 배경에서는 글자색으로 쓰지 않습니다.
  - 형광펜처럼 글자 뒤 배경(잉크 글자)으로 씁니다.
  - 굵은 테두리로 쓸 때는 옅은 잉크 외곽선(`--accent-edge`)을 함께 둡니다.
- **글자 대비 (WCAG, 흰 배경):** 잉크 18.26:1, 흑연 5.11:1. 흑연은 `--surface` 위에서 4.77:1입니다. 종이 그대로 위(3.99:1)에는 흑연 대신 `--text-muted-strong`(5.57:1)을 씁니다.
- **상태 배지:** 수정 필요 `!`(잉크 바탕) · 확인 필요 `?`(잉크 테두리) · 통과 `✓`(종이 바탕). 모양과 기호, 글자로 구분합니다.

## 파일

```
web/
├─ scripts/sync_data.py     데이터·이미지 복사 + assets.json
├─ src/
│  ├─ main.tsx              HashRouter 라우트
│  ├─ pages/                Start(점검 시작) · LiveAnalyze(실시간 분석 패널) · Home(전체 결과 현황) · AdList · AdDetail
│  ├─ components/ui.tsx     배지, 【 】 강조, 이미지 대체, 타임라인, 상단/하단 바
│  ├─ utils/                types.ts (report/README.md 구조) · data.ts (JSON 읽기) · markers.ts (번호 상자) · terms.ts (화면용 표현)
│  └─ styles/               tokens.css (디자인 토큰) · app.css
└─ screenshots/             확인용 화면 캡처 (폭 1440px: 점검 시작, 업로드 성공·실패, 상세 첫 화면 AD01·P001·V102, 리포트 인쇄, 실시간 분석 진행 중·완료 후 상세)
```
