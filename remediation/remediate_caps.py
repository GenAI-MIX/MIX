"""기존 영상 1~100번 — 유튜브 원본 없이 '고지 화면 캡처 + CSV(길이·노출 구간)'로 만드는 수정안.

1) 고지 화면: 캡처를 이미지 광고와 같은 방식으로 고침 (remediate.py --profiles video, 폰 가로 844pt 기준 A7 5.06pt·A4 0.10)
   → data/processed/remediation/video_caps/video_screen/json/VC###.json (화면 수정 결과)
2) 타임라인 (이 파일): CSV 노출 구간으로 A5(노출 ≥ 영상 1/3, 투자성만)·A6(초당 글자 수) 판정 → 모자라면
   영상 수정과 같은 방법(plan_timeline)으로 고지 구간을 늘리는 계획. 같은 JSON에 "timeline"으로 덧붙임.
   상품 유형은 VLM(예서 님 video_NNN.json)의 product_type을 씀 (investment → 투자성).

실행:
  ../.venv/bin/python remediate.py --ad-json data/processed/video_caps/json --all --profiles video_screen \\
      --out ../data/processed/remediation/video_caps --judge-dir none
  ../.venv/bin/python remediate_caps.py
"""
import argparse
import csv
import json
import re
from pathlib import Path

import yaml

from remedy import vlm
from remedy.video import plan_timeline, union_len

CODE_DIR = Path(__file__).resolve().parent
PRODUCT = {"investment": "투자성", "insurance": "보장성", "loan": "대출성", "card": "카드", "other": "기타"}


def intervals(s):
    out = []
    for a, b in re.findall(r"([\d.]+)\s*~\s*([\d.]+)", s or ""):
        out.append([float(a), float(b)])
    return out


def main():
    ap = argparse.ArgumentParser(description="기존 영상 캡처 수정안 — 타임라인")
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--csv", default="data/raw/video_caps/기존영상100_위험고지구간.csv")
    ap.add_argument("--out", default="data/processed/remediation/video_caps/video_screen")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(CODE_DIR / args.config, encoding="utf-8"))
    root = (CODE_DIR / cfg["paths"]["repo_root"]).resolve()
    th = dict(cfg["thresholds"])
    margin = cfg["ladder"]["margin"]
    meta = {r["ad_id"]: r for r in csv.DictReader(open(root / args.csv, encoding="utf-8-sig"))}
    prep = root / "data/processed/video_caps/json"
    out = root / args.out / "json"
    rows = []
    for f in sorted(out.glob("VC*.json")):
        rec = json.loads(f.read_text(encoding="utf-8"))
        m = meta.get(rec["ad_id"])
        if not m:
            continue
        ad = json.loads((prep / f.name).read_text(encoding="utf-8"))
        D = float(m["길이(초)"] or 0)
        wins = intervals(m["노출 구간(초)"])
        t_cap = float(m["캡처 시점(초)"] or 0)
        chars = sum(len(re.sub(r"\s", "", b["text"])) for b in ad["ocr_blocks"] if b.get("type") == "risk_notice")
        vres = vlm.load(CODE_DIR / cfg["paths"]["vlm_dir"], rec["ad_id"])
        ptype = vlm.product_type(vres)
        product = PRODUCT.get(ptype) if ptype else None
        a5 = product in (None, "투자성")
        exps = []
        for i, (a, b) in enumerate(wins):
            dur = max(b - a, 1e-6)
            exps.append({"id": i, "t_start": a, "t_end": b, "kind": "static", "text_card_id": i,
                         # 캡처는 한 장면 → 캡처가 속한 구간의 고지 글자 수로 초당 글자 수를 잼
                         "risk_chars": chars if a - 0.3 <= t_cap <= b + 0.3 else 0,
                         "risk_cps": round(chars / dur, 1) if a - 0.3 <= t_cap <= b + 0.3 else None})
        plan, windows, notes = plan_timeline({"duration": D, "risk_exposures": exps, "cards": []}, th, margin, a5)
        E0, E1 = union_len([[e["t_start"], e["t_end"]] for e in exps]), union_len(list(windows.values()))
        cps0 = max([e["risk_cps"] or 0 for e in exps] or [0])
        cps1 = max([chars / max(w[1] - w[0], 1e-6) for i, w in windows.items() if exps[i]["risk_chars"]] or [0])

        def chk(E, cps):
            return [{"id": "A5", "name": "노출 비율", "value": round(E / D, 3) if D and a5 else None, "threshold": round(1 / 3, 3),
                     "op": ">=", "ok": (E / D >= 1 / 3) if D and a5 and exps else None,
                     **({} if a5 else {"note": "투자성 상품이 아니라 적용하지 않음 (05와 같음)"})},
                    {"id": "A6", "name": "초당 글자 수", "value": round(cps, 1) if cps else None, "threshold": th["cps"],
                     "op": "<=", "ok": (cps <= th["cps"]) if cps else None}]
        rec["video_meta"] = {"source": "기존 영상 1~100 (유튜브 원본 없음 · 고지 화면 캡처 + CSV)", "no": m["번호"],
                             "brand": m["브랜드"], "title": m["영상 제목"], "link": m["링크"], "duration": D,
                             "capture_t": t_cap, "product": product, "product_source": "VLM" if ptype else None}
        rec["timeline"] = {
            "before": [{"t_start": a, "t_end": b, "kind": "original"} for a, b in wins],
            "after": [{"t_start": round(w[0], 2), "t_end": round(w[1], 2),
                       "kind": "extended" if i in plan else "original"} for i, w in windows.items()],
            "notes": notes, "checks_before": chk(E0, cps0), "checks_after": chk(E1, cps1),
            "exposure_s": [round(E0, 2), round(E1, 2)]}
        # 영상 전체 결론: 화면 수정 + 타임라인 연장을 합침
        screen = rec["decision"]
        rec["decision_screen"] = screen
        if plan and screen in ("원본 유지", "고지 없음"):
            rec["decision"] = "수정안 (타임라인)"
        elif plan and screen.startswith("수정안"):
            rec["decision"] = screen.replace("수정안", "수정안 (화면+타임라인)", 1)
        f.write_text(json.dumps(rec, ensure_ascii=False, indent=2, default=int), encoding="utf-8")
        rows.append((rec["ad_id"], rec["decision"], rec.get("grade"), product, f"{E0:.1f}→{E1:.1f}s / {D:.0f}s",
                     "연장" if plan else "-"))
    for r in rows:
        print(*r)
    print(f"{len(rows)}건")


if __name__ == "__main__":
    main()
