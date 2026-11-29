"""색 계산. 수정은 '원본 글자색의 색상(a*, b*)은 그대로 두고 밝기(L*)만' 옮기는 것이 원칙."""
import numpy as np

_M = np.array([[0.4124, 0.3576, 0.1805], [0.2126, 0.7152, 0.0722], [0.0193, 0.1192, 0.9505]])
_WHITE = np.array([0.95047, 1.0, 1.08883])


def _lin(c):
    c = np.asarray(c, float) / 255
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def luminance(rgb):
    return float(_lin(rgb) @ [0.2126, 0.7152, 0.0722])


def contrast(a, b):
    la, lb = luminance(a), luminance(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def to_lab(rgb):
    xyz = (_M @ _lin(rgb)) / _WHITE
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16 / 116)
    return np.array([116 * f[1] - 16, 500 * (f[0] - f[1]), 200 * (f[1] - f[2])])


def from_lab(lab):
    L, a, b = lab
    fy = (L + 16) / 116
    f = np.array([fy + a / 500, fy, fy - b / 200])
    xyz = np.where(f ** 3 > 0.008856, f ** 3, (f - 16 / 116) / 7.787) * _WHITE
    lin = np.clip(np.linalg.solve(_M, xyz), 0, 1)
    c = np.where(lin <= 0.0031308, lin * 12.92, 1.055 * lin ** (1 / 2.4) - 0.055)
    return np.clip(np.round(c * 255), 0, 255).astype(int)


def delta_e(a, b):
    return float(np.linalg.norm(to_lab(a) - to_lab(b)))


def fit_ink(fg, bg, target, keep_polarity=False):
    """fg와 같은 색상을 유지하며 bg 대비 target 명암비를 넘는, fg에 가장 가까운 색.
    keep_polarity: 배경보다 밝은 글자는 밝은 쪽으로만(어두운 글자는 어두운 쪽으로만) — 못 맞추면 None."""
    fg, bg = [int(v) for v in fg], [int(v) for v in bg]
    if contrast(fg, bg) >= target:
        return fg
    lab = to_lab(fg)
    best = None
    dirs = (-1, 1) if luminance(bg) > luminance(fg) else (1, -1)
    for direction in dirs[:1] if keep_polarity else dirs:
        for step in np.arange(1, 101, 0.5):
            L = lab[0] + direction * step
            if not 0 <= L <= 100:
                break
            for chroma in (1.0, 0.8, 0.6, 0.4, 0.2, 0.0):   # 색역 밖이면 채도만 조금씩 줄임
                c = from_lab([L, lab[1] * chroma, lab[2] * chroma])
                if contrast(c, bg) >= target:
                    best = [int(v) for v in c]
                    break
            if best:
                return best
    if keep_polarity:
        return None
    return [0, 0, 0] if luminance(bg) > 0.18 else [255, 255, 255]


def same_polarity(a, b, bg):
    return (luminance(a) > luminance(bg)) == (luminance(b) > luminance(bg))


def contrast_plan(fg, bg, target, pal=(), band=False, photo=False):
    """원본 디자인 결을 살리는 명암 처리 순서. 반환 {"kind", "ink", "bg", "cost", "label"}.
    ① 글자색 명도만 (밝은 글자는 밝게, 어두운 글자는 어둡게 — 명암 관계 유지)
    ② 광고에 이미 쓰인 색 중 명암 관계가 같은 색
    ③ 글자색은 그대로 두고 배경 쪽 조정: 띠·박스면 띠 명도, 아니면 고지 뒤만 은은하게 톤다운 (사진도 같음)
    ④ 마지막 수단: 글자 명암 반전 (흰 글자 → 어두운 글자 등)
    비용 = 바뀌는 색의 ΔE (+ 배경 조정은 면적이 커서 가중, 반전은 큰 벌점) → 가장 작은 것."""
    fg, bg = [int(v) for v in fg], [int(v) for v in bg]
    opts = []
    t = fit_ink(fg, bg, target, keep_polarity=True)
    if t is not None:
        opts.append({"kind": "text", "ink": t, "bg": None, "cost": delta_e(fg, t) * (1.6 if photo else 1.0),
                     "label": "글자색 명도만 조정 (색상·명암 관계 유지)"})
    for c, _ in pal:
        c = [int(v) for v in c]
        if same_polarity(c, fg, bg) and contrast(c, bg) >= target:
            opts.append({"kind": "palette", "ink": c, "bg": None, "cost": delta_e(fg, c) + 6,
                         "label": "광고에 쓰인 색으로 글자색 변경 (명암 관계 유지)"})
            break
    b = fit_ink(bg, fg, target, keep_polarity=True)
    if b is not None:
        w = 0.8 if band else (1.0 if photo else 1.3)
        opts.append({"kind": "band" if band else "tone", "ink": fg, "bg": b, "cost": delta_e(bg, b) * w,
                     "label": (f"띠·박스 색 명도 조정 (글자색 유지)" if band else
                               "고지 뒤 배경만 은은하게 톤다운 (글자색 유지)")})
    f = fit_ink(fg, bg, target)
    opts.append({"kind": "flip", "ink": f, "bg": None, "cost": delta_e(fg, f) + 60,
                 "label": "글자 명암 반전 (다른 방법으로 대비 부족)"})
    return min(opts, key=lambda o: o["cost"])


def palette(img, k=10, min_share=0.008):
    """광고에 실제로 쓰인 색 (축소 이미지를 median-cut으로 k색). 반환: [(rgb, 비율)] 비율 큰 순."""
    from PIL import Image
    im = Image.fromarray(np.asarray(img).astype(np.uint8)) if not hasattr(img, "convert") else img.convert("RGB")
    im = im.copy()
    im.thumbnail((240, 240))
    q = im.quantize(colors=k, method=Image.Quantize.MEDIANCUT)
    pal = q.getpalette()[:3 * k]
    counts = q.getcolors()
    tot = sum(c for c, _ in counts)
    out = [([pal[3 * i], pal[3 * i + 1], pal[3 * i + 2]], c / tot) for c, i in counts]
    return [(c, s) for c, s in sorted(out, key=lambda x: -x[1]) if s >= min_share]


def pick_ink(fg, bg_pixels, pal, target):
    """글자색 고르기: 원래 색 → 원래 색의 밝기(명암 관계 유지) → 명암 관계가 같은 광고 팔레트 색. 반환 (색, 방법) 또는 (None, 이유)."""
    px = np.asarray(bg_pixels, float).reshape(-1, 3)
    lum = px.astype(np.float64) @ np.array([0.299, 0.587, 0.114])
    lo = px[lum <= np.percentile(lum, 10)].mean(0)
    hi = px[lum >= np.percentile(lum, 90)].mean(0)
    ok = lambda c: min(contrast(c, lo), contrast(c, hi)) >= target
    if ok(fg):
        return [int(v) for v in fg], "원래 글자색 그대로"
    ref = lo if luminance(fg) > luminance(lo) else hi
    c = fit_ink(fg, ref, target, keep_polarity=True)      # 명암 관계 유지 (흰 글자는 흰 쪽으로)
    if c is not None and ok(c):
        return c, "글자색 명도만 조정 (명암 관계 유지)"
    mid = (lo + hi) / 2
    for c, _ in sorted(pal, key=lambda x: delta_e(fg, x[0])):
        if same_polarity(c, fg, mid) and ok(c):
            return [int(v) for v in c], "광고에 쓰인 색으로 글자색 변경"
    return None, "명암 관계를 유지한 글자색만으로는 대비 부족"
