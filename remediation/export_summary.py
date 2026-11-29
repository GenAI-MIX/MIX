"""리포트 요약(서비스 결과 화면)용 통합 결과 파일 만들기.

remediate.py / remediate_video.py 결과(JSON)를 광고 하나당 한 항목으로 모아
data/processed/remediation/report_input.json 으로 저장한다. 형식은 README "리포트 연동" 참고.

  python export_summary.py
"""
import csv
import datetime
import json
from pathlib import Path

import yaml

CODE_DIR = Path(__file__).resolve().parent


def slim_checks(cs):
    return [{"id": c["id"], "name": c["name"], "value": c.get("value"), "threshold": c.get("threshold"),
             "ok": c.get("ok")} for c in (cs or [])]


def image_entry(rec, panel, fixed):
    best = next((c for c in rec.get("candidates", []) if c.get("recommended")), None)
    out = {
        "decision": rec["decision"],
        "checks_before": slim_checks(rec.get("checks_before")),
        "checks_after": slim_checks(rec.get("checks_after")),
        "recommended": None,
        "candidates": [{"name": c["name"], "label": c["label"], "passed": c.get("passed", False),
                        "why_not": c.get("why", []), "changed_pct": c.get("changed_pct")}
                       for c in rec.get("candidates", [])],
        "designer_brief": rec.get("brief"),
        "panel_image": panel,
        "fixed_image": fixed,
    }
    if best:
        tr = next((s.get("contrast_treatment") for s in best.get("steps", []) if s.get("contrast_treatment")), None)
        out["recommended"] = {
            "name": best["name"], "label": best["label"], "changed_pct": best.get("changed_pct"),
            "size_factor": best.get("size_factor"), "ink_delta_e": best.get("ink_delta_e"),
            "rows_removed": best.get("rows_removed"), "rows_trimmed": best.get("rows_trimmed"),
            "visual_scale": best.get("visual_scale"), "height_added": best.get("height_added"),
            "contrast_treatment": tr,
        }
    return out


def main():
    cfg = yaml.safe_load(open(CODE_DIR / "config.yaml", encoding="utf-8"))
    root = (CODE_DIR / cfg["paths"]["repo_root"]).resolve()
    out = root / cfg["paths"]["out"]
    rel = lambda p: str(p.relative_to(root)) if p.exists() else None

    images = {}
    for key, prof in [(k, p) for k, p in cfg["profiles"].items() if k != "video_screen"]:
        jd = out / key / "json"
        for p in sorted(jd.glob("*.json")) if jd.exists() else []:
            rec = json.loads(p.read_text(encoding="utf-8"))
            ad = images.setdefault(rec["ad_id"], {"ad_id": rec["ad_id"], "kind": "image",
                                                  "situation": rec.get("situation"), "profiles": {},
                                                  "content_add": rec.get("content_add", []),
                                                  "content_flag": rec.get("content_flag", [])})
            ad["profiles"][key] = {"label": prof["label"],
                                   **image_entry(rec, rel(out / key / "viz" / f"{rec['ad_id']}.jpg"),
                                                 rel(out / key / "fixed" / f"{rec['ad_id']}.png"))}

    videos = []
    vd = out / "video" / "json"
    meta = {p.stem: json.loads(p.read_text(encoding="utf-8"))
            for p in (root / cfg["paths"]["video_json"]).glob("*.json")}
    for p in sorted(vd.glob("*.json")) if vd.exists() else []:
        rec = json.loads(p.read_text(encoding="utf-8"))
        m = meta.get(rec["ad_id"], {})
        videos.append({
            "ad_id": rec["ad_id"], "kind": "video", "brand": m.get("brand"), "media": m.get("media"),
            "duration": m.get("duration"), "size": m.get("size"),
            "decision": rec["decision"],
            "checks_before": slim_checks(rec.get("checks_before")),
            "checks_after": slim_checks(rec.get("checks_after")),
            "timeline": {"before": rec.get("windows_before"), "after": rec.get("windows_after"),
                         "end_card_hold": rec.get("hold")},
            "frames": rec.get("frames", []),
            "edit_sheet": rec.get("edit_sheet", []),
            "why_not": rec.get("fails", []) or ([rec["note"]] if rec.get("note") else []),
            "panel_image": rel(out / "video" / "viz" / f"{rec['ad_id']}.jpg"),
        })

    # 기존 영상 1~100 (유튜브 원본 없음): 고지 화면 캡처 수정 + CSV 노출 구간 타임라인
    caps = []
    for p in sorted((out / "video_caps" / "video_screen" / "json").glob("VC*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        tl = rec.get("timeline") or {}
        caps.append({"ad_id": rec["ad_id"], **(rec.get("video_meta") or {}), "decision": rec["decision"],
                     "screen_decision": rec.get("decision_screen"), "screen_grade": rec.get("grade"),
                     "screen_checks_before": rec.get("checks_before"), "screen_checks_after": rec.get("checks_after"),
                     "timeline_before": tl.get("before"), "timeline_after": tl.get("after"), "timeline_notes": tl.get("notes"),
                     "timeline_checks_before": tl.get("checks_before"), "timeline_checks_after": tl.get("checks_after"),
                     "vlm": rec.get("vlm"),
                     "fixed_image": rel(out / "video_caps" / "video_screen" / "fixed" / f"{rec['ad_id']}.png")
                     if rec.get("recommended") else None,
                     "panel_image": rel(out / "video_caps" / "video_screen" / "viz" / f"{rec['ad_id']}.jpg")})
    # 디자이너 검토 건: 구조화된 디자이너 브리프가 없으면 결과 JSON에서 만들어 넣음 (예전 실행 결과 보완)
    import re as _re
    from remediate import designer_brief, profile_th
    from PIL import Image as _Image
    for k in [k for k in cfg["profiles"] if k != "video_screen" and (out / k / "json").exists()]:
        th_k = profile_th(cfg, k)
        for p in sorted((out / k / "json").glob("*.json")):
            r = json.loads(p.read_text(encoding="utf-8"))
            if r.get("decision") != "디자이너 검토" or r.get("designer_brief"):
                continue
            ad = json.loads((root / cfg["paths"]["ad_json"] / p.name).read_text(encoding="utf-8"))
            m_ = _re.search(r"약 (\d+)px", r.get("brief") or "")
            grow = int(m_.group(1)) if m_ else 0
            dg = {"checks": r.get("checks_before", []), "targets": []}
            cp = {"add": r.get("content_add", [])}
            with _Image.open(root / ad["image"]) as im_:
                bd = designer_brief(ad, dg, r.get("candidates", []), grow, im_, th_k, cp, r.get("vlm") or {},
                                    {b["id"]: b for b in ad["ocr_blocks"]})
            r["designer_brief"] = bd
            r["brief"] = "디자이너 브리프: " + bd["summary"]
            p.write_text(json.dumps(r, ensure_ascii=False, indent=2, default=int), encoding="utf-8")
    # 판형별 summary.csv · profiles_summary.csv를 결과 JSON에서 다시 만듦 (나눠 돌려도 항상 최신)
    pkeys = [k for k in cfg["profiles"] if k != "video_screen" and (out / k / "json").exists()]
    by = {}
    for k in pkeys:
        rows = []
        for p in sorted((out / k / "json").glob("*.json")):
            r = json.loads(p.read_text(encoding="utf-8"))
            cb = {c["id"]: c["ok"] for c in r.get("checks_before", [])}
            ca = {c["id"]: c["ok"] for c in r.get("checks_after", [])}
            rows.append({"ad_id": r["ad_id"], "decision": r["decision"], "grade": r.get("grade") or "",
                         "needs_input": bool(r.get("needs_input")),
                         **{f"{x}_before": cb.get(x) for x in ("A2", "A3", "A4")},
                         **{f"{x}_after": ca.get(x) for x in ("A2", "A3", "A4")},
                         "recommended": r.get("recommended") or "",
                         "passing": "+".join(c["name"] for c in r.get("candidates", []) if c.get("passed")),
                         "added": "+".join(a["check_id"] for a in r.get("content_add", [])),
                         "flagged": "+".join(f["check_id"] for f in r.get("content_flag", []))})
            by.setdefault(r["ad_id"], {})[k] = r["decision"] + (f" ({r['grade']})" if r.get("grade") else "")
        with open(out / k / "summary.csv", "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.DictWriter(fh, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    with open(out / "profiles_summary.csv", "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["ad_id"] + [cfg["profiles"][k]["label"] for k in pkeys])
        for ad_id in sorted(by):
            w.writerow([ad_id] + [by[ad_id].get(k, "") for k in pkeys])
    th = cfg["thresholds"]
    doc = {
        "generated_at": datetime.datetime.now().isoformat(timespec="seconds"),
        "thresholds": {k: th[k] for k in ("contrast", "ratio_image", "ratio_video", "exposure_frac", "cps", "video_pt")},
        "profiles": {k: v["label"] for k, v in cfg["profiles"].items()},
        "decisions": ["원본 유지", "수정안", "수정안 + 표현 검토", "표현 검토", "디자이너 검토", "고지 없음"],
        "images": list(images.values()),
        "videos": videos,
        "video_captures": caps,
    }
    dst = out / "report_input.json"
    dst.write_text(json.dumps(doc, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(dst, f"이미지 {len(images)} · 영상 {len(videos)} · 기존 영상 캡처 {len(caps)}")


if __name__ == "__main__":
    main()
