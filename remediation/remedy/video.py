"""영상 광고 수정안. 영상 길이·화면 크기는 그대로 두고, 위험고지 자막만 고친다.

- 타임라인 (A5 노출 1/3, A6 초당 글자 수): 기존 고지 자막을 앞 장면까지 이어서 보여 줌 (영상 길이 그대로)
- 화면 (A2 명암비, A4 헤드라인 대비, A7 글자 크기): 원래 자리·색·단 폭 유지, 기준을 살짝 넘길 크기로 다시 씀.
  아래 기준선은 그대로 두고 위로 키움. 글자색은 그대로, 명암비가 모자라면 배경과 같은 색조의 띠를 깔아 해결
- ffmpeg overlay로 실제 수정 영상(mp4)을 만들고, 그 영상에서 프레임을 뽑아 다시 잰다
"""
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .color import contrast, delta_e, fit_ink, luminance, palette, pick_ink
from .measure import analyze_block
from .render import erase, extract_words, ink_color, lines_of, paste_word, scale_word, split_word, wrap


def grab(video, t, dst):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", str(dst)],
                   check=True)
    return Image.open(dst).convert("RGB")


def checks(m, duration, th, product=None):
    """05와 같은 기준. A5(노출 시간)는 05처럼 투자성 상품에만 (상품유형을 모르면 적용), 1/3과 반올림 없이 비교.
    A2 명암비를 잴 수 없으면(null) 05처럼 '확인 필요'로 표시 (ok=None, needs_check=True)."""
    d = duration or 0
    e = m.get("risk_exposure_s") or 0
    vp = (m.get("risk_display_min_pt") or {}).get("mobile_landscape")
    a5_applies = product in (None, "", "투자성")
    rows = [("A2", "명암비", m.get("risk_contrast_min"), th["contrast"], ">="),
            ("A4", "헤드라인 대비", m.get("risk_headline_ratio_min"), th["ratio_video"], ">="),
            ("A5", "노출 비율", (e / d) if d and a5_applies else None, 1 / 3, ">="),
            ("A6", "초당 글자 수", m.get("risk_cps_max"), th["cps"], "<="),
            ("A7", "글자 크기(pt)", vp, th["video_pt"], ">=")]
    out = []
    for i, n, v, t, op in rows:
        ok = None if v is None else bool(v >= t if op == ">=" else v <= t)
        row = {"id": i, "name": n, "value": round(v, 3) if isinstance(v, float) else v, "threshold": round(t, 3), "op": op, "ok": ok}
        if i == "A5" and not a5_applies:
            row["note"] = "투자성 상품이 아니라 적용하지 않음 (05와 같음)"
        if i == "A2" and v is None and m.get("n_risk_cards"):
            row["needs_check"] = True
            row["note"] = "명암비를 잴 수 없음 — 화면에서 확인 필요 (05: 확인필요)"
        out.append(row)
    return out


def union_len(windows):
    tot, end = 0.0, -1e9
    for a, b in sorted(windows):
        if b <= end:
            continue
        tot += b - max(a, end)
        end = b
    return tot


def plan_timeline(ad, th, margin, a5=True):
    """고지 노출 구간을 늘릴 계획. 반환: {card_id: (new_start, new_end)}, 메모."""
    D = ad["duration"]
    exps = ad.get("risk_exposures", [])
    cards = {c["id"]: c for c in ad["cards"]}
    windows = {e["id"]: [e["t_start"], e["t_end"]] for e in exps}
    plan, notes = {}, []
    # A6: 너무 빨리 지나가는 고지 → 그 자막을 읽을 수 있을 만큼 앞으로 늘림
    for e in exps:
        if e.get("risk_cps") and e["risk_cps"] > th["cps"]:
            need = e["risk_chars"] / (th["cps"] / margin) - (e["t_end"] - e["t_start"])
            a = max(0.0, e["t_start"] - need)
            windows[e["id"]][0] = a
            notes.append(f"A6: 자막 {e['risk_chars']}자를 읽을 시간 확보 → {e['t_start']:.1f}초가 아니라 {a:.1f}초부터 표시")
    # A5: 전체 노출이 영상의 1/3 미만 → 글자가 가장 많은 정지 자막을 앞 장면까지 유지
    need_total = D * th["exposure_frac"] * margin if a5 else 0.0     # A5는 투자성에만 (05와 같음)
    have = union_len(windows.values())
    statics = [e for e in exps if e.get("kind") == "static" and e.get("text_card_id") is not None]
    if have < need_total and statics:
        main = max(statics, key=lambda e: e["risk_chars"])
        w = windows[main["id"]]
        short = need_total - have
        a = max(0.0, w[0] - short)
        short -= w[0] - a
        b = min(D, w[1] + max(0.0, short))
        windows[main["id"]] = [a, b]
        notes.append(f"A5: 노출 {have:.1f}초 → 영상 {D:.1f}초의 1/3({D / 3:.1f}초) 이상이 되도록 "
                     f"고지 자막을 {a:.1f}~{b:.1f}초로 유지 (원래 {main['t_start']:.1f}~{main['t_end']:.1f}초)")
    for e in exps:
        if windows[e["id"]] != [e["t_start"], e["t_end"]]:
            plan[e["id"]] = tuple(round(v, 2) for v in windows[e["id"]])
    return plan, windows, notes


class CardFix:
    """정지 고지 자막 하나를 다시 그린 오버레이 두 장: main(원래 구간: 원래 글자를 지우고 덮음), ext(늘린 구간: 띠+글자)."""

    def __init__(self, frame, card, blocks, obstacles, h_target, fonts, mcfg, th, ladder, static=True, extra=()):
        W, H = frame.size
        img = np.asarray(frame).copy()
        lines = lines_of(blocks)
        big = max(blocks, key=lambda b: len(b["text"]))
        probe = analyze_block(img, card["bbox"], mcfg)
        fg = probe["fg_rgb"] or [255, 255, 255]
        weight = fonts.closest_weight(img, big)
        x0, y0, x1, y1 = card["bbox"]
        h0 = float(np.median([b["h_px"] for b in blocks if b.get("h_px")] or [y1 - y0]))
        same = [o for o in obstacles if o[1] < y1 and o[3] > y0]
        gap = 0.8 * h0
        lw = max([o[2] + gap for o in same if o[2] <= x0 + 2] + [min(0.04 * W, x0)])
        rw = min([o[0] - gap for o in same if o[0] >= x1 - 2] + [max(0.96 * W, x1)])
        font = fonts.font_for(weight, h_target)
        # 원래 줄 구조 유지: 글머리표 목록이거나 줄이 몇 줄 안 되면 원래 줄마다 줄바꿈 (한 문단으로 합치지 않음)
        bullet = (sum(1 for l in lines if l["text"].lstrip()[:1] in "■•※*·-▶●") >= max(2, len(lines) // 2)) or len(lines) <= 6
        text = " ".join(l["text"] for l in lines)          # 자막은 한 문단으로 다시 줄바꿈 (짧은 꼬리 줄 방지)
        tops = [l["bbox"][1] for l in lines]
        pr = float(np.clip(np.median(np.diff(tops)) / h0 if len(lines) > 1 else 1.5, 1.25, 1.8))
        pitch = h_target * pr
        # 자리 후보 (원래 결에서 가까운 순): 원래 기준선 → 아래 안전선 → 위 안전선, 가로 중심은 원래 단 → 화면 가운데.
        # 각 자리에서 실제로 비어 있는 가로 폭을 재고 그 폭에 맞춰 줄바꿈 (넓히기만 하지 않고 좁히기도 함)
        safe_b, safe_t = H * 0.955, H * 0.05
        gap = 0.8 * h0

        # 원본 글자 픽셀 재배치: 원래 글꼴·강조색·기호·철자를 그대로 (다시 타이핑하지 않음)
        wl = [extract_words(img, l["bbox"], h0) for l in lines] if h0 >= 8 and h_target / h0 <= 2.4 else [None]
        self.pixel = all(w is not None for w in wl)
        sc = h_target / h0
        if self.pixel:
            # 사진 위 글자는 알파에 배경 결이 옅게 묻음 → 그대로 붙이면 글자 주변에 밝은 상자가 보임. 옅은 알파는 버림
            for ws in wl:
                for w in ws:
                    w["a"] = np.clip((w["a"] - 0.2) / 0.8, 0, 1)
        words_by_line = [[scale_word(w, sc) for w in ws] for ws in wl] if self.pixel else None
        # 크기를 바꿀 필요가 없으면(명암·문구 추가만) 원래 글자는 지우지도 옮기지도 않음 → 원래 자리 그대로, 외곽선·추가 문구만 얹음
        self.keep_orig = bool(self.pixel and abs(sc - 1) < 0.06)
        if self.pixel:
            fg = ink_color([w for ws in words_by_line for w in ws])
            ext_ = [np.nonzero(w["a"].max(axis=1) > 0.3)[0] for ws in words_by_line for w in ws]
            ext_ = [e[-1] - e[0] + 1 for e in ext_ if len(e)]
            # 원본 줄 간격을 그대로 따르되(1.25배 하한 없음), 글자끼리 닿지만 않게
            orig_pr = float(np.median(np.diff(tops)) / h0) if len(lines) > 1 else 1.5
            pitch = h_target * max(orig_pr, 1.0)
            if ext_:
                pitch = max(pitch, 1.12 * float(max(ext_)))      # 가장 큰 글자(굵은 줄 포함)도 겹치지 않게
        wsp = 0.3 * h_target
        # 덧붙이는 문구: 【 】는 글꼴마다 옆 여백이 커서 벌어져 보임 → [ ], 겹친 공백 정리 (이미지와 같은 규칙)
        extra_lines = [re.sub(r"\s+", " ", e.replace("【", "[").replace("】", "]")).strip() for e in extra]

        def layout(width):
            if self.pixel:
                wbl = [[p_ for w in ws for p_ in (split_word(w, width) or [w])] for ws in words_by_line]
                widths = [sum(w["a"].shape[1] for w in ws) + wsp * (len(ws) - 1) for ws in wbl]
                if max(widths) <= width * 1.03:      # 원래 줄이 들어가면 줄바꿈을 바꾸지 않음
                    tl = [("px", ws) for ws in wbl]
                else:
                    tl, cur, cw = [], [], 0.0
                    for w in [w for ws in wbl for w in ws]:
                        ww = w["a"].shape[1]
                        if cur and cw + wsp + ww > width:
                            tl.append(("px", cur)); cur, cw = [], 0.0
                        cw += (wsp if cur else 0) + ww
                        cur.append(w)
                    if cur:
                        tl.append(("px", cur))
            else:
                # 글머리표 목록이면 원래 줄 구조를 지킴 (항목마다 줄바꿈)
                tl = [t for l in lines for t in wrap(l["text"], font, width)] if bullet else wrap(text, font, width)
            ex_ = [t for e in extra_lines for t in wrap(e, font, width)]
            return tl + ex_, pitch * (len(tl) + len(ex_) - 1) + h_target * 1.45 + (0.5 * h_target if ex_ and tl else 0)

        def span(t_, b_, cx_):
            rowo = [o for o in obstacles if o[1] < b_ + gap / 2 and o[3] > t_ - gap / 2]
            if any(o[0] < cx_ < o[2] for o in rowo):
                return None
            # 기본 좌우 한계는 화면 4% 여백, 단 원래 고지가 그보다 넓게 쓰였으면 원래 폭까지 허용
            l_ = max([o[2] + gap for o in rowo if o[2] <= cx_] + [min(0.04 * W, x0)])
            r_ = min([o[0] - gap for o in rowo if o[0] >= cx_] + [max(0.96 * W, x1)])
            return (l_, r_) if r_ - l_ > max(0.25 * W, 6 * h_target) else None

        orig_w = max(x1 - x0, 8 * h_target)
        # 고지 형태 유지 조건: 원래 단 폭보다 좁아지지 않음(원래가 넓으면 화면 폭 60% 이상), 블록 높이 ≤ 화면 20%,
        # 줄 수 ≤ 원래의 2배. 화면 가운데가 아니라 위·아래 가장자리 띠에만 둠 → 못 맞추면 자동 수정안을 내지 않음
        min_w = max(0.9 * (x1 - x0), 0.6 * W if (x1 - x0) > 0.5 * W else 0)
        max_lines = max(2 * len(lines), 3) + 2 * len(extra)
        max_bh = max(0.2 * H, 1.5 * (y1 - y0) * h_target / h0)    # 원래 고지 블록이 이미 크면 그 비율까지
        chosen, last = None, None
        for anchor, yb in (("bottom", y1), ("bottom", max(y1, safe_b)), ("top", safe_t)):
            for cx in ((x0 + x1) / 2, W / 2):
                width = orig_w
                for _ in range(5):
                    tl, bh = layout(width)
                    top_, bot_ = (yb - bh, yb) if anchor == "bottom" else (yb, yb + bh)
                    sp = span(top_, bot_, cx)
                    if sp is None:
                        break
                    half = min(cx - sp[0], sp[1] - cx)
                    new_w = min(2 * half, max(0.9 * W, x1 - x0))
                    if abs(new_w - width) < 4:
                        break
                    width = new_w
                tl, bh = layout(width)
                top_, bot_ = (yb - bh, yb) if anchor == "bottom" else (yb, yb + bh)
                al, ar = cx - width / 2, cx + width / 2
                shape_ok = (width >= min_w - 2 and bh <= max_bh and len(tl) <= max_lines
                            and (bot_ >= 0.75 * H or top_ <= 0.25 * H))
                ok_ = (shape_ok and top_ >= 0.03 * H and bot_ <= H * 0.985 and
                       not any(o[3] > top_ and o[1] < bot_ and o[0] < ar and o[2] > al for o in obstacles))
                self.tried = getattr(self, "tried", []) + [{"anchor": anchor, "cx": round(cx), "width": round(width), "min_w": round(min_w),
                                                             "bh": round(bh), "max_bh": round(max_bh), "lines": len(tl),
                                                             "max_lines": max_lines, "top": round(top_), "bot": round(bot_),
                                                             "shape_ok": shape_ok, "ok": ok_}]
                if shape_ok and last is None:
                    last = (al, ar, tl, top_, bot_)
                if ok_:
                    chosen = (al, ar, tl, top_, bot_)
                    break
            if chosen:
                break
        self.shape_fail = chosen is None
        if chosen is None:
            # 형태를 지키는 자리가 없음 → 원래 자리·폭 그대로 (결과로 내보내지 않고 디자이너 검토)
            tl, bh = layout(x1 - x0)
            chosen = last or (x0, x1, tl, y1 - bh, y1)
        if self.keep_orig:
            # 원래 줄 그대로(원래 x·y), 추가 문구는 마지막 줄 아래에 같은 간격으로
            tl0 = [("px", ws, l["bbox"][0], l["bbox"][1]) for ws, l in zip(words_by_line, lines)]
            ext_tl = [t for e in extra_lines for t in wrap(e, font, max(x1 - x0, 0.6 * W))]
            # 원래 마지막 줄의 실제 글자 아래끝 (검출 상자보다 아래로 내려가는 받침·괄호 포함)
            ylast = lines[-1]["bbox"][1] + max([int((w["a"].max(axis=1) > 0.3).nonzero()[0].max()) + 1 - w["pad"]
                                                for w in words_by_line[-1] if (w["a"].max(axis=1) > 0.3).any()] or [h0])
            self.y_last = max(y1, ylast)
            gap_k = 0.5 * h_target + max(pitch - h_target, 0.3 * h_target)     # 원래 마지막 줄과 띄움
            top_k, bot_k = y0, self.y_last + gap_k + pitch * max(0, len(ext_tl) - 1) + 1.3 * h_target if ext_tl else y1
            clash = any(o[3] > y1 and o[1] < bot_k and o[0] < x1 and o[2] > x0 for o in obstacles)
            self.extra_above = False
            if bot_k <= H * 0.985 and not clash:
                chosen = (x0, max(x1, x0 + 0.6 * W) if ext_tl else x1, tl0 + ext_tl, top_k, bot_k)
                self.shape_fail = False
            else:
                # 아래에 자리가 없으면 원래 고지 바로 위에 덧붙임 (원래 글자는 그대로 — 지우면 사진 위에 얼룩진 띠가 생김)
                top_a = y0 - gap_k - pitch * max(0, len(ext_tl) - 1) - 1.3 * h_target
                clash_a = any(o[1] < y0 and o[3] > top_a and o[0] < x1 and o[2] > x0 for o in obstacles)
                if ext_tl and top_a >= 0.03 * H and not clash_a:
                    chosen = (x0, max(x1, x0 + 0.6 * W), tl0 + ext_tl, top_a, y1)
                    self.shape_fail = False
                    self.extra_above = True
                    self.y_above = top_a
                else:
                    self.keep_orig = False
        avail_l, avail_r, text_lines, top, bottom = chosen
        self.placement = ("원래 자리" if abs(bottom - y1) < 2 and abs((avail_l + avail_r) / 2 - (x0 + x1) / 2) < 2
                          else "자리 조정 (겹침 피함)")
        self.fail = ["원래 고지 형태(아래·위 띠, 원래 폭)를 지키면서 기준 크기로 넣을 자리가 없음"] if self.shape_fail else []
        if top < 0.03 * H:
            self.fail.append("화면 위쪽까지 넘침")
        if not self.shape_fail and any(o[3] > top and o[1] < bottom and o[0] < avail_r and o[2] > avail_l for o in obstacles):
            self.fail.append("어느 자리에 두어도 다른 글자와 겹침")
        # 원래 자리 정렬: 원래 줄들이 가운데 정렬이면 가운데, 아니면 왼쪽
        cents = [(l["bbox"][0] + l["bbox"][2]) / 2 for l in lines]
        lefts = [l["bbox"][0] for l in lines]
        center = len(lines) > 1 and np.std(cents) + 2 < np.std(lefts)
        center = center or len(lines) == 1
        # 지운 배경 (원래 구간용): 원래 글자 영역을 주변색으로 채움
        plate = img.copy()
        erase(plate, [int(x0), int(y0), int(x1), int(y1)], pad=max(3, int(0.4 * h0)))
        pad = int(0.45 * h_target)
        self.size = (W, H)
        self.static = static
        self.target_c = th["contrast"] * ladder["contrast_margin"]
        self.pal = palette(img)
        self.fg = fg
        self.font = font
        rows, boxes = [], []
        d0 = ImageDraw.Draw(Image.new("RGB", (W, H)))
        asc = font.getbbox("가")[1]
        for i, t in enumerate(text_lines):
            if isinstance(t, tuple):
                tw = sum(w["a"].shape[1] for w in t[1]) + wsp * (len(t[1]) - 1)
                if len(t) == 4:                          # 원래 자리 그대로
                    x, y = t[2], t[3]
                    xs_ = [w["xa"] for w in t[1] if w.get("xa") is not None]
                    xe_ = [w["xa"] + w["a"].shape[1] for w in t[1] if w.get("xa") is not None]
                    bx0, bx1 = (min(xs_), max(xe_)) if xs_ else (x, x + tw)
                    rows.append((x, y, t))
                    boxes.append([int(bx0) - 2, int(y) - 3, int(bx1) + 2, int(y + h_target * 1.3) + 3])
                    continue
                x = (avail_l + avail_r - tw) / 2 if center else avail_l
                y = top + i * pitch                      # 글자 윗선
                rows.append((x, y, t))
                boxes.append([int(x) - 2, int(y) - 3, int(x + tw) + 2, int(y + h_target * 1.3) + 3])
                continue
            tw = font.getlength(t)
            x = (avail_l + avail_r - tw) / 2 if center else avail_l
            y = top + i * pitch - asc
            if not self.keep_orig and any(isinstance(t_, tuple) for t_ in text_lines[:i]):
                y += 0.5 * h_target          # 원래 고지 다음 덧붙이는 문구는 반 줄 띄움
            if self.keep_orig:
                k_ = i - len(lines) + 1
                x = x0
                y = self.y_last + 0.5 * h_target + max(pitch - h_target, 0.3 * h_target) + (k_ - 1) * pitch - asc
                if getattr(self, "extra_above", False):
                    y = self.y_above + (k_ - 1) * pitch - asc
            bb = d0.textbbox((x, y), t, font=font)
            rows.append((x, y, t))
            boxes.append([int(bb[0]) - 2, int(bb[1]) - 3, int(bb[2]) + 2, int(bb[3]) + 3])
        self.sp = wsp
        self.rows, self.boxes = rows, boxes
        if self.pixel and any(l["bbox"][0] <= 4 or l["bbox"][2] >= W - 4 for l in lines):
            self.fail.append("원래 자막이 화면 끝에서 잘려 있음 (흐르는 자막의 일부만 보임) — 원문 전체 필요")
        if any(b[0] < 2 or b[2] > W - 2 for b in boxes):
            self.fail.append("글자가 화면 밖으로 넘침 (흐르는 자막을 고정 자막으로 바꿀 자리가 좁음)")
        tb = [min(b[0] for b in boxes) - pad, min(b[1] for b in boxes) - pad, max(b[2] for b in boxes) + pad,
              max(b[3] for b in boxes) + pad]
        self.text_rect = tb
        # 원래 작은 글자를 지울 영역: 다른 글자(헤드라인 등)와 겹치는 쪽은 잘라내서 그 글자는 건드리지 않음
        r0 = [int(x0) - pad, int(y0) - pad, int(x1) + pad, int(y1) + pad]
        for o in obstacles:
            if o[0] < r0[2] and o[2] > r0[0] and o[1] < r0[3] and o[3] > r0[1]:
                if (o[1] + o[3]) / 2 < (y0 + y1) / 2:
                    r0[1] = max(r0[1], int(o[3]) + 1)
                else:
                    r0[3] = min(r0[3], int(o[1]) - 1)
        self.orig_rect = r0
        # 원래 구간: 정지 배경이면 지운 배경 위에서, 움직이면 (블러로 지운) 원래 프레임 위에서 글자색 고르기
        under = plate if static else img
        reg = under[max(0, tb[1]):tb[3], max(0, tb[0]):tb[2]]
        ink, how = pick_ink(fg, reg, self.pal, self.target_c)
        self.need_local_fade = ink is None
        if ink is None:
            ink = fg
        self.ink, self.how = ink, how
        self.info = {"card": card["id"], "text_source": "원본 글자 그대로" if self.pixel else "OCR", "font": fonts.name(weight), "h_before_px": h0, "h_after_px": round(h_target, 1),
                     "size_factor": round(h_target / h0, 2), "lines": len(text_lines), "fg": fg, "ink": ink,
                     "ink_how": how, "center": bool(center), "static_bg": bool(static)}
        m = Image.new("L", (W, H), 0)
        ImageDraw.Draw(m).rectangle(self.orig_rect, fill=255)
        m = m.filter(ImageFilter.GaussianBlur(max(2, pad * 0.3)))
        patch = Image.fromarray(plate).convert("RGBA")
        patch.putalpha(m)
        main = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if static and not self.keep_orig:
            main.alpha_composite(patch)
        if self.need_local_fade:      # 글자색만으로 안 되면 외곽선 (배경은 덮지 않음)
            main.alpha_composite(self.outline_layer(ink, np.median(reg.reshape(-1, 3), axis=0)))
            self.how = "글자에 얇은 외곽선 (방송 자막 방식, 배경은 그대로)"
            self.info["ink_how"] = self.how
        else:
            main.alpha_composite(self.text_layer(ink))
        self.main = main

    def outline_layer(self, ink, bg, dx=0, dy=0):
        """박스 없이 글자 테두리만: 방송 자막처럼 얇은 외곽선 + 부드러운 그림자 (배경 색조를 어둡게/밝게 한 색)."""
        txt = self.text_layer(ink, dx, dy)
        a = txt.getchannel("A")
        # 외곽선 두께는 글자 크기에 비례 (작은 글자에 2px 외곽선을 두르면 글자 사이가 메워져 어두운 띠가 됨)
        r = max(1, min(int(round(self.size[1] / 540)), int(round(self.info.get("h_after_px", 24) / 9))))
        big_txt = self.info.get("h_after_px", 24) >= 15      # 15px 이상은 원래 세기, 작은 글자는 얇게 (글자 사이가 메워져 띠가 되지 않게)
        grown = a.filter(ImageFilter.MaxFilter(2 * r + 1)).filter(ImageFilter.GaussianBlur(r * (0.8 if big_txt else 0.5)))
        col = fit_ink([int(v) for v in bg], ink, self.target_c * 1.4)
        lay = Image.new("RGBA", self.size, tuple(int(v) for v in col) + (0,))
        lay.putalpha(grown.point(lambda v: min(255, int(v * (1.6 if big_txt else 1.3)))))
        lay.alpha_composite(txt)
        return lay

    def text_layer(self, ink, dx=0, dy=0):
        """글자 층: 원본 글자 조각은 색만 (ink - 원래색)만큼 옮겨 붙이고, 덧붙인 문구는 같은 색 글꼴로."""
        W, H = self.size
        rgb = np.zeros((H, W, 3), float)
        al = np.zeros((H, W, 1), float)
        shift = np.array(ink, float) - np.array(self.fg, float)
        for x, y, t in self.rows:
            if isinstance(t, tuple):
                xx = x + dx
                exact = len(t) == 4                       # 원래 자리 그대로: 조각마다 원래 x
                for w in t[1]:
                    hh, ww = w["a"].shape
                    if exact and w.get("xa") is not None:
                        xx = w["xa"] + dx
                    yy, x_ = int(round(y + dy - w["pad"])), int(round(xx))
                    ya, xa, yb, xb = max(0, yy), max(0, x_), min(H, yy + hh), min(W, x_ + ww)
                    if yb > ya and xb > xa:
                        a_ = w["a"][ya - yy:yb - yy, xa - x_:xb - x_][..., None]
                        c_ = np.clip(w["c"][ya - yy:yb - yy, xa - x_:xb - x_] + shift, 0, 255)
                        keep = a_ > al[ya:yb, xa:xb]
                        rgb[ya:yb, xa:xb] = np.where(keep, c_, rgb[ya:yb, xa:xb])
                        al[ya:yb, xa:xb] = np.maximum(al[ya:yb, xa:xb], a_)
                    xx += ww + self.sp
        lay = Image.fromarray(np.concatenate([rgb, al * 255], axis=2).clip(0, 255).astype(np.uint8), "RGBA")
        dd = ImageDraw.Draw(lay)
        for x, y, t in self.rows:
            if not isinstance(t, tuple):
                dd.text((x + dx, y + dy), t, font=self.font, fill=tuple(int(v) for v in ink) + (255,))
        return lay

    def local_fade(self, bg, dx=0, dy=0):
        """마지막 수단: 글자 바로 뒤만 원래 톤을 부드럽게 가라앉힘 (가장자리가 보이지 않게 넓게 흐림)."""
        W, H = self.size
        col = fit_ink([int(v) for v in bg], self.fg, self.target_c * 1.35)
        tb = self.text_rect
        a = Image.new("L", (W, H), 0)
        r = int((tb[3] - tb[1]) * 0.35)
        g = max(2, int((tb[3] - tb[1]) * 0.18))
        ImageDraw.Draw(a).rounded_rectangle([tb[0] + dx - g, tb[1] + dy - g, tb[2] + dx + g, tb[3] + dy + g], radius=r, fill=242)
        a = a.filter(ImageFilter.GaussianBlur(g))
        lay = Image.new("RGBA", (W, H), tuple(int(v) for v in col) + (0,))
        lay.putalpha(a)
        return lay

    def ext_at(self, dx, dy, bg_pixels):
        """늘린 구간용: 글자를 (dx, dy)로 옮기고, 그 장면 배경에 맞춰 글자색을 다시 고름."""
        ink, how = pick_ink(self.fg, bg_pixels, self.pal, self.target_c)
        W, H = self.size
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        if ink is None:
            ink, how = self.fg, "글자에 얇은 외곽선 (방송 자막 방식, 배경은 그대로)"
            lay.alpha_composite(self.outline_layer(ink, np.median(np.asarray(bg_pixels).reshape(-1, 3), axis=0), dx, dy))
        else:
            lay.alpha_composite(self.text_layer(ink, dx, dy))
        return lay, ink, how


def free_windows(ad, rect, busy, before_t, after_t, need, pad=20):
    """같은 자막을 더 보여줄 장면 고르기. 장면마다 원래 자리 → 왼쪽·오른쪽 아래 → 위쪽 순으로 다른 글자가 없는 자리를 찾음.
    원래 구간에 가까운 장면부터 need초만큼. 반환: [(a, b, dx, dy)], 확보한 초."""
    W, H = ad["size"]
    rw, rh = rect[2] - rect[0], rect[3] - rect[1]
    m = 0.05 * W
    top_dy = 0.06 * H - rect[1]
    cx = (W - rw) / 2 - rect[0]
    offsets = [(0, 0), (m - rect[0], 0), (cx, 0), (W - m - rect[2], 0),
               (0, top_dy), (m - rect[0], top_dy), (cx, top_dy), (W - m - rect[2], top_dy)]
    blocks_by_screen = {}
    for b in ad["ocr_blocks"]:
        blocks_by_screen.setdefault(b["screen_id"], []).append(b)

    def free(sid, dx, dy):
        x0, y0, x1, y1 = rect[0] + dx - pad, rect[1] + dy - pad, rect[2] + dx + pad, rect[3] + dy + pad
        if x0 < 0 or x1 > W or y0 < 0 or y1 > H:
            return False
        return not any(bl["bbox"][0] < x1 and bl["bbox"][2] > x0 and bl["bbox"][1] < y1 and bl["bbox"][3] > y0
                       for bl in blocks_by_screen.get(sid, []) if bl.get("type") != "risk_notice")
    cands = []
    for s_ in ad["screens"]:
        a, b = s_["t_start"], s_["t_end"]
        for ba, bb in busy:           # 이미 고지가 있는 구간은 빼고
            if a < bb and b > ba:
                if a >= ba:
                    a = max(a, bb)
                if b <= bb:
                    b = min(b, ba)
        if b - a < 0.4:
            continue
        off = next(((int(dx), int(dy)) for dx, dy in offsets if free(s_["id"], dx, dy)), None)
        if off is None:
            continue
        dist = before_t - b if b <= before_t else (a - after_t if a >= after_t else 0)
        cands.append((max(dist, 0), a, b, off))
    out, got = [], 0.0
    for _, a, b, off in sorted(cands):
        if got >= need:
            break
        take = min(b - a, need - got)
        seg = (b - take, b) if b <= before_t else (a, a + take)
        out.append((round(seg[0], 2), round(seg[1], 2), off[0], off[1]))
        got += take
    return sorted(out), got


def hold_plan(ad, card_win, need, max_frac=0.6):
    """V3: 엔드 카드(정지 고지 화면)를 need초 일찍 시작. 바로 앞 컷의 끝을 그만큼 잘라내고 엔드 카드 첫 프레임으로 채움.
    음성은 그대로 → 전체 길이 그대로. 앞 컷을 max_frac 넘게 자르면 불가. 반환 (t_cut, need) 또는 None."""
    t0 = card_win[0]
    # 고지 시작 직전 화면(같은 화면에서 고지가 중간에 뜨는 경우 포함): 그 화면이 시작된 뒤 고지 전까지의 길이
    prev = [s_ for s_ in ad["screens"] if s_["t_start"] < t0 - 0.05 <= s_["t_end"] + 0.05]
    # 화면 구간 정보가 없으면(전처리가 글자 있는 화면만 나눔) 고지 앞 전체를 한 덩어리로 보고 더 보수적으로
    avail = (t0 - min(prev, key=lambda s_: t0 - s_["t_start"])["t_start"]) * max_frac if prev else t0 * 0.35
    if need > avail:
        return None
    return (round(t0 - need, 2), round(need, 2))


def inpaint_rect(img_rgba, rect, feather=4):
    """원래 작은 글자 자리를 주변 경계 픽셀로 보간해 채움 (블러는 글자의 평균 어둡기가 남아 회색 흔적이 보임).
    가장자리는 feather px만큼 부드럽게 섞음. ffmpeg delogo와 같은 방식이라 미리보기·렌더 결과가 같음."""
    from .render import erase
    W_, H_ = img_rgba.size
    x0, y0, x1, y1 = [int(v) for v in rect]
    x0, y0, x1, y1 = max(1, x0), max(1, y0), min(W_ - 1, x1), min(H_ - 1, y1)
    if x1 - x0 < 4 or y1 - y0 < 4:
        return img_rgba
    arr = np.asarray(img_rgba.convert("RGB")).copy()
    filled = arr.copy()
    erase(filled, [x0, y0, x1, y1], pad=0)
    m = np.zeros(arr.shape[:2], float)
    m[y0:y1, x0:x1] = 1.0
    if feather > 0:
        m = np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(feather))).astype(float) / 255
        m[y0 + feather:y1 - feather, x0 + feather:x1 - feather] = 1.0
    out = arr * (1 - m[..., None]) + filled * m[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8)).convert("RGBA")


def residual_ratio(before, after, boxes, cover, pad=2):
    """원래 글자 상자 중 새 글자가 덮지 않은 부분에서, 수정 후 가장자리(글자 획) 세기 ÷ 수정 전 세기.
    원래 글자가 잘 지워졌으면 작음(배경 결만 남음), 흔적이 남으면 큼. 덮지 않은 부분이 거의 없으면 None."""
    a = np.asarray(before.convert("L"), float)
    b = np.asarray(after.convert("L"), float)
    H_, W_ = a.shape
    m = np.zeros((H_, W_), bool)
    for x0, y0, x1, y1 in boxes:
        m[max(0, int(y0)):min(H_, int(y1)), max(0, int(x0)):min(W_, int(x1))] = True
    for x0, y0, x1, y1 in cover:
        m[max(0, int(y0) - pad):min(H_, int(y1) + pad), max(0, int(x0) - pad):min(W_, int(x1) + pad)] = False
    if m.sum() < 200:
        return None
    g = lambda z: np.abs(np.diff(z, axis=1, append=z[:, -1:])) + np.abs(np.diff(z, axis=0, append=z[-1:, :]))
    ga, gb = g(a)[m].mean(), g(b)[m].mean()
    return round(float(gb / max(ga, 1e-6)), 3)


def render_video(src, dst, overlays, blurs=(), hold=None):
    """overlays: [(png, [(a, b), ...])], blurs: [(rect, [(a, b)])] — 움직이는 배경의 원래 작은 글자 자리를 흐려서 지움.
    영상 길이·해상도·음성 그대로."""
    args = ["ffmpeg", "-v", "error", "-y", "-i", str(src)]
    for png, _ in overlays:
        args += ["-i", str(png)]
    chain, last, n = [], "0:v", 0
    if hold:   # (t_cut, need): [0,t_cut] + 엔드카드 첫 프레임 need초 + [t_cut+need, 끝]  (음성은 원본 그대로)
        tc, nd = hold
        t0 = tc + nd
        chain.append(f"[0:v]split=3[h0][h1][h2];[h0]trim=0:{tc:.3f},setpts=PTS-STARTPTS[ha];"
                     f"[h1]trim={t0:.3f}:{t0 + 0.05:.3f},setpts=PTS-STARTPTS,tpad=stop_mode=clone:stop_duration={nd:.3f},"
                     f"trim=0:{nd:.3f},setpts=PTS-STARTPTS[hb];[h2]trim=start={t0:.3f},setpts=PTS-STARTPTS[hc];"
                     f"[ha][hb][hc]concat=n=3:v=1:a=0,setpts=PTS-STARTPTS[vh]")
        last = "vh"
    if blurs:
        wh = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                             "-of", "csv=p=0", str(src)], capture_output=True, text=True).stdout.strip().split(",")
        VW, VH = int(wh[0]), int(wh[1])
    for k, (rect, wins) in enumerate(blurs):
        # 원래 작은 글자 자리: 매 프레임 주변 경계로 보간해 지움 (delogo — 블러처럼 회색 흔적이 남지 않음)
        x0, y0, x1, y1 = [int(v) for v in rect]
        x0, y0 = max(1, x0), max(1, y0)
        x1, y1 = min(VW - 2, x1), min(VH - 2, y1)
        w, h = x1 - x0, y1 - y0
        if w < 4 or h < 4:
            continue
        en = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in wins)
        chain.append(f"[{last}]delogo=x={x0}:y={y0}:w={w}:h={h}:show=0:enable='{en}'[vb{k}]")
        last = f"vb{k}"
    for k, (_, wins) in enumerate(overlays):
        en = "+".join(f"between(t,{a:.2f},{b:.2f})" for a, b in wins)
        out = f"v{k}"
        chain.append(f"[{last}][{k + 1}:v]overlay=0:0:enable='{en}'[{out}]")
        last = out
    args += ["-filter_complex", ";".join(chain), "-map", f"[{last}]", "-map", "0:a?", "-c:v", "libx264", "-crf", "20",
             "-preset", "veryfast", "-pix_fmt", "yuv420p", "-c:a", "copy", str(dst)]
    subprocess.run(args, check=True)
