"""수정 렌더링. 원본 픽셀은 고쳐야 하는 블록 영역 밖에서는 건드리지 않는다.

L1 recolor   : 글자 모양(원본 폰트·안티앨리어싱)은 그대로, 글자 픽셀의 밝기만 옮김
L2 retypeset : 블록을 주변 배경으로 지우고, 같은 자리·같은 정렬·같은 색·가장 비슷한 굵기로 다시 조판
L3 extend    : L2로 자리가 모자라면 고지 아래 가장 평평한 배경 줄을 늘려(seam) 공간을 만듦
"""
from pathlib import Path
import re
import warnings
import numpy as np
warnings.filterwarnings("ignore", "All-NaN slice")
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from .color import contrast, contrast_plan, delta_e, fit_ink, luminance, palette
from .measure import analyze_block, glyph_height, ink_mask, to_gray


# ---------- 공통 ----------
def erase(img, box, pad=3):
    """상자 안을 좌우·상하 바깥 픽셀의 선형 보간으로 채움 (그라데이션 배경도 자연스럽게)."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = max(0, box[0] - pad), max(0, box[1] - pad), min(W, box[2] + pad), min(H, box[3] + pad)
    L = img[y0:y1, max(0, x0 - 3):max(1, x0)].astype(float).mean(1) if x0 > 0 else None
    R = img[y0:y1, x1:min(W, x1 + 3)].astype(float).mean(1) if x1 < W else None
    T = img[max(0, y0 - 3):max(1, y0), x0:x1].astype(float).mean(0) if y0 > 0 else None
    B = img[y1:min(H, y1 + 3), x0:x1].astype(float).mean(0) if y1 < H else None
    L = L if L is not None else R
    R = R if R is not None else L
    T = T if T is not None else B
    B = B if B is not None else T
    tx = np.linspace(0, 1, x1 - x0)[None, :, None]
    ty = np.linspace(0, 1, y1 - y0)[:, None, None]
    horiz = L[:, None] * (1 - tx) + R[:, None] * tx
    vert = T[None] * (1 - ty) + B[None] * ty
    img[y0:y1, x0:x1] = np.clip((horiz + vert) / 2, 0, 255).astype(np.uint8)


def erase_flat(img, box, pad=3):
    """띠·단색·그라데이션 배경: 줄마다 '글자가 아닌 픽셀'의 중앙값으로 채움 → 옆 글자 색이 번져 생기는 세로 줄무늬가 없음.
    가로 방향으로 색이 변하는 배경은 왼쪽·오른쪽 끝 색 차이만큼 기울기를 더함."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = max(0, box[0] - pad), max(0, box[1] - pad), min(W, box[2] + pad), min(H, box[3] + pad)
    reg = img[y0:y1, x0:x1].astype(float)
    ink = ink_mask(to_gray(img[y0:y1, x0:x1]))
    k = np.pad(ink, 2)
    near = np.zeros_like(ink)
    for dy in range(5):
        for dx in range(5):
            near |= k[dy:dy + ink.shape[0], dx:dx + ink.shape[1]]
    rows = np.zeros((y1 - y0, 3))
    have = np.zeros(y1 - y0, bool)
    for r in range(y1 - y0):
        px = reg[r][~near[r]]
        if len(px) >= 8:
            rows[r] = np.median(px, axis=0)
            have[r] = True
    if not have.any():
        rows[:] = np.median(reg.reshape(-1, 3), axis=0)
    else:
        idx = np.arange(len(rows))
        for c in range(3):
            rows[:, c] = np.interp(idx, idx[have], rows[have, c])
    ker = np.ones(5) / 5
    rows = np.stack([np.convolve(np.pad(rows[:, c], 2, mode="edge"), ker, mode="valid") for c in range(3)], axis=1)
    # 칸 방향(가로 그라데이션): 칸마다 글자 아닌 픽셀 중앙값 - 전체 평균
    cols = np.zeros((x1 - x0, 3))
    chave = np.zeros(x1 - x0, bool)
    for c_ in range(x1 - x0):
        px = reg[:, c_][~near[:, c_]]
        if len(px) >= 4:
            cols[c_] = np.median(px, axis=0)
            chave[c_] = True
    if chave.sum() > 3:
        idx = np.arange(len(cols))
        for c in range(3):
            cols[:, c] = np.interp(idx, idx[chave], cols[chave, c])
        k2 = np.ones(15) / 15
        cols = np.stack([np.convolve(np.pad(cols[:, c], 7, mode="edge"), k2, mode="valid") for c in range(3)], axis=1)
        cols = cols - cols.mean(axis=0, keepdims=True)
    else:
        cols[:] = 0
    fill = rows[:, None, :] + cols[None, :, :]
    img[y0:y1, x0:x1] = np.clip(fill, 0, 255).astype(np.uint8)


def recolor(img, box, fg, bg, new_fg):
    x0, y0, x1, y1 = [int(v) for v in box]
    reg = img[y0:y1, x0:x1].astype(float)
    fg, bg, new_fg = (np.array(v, float) for v in (fg, bg, new_fg))
    d = fg - bg
    a = np.clip(((reg - bg) @ d) / max(d @ d, 1e-6), 0, 1)[..., None]
    a[a < 0.08] = 0                     # 배경 픽셀은 그대로
    img[y0:y1, x0:x1] = np.clip(reg + a * (new_fg - fg), 0, 255).astype(np.uint8)


# ---------- 폰트 ----------
class Fonts:
    """레포에 넣은 글꼴 라이브러리 (config fonts.families). 후보 = (글꼴, 굵기) 조합.
    원본 고지 글자와 '글자 폭 비율(글자 하나 폭 / 글자 높이)'·'획 굵기(잉크 밀도)'를 비교해 가장 가까운 후보를 고름."""

    def __init__(self, cfg):
        d = Path(cfg["dir"]).expanduser()
        if not d.is_absolute():
            d = Path(__file__).resolve().parents[1] / d
        self.dir = d
        self.cands = {}
        missing = []
        for fam, f in cfg["families"].items():
            if "variable" in f:
                for w in f["weights"]:
                    self.cands[f"{fam}|{w}"] = {"family": fam, "weight": w, "concept": f["concept"],
                                                "prior": f.get("prior", 0), "path": d / f["variable"], "var": w}
                missing += [] if (d / f["variable"]).exists() else [f["variable"]]
            else:
                for w, fn in f["files"].items():
                    self.cands[f"{fam}|{w}"] = {"family": fam, "weight": w, "concept": f["concept"],
                                                "prior": f.get("prior", 0), "path": d / fn, "var": None}
                    missing += [] if (d / fn).exists() else [fn]
        if missing:
            raise FileNotFoundError(f"글꼴 파일 없음: {d} / {missing} — remediation/fonts 폴더를 확인하세요")
        self.ui = str(d / cfg.get("ui", "Pretendard-Regular.otf"))
        self.paths = [self.ui]                 # 패널용 (예전 코드 호환)
        self._ratio = {}

    def load(self, key, size):
        c = self.cands[key]
        f = ImageFont.truetype(str(c["path"]), max(6, int(size)))
        if c["var"]:
            f.set_variation_by_name(c["var"])
        return f

    def name(self, key):
        c = self.cands[key]
        return f"{c['family']} {c['weight']} ({c['concept']})"

    def ink_ratio(self, key):
        """글꼴 크기 1px당 측정 글자 높이 (재측정과 같은 _glyph_height 식으로 보정)."""
        if key not in self._ratio:
            f = self.load(key, 200)
            im = Image.new("L", (2600, 320), 255)
            ImageDraw.Draw(im).text((10, 40), "※투자원금 손실 가능 설명서 필독", font=f, fill=0)
            ink = np.asarray(im) < 128
            self._ratio[key] = (glyph_height(ink.sum(1).astype(float)) or 140) / 200
        return self._ratio[key]

    def font_for(self, key, ink_h):
        return self.load(key, round(ink_h / self.ink_ratio(key)))

    @staticmethod
    def _features(ink, h, n):
        cols = np.where(ink.any(axis=0))[0]
        rows = np.where(ink.any(axis=1))[0]
        if len(cols) == 0 or len(rows) < 3:
            return None
        width = cols[-1] - cols[0] + 1
        prof = ink[rows[0]:rows[-1] + 1].sum(axis=1).astype(float)      # 세로 방향 획 분포 (글꼴 고유의 모양)
        prof = np.interp(np.linspace(0, len(prof) - 1, 24), np.arange(len(prof)), prof)
        prof = (prof - prof.mean()) / (prof.std() + 1e-6)
        return width / max(n * h, 1), ink.sum() / max(width * h, 1), prof

    def closest_weight(self, img, block):
        """원본 블록과 가장 비슷한 (글꼴, 굵기) 키."""
        x0, y0, x1, y1 = [int(v) for v in block["bbox"]]
        text = block["text"]
        n = max(len(text.replace(" ", "")), 1)
        h = block.get("h_px") or (y1 - y0)
        ink0 = ink_mask(to_gray(img[y0:y1, x0:x1]))
        f0 = self._features(ink0, h, n)
        if f0 is None:
            return "Pretendard|Regular"
        best, err = "Pretendard|Regular", 1e9
        for key, c in self.cands.items():
            if h < 22 and c["prior"] >= 0.1:
                continue        # 원본 글자가 너무 작으면 모양 비교가 불안정 → 명조·손글씨·제목용은 후보에서 뺌 (고딕만)
            f = self.font_for(key, h)
            w = int(f.getlength(text)) + 20
            im = Image.new("RGB", (w, int(h * 3)), (255, 255, 255))
            ImageDraw.Draw(im).text((5, int(h * 0.6)), text, font=f, fill=(0, 0, 0))
            # 원본(인쇄·JPEG 압축으로 살짝 번진 글자)과 같은 조건으로: 약하게 흐린 뒤 같은 잉크 판정식
            im = im.filter(ImageFilter.GaussianBlur(max(0.4, h / 40)))
            f1 = self._features(ink_mask(to_gray(np.asarray(im))), h, n)
            if f1 is None:
                continue
            # 폭: 자간 조정으로 맞출 수 있는 ±6%는 차이로 보지 않음 / 굵기 / 세로 획 분포 상관
            e_w = max(0.0, abs(f1[0] - f0[0]) / f0[0] - 0.06)
            e_d = abs(f1[1] - f0[1]) / max(f0[1], 1e-3)
            e_p = 1 - float(np.mean(f1[2] * f0[2]))
            e = e_w + 0.6 * e_d + 0.5 * e_p + c["prior"]
            if e < err:
                best, err = key, e
        return best


# ---------- 조판 ----------
def lines_of(blocks):
    """같은 줄의 블록을 묶어 원본 줄바꿈을 그대로 보존."""
    rows = []
    for b in sorted(blocks, key=lambda b: (b["bbox"][1] + b["bbox"][3]) / 2):
        cy = (b["bbox"][1] + b["bbox"][3]) / 2
        if rows and abs(cy - rows[-1]["cy"]) < 0.5 * (b["bbox"][3] - b["bbox"][1]):
            rows[-1]["bs"].append(b)
        else:
            rows.append({"cy": cy, "bs": [b]})
    out = []
    for r in rows:
        bs = sorted(r["bs"], key=lambda b: b["bbox"][0])
        out.append({"text": " ".join(b["text"] for b in bs),
                    "bbox": [min(b["bbox"][0] for b in bs), min(b["bbox"][1] for b in bs),
                             max(b["bbox"][2] for b in bs), max(b["bbox"][3] for b in bs)]})
    return out


def alignment(lines, W):
    if len(lines) >= 2:
        lefts = np.std([l["bbox"][0] for l in lines])
        cents = np.std([(l["bbox"][0] + l["bbox"][2]) / 2 for l in lines])
        rights = np.std([l["bbox"][2] for l in lines])
        if cents + 2 < lefts and rights > 3:      # 양끝 맞춤(오른끝 일정) 문단은 들여쓰기만 다른 왼쪽 정렬
            return "center"
        return "left"
    b = lines[0]["bbox"]
    return "center" if abs((b[0] + b[2]) / 2 - W / 2) < 0.04 * W else "left"


def wrap(text, font, width):
    words, out, cur = text.split(" "), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if font.getlength(t) <= width or not cur:
            cur = t
        else:
            out.append(cur)
            cur = w
    return out + ([cur] if cur else [])


def row_diff(img):
    """줄마다 바로 윗줄과의 색 차이 — 가로 구간별 평균의 최댓값 (한쪽 사진·모서리도 잡음). 길이 H-1."""
    a = img.astype(np.int16)
    col = np.abs(a[1:] - a[:-1]).mean(axis=2)
    W = col.shape[1]
    win = max(8, W // 24)
    if W <= win:
        return col.mean(axis=1)
    cs = np.concatenate([np.zeros((col.shape[0], 1)), np.cumsum(col, axis=1)], axis=1)
    return ((cs[:, win:] - cs[:, :-win]) / win).max(axis=1)


def seam_score(img, y, k=4):
    """y줄을 늘렸을 때 티가 나는 정도 = 위아래 k줄과의 색 차이. 폭 전체 평균이 아니라 가로 구간별 최댓값
    (사진·둥근 모서리가 한쪽에만 걸려도 그 구간이 늘어나 줄무늬가 생기므로)."""
    a = img[max(0, y - k):y + k + 1].astype(float)
    col = np.abs(a - img[y].astype(float)).mean(axis=(0, 2))
    win = max(8, img.shape[1] // 24)
    if len(col) <= win:
        return float(col.mean())
    cs = np.concatenate([[0], np.cumsum(col)])
    return float(((cs[win:] - cs[:-win]) / win).max())


def flattest_row(img, y_from, y_to, blocked=(), span=None):
    """y_from~y_to 중 가장 평평한 줄. blocked: 지나가면 안 되는 요소(로고·사진·다른 글자) 상자 —
    그 높이의 줄을 늘리면 요소가 세로로 늘어나므로 후보에서 뺌."""
    y_from, y_to = int(max(4, y_from)), int(min(y_to, img.shape[0] - 5))
    if y_from >= y_to:
        return min(max(4, y_from), img.shape[0] - 5)
    ys = [y for y in range(y_from, y_to) if not seam_hits(img, y, blocked, span=span)]
    return min(ys or range(y_from, y_to), key=lambda y: seam_score(img, y) + (0 if ys else 1e3))


def seam_hits(img, y, blocked, thr=6.0, span=None):
    """y줄을 늘렸을 때 실제로 일그러지는 요소가 있는지: 요소 상자 안에서 그 줄이 위아래 줄과 다르면(글자·사진 결) 일그러짐.
    세로선·단색 면처럼 위아래가 같은 부분은 늘려도 티가 안 남."""
    H, W = img.shape[:2]
    for b in blocked:
        if not (b[1] - 1 <= y <= b[3] + 1):
            continue
        # 길이가 정해진 요소(로고·아이콘·글자)는 위아래가 같아 보여도 늘리면 길어짐 → 무조건 막음.
        # 고지 문단 위아래로 한참 이어지는 테두리·옆 단만, 그 줄이 위아래와 같을 때 허용
        x0, x1 = max(0, int(b[0])), min(W, int(b[2]))
        if x1 - x0 < 2:
            continue
        continuing = span is not None and b[1] < min(span[0], y - 3 * span[2]) and b[3] > y + span[2]
        if not continuing:
            # 요소 상자는 대략적임 → 그 줄의 그 구간에 실제 요소 픽셀(배경과 다른 색)이 있을 때만 막음
            seg = img[y, x0:x1].astype(float)
            bgc = np.median(seg, axis=0)
            if int((np.abs(seg - bgc).sum(axis=1) > 45).sum()) >= 2:
                return True
            continue
        a = img[max(0, y - 4):y + 5, x0:x1].astype(float)
        if float(np.abs(a - img[y, x0:x1].astype(float)).mean()) > thr:
            return True
    return False


def insert_rows(img, y, n):
    """y번째 줄(평평한 배경)을 n번 반복해 끼워 넣음 — 아래 내용은 그대로 아래로 밀림."""
    return np.concatenate([img[:y], np.repeat(img[y:y + 1], n, axis=0), img[y:]], axis=0)


# ---------- 원본 글자 픽셀 재배치 (다시 쓰지 않고 원본 글자 이미지를 키워 배치) ----------
from PIL import ImageFont as _IF
_REF_FONT = _IF.truetype(str(__import__("pathlib").Path(__file__).resolve().parents[1] / "fonts" / "Pretendard-Regular.otf"), 40)


def extract_words(img, line_bbox, h0, text=None):
    """한 줄의 원본 글자를 단어 조각으로 잘라 (알파, 색) 형태로 꺼냄. 배경이 평평해야 깨끗함.
    반환: [{"a": 알파(h,w), "c": 색(h,w,3), "pad": 위쪽 여백}] 또는 None(배경이 얼룩짐)."""
    H, W = img.shape[:2]
    x0, y0, x1, y1 = [int(v) for v in line_bbox]
    pad = max(2, int(0.15 * h0))          # 위아래 이웃 줄 글자가 섞이지 않게 줄 상자에 가깝게
    ys, ye, xs, xe = max(0, y0 - pad), min(H, y1 + pad), max(0, x0 - 2), min(W, x1 + 2)
    reg = img[ys:ye, xs:xe].astype(float)
    if reg.size == 0:
        return None
    ink = ink_mask(to_gray(img[ys:ye, xs:xe]))
    k = np.pad(ink, 1)
    near = ink | k[:-2, 1:-1] | k[2:, 1:-1] | k[1:-1, :-2] | k[1:-1, 2:]
    bgp = reg[~near]
    if len(bgp) < 20:
        return None
    # 배경 모델: 줄(행)마다 중앙값 + 열 보정 → 세로·가로 그라데이션 배경도 글자만 깨끗이 분리
    g_med = np.median(bgp, axis=0)
    rowbg = np.array([np.median(reg[r][~near[r]], axis=0) if (~near[r]).sum() >= 5 else g_med
                      for r in range(reg.shape[0])])
    res = reg - rowbg[:, None, :]
    resm = np.where(near[..., None], np.nan, res)
    colc = np.nan_to_num(np.nanmedian(resm, axis=0)) if (~near).any(axis=0).any() else np.zeros(reg.shape[1:])
    bg = rowbg[:, None, :] + colc[None, :, :]
    if np.abs(reg - bg)[~near].sum(axis=1).mean() > 40:   # 모델로도 설명 안 되는 얼룩(사진 질감) → 픽셀 재배치 불가
        return None
    dist = np.abs(reg - bg).sum(axis=2)
    full = np.percentile(dist[ink], 90) if ink.sum() > 10 else dist.max()
    a = np.clip(dist / max(full, 1.0), 0, 1)
    a[a < 0.06] = 0
    # 이 줄 자신의 글자 띠만 남김: 줄 가운데를 포함하는 '글자 있는 행'의 연속 구간 (위아래 이웃 줄 조각 제거)
    rowp = (a > 0.3).sum(axis=1).astype(float)
    if rowp.max() > 0:
        on = rowp >= 0.04 * rowp.max()
        c_ = int(np.clip((y0 + y1) / 2 - ys, 0, len(on) - 1))
        if not on[c_]:
            near_on = np.nonzero(on)[0]
            c_ = int(near_on[np.argmin(np.abs(near_on - c_))])
        top_, bot_ = c_, c_
        while top_ > 0 and on[top_ - 1]:
            top_ -= 1
        while bot_ < len(on) - 1 and on[bot_ + 1]:
            bot_ += 1
        keep = np.zeros(len(on), bool)
        keep[max(0, top_ - 1):bot_ + 2] = True
        a[~keep] = 0
    c = bg + (reg - bg) / np.maximum(a, 1e-3)[..., None]
    c = np.clip(np.where(a[..., None] > 0, c, bg), 0, 255)
    cols = (a > 0.3).any(axis=0)
    # 단어 경계: OCR 문구의 띄어쓰기 수만큼 가장 넓은 틈 (한글은 한 글자 안 ㅇ|ㅣ 틈이 단어 틈만큼 넓을 때가 있어
    # 고정 기준으로 자르면 '이|익금'처럼 글자가 찢어짐). 문구가 없으면 글자 높이의 28% 기준.
    nz = np.nonzero(cols)[0]
    if len(nz) == 0:
        return None
    gaps, st = [], None
    for xi in range(int(nz[0]), int(nz[-1]) + 1):
        if not cols[xi] and st is None:
            st = xi
        if cols[xi] and st is not None:
            gaps.append((xi - st, st, xi)); st = None
    # 단어 경계: OCR 문구에서 띄어쓰기의 위치를 글자 폭 비율로 예측하고, 그 자리에 가장 가까운 실제 틈에서만 자름.
    # (작은 글씨는 단어 틈과 글자 안 틈(ㅇ|ㅣ)의 폭이 비슷해 폭만으로 고르면 '이|익금'처럼 찢어짐)
    big = []
    if text and text.strip() and gaps:
        t_ = text.strip()
        L = _REF_FONT.getlength(t_) or 1.0
        x_a, x_b = float(nz[0]), float(nz[-1] + 1)
        tol = 0.6 * h0
        used = set()
        for m_ in re.finditer(r"\s+", t_):
            px_ = x_a + (x_b - x_a) * (_REF_FONT.getlength(t_[:m_.start()]) + _REF_FONT.getlength(m_.group()) / 2) / L
            cand_ = [g for g in gaps if g not in used and abs((g[1] + g[2]) / 2 - px_) <= tol]
            if cand_:
                g = max(cand_, key=lambda g: (g[0], -abs((g[1] + g[2]) / 2 - px_)))
                used.add(g); big.append(g)
    elif gaps:
        big = [g for g in gaps if g[0] >= max(2, int(0.28 * h0))]
    cuts = sorted((g[1], g[2]) for g in big)
    words, start = [], int(nz[0])
    for g0, g1 in cuts:
        words.append((start, g0)); start = g1
    words.append((start, int(nz[-1]) + 1))
    out = [{"a": a[:, s0:s1], "c": c[:, s0:s1], "pad": y0 - ys, "xa": xs + s0} for s0, s1 in words if s1 - s0 >= 2]
    return out or None


def split_word(w, max_w):
    """한 조각이 줄 폭보다 넓으면 글자 사이(실제로 비어 있는 세로줄 2개 이상)에서만 나눔.
    글자 안을 자르면 글자가 찢어지므로(이|익금), 깨끗한 틈이 없으면 None → 원본 글자 재배치 포기.
    나뉜 뒤 조각은 join=True (같은 줄에 이어 놓을 때 단어 사이 간격을 넣지 않음)."""
    max_w = max(8, max_w)
    out, cur = [], w
    while cur["a"].shape[1] > max_w:
        colsum = cur["a"].sum(axis=0)
        thr = 0.02 * colsum.max()
        empty = colsum <= thr
        # 빈 세로줄 묶음(틈)을 찾고, 그중 가장 넓은 틈에서 자름 — 한글은 한 글자 안(ㅇ|ㅣ)에도 좁은 틈이 있으므로
        # 글자 높이의 22% 이상 되는 틈(단어·글자 사이)만 인정, 없으면 None
        h_ = max(1, int((cur["a"].max(axis=1) > 0.3).sum()))
        runs, st = [], None
        for x in range(len(empty)):
            if empty[x] and st is None:
                st = x
            if (not empty[x] or x == len(empty) - 1) and st is not None:
                runs.append((st, x)); st = None
        lo_x = max(2, int(max_w * 0.3))
        ok_runs = [(b - a, a, b) for a, b in runs if lo_x <= (a + b) // 2 < max_w and b - a >= max(2, 0.22 * h_)]
        if not ok_runs:
            return None
        wid = max(r[0] for r in ok_runs)
        _, a_, b_ = max(r for r in ok_runs if r[0] >= 0.7 * wid)    # 넓은 틈 중 가장 오른쪽 (줄을 꽉 채움)
        cut = (a_ + b_) // 2
        out.append({"a": cur["a"][:, :cut], "c": cur["c"][:, :cut], "pad": cur["pad"], "join": cur.get("join", False)})
        cur = {"a": cur["a"][:, cut:], "c": cur["c"][:, cut:], "pad": cur["pad"], "join": True}
    out.append(cur)
    return [o for o in out if o["a"].shape[1] > 1]


def ink_color(words):
    """원본 글자 조각들의 대표 글자색 (덧붙이는 문구도 같은 색으로)."""
    px = np.concatenate([w["c"][w["a"] > 0.8] for w in words if (w["a"] > 0.8).any()] or [np.zeros((1, 3))])
    return [int(v) for v in np.median(px, axis=0)]


def scale_word(w, s):
    if abs(s - 1) < 1e-6:          # 크기 그대로면 다시 샘플링하지 않음 (샤프닝이 옅은 알파를 조각 전체에 퍼뜨려 상자가 보임)
        return {"a": w["a"].copy(), "c": w["c"].copy(), "pad": w["pad"], "join": w.get("join", False), "xa": w.get("xa")}
    hh, ww = w["a"].shape
    nw, nh = max(1, int(round(ww * s))), max(1, int(round(hh * s)))
    a = np.asarray(Image.fromarray((w["a"] * 255).astype(np.uint8)).resize((nw, nh), Image.LANCZOS)
                   .filter(ImageFilter.UnsharpMask(radius=1.2, percent=60, threshold=2))).astype(float) / 255
    a[a < 0.05] = 0
    c = np.asarray(Image.fromarray(w["c"].astype(np.uint8)).resize((nw, nh), Image.LANCZOS)).astype(float)
    return {"a": a, "c": c, "pad": w["pad"] * s, "join": w.get("join", False),
            "xa": w.get("xa") if abs(s - 1) < 1e-6 else None}


def paste_word(arr, w, x, y, shift):
    """글자 조각을 (x, y: 글자 윗선)에 합성. shift: 색 밝기 조정량(색상 유지, 원래 강조색 차이는 그대로)."""
    H, W = arr.shape[:2]
    hh, ww = w["a"].shape
    yy, xx = int(round(y - w["pad"])), int(round(x))
    ya, xa = max(0, yy), max(0, xx)
    yb, xb = min(H, yy + hh), min(W, xx + ww)
    if yb <= ya or xb <= xa:
        return
    a = w["a"][ya - yy:yb - yy, xa - xx:xb - xx][..., None]
    c = np.clip(w["c"][ya - yy:yb - yy, xa - xx:xb - xx] + shift, 0, 255)
    arr[ya:yb, xa:xb] = arr[ya:yb, xa:xb] * (1 - a) + c * a


def retypeset(img, target, blocks, obstacles, fonts, th, ladder, mcfg, extra=(), mode="keep"):
    """extra: ① 내용 수정으로 문단 끝에 덧붙일 문장들 (같은 폰트·색·정렬로)."""
    """한 문단을 다시 조판. 반환: (새 이미지, 그린 줄 bbox들, 정보)."""
    H, W = img.shape[:2]
    lines = lines_of(blocks)
    big = max(blocks, key=lambda b: len(b["text"]))
    probe = analyze_block(img, big["bbox"], mcfg)
    fg, bg = probe["fg_rgb"] or [40, 40, 40], probe["bg_rgb"] or [255, 255, 255]
    weight = target.get("font_key") or fonts.closest_weight(img, big)   # 광고 하나에 글꼴 하나
    align = alignment(lines, W)

    x0 = min(l["bbox"][0] for l in lines)
    x1 = max(l["bbox"][2] for l in lines)
    y0 = min(l["bbox"][1] for l in lines)
    y1 = max(l["bbox"][3] for l in lines)
    # 가로 범위: 원래 단(column)에서 시작해, 같은 높이의 다른 요소(로고 등)나 원래 여백에 닿을 때까지만 넓힘
    margin = max(8, min(x0, W - x1))
    sit0 = target.get("situation") or {}
    band0 = sit0.get("band") if sit0.get("container") in ("footer", "box", "plain") and sit0.get("background") != "photo" else None
    # 글자가 커지면 아래로 길어지므로, 원래 문단 줄만이 아니라 늘어날 범위 전체에서 옆 요소(로고·QR)를 피함
    y_reach = max(y1 + 3 * target["target_h_px"], band0[3] if band0 else y1)
    # 덧붙이기만 하면(크기 그대로) 새 글자는 원래 줄 아래에만 생김 → 그 아래 행들만 봄
    append_only = bool(extra) and target["target_h_px"] <= target["h_px"] * 1.02
    if append_only:
        # 원래 줄과 같은 높이의 요소(같은 줄의 다른 글자 조각)는 새 줄과 안 만남.
        # 단(column) = 원래 줄 + 같은 높이로 이어지는 조각들의 가로 범위.
        # 그 단 바로 아래 요소(로고 등)는 공간을 늘리면 함께 밑으로 밀리므로 옆 벽이 아님 → 세로 한도로만 다룸
        frag = [o for o in obstacles if y0 - 2 <= (o[1] + o[3]) / 2 <= y1 + 2]
        cx0 = min([x0] + [o[0] for o in frag]); cx1 = max([x1] + [o[2] for o in frag])
        same_row = [o for o in obstacles if o[1] < y_reach and (o[1] + o[3]) / 2 > y1
                    and not (o[1] > y1 and o[0] < cx1 and o[2] > cx0)]
    else:
        same_row = [o for o in obstacles if o[1] < y_reach and o[3] > y0]
    gap = 0.8 * target["h_px"]
    # 같은 줄 범위의 요소(QR·로고·박스)를 전체 폭에서 빼고, 원래 글자 범위와 가장 많이 겹치는 빈 구간을 씀
    # (요소가 문단 사각형 안쪽에 있어도 피함)
    cuts = sorted((o[0] - gap, o[2] + gap) for o in same_row)
    free, cur = [], margin - 1
    for c0, c1 in cuts:
        if c0 > cur:
            free.append((cur, c0))
        cur = max(cur, c1)
    if cur < W - margin + 1:
        free.append((cur, W - margin + 1))
    span_ = max(free, key=lambda iv: (min(iv[1], x1) - max(iv[0], x0), iv[1] - iv[0])) if free else (margin - 1, W - margin + 1)
    left_wall, right_wall = span_[0] + 1, span_[1] - 1
    x0, x1 = max(x0, left_wall), min(x1, right_wall)
    if align == "center":
        half = min((x0 + x1) / 2 - left_wall, right_wall - (x0 + x1) / 2)
        avail_l, avail_r = (x0 + x1) / 2 - max(half, (x1 - x0) / 2), (x0 + x1) / 2 + max(half, (x1 - x0) / 2)
    else:
        avail_l, avail_r = x0, max(x1, right_wall)
    avail_r = min(avail_r, W - max(8, 0.02 * W))
    h0 = target["h_px"]
    tops = [l["bbox"][1] for l in lines]
    pitch_ratio = float(np.median(np.diff(tops))) / h0 if len(lines) > 1 else 1.55
    pitch_ratio = float(np.clip(pitch_ratio, 1.3, 2.2))

    # 원본 글자 픽셀 재배치가 가능한지 (배경이 평평하고 원래 글자가 너무 작지 않음, 원문 입력이 없을 때)
    words_by_line = None
    glyph_h = None
    s_ = target["target_h_px"] / max(h0, 1)
    px_skip = None
    if target.get("text_override"):
        px_skip = "원문 입력"
    elif target.get("_no_px"):
        px_skip = "원본 글자 재배치안이 검사 불합격 → 같은 계열 글꼴로 다시 씀"
    elif h0 < 8:
        px_skip = f"원본 글자 높이 {h0}px < 8"
    elif s_ > 2.4:
        px_skip = f"확대 배율 {s_:.2f} > 2.4"
    else:
        wl = [extract_words(img, l["bbox"], h0, l.get("text")) for l in lines]
        if all(w is not None for w in wl):
            words_by_line = [[scale_word(w, s_) for w in ws] for ws in wl]
        else:
            px_skip = f"글자 뒤 배경이 고르지 않은 줄 {sum(w is None for w in wl)}/{len(wl)}"
    # 문단 전체를 한 번에 지움 (블록마다 지우면 이웃 글자가 보간에 섞여 줄무늬가 남음)
    # 문구 추가만 하고 크기는 그대로면 원본은 건드리지 않고 아래에 이어 씀 (글머리표·표 등 원본 그래픽 보존)
    if not append_only:
        # 고지 줄만 지움 (문단 사각형 전체를 지우면 그 안의 도장·로고·굵은 머리말 같은 다른 요소까지 사라짐)
        er = erase if (target.get("situation") or {}).get("background") == "photo" else erase_flat
        for l in lines:
            er(img, [int(v) for v in l["bbox"]], pad=max(2, int(0.2 * h0)))

    new_h = target["target_h_px"]
    font = fonts.font_for(weight, new_h)
    # 원문 문구가 입력돼 있으면 OCR 대신 그 문구로 (줄바꿈은 원문 그대로)
    src_text = target.get("text_override") or (target.get("text_fallback") if words_by_line is None else None)
    src_lines = src_text.split("\n") if src_text else [l["text"] for l in lines]
    text_lines = [t for l in src_lines for t in wrap(l, font, avail_r - avail_l)]
    if words_by_line is not None:
        # 원래 줄이 그대로 들어가면 원래 줄 구조 유지, 아니면 단어 조각을 이어서 다시 흘림
        space = 0.3 * new_h
        maxw = avail_r - avail_l
        parts = [[split_word(w, maxw) for w in ws] for ws in words_by_line]
        if any(p is None for ps in parts for p in ps):
            words_by_line, px_skip = None, "단어 조각이 줄 폭보다 넓고 글자 사이 틈이 없음 (자르면 글자가 찢어짐)"
            src_text = target.get("text_override") or target.get("text_fallback")
            src_lines = src_text.split("\n") if src_text else [l["text"] for l in lines]
            text_lines = [t for l in src_lines for t in wrap(l, font, avail_r - avail_l)]
        else:
            words_by_line = [[p for ps in pl for p in ps] for pl in parts]
    if words_by_line is not None:
        fg = ink_color([w for ws in words_by_line for w in ws])      # 덧붙이는 문구·대비 계산도 원본 글자색 기준
        # 실제 글자 세로 범위(받침·기호 포함)로 줄 간격 하한
        ext = [np.nonzero(w["a"].max(axis=1) > 0.3)[0] for ws in words_by_line for w in ws]
        ext = [e[-1] - e[0] + 1 for e in ext if len(e)]
        glyph_h = float(max(ext)) if ext else new_h * 1.2            # 가장 큰 글자(굵은 줄 포함) 기준
        pitch_ratio = max(pitch_ratio, 1.12 * glyph_h / new_h)
        widths = [sum(w["a"].shape[1] for w in ws) + space * (len(ws) - 1) for ws in words_by_line]
        if all(l["bbox"][0] + wd <= avail_r for l, wd in zip(lines, widths)):
            # 원래 줄이 각자 시작 위치에서 다 들어가면 줄 구조·들여쓰기까지 그대로
            text_lines = [("px", ws, l["bbox"][0]) for ws, l in zip(words_by_line, lines)]
        else:
            text_lines, cur, cw = [], [], 0.0
            for w in [w for ws in words_by_line for w in ws]:
                ww = w["a"].shape[1]
                if cur and cw + (0 if w.get("join") else space) + ww > avail_r - avail_l:
                    text_lines.append(("px", cur)); cur, cw = [], 0.0
                cw += (0 if (not cur or w.get("join")) else space) + ww
                cur.append(w)
            if cur:
                text_lines.append(("px", cur))
    if append_only:
        text_lines = []
    n_orig = len(text_lines)
    add_gap = 0.0
    # 덧붙이는 문구: 【 】 전각 괄호는 글꼴마다 옆 여백이 커서 벌어져 보임 → [ ]로, 겹친 공백은 하나로
    extra = [re.sub(r"\s+", " ", e.replace("【", "[").replace("】", "]")).strip() for e in extra]
    text_lines += [t for e in extra for t in wrap(e, font, avail_r - avail_l)]
    pitch = new_h * pitch_ratio
    # 덧붙이는 문구는 같은 단의 가장 아래 고지 줄 밑에 (다른 고지 문단이 아래에 이어지면 그 밑으로)
    col_below = [o for o in obstacles if o[0] < x1 and o[2] > x0 and o[1] >= y1 - 2 and o[1] - y1 < 2.5 * h0
                 and (o[3] - o[1]) <= 1.8 * h0]        # 같은 크기의 고지 줄만 (로고·그래픽 밑으로 가지 않게)
    last_bottom = max([y1] + [o[3] for o in col_below]) if append_only else y1
    frame_y = None
    if extra:
        # 원래 고지 아래로 가로 테두리(얇은 선)가 있으면 그 안쪽에만 덧붙임 (테두리 밖 여백에 놓이지 않게)
        cx0_, cx1_ = int(max(0, x0)), int(min(W, x1))
        ref_ = np.median(img[int(y0):int(last_bottom) + 1, cx0_:cx1_].reshape(-1, 3).astype(float), axis=0)
        for yb_ in range(int(last_bottom) + 2, int(min(H - 1, last_bottom + 4 * pitch_ratio * h0))):
            row_ = img[yb_, cx0_:cx1_].astype(float)
            if (np.abs(row_ - ref_).sum(axis=1) > 60).mean() > 0.6:
                frame_y = yb_
                break
    top = (last_bottom + max(pitch - h0, 0.5 * h0)) if append_only else y0
    # 원래 줄 다음에 덧붙이는 문구는 반 줄 정도 띄움 (본문에 붙어 보이지 않게)
    add_gap = 0.4 * new_h if (extra and n_orig and not append_only) else 0.0
    block_h = pitch * (len(text_lines) - 1) + new_h * 1.6 + add_gap
    # 자리 확인: 아래쪽 첫 장애물(다른 텍스트 블록) 또는 원본 하단 여백
    below = [o[1] for o in obstacles if o[1] >= y1 - 2 and o[0] < avail_r and o[2] > avail_l]
    limit = min(below) - 0.6 * h0 if below else H - max(0.0, min(H - y1, 0.04 * H))
    band_bottom = None
    if band0:
        # 띠·박스 안 고지는 띠 아래 끝을 넘지 않음 (모자라면 띠 안에서 줄을 늘려 띠 자체가 길어짐).
        # 띠 끝은 지운 뒤 이미지에서 직접 잼: 고지 자리 배경색과 같은 줄이 이어지는 데까지
        cx0, cx1 = int(max(0, x0)), int(min(W, x1))
        band_col = np.median(img[int(y0):int(y1), cx0:cx1].reshape(-1, 3).astype(float), axis=0)
        yb = int(y1)
        while yb + 1 < H and np.abs(np.median(img[yb + 1, cx0:cx1].astype(float), axis=0) - band_col).sum() < 45:
            yb += 1
        limit = min(limit, yb - 0.5 * h0)
        band_bottom = yb
    if frame_y is not None:
        limit = min(limit, frame_y - 0.5 * h0)
        band_bottom = min(band_bottom or frame_y, frame_y - 1)
    need = top + block_h - limit
    grow = 0
    info = {"text_source": "원문 입력" if target.get("text_override") else ("원본 글자 그대로" if words_by_line is not None
                                                                     else ("VLM 문구" if target.get("text_fallback") else "OCR")), "px_skip": px_skip, "avail": [int(avail_l), int(avail_r), int(x0), int(x1)], "span": [int(v) for v in span_], "cuts": [[int(v) for v in o] for o in same_row], "y1": int(y1), "font": fonts.name(weight), "align": align, "lines": len(text_lines), "orig_lines": len(lines),
            "size_factor": round(new_h / h0, 2), "level": "L2"}
    if new_h / h0 > ladder["max_size_factor"]:
        info["level"] = "L4"   # 원래 디자인이 감당할 수 없는 확대 — 자동안은 참고용, 디자이너 검토
    if need > 0 and mode in ("tight", "tight+"):
        # A안: 캔버스·주변은 그대로, 줄 간격만 원본 범위 아래로 좁혀 고지 영역 안에서 해결
        pr_min = max(1.249, 1.12 * glyph_h / new_h) if words_by_line is not None else 1.249
        for pr in np.arange(pitch_ratio - 0.05, pr_min, -0.05):
            pitch = new_h * pr
            top = (last_bottom + max(pitch - h0, 0.5 * h0)) if append_only else y0
            block_h = pitch * (len(text_lines) - 1) + new_h * 1.6 + add_gap
            need = top + block_h - limit
            if need <= 0:
                break
        info["pitch_ratio"] = (round(pitch_ratio, 2), round(pitch / new_h, 2))
        if need > 0:
            info["short_px"] = int(np.ceil(need))     # 이만큼 자리가 모자람 → A안만으로는 불가
    if need > 0 and mode in ("keep", "tight+"):         # 모자란 만큼만 일단 늘림 (뒤에서 B·C로 규격 복원)
        info.pop("short_px", None)
        grow = int(np.ceil(need + 0.3 * h0))
        # 고지 자신의 배경(지운 자리) 안에서 가장 평평한 줄을 늘림 → 고지 띠의 색·질감이 그대로 연장됨
        span_y = (y0 - 3 * h0, None, h0)
        blk = list(obstacles) + ([[l["bbox"][0], l["bbox"][1], l["bbox"][2], l["bbox"][3]] for l in lines] if append_only else [])
        if append_only:   # 원래 글자는 그대로 → 글자 아래 띠 안의 줄을 늘림 (띠 밖 흰 여백을 늘리면 덧붙인 줄이 띠 밖에 놓임)
            lo_, hi_ = int(y1) + 2, max(int(band_bottom or 0), int(y1 + 0.6 * pitch))
            if frame_y is not None:
                hi_ = min(hi_, frame_y - 1)
            seam = flattest_row(img, lo_, max(lo_ + 1, hi_), blk, span_y)
        else:
            seam = flattest_row(img, y0, y1 + 1, blk, span_y)
            if seam_hits(img, seam, blk, span=span_y) and band_bottom:
                seam = flattest_row(img, y0, band_bottom, blk, span_y)     # 고지 줄 높이에 로고 등이 있으면 띠 안 다른 줄
        crosses = seam_hits(img, seam, blk, span=span_y)
        info["seam_blockers"] = [[int(v) for v in b] for b in blk if b[1] - 1 <= seam <= b[3] + 1][:6]
        info["seam_score"] = round(seam_score(img, seam), 2)
        if info["seam_score"] > ladder["seam_max_diff"] or crosses:
            # 줄 전체가 평평하지 않음(옆에 다른 단·사진) → 늘리면 옆 내용이 늘어남. 자동안은 참고용
            info["level"] = "L4"
            info["note"] = "옆 단/사진/로고를 지나지 않고 늘릴 줄이 없음"
        img = insert_rows(img, seam, grow)
        info.update(level="L4" if info["level"] == "L4" else "L3", seam_y=seam, grow_px=grow)

    # 줄마다 그 아래 배경을 보고 색을 정함: 원본 글자색 그대로 → 모자라면 밝기만 이동 → 그래도 안 되면 은은한 스크림
    pil = Image.fromarray(img)
    d = ImageDraw.Draw(pil)
    asc = font.getbbox("가")[1]
    target_c = th["contrast"] * ladder["contrast_margin"]
    placed, inks, scrims = [], [], 0
    for i, t in enumerate(text_lines):
        if isinstance(t, tuple):        # 원본 글자 조각 줄
            ws = t[1]
            tw = sum(w["a"].shape[1] for w in ws) + 0.3 * new_h * sum(1 for w in ws[1:] if not w.get("join"))
            if align == "center":
                x = (avail_l + avail_r - tw) / 2
            else:
                x = t[2] if len(t) > 2 else avail_l
            y = top + i * pitch + (add_gap if i >= n_orig else 0)    # 글자 윗선
            bb = [int(x), int(y - 1), int(x + tw), int(y + new_h + 2)]
            placed.append((x, y, t, bb, i >= n_orig))
            continue
        if not t.strip():
            continue
        y = top + i * pitch - asc + (add_gap if i >= n_orig else 0)
        tw = font.getlength(t)
        x = (avail_l + avail_r - tw) / 2 if align == "center" else avail_l
        bb = [int(v) for v in d.textbbox((x, y), t, font=font)]
        placed.append((x, y, t, bb, i >= n_orig))
    arr = np.asarray(pil).astype(float)
    sit = target.get("situation") or {}
    bgm_all = np.median(arr[int(max(0, y0)):int(min(arr.shape[0], y1 + 1)), int(x0):int(x1)].reshape(-1, 3), axis=0) if x1 > x0 else bg
    inside = [bb for *_, bb, _ in placed if bb[3] > 0 and bb[1] < arr.shape[0]]
    treatment = None
    base_ink = fg
    if inside:
        ux0, uy0 = max(0, min(b[0] for b in inside)), max(0, min(b[1] for b in inside))
        ux1, uy1 = min(arr.shape[1], max(b[2] for b in inside)), min(arr.shape[0], max(b[3] for b in inside))
        reg = arr[uy0:uy1, ux0:ux1].reshape(-1, 3)
        lum = reg.astype(np.float64) @ np.array([0.299, 0.587, 0.114])
        worst = reg[lum >= np.percentile(lum, 90)].mean(0) if luminance(fg) < 0.35 else reg[lum <= np.percentile(lum, 10)].mean(0)
        bgm = np.median(reg, axis=0)
        if contrast(fg, worst) < target_c:
            band = sit.get("band")
            is_band = bool(sit.get("container") in ("footer", "box", "plain") and band and sit.get("background") != "photo")
            plan = contrast_plan(fg, worst, target_c, palette(np.clip(arr, 0, 255).astype(np.uint8)),
                                 band=is_band, photo=sit.get("background") == "photo")
            treatment = plan["label"]
            if plan["kind"] == "band":
                band_shift = fit_ink(bgm, fg, target_c, keep_polarity=True) or plan["bg"]
                bx0, by0, bx1, by1 = band
                by1 = by1 + grow if grow and by1 >= (info.get("seam_y") or 10 ** 9) else by1
                sub = arr[by0:by1 + 1, bx0:bx1 + 1]
                msk = (np.abs(sub - bgm).sum(axis=2) < 45)[..., None]
                arr[by0:by1 + 1, bx0:bx1 + 1] = np.where(msk, np.clip(sub + (np.array(band_shift) - bgm), 0, 255), sub)
                treatment += f" ΔE {delta_e(bgm, band_shift):.0f}"
            elif plan["kind"] == "tone":
                base = np.array(fit_ink(bgm, fg, target_c * 1.1, keep_polarity=True) or plan["bg"], float)
                tone_down(arr, (ux0, uy0, ux1, uy1), fg, bgm, base, int(2.2 * new_h))
            else:
                base_ink = plan["ink"]
    for x, y, t, bb, _ in placed:
        reg = arr[max(0, bb[1]):bb[3], max(0, bb[0]):bb[2]].reshape(-1, 3)
        if len(reg) == 0:            # 캔버스 밖으로 넘친 줄 (A안 공간 부족)
            inks.append(fg)
            continue
        reg = reg.astype(np.float64)
        lum = reg @ np.array([0.299, 0.587, 0.114])
        lo, hi = reg[lum <= np.percentile(lum, 10)].mean(0), reg[lum >= np.percentile(lum, 90)].mean(0)
        # 남은 차이는 글자색 밝기만 조정 (색상·명암 관계 유지, 안 되면 반전)
        ref = lo if luminance(base_ink) > luminance(lo) else hi
        inks.append(fit_ink(base_ink, ref, target_c, keep_polarity=True) or fit_ink(base_ink, ref, target_c))
    if treatment is None and any(delta_e(fg, c) > 1 for c in inks):
        treatment = "글자색 명도만 조정 (색상 유지)"
    if any(not same_side(fg, c, bgm_all) for c in inks):
        treatment = (treatment or "") + " · 일부 줄 글자 명암 반전"
    info["contrast_treatment"] = treatment
    base_img = np.clip(arr, 0, 255).astype(np.uint8)
    # 그린 뒤 재측정과 같은 식으로 재서, 기준에 못 미치는 줄은 글자색을 한 단계 더 옮겨 다시 그림
    for it in range(4):
        pil = Image.fromarray(base_img.copy())
        d = ImageDraw.Draw(pil)
        drawn, added = [], []
        canvas = np.asarray(pil).astype(float)
        for (x, y, t, bb, is_new), ink in zip(placed, inks):
            if isinstance(t, tuple):
                xx = x
                for k_, w in enumerate(t[1]):
                    if k_ and not w.get("join"):
                        xx += 0.3 * new_h
                    paste_word(canvas, w, xx, y, np.array(ink, float) - np.array(fg, float))
                    xx += w["a"].shape[1]
            drawn.append([bb[0] - 2, bb[1] - 3, bb[2] + 2, bb[3] + 3])
            added.append(is_new)
        pil = Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8))
        d = ImageDraw.Draw(pil)
        for (x, y, t, bb, is_new), ink in zip(placed, inks):
            if not isinstance(t, tuple):
                d.text((x, y), t, font=font, fill=tuple(int(v) for v in ink))
        out = np.asarray(pil)
        weak = []
        for k, bx in enumerate(drawn):
            r = analyze_block(out, bx, mcfg)
            if r["contrast_ratio"] is not None and r["contrast_ratio"] < th["contrast"] * 1.04:
                weak.append(k)
        if not weak:
            break
        for k in weak:
            reg = base_img[max(0, drawn[k][1]):drawn[k][3], max(0, drawn[k][0]):drawn[k][2]].reshape(-1, 3).astype(float)
            if len(reg) == 0:
                continue
            lum = reg.astype(np.float64) @ np.array([0.299, 0.587, 0.114])
            lo, hi = reg[lum <= np.percentile(lum, 10)].mean(0), reg[lum >= np.percentile(lum, 90)].mean(0)
            ref = lo if luminance(inks[k]) > luminance(lo) else hi
            inks[k] = fit_ink(inks[k], ref, target_c * (1.25 + 0.25 * it))
    worst = max(inks, key=lambda c: delta_e(fg, c)) if inks else fg
    info.update(fg_before=[int(v) for v in fg], fg_after=[int(v) for v in worst],
                ink_delta_e=round(delta_e(fg, worst), 1), scrim_lines=scrims, added_flags=added,
                added_lines=len(text_lines) - n_orig)
    return np.asarray(pil).copy(), drawn, info, (grow, info.get("seam_y"))


def same_side(a, b, bg):
    return (luminance(a) > luminance(bg)) == (luminance(b) > luminance(bg))


def tone_down(arr, box, fg, bgm, base, ramp):
    """고지 뒤 배경만 base 쪽으로 은은하게 옮김 (가장자리는 부드럽게, 박스 없음).
    글자 픽셀(배경→글자색 방향으로 가까운 픽셀)은 그대로 두고, 배경의 질감(사진 결)은 살린 채 밝기만 이동."""
    H, W = arr.shape[:2]
    ux0, uy0, ux1, uy1 = [int(v) for v in box]
    fy0, fy1 = max(0, uy0 - ramp), min(H, uy1 + ramp)
    fx0, fx1 = (0, W) if (ux1 - ux0) > 0.6 * W else (max(0, ux0 - ramp), min(W, ux1 + ramp))
    if H - uy1 < 4 * ramp / 2.2:
        fy1 = H
    yy = np.arange(fy1 - fy0)[:, None]
    av = np.clip(yy / max(ramp, 1), 0, 1)
    if fy1 < H:
        av = np.minimum(av, np.clip((fy1 - fy0 - yy) / max(ramp, 1), 0, 1))
    if (fx0, fx1) != (0, W):
        xx = np.arange(fx1 - fx0)[None, :]
        av = av * np.clip(np.minimum(xx, (fx1 - fx0) - xx) / max(ramp, 1), 0, 1)
    sub = arr[fy0:fy1, fx0:fx1]
    fgv, bgv = np.array(fg, float), np.array(bgm, float)
    dv = fgv - bgv
    t = np.clip(((sub - bgv) * dv).sum(axis=2) / max(float((dv * dv).sum()), 1.0), 0, 1)   # 0=배경, 1=글자
    arr[fy0:fy1, fx0:fx1] = np.clip(sub + (av * (1 - t))[..., None] * (np.array(base, float) - bgv), 0, 255)


def new_band(img, texts, fonts, th, ladder, h_px, margin):
    """고지 문단이 아예 없을 때: 광고 맨 아래 배경색을 그대로 이어 붙인 띠에 문구를 넣음."""
    H, W = img.shape[:2]
    bg = np.median(img[-max(3, H // 100):].reshape(-1, 3), axis=0).astype(int).tolist()
    font = fonts.font_for("Pretendard|Medium", h_px)
    lines = [t for e in texts for t in wrap(e, font, W - 2 * margin)]
    pitch = h_px * 1.6
    band = int(pitch * len(lines) + h_px * 1.6)
    img = insert_rows(img, H - 1, band)
    ink = fit_ink([60, 60, 60] if luminance(bg) > 0.4 else [235, 235, 235], bg, th["contrast"] * ladder["contrast_margin"])
    pil = Image.fromarray(img)
    d = ImageDraw.Draw(pil)
    asc = font.getbbox("가")[1]
    drawn = []
    for i, t in enumerate(lines):
        x, y = margin, H + h_px * 0.6 + i * pitch - asc
        d.text((x, y), t, font=font, fill=tuple(ink))
        bb = d.textbbox((x, y), t, font=font)
        drawn.append([int(bb[0]) - 2, int(bb[1]) - 3, int(bb[2]) + 2, int(bb[3]) + 3])
    return np.asarray(pil).copy(), drawn, {"level": "L3", "grow_px": band, "font": fonts.name("Pretendard|Medium"),
                                           "added_lines": len(lines), "new_band": True}


# ---------- 규격 복원: 늘린 만큼 다른 곳에서 확보해 캔버스 크기를 원본과 같게 ----------
def protected_rows(H, boxes, pad):
    keep = np.zeros(H, bool)
    for b in boxes:
        keep[max(0, int(b[1]) - pad):min(H, int(b[3]) + pad)] = True
    return keep


def redistribute(img, n, protect, max_score, partial=False, min_run=1, cap=0.7):
    """B안: 글자·인물이 없는 평평한 배경 줄(위아래와 거의 같은 줄) n개를 빼서 원래 높이로 되돌림.
    반환: (이미지, 뺀 줄 index 목록) 또는 (None, 부족한 줄 수)."""
    H = img.shape[0]
    score = np.full(H, 1e9)
    d = row_diff(img)                                   # 바로 윗줄과의 차이 (가로 구간별 최댓값)
    score[1:-1] = np.maximum(d[:-1], d[1:])
    score[protect] = 1e9
    ok = np.where(score <= max_score)[0]
    if min_run > 1 and len(ok):      # 짧은 구간(사물 경계 근처)은 빼고 길게 이어지는 고른 구간만
        rs = np.split(ok, np.where(np.diff(ok) > 1)[0] + 1)
        ok = np.concatenate([r for r in rs if len(r) >= min_run] or [np.array([], int)]).astype(int)
    if len(ok) < n and not partial:
        return None, n - len(ok)
    if len(ok) == 0:                 # 평평한 줄이 하나도 없음 (부분 회수 모드)
        redistribute.keep = 1.0
        return img.copy(), []
    # 여백 리듬 유지: 모든 평평한 구간을 같은 비율로 줄임 (한 곳만 크게 줄지 않게, 구간당 최대 70%)
    rows = []
    runs = np.split(ok, np.where(np.diff(ok) > 1)[0] + 1)
    ratio = min(cap, n / max(len(ok), 1))
    quota = {int(r[0]): min(int(len(r) * cap), int(np.ceil(len(r) * ratio))) for r in runs}
    start = {int(y): int(r[0]) for r in runs for y in r}
    capd = {int(r[0]): int(len(r) * cap) for r in runs}
    used, taken = {}, set()
    for lim in (quota, capd):            # 1차: 같은 비율, 2차: 모자라면 구간 한도(70%)까지
        for y in sorted(ok, key=lambda y: score[y]):
            if len(rows) == n:
                break
            k = start[int(y)]
            if int(y) not in taken and used.get(k, 0) < lim[k]:
                rows.append(int(y)); taken.add(int(y)); used[k] = used.get(k, 0) + 1
    redistribute.keep = 1 - max([used.get(int(r[0]), 0) / len(r) for r in runs] or [0])
    if len(rows) < n and not partial:
        return None, n - len(rows)
    return np.delete(img, rows, axis=0), sorted(rows)


def scale_visual(img, n, y_top, min_scale, xl=0, xr=None):
    """C안: 고지 위쪽 전체(비주얼·카피)를 같은 비율로 조금 줄여 n줄을 확보. 좌우 빈 곳은 가장자리 색으로 채움.
    반환: (이미지, 배율) 또는 (None, 필요한 배율)."""
    H, W = img.shape[:2]
    scale_visual.why = None
    y_top = int(y_top)
    s = (y_top - n) / max(y_top, 1)
    if s < min_scale or y_top <= n:
        return None, round(s, 3)
    xr = W if xr is None else int(xr)
    xl = int(xl)
    nh = y_top - n
    # 가장자리 검사: 바깥 띠(세로로만 눌림)와 안쪽 경계 띠에 사진·격자 같은 내용이 있으면
    # 안쪽만 줄였을 때 경계에서 어긋나고 찢어짐 → 이 방법은 쓰지 않음
    sw = max(4, int(0.012 * W))
    def _busy(x_a, x_b):
        if x_b - x_a < 1:
            return False
        strip = img[:y_top, max(0, x_a):min(W, x_b)].astype(float).mean(axis=2)
        return float(np.median(strip.std(axis=0))) > 10      # 세로 방향으로 내용이 바뀜 = 눌리면 일그러짐
    if any(_busy(a, b) for a, b in ((0, xl), (xr, W), (xl, xl + sw), (xr - sw, xr))):
        scale_visual.why = "비주얼 좌우 가장자리까지 사진·격자가 있어 축소하면 경계가 어긋남"
        return None, round(s, 3)
    scale_visual.why = None
    out = np.empty((nh, W, 3), np.uint8)
    # 바깥 여백·테두리(xl 왼쪽, xr 오른쪽)는 세로로만 눌러 선이 끊기지 않게
    if xl > 0:
        out[:, :xl] = np.asarray(Image.fromarray(img[:y_top, :xl]).resize((xl, nh), Image.LANCZOS))
    if xr < W:
        out[:, xr:] = np.asarray(Image.fromarray(img[:y_top, xr:]).resize((W - xr, nh), Image.LANCZOS))
    # 안쪽 내용(카피·비주얼)은 가로세로 같은 비율로
    iw = xr - xl
    nw = int(round(iw * s))
    small = np.asarray(Image.fromarray(img[:y_top, xl:xr]).resize((nw, nh), Image.LANCZOS))
    lpad = xl + (iw - nw) // 2
    out[:, lpad:lpad + nw] = small
    out[:, xl:lpad] = small[:, :6].mean(axis=1, keepdims=True).astype(np.uint8)
    out[:, lpad + nw:xr] = small[:, -6:].mean(axis=1, keepdims=True).astype(np.uint8)
    return np.concatenate([out, img[y_top:]], axis=0), round(s, 3)
