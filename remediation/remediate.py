"""06 수정안 생성 실행 진입점.

  python remediate.py --ids P021,AD42     # 지정 광고
  python remediate.py --all               # 전체 (data/processed/image/json/*.json)
"""
import argparse
import csv
import json
import re
from pathlib import Path

import numpy as np
import yaml
from PIL import Image

from remedy.color import contrast, contrast_plan, delta_e, fit_ink, palette
from remedy.content import load_judge, load_suggest, plan
from remedy.diagnose import diagnose, host_target
from remedy.measure import analyze_block
from remedy.render import Fonts, new_band, protected_rows, recolor, redistribute, retypeset, row_diff, scale_visual, tone_down
from remedy.situation import classify, emphasis_colors, graphic_boxes, label as sit_label
from remedy.verify import remeasure
from remedy import vlm
from remedy.viz import panel, panel_candidates

CODE_DIR = Path(__file__).resolve().parent


def find_metric_cfg(d):
    if isinstance(d, dict):
        if "fg_extreme_quantile" in d:
            return d
        for v in d.values():
            r = find_metric_cfg(v)
            if r:
                return r
    return None


def fix_ad(ad, root, cfg, fonts, mcfg, out, phrases, judge_dir):
    th, ladder = cfg["thresholds"], cfg["ladder"]
    orig = Image.open(root / ad["image"]).convert("RGB")
    dg = diagnose(ad, th, ladder)
    ad["_checks"] = dg["checks"]
    ad["_profile"] = th.get("profile_label", "")
    situation = classify(ad, np.asarray(orig))
    pal_ = palette(orig)                # 광고에 실제로 쓰인 색 (글자색 후보)
    ad["_situation"] = sit_label(situation)
    # 고지 글꼴은 광고당 하나: 가장 긴 위험고지 줄로 원본과 가장 비슷한 글꼴·굵기를 고름
    risk_blocks = [b for b in ad["ocr_blocks"] if b["type"] == "risk_notice" and len(b["text"].replace(" ", "")) >= 8]
    font_key = fonts.closest_weight(np.asarray(orig), max(risk_blocks, key=lambda b: len(b["text"]))) if risk_blocks else None
    rec_font = fonts.name(font_key) if font_key else None
    for t in dg.get("targets", []):
        t["situation"] = situation
        t["font_key"] = font_key
    # 원문 문구 입력: inputs/notice_text/{ad_id}.txt (빈 줄로 문단 구분, 위에서부터 고지 문단 순서)
    ov = CODE_DIR / "inputs" / "notice_text" / f"{ad['ad_id']}.txt"
    vres = vlm.load(CODE_DIR / cfg["paths"]["vlm_dir"], ad["ad_id"]) if cfg["paths"].get("vlm_dir") else None
    blocks0 = {b["id"]: b for b in ad["ocr_blocks"]}
    tg = sorted([t for t in dg.get("targets", []) if t["action"] == "retypeset"], key=lambda t: t["bbox"][1])
    vlm_text_used = []
    if ov.exists():
        paras_ = [p_.strip() for p_ in ov.read_text(encoding="utf-8").split("\n\n") if p_.strip()]
        if len(paras_) == len(tg):
            for t, p_ in zip(tg, paras_):
                t["text_override"] = p_
        elif tg:
            max(tg, key=lambda t: len(t["blocks"]))["text_override"] = "\n\n".join(paras_)
    elif vres:
        # VLM이 읽은 고지 문구 중 이 문단과 거의 같은 것 → 원본 글자 재배치가 안 될 때 OCR 대신 (OCR 오탈자 보정)
        for t in tg:
            vt, sc = vlm.disclosure_text_for(vres, [blocks0[i] for i in t["blocks"] if i in blocks0])
            if vt:
                t["text_fallback"] = vt
                vlm_text_used.append({"paragraph": t.get("paragraph"), "match": sc})
    blocks = {b["id"]: b for b in ad["ocr_blocks"]}
    judge = load_judge(judge_dir, ad["ad_id"], cfg["paths"].get("judge_model")) if judge_dir else None
    sug = load_suggest(CODE_DIR / cfg["paths"]["suggest_dir"], ad["ad_id"]) if judge and cfg["paths"].get("suggest_dir") else None
    cp = plan(ad, judge, phrases, sug)                  # ① 내용: 추가할 문구·표시할 표현 (+ 05 추천 멘트)
    rec = {"ad_id": ad["ad_id"], "situation": ad["_situation"], "font": rec_font, "decision": dg["decision"], "checks_before": dg["checks"], "note": dg.get("note"),
           "judge_model": cp["model"], "content_add": cp["add"], "content_flag": cp["flag"]}
    viz = out / "viz" / f"{ad['ad_id']}.jpg"
    flag_boxes = [b for f in cp["flag"] for b in f["boxes"]]
    content_notes = content_lines(cp)
    texts = [a["text"] for a in cp["add"]]
    ad["_placeholder"] = any("【" in t for t in texts)
    host = host_target(ad, dg) if texts else None
    for t in dg.get("targets", []):
        t.setdefault("situation", situation)
        t.setdefault("font_key", font_key)
    if not dg["targets"] and not (texts and dg["decision"] == "고지 없음"):
        decision = dg["decision"] if not cp["flag"] else "표현 검토"
        rec["decision"] = decision
        panel(viz, fonts.paths[0], ad, decision, orig, flag_boxes=flag_boxes,
              notes=[dg["note"]] + content_notes)
        return rec

    before_boxes = [blocks[i]["bbox"] for t in dg["targets"] for i in t["blocks"]]
    # 글자 말고도 건드리면 안 되는 요소(QR·혜택 박스·아이콘): 고지 주변에서 찾아 장애물·보호 줄로 씀
    Hh, Ww = orig.height, orig.width
    fix_ids = {i for t in dg["targets"] for i in t["blocks"]}
    ys_ = [blocks[i]["bbox"][1] for i in fix_ids] or [int(0.8 * Hh)]
    ye_ = [blocks[i]["bbox"][3] for i in fix_ids] or [Hh]
    gfx = graphic_boxes(np.asarray(orig), ad, [0, max(0, min(ys_) - int(0.18 * Hh)), Ww, min(Hh, max(ye_) + int(0.06 * Hh))], fix_ids)
    # VLM 결과가 있으면 얼굴·제품·로고 같은 핵심 요소도 보호 (공간 확보·배치·최종 검사)
    # VLM이 헤드라인·혜택·가입 유도로 본 문구 → 핵심 요소로 보호 (늘릴 줄·배치·최종 검사에서 건드리지 않음)
    claim_ids = vlm.claims_blocks(vres, ad["ocr_blocks"]) - fix_ids
    gfx += [blocks[i]["bbox"] for i in claim_ids]
    rec["vlm"] = dict(vlm.summary(vres), protected_claim_blocks=sorted(claim_ids), notice_text_from_vlm=vlm_text_used,
                      unmatched_risk=vlm.unmatched_risk(vres, [blocks[i] for i in fix_ids] +
                                                        [b for b in ad["ocr_blocks"] if b.get("type") == "risk_notice"]))

    def build(mode):
        """모든 고칠 문단을 아래에서 위로 처리. mode: tight(A) / keep(B·C, 일단 늘린 뒤 규격 복원)."""
        img = np.asarray(orig).copy()
        changed, drawn, steps, seams = {}, [], [], []
        for t in sorted(dg["targets"], key=lambda t: -t["bbox"][1]):
            bs = [blocks[i] for i in t["blocks"]]
            if t["action"] == "recolor":
                lows = [(b, analyze_block(img, b["bbox"], mcfg)) for b in bs if b["id"] in t["low_contrast_blocks"]]
                lows = [(b, r) for b, r in lows if r["fg_rgb"]]
                if not lows:
                    continue
                # 문단 단위로 한 가지 처리 (줄마다 따로 하면 줄무늬가 생김). 원본 결 우선:
                # 명암 관계 유지 글자색 → 광고 색 → 글자색 그대로 두고 고지 문단 뒤만 톤다운 → 반전
                fg_p = [int(v) for v in np.median([r["fg_rgb"] for _, r in lows], axis=0)]
                bg_p = [int(v) for v in np.median([r["bg_rgb"] for _, r in lows], axis=0)]
                ub = [min(b["bbox"][0] for b, _ in lows), min(b["bbox"][1] for b, _ in lows),
                      max(b["bbox"][2] for b, _ in lows), max(b["bbox"][3] for b, _ in lows)]
                lh = float(np.median([b["bbox"][3] - b["bbox"][1] for b, _ in lows]))
                snap = img.copy()
                mult = ladder["contrast_margin"]
                for _ in range(5):          # 재측정과 같은 식으로 확인하며 한 단계씩
                    img[:] = snap
                    pl = contrast_plan(fg_p, bg_p, th["contrast"] * mult, pal_, band=False, photo=sit_bg == "photo")
                    if pl["kind"] == "tone":
                        fimg = img.astype(float)
                        tone_down(fimg, ub, fg_p, bg_p, pl["bg"], max(8, int(2.0 * lh)))
                        img[:] = np.clip(fimg, 0, 255).astype(np.uint8)
                    else:
                        for b, r in lows:
                            recolor(img, b["bbox"], r["fg_rgb"], r["bg_rgb"], pl["ink"])
                    rs = [analyze_block(img, b["bbox"], mcfg)["contrast_ratio"] for b, _ in lows]
                    if all(v is None or v >= th["contrast"] * 1.04 for v in rs):
                        break
                    mult += 0.3
                for b, r in lows:
                    changed[b["id"]] = "recolor"
                    drawn.append((b["bbox"], "recolor"))
                    steps.append({"paragraph": t["paragraph"], "level": "L1", "block": b["id"],
                                  "fg_before": r["fg_rgb"], "fg_after": pl["ink"], "contrast_treatment": pl["label"],
                                  "ink_delta_e": round(delta_e(r["fg_rgb"], pl["ink"]), 1)})
            else:
                obstacles = [b["bbox"] for b in ad["ocr_blocks"] if b["id"] not in t["blocks"] and b["id"] not in changed]
                obstacles += [g_ for g_ in gfx if not (g_[0] >= t["bbox"][0] - 4 and g_[2] <= t["bbox"][2] + 4
                                                      and g_[1] >= t["bbox"][1] - 4 and g_[3] <= t["bbox"][3] + 4)]
                obstacles += [b for b, _ in drawn]
                extra = texts if host is t else ()
                img, lines, info, (grow, seam) = retypeset(img, t, bs, obstacles, fonts, th, ladder, mcfg, extra, mode)
                if grow:
                    drawn = [([b[0], b[1] + grow * (b[1] > seam), b[2], b[3] + grow * (b[1] > seam)], k) for b, k in drawn]
                    seams.append((seam, grow))
                for b in bs:
                    changed[b["id"]] = "retypeset"
                drawn += [(b, "added" if new else "retypeset") for b, new in zip(lines, info.pop("added_flags"))]
                steps.append({"paragraph": t["paragraph"], **info})
        if texts and host is None:          # 고지 문단이 없음 → 맨 아래에 띠
            hp = (dg.get("need_h_px") or th["image_pt"] * ad["size"][0] / th["display_width_pt"] * ladder["margin"])
            margin = int(min([b["bbox"][0] for b in ad["ocr_blocks"]] or [ad["size"][0] * 0.05]))
            H = img.shape[0]
            img, lines, info = new_band(img, texts, fonts, th, ladder, hp, max(margin, 8))
            drawn += [(b, "added") for b in lines]
            seams.append((H - 1, info["grow_px"]))
            steps.append({"paragraph": None, **info})
        return img, drawn, steps, changed, seams

    def gfx_hits(drawn, seams):
        """새로 쓴 글자가 요소(QR·박스·아이콘)나 다른 글자와 겹치는지 (줄 삽입 후 좌표에서)."""
        hits = 0
        others = [b_["bbox"] for b_ in ad["ocr_blocks"] if b_["id"] not in fix_ids and b_["type"] != "risk_notice"]
        for g_ in gfx + others:
            gy0, gy1 = map_y(g_[1], seams), map_y(g_[3], seams)
            sh_ = 0.2 * (gy1 - gy0)          # OCR 상자는 글자보다 조금 큼 → 실제 글자 범위로 좁혀서 비교
            gy0, gy1 = gy0 + sh_, gy1 - sh_
            for d_, k_ in drawn:
                if k_ == "recolor":
                    continue
                ix = min(d_[2], g_[2]) - max(d_[0], g_[0])
                iy = min(d_[3], gy1) - max(d_[1], gy0)
                if ix > 4 and iy > 4 and ix * iy > 0.15 * (d_[2] - d_[0]) * (d_[3] - d_[1]):
                    hits += 1
                    break
        return hits

    def map_y(y, seams):            # 원본 y → 줄 삽입 후 y
        for sy, g in seams:
            y = y + g * (y > sy)
        return y

    sit_bg = situation.get("background")
    band_rgb = None
    if fix_ids:
        bb_ = [blocks[i]["bbox"] for i in fix_ids]
        rx0, ry0, rx1, ry1 = min(b[0] for b in bb_), min(b[1] for b in bb_), max(b[2] for b in bb_), max(b[3] for b in bb_)
        reg_ = np.asarray(orig)[ry0:ry1, rx0:rx1].reshape(-1, 3).astype(float)
        band_rgb = np.median(reg_, axis=0) if len(reg_) else None

    def visual_gate(img, drawn):
        """완성본 최종 검사: ① 새 글자 상자에 다른 요소가 닿는지(완성 이미지에서 다시 찾아 봄) ② 새 글자가 원래 고지 배경 밖으로 넘쳤는지."""
        reasons = []
        boxes = [b_ for b_, k_ in drawn if k_ != "recolor"]
        if not boxes:
            return reasons
        Hc = img.shape[0]
        ux0, uy0 = min(b_[0] for b_ in boxes), min(b_[1] for b_ in boxes)
        ux1, uy1 = max(b_[2] for b_ in boxes), max(b_[3] for b_ in boxes)
        fake = {"ocr_blocks": [{"id": -i - 1, "bbox": b_} for i, b_ in enumerate(boxes)]}
        pad_ = int(0.03 * Hc)
        gb = graphic_boxes(img, fake, [0, max(0, uy0 - pad_), img.shape[1], min(Hc, uy1 + pad_)],
                           {-i - 1 for i in range(len(boxes))})
        touch = 0
        for g_ in gb:
            gh_ = 0.15 * (g_[3] - g_[1])
            g_ = [g_[0], g_[1] + gh_, g_[2], g_[3] - gh_]
            for b_ in boxes:
                ix_ = min(g_[2], b_[2] - 2) - max(g_[0], b_[0] + 2)
                iy_ = min(g_[3], b_[3] - 2) - max(g_[1], b_[1] + 2)
                lh_ = b_[3] - b_[1]
                if ix_ > 2 and iy_ > 2 and ix_ * iy_ > 0.6 * lh_ * lh_:      # 모서리를 스치는 정도는 제외
                    touch += 1
                    break
        if touch:
            reasons.append(f"완성본에서 새 글자가 다른 요소 {touch}곳과 닿음")
        if sit_bg != "photo":
            # 줄이 배경 경계에 걸쳤는지: 줄의 윗부분·아랫부분 배경색이 크게 다르면 띠 밖으로 반쯤 넘친 것
            off = 0
            for b_ in boxes:
                y0_, y1_ = max(0, b_[1]), min(img.shape[0], b_[3])
                if y1_ - y0_ < 6:
                    continue
                mid = (y0_ + y1_) // 2
                top_ = img[y0_:mid, max(0, b_[0]):b_[2]].reshape(-1, 3).astype(float)
                bot_ = img[mid:y1_, max(0, b_[0]):b_[2]].reshape(-1, 3).astype(float)
                if len(top_) and len(bot_):
                    mt = np.median(top_, axis=0); mb = np.median(bot_, axis=0)
                    if np.abs(mt - mb).sum() > 90:
                        off += 1
            if off:
                reasons.append(f"새 글자 {off}줄이 배경 경계에 걸침 (고지 띠 밖으로 넘침)")
        return reasons

    def finish(name, label, img, drawn, steps, changed, extra_info):
        if name in "BTCD" and overlap:
            extra_info = dict(extra_info, fail=list(extra_info.get("fail", [])) + [f"새 글자가 다른 요소 {overlap}곳과 겹침"])
        vg = visual_gate(img, drawn)
        vg += [f"늘린 줄이 다른 요소(로고·사진·글자)를 지나가 요소가 늘어남" for st in steps if st.get("level") == "L4"][:1]
        # 원본 글자를 옮기지 못해 OCR로 다시 쓰는데 인식 신뢰도가 낮으면 숫자·이름이 바뀔 수 있음 → 완성본 불가
        if any(st.get("text_source") == "OCR" for st in steps):
            confs = [blocks[i].get("conf") or 0 for i in fix_ids if i in blocks and changed.get(i) == "retypeset"]
            if confs and min(confs) < 0.97:
                vg.append(f"원본 글자를 옮길 수 없고 OCR 신뢰도 {min(confs):.2f}라 문구가 바뀔 위험 (원문 입력 필요)")
        if vg:
            extra_info = dict(extra_info, fail=list(extra_info.get("fail", [])) + vg)
        ok_shape = img.shape == np.asarray(orig).shape or (extra_info.get("_free_height") and img.shape[1] == orig.width)
        checks_after, measured = remeasure(ad, img, changed, drawn, mcfg, th, analyze_block)
        big = any(s.get("size_factor", 1) > ladder["max_size_factor"] for s in steps)
        short = sum(s.get("short_px", 0) for s in steps)
        passed = (ok_shape and not big and not short and all(c["ok"] is not False for c in checks_after)
                  and not extra_info.get("fail"))          # 겹침·넘침 등 검사 실패가 하나라도 있으면 불합격
        same = img.shape == np.asarray(orig).shape
        diff = (np.abs(img.astype(int) - np.asarray(orig).astype(int)).max(axis=2) > 16).mean() if same else 0.0
        dEs = [s["ink_delta_e"] for s in steps if "ink_delta_e" in s]
        sf = [s["size_factor"] for s in steps if "size_factor" in s]
        why = []
        if short:
            why.append(f"고지 영역에 {short}px 부족")
        if big:
            why.append(f"글자 ×{max(sf):.1f} 확대 필요")
        why += [f"{c['id']} 미달" for c in checks_after if c["ok"] is False]
        why += extra_info.pop("fail", [])
        return {"name": name, "label": label, "img": img, "drawn": drawn, "steps": steps, "passed": passed,
                "checks_after": checks_after, "measured": measured, "why": why,
                "changed_pct": round(float(diff) * 100, 1), "ink_delta_e": max(dEs) if dEs else 0.0,
                "size_factor": max(sf) if sf else 1.0, **extra_info}

    # 1차: 원본 글자 픽셀 재배치. 통과안이 하나도 없으면 2차: 같은 글꼴로 다시 씀 (재배치가 공간을 더 쓰는 경우)
    for no_px in (False, True):
        for t in dg["targets"]:
            t["_no_px"] = no_px
        cands = []
        overlap = 0
        img, drawn, steps, changed, seams = build("keep")
        overlap = gfx_hits(drawn, seams)
        grow_total = sum(g for _, g in seams)
        if not grow_total:
            cands.append(finish("A", "제자리 수정 (규격·배치 그대로)", img, drawn, steps, changed,
                                {"fail": [f"새 글자가 다른 요소 {overlap}곳과 겹침"]} if overlap else {}))
        else:
            # A안: 고지 영역 안에서만 (줄 간격 정리)
            iA, dA, sA, cA, seA = build("tight")
            hA = gfx_hits(dA, seA)
            cands.append(finish("A", "A안 · 고지 영역 안에서 줄 간격 정리", iA, dA, sA, cA,
                                {"fail": [f"새 글자가 다른 요소 {hA}곳과 겹침"]} if hA else {}))
            # B·C는 A안처럼 줄 간격을 먼저 정리하고, 그래도 모자란 만큼만 다른 곳에서 확보
            img, drawn, steps, changed, seams = build("tight+")
            grow_total = sum(g for _, g in seams)
            overlap = gfx_hits(drawn, seams)    # 겹치면 B·T·C·D 모두 같은 배치라 전부 불가
        if grow_total and situation.get("canvas") == "detail":
            # 상세페이지는 높이가 자유로운 매체 → 늘린 그대로가 수정안
            cands.append(finish("H", "H안 · 상세페이지 높이를 늘림 (폭 그대로)", img, drawn, steps, changed,
                                {"height_added": grow_total, "_free_height": True}))
        if grow_total:
            # 보호할 줄: 모든 글자(원본 블록은 삽입 후 좌표로) + 새로 쓴 줄
            H2 = img.shape[0]
            prot_boxes = [[0, map_y(b["bbox"][1], seams), 0, map_y(b["bbox"][3], seams)] for b in ad["ocr_blocks"]]
            prot_boxes += [b for b, _ in drawn]
            # 원본 고지 줄(덧붙이기만 한 경우 그대로 남아 있음)의 맨 위 — 공간은 반드시 이 위에서 만듦
            keep_top = min([map_y(blocks[i]["bbox"][1], seams) for i in fix_ids if i in blocks]
                           + [b[1] for b, _ in drawn])
            protect = protected_rows(H2, prot_boxes, int(0.5 * (dg.get("need_h_px") or 10)))
            # B안: 평평한 배경 줄에서 같은 높이만큼 회수
            imgB, rows = redistribute(img, grow_total, protect, ladder["redistribute_max_diff"])
            if imgB is not None:
                rows_a = np.array(rows)
                sh = lambda y: y - int((rows_a < y).sum())
                dB = [([b[0], sh(b[1]), b[2], sh(b[3])], k) for b, k in drawn]
                cands.append(finish("B", "B안 · 배경 여백을 나눠 고지 공간 확보", imgB, dB, steps, changed,
                                    {"rows_removed": len(rows), "gap_keep": round(redistribute.keep, 2)}))
            else:
                cands.append({"name": "B", "label": "B안 · 배경 여백을 나눠 고지 공간 확보", "img": None, "passed": False,
                              "why": [f"평평한 배경 줄이 {rows}px 모자람"]})
                # S안: 사진 속에서도 결이 고른 구간(하늘·벽·바닥)이 길게 이어지면 그 안에서만 조금씩 줄임
                #      (가로 구간별로 위아래 줄 차이가 작고, 30줄 이상 이어지는 구간만 · 구간당 최대 40%)
                imgS, rowsS = redistribute(img, grow_total, protect, 6.0, min_run=30, cap=0.4)
                if imgS is not None:
                    rs_a = np.array(rowsS)
                    shS = lambda y: y - int((rs_a < y).sum())
                    dS = [([b[0], shS(b[1]), b[2], shS(b[3])], k) for b, k in drawn]
                    cands.append(finish("S", "S안 · 사진 속 고른 영역(하늘·벽)을 조금씩 줄여 공간 확보", imgS, dS, steps, changed,
                                        {"rows_smooth": len(rowsS), "gap_keep": round(redistribute.keep, 2)}))
                else:
                    cands.append({"name": "S", "label": "S안 · 사진 속 고른 영역(하늘·벽)을 조금씩 줄여 공간 확보",
                                  "img": None, "passed": False, "why": [f"고른 영역이 {rowsS}px 모자람"]})
            # C안: 고지 위 비주얼 전체를 같은 비율로 살짝 축소
            y_top = keep_top - int(0.6 * (dg.get("need_h_px") or 10))
            xs = [b["bbox"][0] for b in ad["ocr_blocks"]] + [b[0] for b, _ in drawn]
            xe = [b["bbox"][2] for b in ad["ocr_blocks"]] + [b[2] for b, _ in drawn]
            pad = int(0.01 * orig.width)
            imgC, sc = scale_visual(img, grow_total, y_top, ladder["min_visual_scale"],
                                    max(0, min(xs) - pad), min(orig.width, max(xe) + pad))
            if imgC is not None:
                dC = [([b[0], b[1] - grow_total, b[2], b[3] - grow_total], k) for b, k in drawn]
                cands.append(finish("C", "C안 · 위쪽 비주얼을 살짝 줄여 공간 확보", imgC, dC, steps, changed,
                                    {"visual_scale": sc}))
            else:
                cands.append({"name": "C", "label": "C안 · 위쪽 비주얼을 살짝 줄여 공간 확보", "img": None, "passed": False,
                              "why": [scale_visual.why or f"비주얼을 {sc:.0%}까지 줄여야 함 (한도 {ladder['min_visual_scale']:.0%})"]})

            # T안: 고지 바로 위 사진의 아래쪽을 조금 다듬음 (글자 없는 줄만, 원본 높이의 6%까지)
            y_cut = keep_top - int(0.6 * (dg.get("need_h_px") or 10))
            free = [y for y in range(y_cut - 1, -1, -1) if not protect[y]]
            rdiff = row_diff(img)
            run = []
            for y in free:
                if run and y != run[-1] - 1:
                    break
                if 0 < y < len(rdiff) and max(rdiff[y - 1], rdiff[y]) > 30:   # 카드·박스 테두리, 둥근 모서리 → 여기서 멈춤
                    break
                run.append(y)
            if len(run) >= grow_total and grow_total <= ladder["max_trim"] * orig.height:
                rows_t = sorted(run[:grow_total])
                imgT = np.delete(img, rows_t, axis=0)
                dT = [([b[0], b[1] - grow_total * (b[1] > rows_t[0]), b[2], b[3] - grow_total * (b[1] > rows_t[0])], k) for b, k in drawn]
                cands.append(finish("T", "T안 · 사진 아래쪽을 조금 다듬어 공간 확보", imgT, dT, steps, changed,
                                    {"rows_trimmed": grow_total}))
            else:
                cands.append({"name": "T", "label": "T안 · 사진 아래쪽을 조금 다듬어 공간 확보", "img": None, "passed": False,
                              "why": [f"고지 바로 위 글자 없는 구간 {len(run)}px < 필요 {grow_total}px"
                                      if len(run) < grow_total else f"다듬을 양 {grow_total}px가 한도({ladder['max_trim']:.0%}) 초과"]})

            # 조합안: 평평한 배경 줄 → 사진 아래쪽 다듬기 → 남은 만큼만 비주얼 축소 (각 방법을 조금씩)
            if not any(c["passed"] for c in cands):
                lab = "조합안 · 여백 회수 + 사진 다듬기 + 비주얼 살짝 축소"
                imgP, rowsP = redistribute(img, grow_total, protect, ladder["redistribute_max_diff"], partial=True)
                keepP = redistribute.keep if rowsP else 1.0
                ra = np.array(rowsP or [10 ** 9])
                shP = lambda y: y - int((ra < y).sum())
                dP = [([b[0], shP(b[1]), b[2], shP(b[3])], k) for b, k in drawn]
                protP = np.delete(protect, rowsP) if rowsP else protect
                rest = grow_total - len(rowsP)
                keep_top2 = min(shP(keep_top), min(b[1] for b, _ in dP))
                y_cut2 = keep_top2 - int(0.6 * (dg.get("need_h_px") or 10))
                run2 = []
                rdP = row_diff(imgP)
                for y in range(y_cut2 - 1, -1, -1):
                    if protP[y] or (0 < y < len(rdP) and max(rdP[y - 1], rdP[y]) > 30):
                        break
                    run2.append(y)
                n_trim = min(rest, len(run2), int(ladder["max_trim"] * orig.height))
                if n_trim:
                    rows_t2 = sorted(run2[:n_trim])
                    imgP = np.delete(imgP, rows_t2, axis=0)
                    dP = [([b[0], b[1] - n_trim * (b[1] > rows_t2[0]), b[2], b[3] - n_trim * (b[1] > rows_t2[0])], k) for b, k in dP]
                rest -= n_trim
                if n_trim and keep_top2 > rows_t2[0]:
                    keep_top2 -= n_trim
                # 남은 만큼 사진 속 고른 영역(하늘·벽)에서도 조금씩 (S안과 같은 기준)
                n_smooth = 0
                if rest > 0:
                    protP2 = np.delete(protP, rows_t2) if n_trim else protP
                    imgQ, rowsQ = redistribute(imgP, rest, protP2[:imgP.shape[0]], 6.0, partial=True, min_run=30, cap=0.4)
                    if rowsQ:
                        rq = np.array(rowsQ)
                        imgP = imgQ
                        dP = [([b[0], b[1] - int((rq < b[1]).sum()), b[2], b[3] - int((rq < b[1]).sum())], k) for b, k in dP]
                        keep_top2 -= int((rq < keep_top2).sum())
                        n_smooth = len(rowsQ)
                        rest -= n_smooth
                y_top2 = min(keep_top2, min(b[1] for b, _ in dP)) - int(0.6 * (dg.get("need_h_px") or 10))
                if rest > 0:
                    imgD, sc2 = scale_visual(imgP, rest, y_top2, ladder["min_visual_scale_combo"],
                                             max(0, min(xs) - pad), min(orig.width, max(xe) + pad))
                else:
                    imgD, sc2 = imgP, 1.0
                if imgD is not None:
                    dD = [([b[0], b[1] - rest, b[2], b[3] - rest], k) for b, k in dP]
                    cands.append(finish("D", lab, imgD, dD, steps, changed,
                                        {"rows_removed": len(rowsP), "gap_keep": round(keepP, 2), "rows_trimmed": n_trim,
                                     "rows_smooth": n_smooth,
                                         "visual_scale": sc2 if sc2 < 1 else None}))
                else:
                    cands.append({"name": "D", "label": lab, "img": None, "passed": False,
                                  "why": [scale_visual.why or f"여백 {len(rowsP)}px·다듬기 {n_trim}px 후에도 비주얼을 {sc2:.0%}까지 줄여야 함"]})

        used_px = any(st.get("text_source") == "원본 글자 그대로" for c in cands for st in c.get("steps", []))
        if any(c["passed"] for c in cands) or not used_px:
            break
    ok = [c for c in cands if c["passed"]]
    # 추천: 덜 건드리는 순서 A(고지 영역 안) → B(배경 여백만) → C(비주얼 축소)
    # 통과안 중 등급이 가장 좋은 것(A 우선, B면 사유가 적은 것) → 같으면 덜 건드리는 순서
    for c in ok:
        c["grade"], c["grade_reasons"] = grade_of(c, ad, orig, blocks, fix_ids)
    best = min(ok, key=lambda c: (c["grade"] != "A", len(c["grade_reasons"]),
                                  "HABSTCD".index(c["name"]), c["changed_pct"])) if ok else None
    for c in cands:
        c["recommended"] = c is best
        if c.get("img") is not None:
            Image.fromarray(c["img"]).save(out / "fixed" / f"{ad['ad_id']}_{c['name']}.png")
    if best is not None:
        decision = "수정안 + 표현 검토" if cp["flag"] else "수정안"
        Image.fromarray(best["img"]).save(out / "fixed" / f"{ad['ad_id']}.png")
    else:
        decision = "디자이너 검토"
    brief = None
    brief_doc = None
    if best is None and (grow_total or dg.get("targets")):
        brief_doc = designer_brief(ad, dg, cands, grow_total, orig, th, cp, rec.get("vlm") or {}, blocks)
        brief = "디자이너 브리프: " + brief_doc["summary"]
    fonts_used = sorted({s["font"] for c in cands for s in c.get("steps", []) if "font" in s})
    notes = ([f"글꼴: {rec_font} — 글꼴 11종 중 원본 고지 글자의 폭 비율·획 굵기에 가장 가까운 것 · 정렬·글자색 원본 기준"] if rec_font else [])
    notes += ([brief] if brief else []) + content_notes
    panel_candidates(viz, fonts.paths[0], ad, decision, orig, before_boxes, cands, notes, flag_boxes)
    grade, grade_reasons = grade_of(best, ad, orig, blocks, fix_ids) if best is not None else (None, [])
    pub = lambda c: {k: v for k, v in c.items() if k not in ("img", "drawn")}
    rec.update(decision=decision, recommended=best["name"] if best else None, brief=brief, designer_brief=brief_doc,
               grade=grade, grade_reasons=grade_reasons,
               # 디자인 등급과 별개: 05가 요구한 추가 고지에 광고주만 아는 값(보수율·손실 추정액 등)이 빈칸으로 남음
               needs_input=bool(best is not None and ad.get("_placeholder")
                                and any(st.get("added_lines") for st in best.get("steps", []))),
               candidates=[pub(c) for c in cands],
               checks_after=best["checks_after"] if best else (cands[0].get("checks_after") or []))
    return rec


def grade_of(best, ad, orig, blocks, fix_ids):
    """완성본 등급. A = 그대로 써도 되는 수준, B = 완성본이지만 확인할 것이 있음 (사유 목록).
    ① 문구 정확성 ② 타이포 보존(강조색) ③ 구도 보존(공간을 고지 영역 밖에서 만들었는지). ④ 겹침·⑤ 재측정은 통과해야 완성본이 됨."""
    reasons = []
    steps = best.get("steps", [])
    rewrote = [s for s in steps if s.get("font")]
    if rewrote:
        if any(s.get("text_source") in ("OCR", "VLM 문구") for s in rewrote):
            confs = [blocks[i].get("conf") or 0 for i in fix_ids if i in blocks]
            if not confs or min(confs) < 0.97:
                reasons.append("고지 문구를 이미지에서 읽은 글자(OCR)로 다시 씀 — 원문 문구 확인 필요")
            else:
                reasons.append("고지 문구를 OCR로 다시 씀 (인식 신뢰도 높음) — 원문과 대조 권장")
        if any(s.get("text_source") == "OCR" for s in rewrote) and \
                emphasis_colors(np.asarray(orig), [blocks[i] for i in fix_ids if i in blocks]):   # 원본 글자 그대로면 강조색 유지됨
            reasons.append("원본 고지의 강조색(다른 색 글자)이 한 가지 색으로 바뀜")
    # 구도 보존 기준 (지각 기준: 비율·리듬이 유지되면 A)
    #  · 비주얼 축소: 테두리·바깥 여백은 그대로 두고 안쪽을 같은 비율로 → 90% 이상이면 구도 유지
    #  · 여백 회수: 모든 빈 구간을 같은 비율로 줄여 각 구간이 원래의 50% 이상 남으면 여백 리듬 유지
    #  · 사진 다듬기: 글자 없는 사진 아래쪽만, 원본 높이의 4% 이하
    Hh = orig.height
    vs = best.get("visual_scale")
    if vs and vs < 0.90:
        reasons.append(f"위쪽 비주얼을 {vs:.0%}로 줄임 (90% 미만) — 구도 확인 필요")
    if best.get("rows_removed") and best["rows_removed"] > 0.02 * Hh and (best.get("gap_keep") or 0) < 0.5:
        reasons.append(f"배경 여백 {best['rows_removed']}px를 줄여 가장 많이 준 빈 구간이 원래의 "
                       f"{(best.get('gap_keep') or 0):.0%}만 남음 — 여백 비율 확인 필요")
    if best.get("rows_smooth"):
        reasons.append(f"사진 속 고른 영역(하늘·벽)에서 {best['rows_smooth']}px를 줄임 — 사진 결 확인 필요")
    if best.get("rows_trimmed") and best["rows_trimmed"] > 0.04 * Hh:
        reasons.append(f"사진 아래쪽을 {best['rows_trimmed']}px(높이의 {best['rows_trimmed'] / Hh:.0%}) 잘라냄 — 구도 확인 필요")
    trs = [s.get("contrast_treatment") or "" for s in steps]
    if any("반전" in t for t in trs):
        reasons.append("명암 관계를 지키는 방법으로 대비가 안 돼 글자 명암을 반전함 (흰 글자 → 어두운 글자 등)")
    if any("톤다운" in t for t in trs) and ad.get("_situation", "").find("사진") >= 0:
        reasons.append("사진 위 고지 뒤를 은은하게 톤다운함")
    return ("A" if not reasons else "B"), reasons


def designer_brief(ad, dg, cands, grow, orig, th, cp, vinfo, blocks):
    """디자이너에게 보내는 작업 지시서: 무엇을 · 얼마나 · 어디서 공간을 · 무엇은 지키고 · 어떤 방향으로."""
    H = orig.height
    unit = th.get("unit", "pt")
    fails = [c for c in dg.get("checks", []) if c.get("ok") is False]
    todo = []
    for c in fails:
        if c["id"] == "A3":
            todo.append(f"위험고지 글자를 키우기: 지금 {c['value']}{unit} → {c['threshold']}{unit} 이상 ({th.get('profile_label', '')} 기준)")
        elif c["id"] == "A2":
            todo.append(f"고지 글자와 배경 명암비 높이기: 지금 {c['value']} → 3.0 이상 (흰 글자는 흰 글자 그대로 두고 배경을 살짝 진하게 하는 식 권장)")
        elif c["id"] == "A4":
            todo.append(f"헤드라인 대비 고지 글자 비율 높이기: 지금 {c['value']} → {c['threshold']} 이상")
    for t in dg.get("targets", []):
        if t.get("action") == "retypeset" and t.get("target_h_px") and t.get("h_px"):
            todo.append(f"고지 글자 높이 약 {t['h_px']:.0f}px → {t['target_h_px']:.0f}px (×{t['target_h_px'] / t['h_px']:.2f})")
            break
    adds = [a["text"] for a in cp.get("add", [])]
    if adds:
        todo.append("05 판정에 따라 고지 문구 추가: " + " / ".join(adds))
    # 광고 안에서 쓸 수 있는 공간 (자동 시도에서 잰 값)
    why = {c["name"]: " ".join(c.get("why") or []) for c in cands}
    num = lambda s_, pat: int(re.search(pat, s_).group(1)) if s_ and re.search(pat, s_) else None
    flat_short = num(why.get("B"), r"평평한 배경 줄이 (\d+)px 모자람")
    flat_avail = max(0, grow - flat_short) if flat_short is not None else (grow if "B" in why and not why["B"] else None)
    trim_avail = num(why.get("T"), r"글자 없는 구간 (\d+)px")
    space = []
    if grow:
        space.append(f"필요한 추가 공간: 고지 영역에 약 {grow}px (광고 높이의 {grow / H:.0%}) — 광고 규격 {orig.width}×{H}px는 유지")
    if flat_avail is not None:
        space.append(f"배경 여백에서 회수 가능: 약 {flat_avail}px (빈 구간을 같은 비율로 줄일 때)")
    if trim_avail is not None:
        space.append(f"고지 바로 위 글자 없는 구간: {trim_avail}px")
    reasons = []
    allwhy = " ".join(why.values())
    if "OCR 신뢰도" in allwhy:
        reasons.append("원본 글자를 그대로 옮길 수 없고 OCR 인식이 불확실해 자동으로 다시 쓰면 문구·숫자가 바뀔 위험 → 고지 원문(텍스트)이 있으면 자동 재시도 가능 (inputs/notice_text)")
    if "사진·격자" in allwhy:
        reasons.append("비주얼이 좌우 끝까지 이어진 사진·격자라 축소하면 경계가 어긋남")
    if "다른 요소" in allwhy:
        reasons.append("새 글자 자리가 로고·사진·다른 글자와 겹침")
    if "늘어남" in allwhy:
        reasons.append("공간을 늘릴 줄이 로고·사진을 지나가 요소가 늘어남")
    if "배경 경계" in allwhy:
        reasons.append("고지 띠·박스 안에 다 들어가지 않음")
    if re.search(r"비주얼을 \d+%까지", allwhy):
        reasons.append("비주얼을 90% 미만으로 줄여야 해 구도가 바뀜")
    if "부족" in allwhy and not reasons:
        reasons.append("고지 영역 안의 줄 간격 정리만으로는 공간이 모자람")
    ideas = []
    if grow:
        rest = grow - (flat_avail or 0) - min(trim_avail or 0, int(0.06 * H))
        if flat_avail:
            ideas.append(f"배경 여백 {min(flat_avail, grow)}px 회수" + (f" + 남은 {rest}px는 아래 중 하나" if rest > 0 else "로 충분 (자동안이 다른 이유로 막힘: 위 사유 확인)"))
        ideas.append("고지를 2단(좌우)으로 편집해 세로 길이 줄이기")
        ideas.append("비주얼(사진) 위쪽 여백을 크롭해 전체를 위로 올리기")
        ideas.append("고지 문단 사이 간격·글머리표 정리, 중복 문장 정리 (05·규정 확인)")
    protect = []
    claim_ids = vinfo.get("protected_claim_blocks") or []
    if claim_ids:
        protect.append("헤드라인·혜택 문구(VLM): " + " / ".join(blocks[i]["text"][:20] for i in claim_ids[:4] if i in blocks))
    protect.append("광고 규격(px), 로고·인물·QR")
    summary = (f"{' · '.join(c['id'] + ' ' + c['name'] for c in fails) or '고지 문구 추가'} 때문에 고쳐야 함. "
               + (f"규격 유지 시 고지 영역에 약 {grow}px(높이의 {grow / H:.0%})가 더 필요. " if grow else "")
               + (reasons[0] + "." if reasons else ""))
    return {"summary": summary, "todo": todo, "space": space, "why_not_auto": reasons, "ideas": ideas,
            "keep": protect, "panel": f"viz/{ad['ad_id']}.jpg"}


def content_lines(cp):
    out = []
    for a in cp["add"]:
        tag = "채울 값 있음 " if a["placeholder"] else ""
        chk = "근거 확인 필요 " if a.get("evidence_issue") else ""
        out.append(f"[추가 {a['check_id']} {a['verdict']}] {chk}{tag}{a['text']}")
    for f in cp["flag"]:
        q = f"'{f['ad_quote'][:24]}' " if f["ad_quote"] else ""
        chk = "근거 확인 필요 · " if f.get("evidence_issue") else ""
        alt = next((a["text"] for a in f.get("alternatives", []) if a.get("recheck") == "통과"), None)
        out.append(f"[표현 {f['check_id']} {f['verdict']}] {chk}{q}→ " + (f"추천: {alt}" if alt else f['suggest']))
    return out


def main():
    ap = argparse.ArgumentParser(description="위험고지 표시 수정안 생성 (이미지 광고)")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--ids", help="쉼표로 구분한 ad_id 목록")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--ad-json", help="광고 JSON 폴더 (기본: config paths.ad_json). 예: data/processed/video_caps/json")
    ap.add_argument("--out", help="출력 폴더 (기본: config paths.out)")
    ap.add_argument("--profiles", help="쉼표로 구분한 판형 (기본: config의 전부). 예: A4,A3")
    ap.add_argument("--judge-dir", help="05 판정 결과 폴더 (기본: config paths.judge_dir, 'none'이면 내용 수정 생략)")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(CODE_DIR / args.config, encoding="utf-8"))
    root = (CODE_DIR / cfg["paths"]["repo_root"]).resolve()
    mcfg = find_metric_cfg(yaml.safe_load(open(root / cfg["paths"]["prep_config"], encoding="utf-8")))
    out = Path(args.out).resolve() if args.out else root / cfg["paths"]["out"]
    fonts = Fonts(cfg["fonts"])
    phrases = yaml.safe_load(open(CODE_DIR / "rules" / "phrases.yaml", encoding="utf-8"))
    jd = args.judge_dir or cfg["paths"].get("judge_dir")
    judge_dir = None if jd in (None, "none") else (CODE_DIR / jd if not Path(jd).is_absolute() else Path(jd))
    if args.judge_dir and judge_dir is not None and not Path(args.judge_dir).is_absolute():
        judge_dir = Path.cwd() / args.judge_dir
    if judge_dir is not None and not judge_dir.exists():
        print(f"  05 판정 결과 폴더 없음({judge_dir}) → 표시 방법만 수정")
        judge_dir = None
    files = sorted((root / (args.ad_json or cfg["paths"]["ad_json"])).glob("*.json"))
    if args.ids:
        want = set(args.ids.split(","))
        files = [f for f in files if f.stem in want]
    elif not args.all:
        ap.error("--ids 또는 --all")
    keys = args.profiles.split(",") if args.profiles else [k for k in cfg["profiles"] if k != "video_screen"]
    allrows = []
    for key in keys:
        th = profile_th(cfg, key)
        cfg_p = dict(cfg, thresholds=th)
        out_p = out / key
        for sub in ("json", "fixed", "viz"):
            (out_p / sub).mkdir(parents=True, exist_ok=True)
        print(f"== {th['profile_label']} (글자 기준 {th['image_pt']}{th['unit']})", flush=True)
        rows = run_profile(files, root, cfg_p, fonts, mcfg, out_p, phrases, judge_dir)
        allrows += [dict(r, profile=key) for r in rows]
        if args.all:
            with open(out_p / "summary.csv", "w", newline="", encoding="utf-8-sig") as fh:
                w = csv.DictWriter(fh, fieldnames=list(rows[0]))
                w.writeheader()
                w.writerows(rows)
    if args.all and len(keys) > 1:
        # 광고 × 판형 한눈에 보기
        by = {}
        for r in allrows:
            by.setdefault(r["ad_id"], {})[r["profile"]] = r["decision"]
        with open(out / "profiles_summary.csv", "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["ad_id"] + [cfg["profiles"][k]["label"] for k in keys])
            for ad_id in sorted(by):
                w.writerow([ad_id] + [by[ad_id].get(k, "") for k in keys])


def profile_th(cfg, key):
    p = cfg["profiles"][key]
    th = dict(cfg["thresholds"])
    if "width_mm" in p:
        th.update(display_width_pt=p["width_mm"], image_pt=round(p["font_pt"] * 25.4 / 72 * cfg["ink_ratio"], 2),
                  unit="mm", size_label="글자 높이(mm)")
    else:
        th.update(display_width_pt=p["width"], image_pt=p["min"], unit="pt", size_label="글자 크기(pt)")
    if p.get("ratio_key"):          # 영상 화면: A4 헤드라인 대비 기준이 0.10
        th["ratio_image"] = th[p["ratio_key"]]
    th.update(profile=key, profile_label=p["label"])
    return th


def run_profile(files, root, cfg, fonts, mcfg, out, phrases, judge_dir):
    rows = []
    for f in files:
        ad = json.loads(f.read_text(encoding="utf-8"))
        rec = fix_ad(ad, root, cfg, fonts, mcfg, out, phrases, judge_dir)
        (out / "json" / f.name).write_text(json.dumps(rec, ensure_ascii=False, indent=2, default=int), encoding="utf-8")
        cb = {c["id"]: c["ok"] for c in rec["checks_before"]}
        ca = {c["id"]: c["ok"] for c in rec.get("checks_after", [])}
        rows.append({"ad_id": ad["ad_id"], "decision": rec["decision"],
                     **{f"{k}_before": cb.get(k) for k in ("A2", "A3", "A4")},
                     **{f"{k}_after": ca.get(k) for k in ("A2", "A3", "A4")},
                     "recommended": rec.get("recommended") or "",
                     "passing": "+".join(c["name"] for c in rec.get("candidates", []) if c["passed"]),
                     "added": "+".join(a["check_id"] for a in rec["content_add"]),
                     "flagged": "+".join(f["check_id"] for f in rec["content_flag"])})
        print(f"{ad['ad_id']:6s} {rec['decision']:10s} 추천 {rows[-1]['recommended'] or '-'}  통과안 {rows[-1]['passing'] or '-'}", flush=True)
    return rows

if __name__ == "__main__":
    main()
