# 최종 수정안 이미지

판형별로 **결정이 '수정안'인 광고의 추천 완성본**만 모음 (JPEG 품질 92). 파일명 `{ad_id}_{등급}.jpg` (A = 그대로 써도 됨, B = 확인 사유 있음 — 사유는 `../{판형}/json/{ad_id}.json`의 `grade_reasons`).

| 폴더 | 내용 |
|---|---|
| `A4`, `mobile`, `B5`, `B4`, `A3`, `news`, `A2` | 이미지 광고 판형별 수정안 |
| `video_caps` | 기존 영상 1~100 고지 화면 수정안 (타임라인은 `../video_caps/video_screen/json`) |

- 원본 해상도 PNG와 후보안 전부는 용량 때문에 git에서 제외 (`remediate.py`로 다시 생성).
- 디자이너 검토 건은 이미지 대신 `../{판형}/json/{ad_id}.json`의 `designer_brief`, 모바일 고지 카드 초안은 `../mobile/cards/`.
- 영상 101~180 수정 화면은 `../video/frames/`, 데모 영상은 `../demo/`.
