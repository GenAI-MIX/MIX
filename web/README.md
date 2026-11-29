# clearline 웹 (리포트 뷰어)

> 읽히는 고지가 신뢰를 만듭니다.

`report/build_report.py`가 만든 리포트 JSON(`data/processed/report/`)을 읽어 보여 주는 정적 웹앱입니다.
- Vite + React + TypeScript로 만들었고, 서버와 API 키가 필요 없습니다.
- 라우팅은 HashRouter(`#/ads/AD01`)라 정적 호스팅 어디에 올려도 됩니다.
- JSON 구조는 `report/README.md`를 따릅니다.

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

## 데이터 복사 (`scripts/sync_data.py`)

JSON의 `src`는 레포 루트 기준 상대 경로입니다. 스크립트는 파일을 `web/public/` 아래 **같은 상대 경로**로 복사하므로, JSON을 고치지 않고 그대로 씁니다.

| 복사하는 것 | 위치 |
|---|---|
| 리포트 JSON (`index.json`, `summary.json`, `ads/{id}.json`) | `public/data/processed/report/` |
| JSON 안의 모든 `"src"` 이미지 | `public/{src}` |
| 이미지 광고 원본 (`ad.original_image`, data/raw) — 06 원본(`web/img/{id}/original.jpg`)이 없을 때만 | `public/{original_image}` |
| 데모 영상 `data/processed/remediation/demo/{ID}_원본.mp4` · `{ID}_수정안.mp4` | 같은 경로 |
| 로고 `brand/*.png` | `public/brand/` |

- 이미지 광고 원본은 수정 후 이미지나 06 원본이 아직 없을 때 대신 보여 주려고 복사합니다.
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

## 화면

| 경로 | 데이터 | 내용 |
|---|---|---|
| `#/` 홈 | `summary.json` | 전체 상태 수, 종류별 현황, 자주 걸린 항목, 해야 할 일 수 |
| `#/ads` 광고 목록 | `index.json` | 썸네일 카드, 필터(종류·상태·상품유형), ID·브랜드 검색. 필터는 주소에 남아 뒤로 가기에도 유지됨 |
| `#/ads/{id}` 광고 상세 | `ads/{id}.json` | ① 요약 → ② 해야 할 일 → ③ 항목별 판정 → ④ 표시 방법 수정안 → ⑤ 문구 수정 제안 → 면책 문구·판정 모델·날짜 |

- 데모 영상(`{ID}_원본.mp4`, `{ID}_수정안.mp4`)이 있는 영상은 상세 ④에서 두 영상을 나란히 재생합니다.

## 디자인

- **토큰:** 색·간격·글자 크기·모양 토큰은 `src/styles/tokens.css` 한 파일에 있습니다.
- **색:** 잉크 `#141518`, 흑연 `#6B6E74`, 종이 `#E6E3DC`를 씁니다. 형광 라임 `#D4F25A`는 아래에만 씁니다.
  - 고쳐야 할 고지 줄
  - 수정 후 이미지·값·타임라인
  - '필수' 표시
  - 【 】 빈칸
- **상태 배지:** 수정 필요 `!` · 확인 필요 `?` · 통과 `✓`. 색과 함께 기호와 글자를 넣어 색만으로 구분하지 않습니다.
- **레이아웃:** 모바일 우선이고, 넓은 화면에서는 640px 폭으로 가운데 정렬합니다. 하단 버튼은 고정입니다.

## 파일

```
web/
├─ scripts/sync_data.py     데이터·이미지 복사 + assets.json
├─ src/
│  ├─ main.tsx              HashRouter 라우트
│  ├─ pages/                Home · AdList · AdDetail
│  ├─ components/ui.tsx     배지, 【 】 강조, 이미지 대체, 타임라인, 상단/하단 바
│  ├─ utils/                types.ts (report/README.md 구조) · data.ts (JSON 읽기)
│  └─ styles/               tokens.css (디자인 토큰) · app.css
└─ screenshots/             확인용 화면 캡처 (폭 390px)
```
