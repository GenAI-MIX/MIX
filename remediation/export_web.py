"""웹 화면용 데이터(view model) 만들기.

광고 하나 = JSON 하나. 화면에서 클릭했을 때 그대로 그리면 되도록 이미지 경로·좌표·문장을 모두 넣는다.
웹용 이미지(긴 변 1600px JPEG)도 같이 만든다.

  python export_web.py                  # 판형 A4·모바일
  python export_web.py --profiles A4

출력: data/processed/remediation/web/
  index.json                광고 목록 (카드 그리드용)
  ads/{ad_id}.json          광고 상세 (이미지·영상)
  img/{ad_id}/...           웹용 이미지
형식은 README "웹 연동" 참고.
"""
import argparse
import json
from pathlib import Path

import yaml
from PIL import Image

CODE_DIR = Path(__file__).resolve().parent
MAX_SIDE = 1600

DECISION_TEXT = {
    "원본 유지": "위험고지 표시가 기준을 모두 통과해 원본 그대로 진행하면 됩니다.",
    "수정안": "위험고지만 고친 완성본을 만들었습니다.",
    "수정안 + 표현 검토": "위험고지를 고친 완성본을 만들었고, 카피 표현 몇 곳은 확인이 필요합니다.",
    "표현 검토": "위험고지 표시는 통과했고, 카피 표현 몇 곳은 확인이 필요합니다.",
    "디자이너 검토": "원래 디자인을 지키면서 자동으로 고칠 자리가 없어 디자이너 확인이 필요합니다.",
    "고지 없음": "화면에서 위험고지를 찾지 못했습니다. 고지 문구 추가가 필요합니다.",
}
CHECK_TEXT = {
    "A2": ("명암비", "고지 글자가 배경과 충분히 구분되는지"),
    "A3": ("글자 크기", "출력했을 때 고지 글자가 충분히 큰지"),
    "A4": ("헤드라인 대비", "헤드라인에 비해 고지 글자가 너무 작지 않은지"),
    "A5": ("노출 시간", "영상 길이의 1/3 이상 고지가 보이는지"),
    "A6": ("읽기 속도", "고지가 읽을 수 있는 속도로 지나가는지"),
    "A7": ("자막 크기", "가로 화면에서 고지 자막이 충분히 큰지"),
}
METHOD_TEXT = {
    "A": "고지 영역 안에서 줄 간격만 정리했습니다.",
    "B": "배경 여백을 조금씩 모아 고지 공간을 만들었습니다.",
    "T": "고지 바로 위 사진의 아래쪽을 조금 다듬어 공간을 만들었습니다.",
    "C": "위쪽 비주얼을 같은 비율로 살짝 줄여 공간을 만들었습니다.",
    "D": "여백 회수·사진 다듬기·비주얼 축소를 조금씩 나눠 썼습니다.",
    "H": "상세페이지라 고지 영역 높이를 늘렸습니다.",
}
SEG_TEXT = {"original": "원래 고지", "extended": "같은 자막을 이어서 표시", "moved": "같은 자막을 빈 자리로 옮겨 표시",
            "end_card_hold": "엔드 카드를 일찍 시작"}


def web_img(src, dst, root):
    """웹용 JPEG (긴 변 1600px). 반환: {src, w, h, scale} — scale = 웹 이미지 / 원본 좌표."""
    src, dst = Path(src), Path(dst)
    if not src.exists():
        return None
    im = Image.open(src).convert("RGB")
    s = min(1.0, MAX_SIDE / max(im.size))
    if s < 1:
        im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    dst.parent.mkdir(parents=True, exist_ok=True)
    im.save(dst, quality=85)
    return {"src": str(dst.relative_to(root)), "w": im.width, "h": im.height, "scale": round(s, 5)}


def box(b):
    return [int(v) for v in b] if b is not None else None


def check_rows(before, after=None):
    after = {c["id"]: c for c in (after or [])}
    rows = []
    for c in before:
        name, help_ = CHECK_TEXT.get(c["id"], (c["name"], ""))
        a = after.get(c["id"])
        rows.append({"id": c["id"], "label": name, "help": help_, "threshold": c.get("threshold"),
                     "op": c.get("op", ">="), "before": c.get("value"), "after": a.get("value") if a else None,
                     "pass_before": c.get("ok"), "pass_after": a.get("ok") if a else c.get("ok")})
    return rows


def image_view(ad, prof_recs, root, out, profiles):
    """이미지 광고 한 개의 화면 데이터."""
    ad_id = ad["ad_id"]
    W, H = ad["size"]
    base = out / "img" / ad_id
    orig = web_img(root / ad["image"], base / "original.jpg", root)
    paras = [p for p in ad["paragraphs"] if p["type"] == "risk_notice"]
    view = {
        "id": ad_id, "kind": "image", "brand": ad.get("brand"), "product": ad.get("product"), "media": ad.get("media"),
        "size": [W, H], "original": orig,
        "notices": [{"id": p["id"], "box": box(p["bbox"]), "text": p["text"]} for p in paras],
        "profiles": {},
    }
    for key, rec in prof_recs.items():
        best = next((c for c in rec.get("candidates", []) if c.get("recommended")), None)
        res_dir = root / "data/processed/remediation" / key / "fixed"
        result = None
        if best is not None:
            result = web_img(res_dir / f"{ad_id}.png", base / f"{key}_result.jpg", root)
            if result:
                result["changed_boxes"] = [box(m["bbox"]) for m in best.get("measured", [])]
        alts = []
        for c in rec.get("candidates", []):
            img = web_img(res_dir / f"{ad_id}_{c['name']}.png", base / f"{key}_{c['name']}.jpg", root) if c.get("passed") else None
            alts.append({"name": c["name"], "label": c["label"], "passed": bool(c.get("passed")),
                         "recommended": bool(c.get("recommended")), "image": img,
                         "why_not": c.get("why", []) if not c.get("passed") else [],
                         "explain": METHOD_TEXT.get(c["name"], "")})
        problems = []
        for c in rec.get("checks_before", []):
            if c.get("ok") is False:
                name = CHECK_TEXT.get(c["id"], (c["name"], ""))[0]
                problems.append({"check": c["id"], "label": name,
                                 "text": f"{name} {c.get('value')} (기준 {c.get('threshold')} 이상)",
                                 "boxes": [box(p["bbox"]) for p in paras]})
        for f in rec.get("content_flag", []):
            problems.append({"check": f["check_id"], "label": "표현 검토", "text": f["suggest"],
                             "quote": f.get("ad_quote"), "boxes": [box(b) for b in f.get("boxes", [])],
                             "evidence_check": bool(f.get("evidence_issue")),
                             "alternatives": f.get("alternatives", [])})   # 05 추천 멘트: text·changed·fill·recheck
        view["profiles"][key] = {
            "label": profiles[key]["label"],
            "decision": rec["decision"],
            "summary": DECISION_TEXT.get(rec["decision"], ""),
            "grade": rec.get("grade"),
            "grade_reasons": rec.get("grade_reasons", []),
            "needs_input": rec.get("needs_input", False),
            "situation": rec.get("situation"),
            "font": rec.get("font"),
            "checks": check_rows(rec.get("checks_before", []), rec.get("checks_after")),
            "problems": problems,
            "result": result,
            "method": {"name": best["name"], "label": best["label"], "explain": METHOD_TEXT.get(best["name"], "")} if best else None,
            "alternatives": alts,
            "added_text": [{"check": a["check_id"], "text": a["text"], "needs_input": a.get("placeholder", False),
                            "evidence_check": bool(a.get("evidence_issue"))} for a in rec.get("content_add", [])],
            "designer_brief": rec.get("designer_brief") or rec.get("brief"),
        }
    return view


def video_view(meta, rec, root, out):
    """영상 광고 한 개의 화면 데이터: 타임라인 구간(이름표) + 구간별 대표 장면 전/후."""
    ad_id = meta["ad_id"]
    D = meta.get("duration") or 0
    base = out / "img" / ad_id
    before = [{"start": a, "end": b, "kind": "original", "label": SEG_TEXT["original"]}
              for a, b in (rec.get("windows_before") or {}).values()]
    after = list(before)
    for s in rec.get("steps", []):
        for w in s.get("windows_added", []) or []:
            a, b = w[0], w[1]
            moved = len(w) > 2 and (w[2], w[3]) != (0, 0)
            k = "moved" if moved else "extended"
            after.append({"start": a, "end": b, "kind": k, "label": SEG_TEXT[k]})
    if rec.get("hold"):
        tc, nd = rec["hold"]
        after.append({"start": tc, "end": round(tc + nd, 2), "kind": "end_card_hold", "label": SEG_TEXT["end_card_hold"]})
    after = sorted(after, key=lambda x: x["start"])
    frames = []
    for i, fr in enumerate(rec.get("frames", [])):
        kind = "original" if fr["where"] == "원래 구간" else "extended"
        frames.append({"t": fr["t"], "segment_kind": kind, "label": f"{fr['t']:.1f}초 · {fr['where']}",
                       "before": web_img(root / fr["before"], base / f"f{i}_before.jpg", root) if fr.get("before") else None,
                       "after": web_img(root / fr["after"], base / f"f{i}_after.jpg", root) if fr.get("after") else None,
                       "boxes": [box(m["bbox"]) for m in rec.get("measured", []) if abs(m.get("t", -1) - fr["t"]) < 0.05]})
    if not frames:   # 원본 유지·디자이너 검토: 대표 장면(원본)만
        risk = [c for c in meta.get("cards", []) if c["type"] == "risk_notice"]
        if risk:
            sid = risk[0]["screen_id"]
            fr = next((s["frame"] for s in meta["screens"] if s["id"] == sid), None)
            if fr:
                frames.append({"t": risk[0]["rep_t"], "segment_kind": "original", "label": f"{risk[0]['rep_t']:.1f}초 · 원래 고지",
                               "before": web_img(root / fr, base / "f0_before.jpg", root), "after": None,
                               "boxes": [box(risk[0]["bbox"])]})
    return {
        "id": ad_id, "kind": "video", "brand": meta.get("brand"), "media": meta.get("media"),
        "duration": D, "size": meta.get("size"),
        "decision": rec["decision"], "summary": DECISION_TEXT.get(rec["decision"], ""),
        "grade": rec.get("grade"), "grade_reasons": rec.get("grade_reasons", []), "needs_input": rec.get("needs_input", False),
        "checks": check_rows(rec.get("checks_before", []), rec.get("checks_after")),
        "timeline": {"duration": D, "required_seconds": round(D / 3, 2), "before": before, "after": after,
                     "after_applied": rec["decision"] == "수정안"},   # False면 '이렇게 하면 된다'는 제안 타임라인
        "keyframes": frames,
        "edit_steps": rec.get("edit_sheet", []),
        "why_not": rec.get("fails", []) or ([rec["note"]] if rec.get("note") else []),
    }


def main():
    ap = argparse.ArgumentParser(description="웹 화면용 데이터 만들기")
    ap.add_argument("--profiles", default="A4,mobile")
    args = ap.parse_args()
    cfg = yaml.safe_load(open(CODE_DIR / "config.yaml", encoding="utf-8"))
    root = (CODE_DIR / cfg["paths"]["repo_root"]).resolve()
    rem = root / cfg["paths"]["out"]
    out = rem / "web"
    (out / "ads").mkdir(parents=True, exist_ok=True)
    keys = args.profiles.split(",")
    index = []
    for p in sorted((root / cfg["paths"]["ad_json"]).glob("*.json")):
        ad = json.loads(p.read_text(encoding="utf-8"))
        recs = {}
        for k in keys:
            jp = rem / k / "json" / p.name
            if jp.exists():
                recs[k] = json.loads(jp.read_text(encoding="utf-8"))
        if not recs:
            continue
        v = image_view(ad, recs, root, out, cfg["profiles"])
        (out / "ads" / f"{ad['ad_id']}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
        first = v["profiles"][keys[0]] if keys[0] in v["profiles"] else next(iter(v["profiles"].values()))
        index.append({"id": v["id"], "kind": "image", "brand": v["brand"], "thumb": v["original"],
                      "decision": first["decision"], "grade": first["grade"]})
    for p in sorted((rem / "video" / "json").glob("*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        meta = json.loads((root / cfg["paths"]["video_json"] / p.name).read_text(encoding="utf-8"))
        v = video_view(meta, rec, root, out)
        (out / "ads" / f"{v['id']}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
        thumb = next((k["before"] for k in v["keyframes"] if k.get("before")), None)
        index.append({"id": v["id"], "kind": "video", "brand": v["brand"], "thumb": thumb,
                      "decision": v["decision"], "grade": v["grade"]})
    # 기존 영상 1~100: 유튜브 원본 없이 고지 화면 캡처 + CSV 노출 구간 → 화면 전후 + 타임라인
    caps = rem / "video_caps" / "video_screen" / "json"
    for p in sorted(caps.glob("VC*.json")) if caps.exists() else []:
        rec = json.loads(p.read_text(encoding="utf-8"))
        ad = json.loads((root / "data/processed/video_caps/json" / p.name).read_text(encoding="utf-8"))
        v = image_view(ad, {"video_screen": rec}, root, out, cfg["profiles"])
        tl = rec.get("timeline") or {}
        seg = lambda s: {"start": s["t_start"], "end": s["t_end"], "kind": s["kind"], "label": SEG_TEXT.get(s["kind"], s["kind"])}
        v.update(kind="video_capture", meta=rec.get("video_meta"), vlm=rec.get("vlm"),
                 timeline={"duration": (rec.get("video_meta") or {}).get("duration"),
                           "before": [seg(s) for s in tl.get("before", [])], "after": [seg(s) for s in tl.get("after", [])],
                           "notes": tl.get("notes", []), "checks_before": tl.get("checks_before", []),
                           "checks_after": tl.get("checks_after", [])})
        if (rec.get("video_meta") or {}).get("brand"):
            v["brand"] = rec["video_meta"]["brand"]
        (out / "ads" / f"{v['id']}.json").write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding="utf-8")
        first = v["profiles"]["video_screen"]
        index.append({"id": v["id"], "kind": "video_capture", "brand": v["brand"], "thumb": v["original"],
                      "decision": first["decision"], "grade": first["grade"]})
    (out / "index.json").write_text(json.dumps({"profiles": {k: cfg["profiles"][k]["label"] for k in keys},
                                                "ads": index}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out, len(index), "ads")


if __name__ == "__main__":
    main()
