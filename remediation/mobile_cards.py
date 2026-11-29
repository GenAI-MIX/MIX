"""모바일 피드 전용 (M2): 캐러셀 '고지 카드' — 광고와 같은 규격의 카드에 위험고지 전문을 모바일 기준 크기로.

본 이미지는 그대로 두고(규격 유지), 같은 px 크기의 고지 카드를 캐러셀 다음 장으로 붙이는 방식.
- 글자: 원본 고지 글자 픽셀을 그대로 옮겨 모바일 기준(390pt 폭에서 5.9pt) 이상으로 키워 다시 흘림 → 문구·숫자·강조색이 바뀌지 않음
- 배경·글자색: 원본 고지 영역의 배경색·글자색 (명암비 3.0 미만이면 원본 결 우선 순서로 조정)
- 제목: 원본 고지와 가장 비슷한 글꼴의 굵은 체
- 05가 요구한 추가 고지는 같은 글꼴로 이어 씀 (【 】는 [ ]로)
- 한 장에 다 안 들어가면 여러 장 (1/2, 2/2)
- 원본 글자를 옮길 수 없는 광고(배경이 얼룩져 글자를 분리 못 함)는 만들지 않음 → 원문 입력 필요

실행: ../.venv/bin/python mobile_cards.py [--ids AD34,P001]   (모바일 결과가 디자이너 검토인 광고 대상)
결과: data/processed/remediation/mobile/cards/{ad_id}_{n}.png, mobile/json/{ad_id}.json 의 "mobile_card"
"""
import argparse
import json
import re
from pathlib import Path

import numpy as np
import yaml
from PIL import Image, ImageDraw

from remedy.color import contrast, contrast_plan, palette
from remedy.measure import analyze_block
from remedy.situation import graphic_boxes
from remedy.render import Fonts, extract_words, lines_of, paste_word, scale_word, split_word, wrap
from remediate import find_metric_cfg

CODE_DIR = Path(__file__).resolve().parent


_CORPUS = {}


def build_corpus(files):
    """모든 광고의 OCR 고지문 어절 빈도 (줄 끝 단어 잇기 판단용)."""
    import collections
    c = collections.Counter()
    for f in files:
        try:
            ad = json.loads(Path(f).read_text(encoding="utf-8"))
        except Exception:
            continue
        for b in ad.get("ocr_blocks", []):
            c.update(re.findall(r"\S+", b.get("text") or ""))
    return c


def make_cards(ad, orig, fonts, cfg, mcfg, adds):
    W, H = orig.size
    img = np.asarray(orig).copy()
    blocks = [b for b in ad["ocr_blocks"] if b.get("type") == "risk_notice"]
    if not blocks:
        return None, "위험고지 블록 없음"
    # 고지 사이에 끼어 있는 로고·도장·다른 글자는 먼저 배경색으로 지움 (카드에 조각이 따라 들어가지 않게)
    rid = {b["id"] for b in blocks}
    ry0 = min(b["bbox"][1] for b in blocks) - 4
    ry1 = max(b["bbox"][3] for b in blocks) + 4
    others = [b["bbox"] for b in ad["ocr_blocks"] if b["id"] not in rid and b["bbox"][3] > ry0 and b["bbox"][1] < ry1]
    others += graphic_boxes(img, ad, [0, ry0, W, ry1], rid)
    for x0, y0, x1, y1 in others:
        x0, y0, x1, y1 = max(0, int(x0) - 2), max(0, int(y0) - 2), min(W, int(x1) + 2), min(H, int(y1) + 2)
        if x1 <= x0 or y1 <= y0:
            continue
        ring = np.concatenate([img[max(0, y0 - 3):y0, x0:x1].reshape(-1, 3), img[y1:y1 + 3, x0:x1].reshape(-1, 3)])
        if len(ring):
            img[y0:y1, x0:x1] = np.median(ring, axis=0).astype(np.uint8)
    # 블록마다 따로 꺼냄 (같은 줄로 묶으면 그 사이의 도장·로고까지 잘려 들어감). 읽는 순서: 줄(위→아래) · 왼→오
    h0 = float(np.median([b["h_px"] for b in blocks if b.get("h_px")] or [12]))
    order = sorted(blocks, key=lambda b: (round(((b["bbox"][1] + b["bbox"][3]) / 2) / max(h0, 1)), b["bbox"][0]))
    words, bfg, used = [], [], []
    prev = None
    for b in order:
        bb = list(b["bbox"])
        # 같은 줄에서 앞 블록과 가로로 겹치면 겹친 부분을 잘라냄 (겹친 글자가 두 번·조각으로 들어가지 않게)
        if prev and abs((prev[1] + prev[3]) / 2 - (bb[1] + bb[3]) / 2) < 0.5 * h0 and bb[0] < prev[2]:
            bb[0] = prev[2] + 1
        prev = bb
        if bb[2] - bb[0] < 4:
            continue
        ws = extract_words(img, bb, b.get("h_px") or h0, b.get("text"))
        if ws is None:
            return None, "고지 글자 뒤 배경이 고르지 않아 원본 글자를 옮길 수 없음 (원문 입력 필요)"
        words.append(ws)
        used.append(b)
        pb = analyze_block(img, b["bbox"], mcfg)
        bfg.append(pb["fg_rgb"])
    # 원본 줄 끝에서 끊긴 단어 잇기 (말뭉치 기준): 앞 블록 마지막 어절 + 다음 블록 첫 어절을 붙인 말이
    # 전체 광고 고지문에서 따로 쓰인 것보다 자주 나오면 한 단어 ('바|랍니다' → 붙임, '홈페이지|등을' → 띄움)
    for k in range(1, len(used)):
        ta = (used[k - 1].get("text") or "").split()
        tb = (used[k].get("text") or "").split()
        if not ta or not tb or not words[k]:
            continue
        a_, b_ = ta[-1], tb[0]
        joined = _CORPUS.get(a_ + b_, 0)
        if joined >= 2 and joined > _CORPUS.get(a_, 0) and joined > _CORPUS.get(b_, 0):
            words[k][0]["join"] = True
    # 글자가 아닌 조각 빼기: 본문보다 확연히 큰 조각(로고·도장), 블록 양 끝의 얇은 부스러기(옆 글자 잘림)
    hs = [int((w["a"].max(axis=1) > 0.3).sum()) for ws in words for w in ws]
    hmed = float(np.median(hs)) if hs else h0
    col_ = lambda w: np.median(w["c"][w["a"] > 0.7], axis=0) if (w["a"] > 0.7).any() else None
    cs = [c for ws in words for w in ws if (c := col_(w)) is not None]
    cmed = np.median(cs, axis=0) if cs else None
    clean = []
    for ws in words:
        keep = []
        for k, w in enumerate(ws):
            hh = int((w["a"].max(axis=1) > 0.3).sum())
            c_ = col_(w)
            off = c_ is not None and cmed is not None and float(np.abs(c_ - cmed).sum()) > 90
            thin = w["a"].shape[1] < 0.55 * hmed and (k == 0 or k == len(ws) - 1)
            # 로고·도장: 본문보다 크거나(1.45배), 조금 크면서 색이 다름 / 블록 끝 얇은 부스러기(옆 블록 글자 잘림)
            if hh > 1.45 * hmed or (hh > 1.15 * hmed and off) or thin:
                continue
            keep.append(w)
        clean.append(keep)
    words = clean
    big = max(blocks, key=lambda b: len(b["text"]))
    probe = analyze_block(img, big["bbox"], mcfg)
    fg = probe["fg_rgb"] or [40, 40, 40]
    bg = probe["bg_rgb"] or [255, 255, 255]
    th = cfg["thresholds"]
    prof = cfg["profiles"]["mobile"]
    # 모바일 기준 잉크 높이(px) = 기준 pt × 광고 폭 / 표시 폭 × 여유
    target_h = prof["min"] * W / prof["width"] * cfg["ladder"]["margin"]
    s = max(1.0, target_h / h0)
    if s > 3.2:
        return None, f"원본 고지가 너무 작아 {s:.1f}배로 키우면 글자가 뭉개짐 (원문 입력 필요)"
    fg0 = list(fg)
    if contrast(fg, bg) < th["contrast"]:
        plan = contrast_plan(fg, bg, th["contrast"] * cfg["ladder"]["contrast_margin"], palette(orig))
        if plan["kind"] in ("band", "tone"):
            bg = [int(v) for v in plan["bg"]]
        else:
            fg = [int(v) for v in plan["ink"]]
    shift = np.array(fg, float) - np.array(fg0, float)      # 대비를 고칠 때만 (강조색·파란 심사필 줄은 그대로)
    margin = int(0.08 * W)
    maxw = W - 2 * margin
    # 카드가 휑하지 않게: 기준 크기 이상에서, 한 장에 들어가는 가장 큰 크기(기준의 1.6배·원본의 3배까지)
    est_chars = sum(sum(w["a"].shape[1] for w in ws) for ws in words) / max(h0, 1)    # 글자 높이 단위 총 길이
    avail_h = H * 0.78
    best_s = s
    for f in np.arange(1.6, 1.0, -0.05):
        s_try = min(s * f, 3.0)
        th_ = h0 * s_try
        n_rows = est_chars * th_ / maxw * 1.08 + len(adds) * 2
        if n_rows * 1.6 * th_ + 3 * th_ <= avail_h:
            best_s = s_try
            break
    s = best_s
    target_h = h0 * s
    sw = [[scale_word(w, s) for w in ws] for ws in words]
    # 원래 다른 배경(예: 어두운 상단) 위에 있던 블록은 카드 배경에서 안 읽힘 → 본문 글자색으로 맞춤
    for ws, f_ in zip(sw, bfg):
        if f_ and contrast(f_, bg) < th["contrast"]:
            d_ = np.array(fg, float) - np.array(f_, float) - shift
            for w in ws:
                w["c"] = np.clip(w["c"] + d_, 0, 255)
    flat = []
    for ws in sw:
        for w in ws:
            parts = split_word(w, maxw)
            if parts is None:
                return None, "고지 글자 조각을 카드 폭에 맞게 나눌 수 없음"
            flat += parts
    space = 0.3 * target_h
    rows, cur, cw = [], [], 0.0
    for w in flat:
        ww = w["a"].shape[1]
        gap = 0 if (not cur or w.get("join")) else space
        if cur and cw + gap + ww > maxw:
            rows.append(cur); cur, cw = [], 0.0; gap = 0
        cur.append(w); cw += gap + ww
    if cur:
        rows.append(cur)
    glyph = max(int((w["a"].max(axis=1) > 0.3).sum()) for w in flat)
    pitch = max(1.55 * target_h, 1.15 * glyph)
    weight = fonts.closest_weight(img, big)
    try:
        tfont = fonts.font_for(weight.split("|")[0] + "|Bold", 1.5 * target_h)
    except Exception:
        tfont = fonts.font_for(weight, 1.5 * target_h)
    afont = fonts.font_for(weight, target_h)
    extra = [t for a in adds for t in wrap(re.sub(r"\s+", " ", a.replace("【", "[").replace("】", "]")), afont, maxw)]
    title = "투자 유의사항"
    top0 = int(0.03 * H) + int(0.11 * H) + int(1.6 * target_h)     # 썸네일 아래에서 시작
    avail = H - top0 - int(0.07 * H) - 2.6 * target_h
    per = max(1, int(avail // pitch))
    all_rows = [("px", r) for r in rows] + [("txt", t) for t in extra]
    pages = [all_rows[i:i + per] for i in range(0, len(all_rows), per)]
    out = []
    for n, pg in enumerate(pages, 1):
        card = Image.new("RGB", (W, H), tuple(bg))
        # 원래 광고 썸네일을 오른쪽 위에 (캐러셀에서 어느 광고의 고지인지 바로 보이게)
        th_h = int(0.11 * H)
        thumb = orig.copy(); thumb.thumbnail((int(0.3 * W), th_h))
        tx, ty = W - margin - thumb.width, int(0.03 * H)
        card.paste(thumb, (tx, ty))
        ImageDraw.Draw(card).rectangle((tx - 1, ty - 1, tx + thumb.width, ty + thumb.height), outline=tuple(fg), width=1)
        d = ImageDraw.Draw(card)
        d.text((margin, top0 - 1.2 * target_h), title + (f"  {n}/{len(pages)}" if len(pages) > 1 else ""),
               font=tfont, fill=tuple(fg))
        y = top0 + 1.6 * target_h
        d.line((margin, y - 0.6 * target_h, W - margin, y - 0.6 * target_h), fill=tuple(fg), width=max(1, int(target_h / 8)))
        arr = np.asarray(card).astype(float)
        texts = []
        for kind, r in pg:
            if kind == "px":
                x = margin
                for k, w in enumerate(r):
                    if k and not w.get("join"):
                        x += space
                    paste_word(arr, w, x, y, shift)
                    x += w["a"].shape[1]
            else:
                texts.append((margin, y, r))
            y += pitch
        card = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(card)
        asc = afont.getbbox("가")[1]
        for x, yy, t in texts:
            d.text((x, yy - asc), t, font=afont, fill=tuple(fg))
        out.append(card)
    return {"cards": out, "scale": round(s, 2), "lines": len(all_rows), "fg": fg, "bg": bg,
            "contrast": round(contrast(fg, bg), 2), "font": fonts.name(weight)}, None


def main():
    ap = argparse.ArgumentParser(description="모바일 피드 고지 카드 (캐러셀)")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--ids")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(CODE_DIR / args.config, encoding="utf-8"))
    root = (CODE_DIR / cfg["paths"]["repo_root"]).resolve()
    mcfg = find_metric_cfg(yaml.safe_load(open(root / cfg["paths"]["prep_config"], encoding="utf-8")))
    fonts = Fonts(cfg["fonts"])
    _CORPUS.update(build_corpus(sorted((root / cfg["paths"]["ad_json"]).glob("*.json"))))
    mdir = root / cfg["paths"]["out"] / "mobile"
    (mdir / "cards").mkdir(parents=True, exist_ok=True)
    want = set(args.ids.split(",")) if args.ids else None
    n_ok = n_no = 0
    for p in sorted((mdir / "json").glob("*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        if (want and rec["ad_id"] not in want) or (not want and rec["decision"] != "디자이너 검토"):
            continue
        ad = json.loads((root / cfg["paths"]["ad_json"] / p.name).read_text(encoding="utf-8"))
        orig = Image.open(root / ad["image"]).convert("RGB")
        res, why = make_cards(ad, orig, fonts, cfg, mcfg, [a["text"] for a in rec.get("content_add", [])])
        if res is None:
            rec["mobile_card"] = {"made": False, "why": why}
            n_no += 1
        else:
            files = []
            for k, c in enumerate(res.pop("cards"), 1):
                f = mdir / "cards" / f"{rec['ad_id']}_{k}.png"
                c.save(f)
                files.append(str(f.relative_to(root)))
            rec["mobile_card"] = {"made": True, "status": "초안 — 디자이너 확인 후 사용 (로고·줄 끝 단어 이음 확인)",
                                  "method": "M2 캐러셀 고지 카드 (같은 규격, 원본 고지 글자 그대로 모바일 기준 크기)",
                                  "files": files, **res}
            n_ok += 1
        p.write_text(json.dumps(rec, ensure_ascii=False, indent=2, default=int), encoding="utf-8")
        print(rec["ad_id"], "카드" if res else "불가", (res or {}).get("lines", ""), why or "")
    print(f"고지 카드 {n_ok}건 · 불가 {n_no}건")


if __name__ == "__main__":
    main()
