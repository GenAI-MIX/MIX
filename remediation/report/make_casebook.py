"""06 수정안 최종 자료 PDF: 최종 규칙 변경 · 결과 한눈에 · 방법 정리 · 이미지 20 · 영상 20 · 기존 영상(캡처) 8.
사례는 최종 결과 JSON에서 상황·방법·결과가 겹치지 않게 자동으로 고른다.

  python report/make_casebook.py
"""
import collections
import json
import re
import sys
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_report import (BLUE, GREEN, ORANGE, PURPLE, RED, SUB, INK, H, W, OUT, ROOT, VOUT, F,  # noqa: E402
                         bullets, case_page, fit, fmtv, header, image_lines, load_json, page, table, video_page)

HERE = Path(__file__).resolve().parent
PROFILE = "A4"

CAPS = OUT / "video_caps" / "video_screen"
PROFILES = ["mobile", "B5", "A4", "B4", "A3", "news", "A2"]


def pick_videos(n=20):
    """최종 영상 결과에서 결정별로 고름 (수정안은 편집 방법이 겹치지 않게)."""
    recs = [load_json(p) for p in sorted((VOUT / "json").glob("*.json"))]
    quota = [("수정안", 10), ("디자이너 검토", 4), ("표현 검토", 2), ("원본 유지", 2), ("고지 없음", 2)]
    got = []
    for dec, q in quota:
        pool = [r for r in recs if (r["decision"].startswith("수정안") if dec == "수정안" else r["decision"] == dec)]
        seen = set()
        for r in sorted(pool, key=lambda r: (r.get("grade") != "A", r["ad_id"])):
            sheet = " ".join(r.get("edit_sheet") or [])
            tag = ("엔드 카드" if "다듬고" in sheet else "") + ("자리" if "옮" in sheet else "") + ("확대" if "(×1.0)" not in sheet else "")
            if dec == "수정안" and tag in seen and len([x for x in got if x[0]["decision"].startswith("수정안")]) < q - 3:
                continue
            seen.add(tag)
            if dec == "수정안":
                what = re.sub(r"^자막 \d+: ", "", (r.get("edit_sheet") or ["수정"])[0])[:34]
            elif dec == "디자이너 검토":
                what = re.sub(r"^자막 \d+: ", "", (r.get("fails") or [r.get("note") or "자리 없음"])[0])[:34]
            else:
                what = dec
            got.append((r, what))
            if sum(1 for x in got if (x[0]["decision"].startswith("수정안") if dec == "수정안" else x[0]["decision"] == dec)) >= q:
                break
    return got[:n]


COLOR = {"수정안": BLUE, "수정안 + 표현 검토": BLUE, "표현 검토": ORANGE, "원본 유지": GREEN, "디자이너 검토": PURPLE, "고지 없음": ORANGE}


def pick_images(n=20):
    """A4 결과에서 상황 × 결정 × 추천 방법 × 대비 처리가 겹치지 않게 n개."""
    recs = [load_json(p) for p in sorted((OUT / PROFILE / "json").glob("*.json"))]

    def key(r):
        best = next((c for c in r.get("candidates", []) if c.get("recommended")), {})
        tr = next((s.get("contrast_treatment") for s in best.get("steps", []) if s.get("contrast_treatment")), None)
        return (r.get("situation"), r["decision"], best.get("name"), (tr or "")[:6])
    quota = {"수정안": 11, "원본 유지": 2, "표현 검토": 2, "디자이너 검토": 4, "고지 없음": 1}
    got, seen_key, seen_method, seen_sit = [], set(), collections.Counter(), collections.Counter()
    # 1차: 방법·상황이 새로운 것부터
    for r in sorted(recs, key=lambda r: (seen_sit[r.get("situation")], r["ad_id"])):
        k = key(r)
        dec = "수정안" if r["decision"].startswith("수정안") else r["decision"]
        if quota.get(dec, 0) <= 0 or k in seen_key:
            continue
        if dec == "수정안" and seen_method[k[2]] >= 2 and len(got) < n - 3:
            continue
        if seen_sit[k[0]] >= 3:
            continue
        got.append(r); seen_key.add(k); seen_method[k[2]] += 1; seen_sit[k[0]] += 1; quota[dec] -= 1
        if len(got) >= n:
            break
    for r in recs:      # 모자라면 채움
        if len(got) >= n:
            break
        if r not in got:
            got.append(r)
    order = {"원본 유지": 0, "수정안": 1, "수정안 + 표현 검토": 1, "표현 검토": 2, "디자이너 검토": 3, "고지 없음": 4}
    return sorted(got, key=lambda r: (order.get(r["decision"], 9), r.get("recommended") or "", r["ad_id"]))


def methods_image(pages):
    im, d = page(); header(d, "방법 정리 ① 정적 광고물 (이미지)", len(pages) + 1)
    table(d, 110, 200, [
        ["단계", "하는 일"],
        ["1. 진단", "05와 같은 기준으로 A2 명암비·A3 글자 크기(판형별)·A4 헤드라인 대비 판정. 모두 통과면 원본 유지"],
        ["2. 상황 분류", "매체(세로·배너·상세페이지) × 고지 컨테이너(푸터 패널·박스·사진 위·문서형·표·흩어진 각주) × 배경(단색·그라데이션·사진)"],
        ["3. 글꼴", "글꼴 11종(컨셉별) 중 원본 고지 글자의 폭 비율·획 굵기·획 모양이 가장 비슷한 것 하나를 광고 전체에"],
        ["4. 대비 처리", "단색: 글자 명도 / 띠·박스: 글자·띠 중 덜 바뀌는 쪽 / 사진: 아래쪽을 원래 톤으로 페이드 (새 박스 없음)"],
        ["5. 후보안", "줄 간격(A) · 여백 회수(B) · 사진 다듬기(T) · 비주얼 축소(C) · 조합(D) · 상세페이지 높이(H) — 모두 원본과 같은 규격"],
        ["6. 최종 검사", "완성본에서 요소를 다시 찾아 겹침·띠 밖 넘침·늘어난 로고·찢어진 격자를 확인, 같은 계산식으로 재측정"],
        ["7. 추천·등급", "통과안 중 A등급 우선 → 덜 바꾸는 안. A = 그대로 써도 되는 완성본, B = 확인할 사유 표시. 없으면 디자이너 브리프"],
    ], [330, 1780], size=27)
    table(d, 110, 830, [
        ["판형", "모바일", "B5", "A4", "B4", "A3", "신문 전면", "A2"],
        ["A3 기준", "5.9pt (390pt 폭)", "2.13mm", "2.13mm", "2.13mm", "2.13mm", "2.36mm", "2.13mm"],
    ], [200, 330, 220, 220, 220, 220, 260, 220], size=26)
    bullets(d, 110, 1040, [
        "광고 규격(px)은 바꾸지 않음. 상세페이지만 높이가 자유로운 매체라 예외.",
        "헤드라인·인물·로고는 줄이거나 가리지 않음. 여백 회수·사진 다듬기는 글자가 없는 줄만.",
        "같은 광고라도 판형마다 결과가 다름 → 판형 7개 모두 결과를 만듦. 사례집은 A4 기준.",
    ], size=28, width=2100)
    pages.append(im)


def methods_video(pages):
    im, d = page(); header(d, "방법 정리 ② 영상 광고", len(pages) + 1)
    table(d, 110, 200, [
        ["상황", "방법"],
        ["노출 시간 부족 (A5)", "① 고지 자리가 빈 장면에 같은 자막을 이어 붙임 (그 장면에서 빈 자리로 옮기기 포함)  ② 앞 컷 끝을 다듬어 엔드 카드를 일찍 시작 — 음성·전체 길이 그대로"],
        ["너무 빨리 지나감 (A6)", "같은 방법으로 읽을 시간 확보"],
        ["글자가 작음 (A7·A4)", "원래 자리·단 폭 → 아래 안전선 → 위 안전선 순으로 실제로 비어 있는 폭을 재서 그 폭에 맞춰 다시 씀"],
        ["명암비 부족 (A2)", "박스·띠 없이 글자색으로: 원래 색 → 광고에 이미 쓰인 색 → 원래 색의 명도. 마지막 수단으로만 글자 바로 뒤 국소 톤다운"],
        ["원래 작은 글자", "정지 화면(엔드 카드): 지운 배경 위에 다시 씀 / 움직이는 화면: 그 자리만 블러 (헤드라인과 겹치는 쪽은 제외)"],
        ["흐르는 자막", "같은 띠 자리에 고정 자막으로"],
        ["결과 형태", "고지 화면 수정 전/후 이미지 + 자막 시간대 전/후 타임라인 + 편집 지시 (수정 mp4는 선택)"],
    ], [420, 1690], size=26)
    bullets(d, 110, 1120, [
        "영상 길이·화면 크기는 그대로. 위험고지 자막만 고침.",
        "고친 화면을 같은 계산식으로 다시 재서 명암비·글자 크기·헤드라인 대비 확인, 노출·속도는 새 타임라인으로 계산.",
        "어느 자리에 두어도 다른 글자와 겹치거나 빈 장면이 없으면 디자이너 검토 (필요한 시간·자리 안내).",
    ], size=28, width=2100)
    pages.append(im)


def overview(pages, img_cases, vid_cases):
    im, d = page(); header(d, "사례 목록 (이미지 20 · 영상 20)", len(pages) + 1)
    rows = [["이미지", "상황", "결과"]]
    for r in img_cases:
        best = next((c for c in r.get("candidates", []) if c.get("recommended")), None)
        res = r["decision"] + (f" · {best['label'].split(' · ')[-1]}" if best else "")
        rows.append([r["ad_id"], (r.get("situation") or "-")[:22], (res[:30], COLOR.get(r["decision"], INK))])
    table(d, 110, 190, rows, [150, 520, 440], size=21)
    rows = [["영상", "무엇을 보여주나", "결과"]]
    for r, what in vid_cases:
        rows.append([r["ad_id"], what[:26], (r["decision"], COLOR.get(r["decision"], INK))])
    table(d, 1240, 190, rows, [130, 640, 220], size=21)
    pages.append(im)


def video_basic_page(im, d, ad_id, title):
    """원본 유지·고지 없음 영상: 대표 화면 + 판정."""
    meta = load_json(ROOT / "data/processed/video/json" / f"{ad_id}.json")
    rec = load_json(VOUT / "json" / f"{ad_id}.json")
    risk = [c for c in meta["cards"] if c["type"] == "risk_notice"]
    sid = risk[0]["screen_id"] if risk else (meta["screens"][-1]["id"] if meta["screens"] else None)
    fr = next((s["frame"] for s in meta["screens"] if s["id"] == sid), None)
    lines = [f"{meta.get('brand')} · {meta.get('media')} · {meta['duration']:.1f}초 · {meta['size'][0]}×{meta['size'][1]}"]
    for c in rec["checks_before"]:
        ok = "통과" if c["ok"] else ("미달" if c["ok"] is False else "측정 불가")
        lines.append(f"{c['id']} {c['name']}: {fmtv(c)} ({ok}, 기준 {c['threshold']})")
    lines.append(rec.get("note") or "")
    y = bullets(d, 110, 200, [l for l in lines if l], size=28, width=900)
    if fr and (ROOT / fr).exists():
        t = fit(Image.open(ROOT / fr).convert("RGB"), W - 1150, H - 300)
        im.paste(t, (1040, 200))


def video_case(im, d, rec, color, lines):
    """영상 사례: 왼쪽 설명 · 오른쪽 비교 패널(작게) · 아래 고지 부분 확대 전/후 (글자가 읽히는 배율로)."""
    pan = Image.open(VOUT / "viz" / f"{rec['ad_id']}.jpg").convert("RGB")
    pan = fit(pan, W - 110 - 900, 900)
    px = W - 110 - pan.width
    im.paste(pan, (px, 190)); d.rectangle((px - 2, 188, px + pan.width + 1, 191 + pan.height), outline=(220, 223, 230), width=2)
    d.rectangle((110, 200, 122, 200 + 46 * len(lines)), fill=color)
    y = bullets(d, 140, 200, lines, size=27, width=px - 200)
    d.text((140, y + 10), "편집 지시", font=F("SemiBold", 28), fill=INK)
    bullets(d, 140, y + 58, rec.get("edit_sheet", [])[:4] + ["불가: " + x for x in rec.get("fails", [])][:2],
            size=23, width=px - 200, color=SUB)
    fr = (rec.get("frames") or [None])[0]
    ms = [m for m in rec.get("measured", []) if fr and abs(m.get("t", -1) - fr["t"]) < 0.05]
    if not rec["decision"].startswith("수정안") or not fr or not fr.get("after") or not ms:
        return
    x0 = min(m["bbox"][0] for m in ms); y0 = min(m["bbox"][1] for m in ms)
    x1 = max(m["bbox"][2] for m in ms); y1 = max(m["bbox"][3] for m in ms)
    b = Image.open(ROOT / fr["before"]).convert("RGB"); a = Image.open(ROOT / fr["after"]).convert("RGB")
    pad = int((y1 - y0) * 0.35) + 12
    zh = H - 190 - pan.height - 120                       # 확대에 쓸 높이
    zw = (W - 220 - 60) // 2
    # 글자가 원래 크기 이상으로 보이도록: 확대 칸 폭에 맞춰 고지의 앞부분만 자름
    cw = min(x1 - x0 + 2 * pad, int(zw * (y1 - y0 + 2 * pad) / max(zh, 1)) if zh > 0 else zw)
    cw = max(cw, int(zw * 0.5))
    box = (max(0, x0 - pad), max(0, y0 - pad), min(a.width, x0 - pad + cw), min(a.height, y1 + pad))
    zb, za = fit(b.crop(box), zw, zh), fit(a.crop(box), zw, zh)
    yz = 190 + pan.height + 70
    d.text((110, yz - 44), f"고지 부분 확대 · {fr['where']} {fr['t']:.1f}초 (왼쪽 원본 → 오른쪽 수정)", font=F("SemiBold", 26), fill=INK)
    im.paste(zb, (110, yz)); d.rectangle((109, yz - 1, 110 + zb.width, yz + zb.height), outline=(220, 223, 230), width=2)
    im.paste(za, (110 + zw + 60, yz)); d.rectangle((109 + zw + 60, yz - 1, 110 + zw + 60 + za.width, yz + za.height), outline=BLUE, width=3)


def rule_pages(pages):
    im, d = page(); header(d, "최종 규칙 변경 ① 깨진 수정안 차단 · 배치", len(pages) + 1)
    table(d, 110, 190, [
        ["규칙", "이전", "최종 (계기)"],
        ["비주얼 축소", "비율만 맞으면 사용", "좌우 가장자리에 사진·격자가 있으면 금지 (KB 격자 칸이 찢어짐)"],
        ["공간 만드는 위치", "새로 쓴 줄 위쪽 전체", "원본 고지 줄보다 위에서만 (원래 고지 줄이 눌려 겹침)"],
        ["늘릴 줄", "가장 평평한 줄", "로고·글자 등 요소 픽셀을 지나면 금지, 이어지는 테두리선만 허용 (로고가 늘어남)"],
        ["옆 요소를 지나는 늘림", "참고용으로 통과", "불합격"],
        ["글자 재배치 실패", "디자이너 검토", "같은 계열 글꼴로 다시 써서 한 번 더 시도"],
        ["여백 회수", "점수 낮은 곳부터", "모든 빈 구간을 같은 비율로 (여백 리듬 유지, 구간당 최대 70%)"],
        ["덧붙이는 고지", "가운데·좁은 폭으로 따로 놓임", "원래 문단의 단 폭·왼쪽 끝에 맞춤, 마지막 줄과 0.5줄 이상 간격"],
        ["원본 글자 추출", "단색 배경, 9px 이상", "그라데이션 배경도 분리, 8px 이상"],
    ], [380, 560, 1170], size=25)
    pages.append(im)
    im, d = page(); header(d, "최종 규칙 변경 ② 등급 · VLM · 기존 영상", len(pages) + 1)
    table(d, 110, 190, [
        ["규칙", "최종"],
        ["추천 순서", "통과안 중 등급 우선 (A → B 사유 적은 순 → 덜 건드린 순)"],
        ["A등급 기준", "비주얼 축소 90% 이상 · 여백 회수 후 빈 구간마다 원래의 50% 이상 · 사진 다듬기 높이의 4% 이하"],
        ["값 입력 필요", "05 추가 고지의 빈칸(【 】, 보수율·손실 추정액 등)은 디자인 등급과 분리해 표시"],
        ["VLM 핵심 문구", "헤드라인·혜택·가입 유도 문구(claims)를 문구 맞춤으로 OCR 블록에 연결 → 건드리지 않는 요소"],
        ["VLM 고지 문구", "우리 고지 문단과 80% 이상 같으면 OCR 대신 사용 (OCR 오탈자 보정)"],
        ["VLM 누락 의심", "VLM 고지 중 이미지에서 못 찾은 것 → 검토용 기록 (자동 수정 안 함)"],
        ["VLM 상품 유형", "기존 영상의 A5(노출 시간, 투자성만) 적용 여부"],
        ["기존 영상 1~100", "원본 mp4 없음 → 고지 화면 캡처 + CSV 노출 구간으로 화면 수정(844pt) + 타임라인 연장"],
    ], [380, 1730], size=25)
    bullets(d, 110, 1150, ["VLM 결과의 block_ids는 우리 OCR 번호와 맞지 않아(ocr_mode false) 문구로 연결함.",
                           "VLM 결과가 있는 범위: AD 이미지, 기존 영상 1~100. P001~P100·영상 101~180은 없음."],
            size=26, width=2100, color=SUB)
    pages.append(im)


def rule_page_review(pages):
    im, d = page(); header(d, "최종 규칙 변경 ③ 전수 검수 반영 · 글자색 순서", len(pages) + 1)
    table(d, 110, 190, [
        ["검수에서 찾은 문제", "최종 규칙"],
        ["줄바꿈에서 글자 찢어짐 (이|익금)", "OCR 띄어쓰기 위치를 글자 폭 비율로 예측해 그 자리의 실제 틈에서만 자름"],
        ["OCR로 다시 쓰며 문구 바뀜 (16.5%→165%)", "인식 신뢰도 0.97 미만이면 불합격 → 원문 입력 필요"],
        ["사진·둥근 모서리 위 줄무늬", "늘릴·지울 줄을 가로 구간별로 검사 (한쪽만 걸려도 제외)"],
        ["다듬기가 카드 모서리를 자름", "카드·박스 테두리를 만나면 다듬기 멈춤"],
        ["덧붙인 문구가 테두리 밖·로고 밑", "테두리 안쪽, 같은 크기 고지 줄 다음에만"],
        ["덧붙인 문구가 본문에 붙음 · 【 】 벌어짐", "반 줄 띄움 · [ ]로 바꾸고 공백 정리"],
    ], [700, 1410], size=25)
    table(d, 110, 760, [
        ["글자색 순서 (바뀌는 정도가 가장 작은 것)", "예"],
        ["① 글자색 명도만 — 색상·명암 관계 유지", "회색 글자를 조금 진하게"],
        ["② 광고에 쓰인 색 중 명암 관계가 같은 색", "브랜드 색으로"],
        ["③ 글자색 그대로, 띠 명도 또는 고지 뒤만 은은한 톤다운", "주황 위 흰 글자 → 흰 글자 유지, 고지 뒤만 살짝 진하게"],
        ["④ 마지막 수단: 명암 반전 (B 사유)", "흰 글자 → 어두운 글자"],
    ], [1110, 1000], size=25)
    pages.append(im)


def results_page(pages):
    im, d = page(); header(d, "결과 한눈에 (최종)", len(pages) + 1)
    rows = [["판형", "원본 유지", "수정안", "표현 검토", "디자이너 검토", "A", "B", "값 입력 필요"]]
    for k in PROFILES:
        recs = [load_json(p) for p in sorted((OUT / k / "json").glob("*.json"))]
        if not recs:
            continue
        c = collections.Counter("수정안" if r["decision"].startswith("수정안") else r["decision"] for r in recs)
        g = collections.Counter(r.get("grade") for r in recs)
        rows.append([k, c["원본 유지"], c["수정안"], c["표현 검토"], c["디자이너 검토"], g["A"], g["B"],
                     sum(bool(r.get("needs_input")) for r in recs)])
    y = table(d, 110, 190, rows, [200, 230, 200, 230, 280, 140, 140, 260], size=26)
    vr = [load_json(p) for p in sorted((VOUT / "json").glob("*.json"))]
    cr = [load_json(p) for p in sorted((CAPS / "json").glob("*.json"))]
    cnt = lambda rs: collections.Counter(r["decision"] for r in rs)
    d.text((110, y + 50), "영상 101~180 (원본 mp4)", font=F("SemiBold", 30), fill=INK)
    t = table(d, 110, y + 100, [["결정", "수"]] + [[k, v] for k, v in cnt(vr).most_common()], [430, 150], size=25)
    d.text((900, y + 50), "기존 영상 1~100 (캡처 + CSV · VLM)", font=F("SemiBold", 30), fill=INK)
    table(d, 900, y + 100, [["결정", "수"]] + [[k, v] for k, v in cnt(cr).most_common()], [500, 150], size=25)
    bullets(d, 1700, y + 100, ["수정안 = 규격 그대로 자동 완성본", "A = 그대로 써도 됨", "B = 확인할 사유 표시",
                               "디자이너 검토 = 깨지지 않게 고칠 자리 없음 (디자이너 브리프 제공)",
                               f"모바일 고지 카드(캐러셀, 초안): {sum(1 for p in (OUT / 'mobile' / 'json').glob('*.json') if (load_json(p).get('mobile_card') or {}).get('made'))}건"],
            size=24, width=650, color=SUB)
    pages.append(im)


def caps_case(im, d, rec):
    """기존 영상 캡처: 왼쪽 설명 · 오른쪽 화면 전/후 · 아래 타임라인 전/후."""
    m = rec.get("video_meta") or {}
    tl = rec.get("timeline") or {}
    D = m.get("duration") or 1
    lines = [f"{m.get('brand')} · {D:.0f}초 · 상품 유형 {m.get('product') or '모름'}" + (" (VLM)" if m.get("product_source") else ""),
             f"고지 노출 {tl.get('exposure_s', [0, 0])[0]:.1f}초 → {tl.get('exposure_s', [0, 0])[1]:.1f}초 (영상의 1/3 = {D / 3:.1f}초)"]
    for c in rec.get("checks_before", []):
        if c["ok"] is False:
            after = {x["id"]: x for x in rec.get("checks_after") or []}
            lines.append(f"화면 {c['id']} {c['name']}: {fmtv(c)} → {fmtv(after[c['id']]) if c['id'] in after else '-'}")
    lines += tl.get("notes", [])
    lines.append(f"화면: {rec.get('decision_screen')}" + (f" · 등급 {rec['grade']}" if rec.get("grade") else ""))
    y = bullets(d, 110, 200, lines, size=26, width=880)
    o = Image.open(ROOT / "data/raw/video_caps" / f"{rec['ad_id']}.jpg").convert("RGB")
    fx = CAPS / "fixed" / f"{rec['ad_id']}.png"
    tiles = [("캡처 원본", o)] + ([("수정 화면", Image.open(fx).convert("RGB"))] if rec.get("recommended") and fx.exists() else [])
    tw = (W - 1100 - 40 * (len(tiles) - 1)) // len(tiles)
    x = 1040
    for name, t in tiles:
        t = fit(t, tw, 620)
        d.text((x, 190), name, font=F("SemiBold", 26), fill=INK)
        im.paste(t, (x, 236)); x += tw + 40
    # 타임라인
    y0 = max(y + 40, 940)
    for i, (lab, segs, col) in enumerate([("원래", tl.get("before", []), (190, 60, 60)), ("수정", tl.get("after", []), BLUE)]):
        yy = y0 + i * 110
        d.text((110, yy + 10), lab, font=F("SemiBold", 28), fill=INK)
        x0, x1 = 260, W - 160
        d.rectangle((x0, yy, x1, yy + 60), fill=(236, 239, 244))
        for sgm in segs:
            a, b = x0 + (x1 - x0) * sgm["t_start"] / D, x0 + (x1 - x0) * sgm["t_end"] / D
            d.rectangle((a, yy, max(a + 3, b), yy + 60), fill=col if sgm["kind"] == "original" else ORANGE)
        if i == 1:      # 수정 줄: 원래 고지였던 부분은 파랑, 늘린 부분만 주황
            for sgm in tl.get("before", []):
                a, b = x0 + (x1 - x0) * sgm["t_start"] / D, x0 + (x1 - x0) * sgm["t_end"] / D
                d.rectangle((a, yy, max(a + 3, b), yy + 60), fill=BLUE)
    d.text((260, y0 + 230), f"0초 ~ {D:.0f}초 · 빨강·파랑 원래 고지 구간 · 주황 늘린 구간 (같은 고지 화면을 이어서 표시)",
           font=F("Regular", 24), fill=SUB)


def pick_caps(n=8):
    recs = [load_json(p) for p in sorted((CAPS / "json").glob("*.json"))]
    got = [r for r in recs if r.get("recommended")][:3]
    got += [r for r in recs if r["decision"] == "수정안 (타임라인)"][:3]
    got += [r for r in recs if r["decision"] in ("디자이너 검토",)][:1] + [r for r in recs if r["decision"] == "원본 유지"][:1]
    return got[:n]


def main():
    pages = []
    im, d = page()
    d.rectangle((0, 0, W, H), fill=(245, 248, 255)); d.rectangle((0, 0, 30, H), fill=BLUE)
    d.text((200, 540), "06 수정안 최종 자료", font=F("Bold", 96), fill=INK)
    d.text((200, 680), "최종 규칙 · 결과 · 이미지 20 · 영상 20 · 기존 영상 8", font=F("Medium", 46), fill=BLUE)
    d.text((200, 780), "규격(px)·영상 길이는 그대로, 위험고지만 고친 자동 완성본. 깨지는 경우는 디자이너 검토로.", font=F("Regular", 34), fill=SUB)
    d.text((200, 840), "이미지 사례는 A4 인쇄 판형 기준. VLM(예서 님) 결과 반영.", font=F("Regular", 34), fill=SUB)
    pages.append(im)
    rule_pages(pages)
    rule_page_review(pages)
    results_page(pages)
    methods_image(pages)
    methods_video(pages)
    imgs = pick_images()
    vids = pick_videos()
    overview(pages, imgs, vids)
    for i, r in enumerate(imgs, 1):
        im, d = page()
        header(d, f"이미지 {i:02d} · {r['ad_id']} · {r['decision']}" + (f" · {r['grade']}" if r.get("grade") else ""), len(pages) + 1)
        case_page(im, d, OUT / PROFILE / r["ad_id"], COLOR.get(r["decision"], BLUE), image_lines(r, "A4 인쇄"))
        pages.append(im)
    for i, (rec, what) in enumerate(vids, 1):
        ad_id = rec["ad_id"]
        im, d = page()
        header(d, f"영상 {i:02d} · {ad_id} · {rec['decision']}", len(pages) + 1)
        if rec["decision"] in ("원본 유지", "고지 없음", "표현 검토") or not (VOUT / "viz" / f"{ad_id}.jpg").exists():
            video_basic_page(im, d, ad_id, what)
        else:
            after = {c["id"]: c for c in rec.get("checks_after") or []}
            lines = [f"{c['id']} {c['name']}: {fmtv(c)} → {fmtv(after[c['id']]) if c['id'] in after else '-'}"
                     for c in rec["checks_before"] if c["ok"] is False] or ["기준 미달 항목 없음"]
            if rec.get("grade"):
                lines.append(f"등급 {rec['grade']}" + (": " + " / ".join(rec.get("grade_reasons") or [])[:60] if rec.get("grade_reasons") else ""))
            video_case(im, d, rec, COLOR.get(rec["decision"], BLUE), lines)
        pages.append(im)
    for i, rec in enumerate(pick_caps(), 1):
        im, d = page()
        header(d, f"기존 영상 {i:02d} · {rec['ad_id']} · {rec['decision']}", len(pages) + 1)
        caps_case(im, d, rec)
        pages.append(im)
    old = HERE / "06_수정안_사례집.pdf"
    if old.exists():
        old.unlink()
    dst = HERE / "06_수정안_최종자료.pdf"
    pages[0].save(dst, save_all=True, append_images=pages[1:], resolution=200)
    print(dst, len(pages), "pages")


if __name__ == "__main__":
    main()
