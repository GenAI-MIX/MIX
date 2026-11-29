"""광고 1건의 리포트(JSON)를 만든다. 판단 규칙은 모두 여기에 두고, 프론트는 결과를 보여주기만 한다.

정합성 규칙
1. 이미지 A2·A3·A4는 리포트 기준 판형(06)의 측정값으로 판정을 맞춘다. 05 판정(모바일 기준)은 verdict_05로 남긴다.
2. 06에서 완성본이 없으면(디자이너 검토 등) 수정 후 수치를 보여주지 않는다 (after = None).
3. C5(혜택·불이익 균형)의 원인이 A 항목뿐이면 별도 조치로 올리지 않는다 (표시 방법 수정안에서 함께 다룸).
4. 05 근거 검증에 걸린 항목(issues)은 '위반'이어도 '근거 확인 필요'로 낮춰 조치를 만든다.
"""
import datetime
import re

from legal import evidence
from sources import rel

SCHEMA_VERSION = "1.0"
AREA_ORDER = ["표시 방법", "필수 내용", "금지 표현", "심의 표시", "추천·보증"]
VERDICTS = ["위반", "확인필요", "적합", "해당없음"]
PRIORITY = {"필수": 1, "디자이너": 2, "확인": 3}
OPINION_LABEL = {"AD": "표시 방법·심의 표시", "B": "필수 내용", "CE": "금지 표현·추천·보증"}
DISCLAIMER = "자동 점검 결과입니다. 최종 심의는 준법감시인이 합니다."


def now():
    return datetime.datetime.now().isoformat(timespec="seconds")


# ---------- 기준 판형 ----------
def pick_profile(kind, media, available, wanted=None):
    """요청한 판형 → 매체로 추정(포스터=A4 인쇄, 그 밖=모바일 피드) → 있는 것 중 첫 번째."""
    if not available:
        return None
    if wanted and wanted in available:
        return wanted
    if kind == "video_capture" and "video_screen" in available:
        return "video_screen"
    guess = "A4" if media == "poster" else "mobile"
    return guess if guess in available else available[0]


# ---------- 06 표시 방법 ----------
def _checks_06(checks, has_result):
    out = []
    for c in checks or []:
        out.append({
            "id": c.get("id"), "label": c.get("label") or c.get("name"), "help": c.get("help"),
            "threshold": c.get("threshold"), "op": c.get("op", ">="),
            "before": c.get("before", c.get("value")), "pass_before": c.get("pass_before", c.get("ok")),
            "after": c.get("after") if has_result else None,
            "pass_after": c.get("pass_after") if has_result else None,
        })
    return out


def _img(x):
    return {"src": x.get("src"), "w": x.get("w"), "h": x.get("h")} if x else None


def _profile(p):
    res = p.get("result")
    has_result = bool(res and res.get("src"))
    return {
        "label": p.get("label"),
        "decision": p.get("decision"),
        "summary": p.get("summary"),
        "grade": p.get("grade"),
        "grade_reasons": p.get("grade_reasons") or [],
        "needs_input": bool(p.get("needs_input")),
        "has_result": has_result,
        "checks": _checks_06(p.get("checks"), has_result),
        "problems": [{"check": x.get("check"), "label": x.get("label"), "text": x.get("text")}
                     for x in p.get("problems") or []],
        "method": p.get("method") if has_result else None,
        "alternatives": [{"name": a.get("name"), "label": a.get("label"), "passed": a.get("passed"),
                          "recommended": a.get("recommended"), "explain": a.get("explain"),
                          "why_not": a.get("why_not") or [], "image": _img(a.get("image"))}
                         for a in p.get("alternatives") or []],
        "added_text": p.get("added_text") or [],
        "designer_brief": p.get("designer_brief"),
        "result_image": _img(res) if has_result else None,
    }


def display_fix(rem, kind, profile_key):
    """06 결과를 리포트용으로. 이미지·영상 캡처는 판형별, 영상은 한 덩어리."""
    if not rem:
        return None
    if kind == "video":
        applied = str(rem.get("decision", "")).startswith("수정안")
        tl = rem.get("timeline") or {}
        return {
            "kind": "video",
            "decision": rem.get("decision"),
            "summary": rem.get("summary"),
            "grade": rem.get("grade"),
            "grade_reasons": rem.get("grade_reasons") or [],
            "needs_input": bool(rem.get("needs_input")),
            "has_result": applied,
            "checks": _checks_06(rem.get("checks"), applied),
            "timeline": {"duration": tl.get("duration"), "required_seconds": tl.get("required_seconds"),
                         "before": tl.get("before") or [], "after": tl.get("after") or [],
                         "after_applied": tl.get("after_applied", applied)},
            "keyframes": [{"t": k.get("t"), "label": k.get("label"), "segment_kind": k.get("segment_kind"),
                           "before": _img(k.get("before")), "after": _img(k.get("after"))}
                          for k in rem.get("keyframes") or []],
            "edit_steps": rem.get("edit_steps") or [],
            "why_not": rem.get("why_not") or [],
        }
    profiles = rem.get("profiles") or {}
    out = {
        "kind": kind,
        "profile": profile_key,
        "profile_label": (profiles.get(profile_key) or {}).get("label"),
        "original_image": _img(rem.get("original")),
        "profiles": {k: _profile(v) for k, v in profiles.items()},
        "matrix": [{"profile": k, "label": v.get("label"), "decision": v.get("decision"), "grade": v.get("grade")}
                   for k, v in profiles.items()],
    }
    if kind == "video_capture":
        tl = rem.get("timeline") or {}
        out["timeline"] = {"duration": tl.get("duration"), "before": tl.get("before") or [],
                           "after": tl.get("after") or [], "notes": tl.get("notes") or [],
                           "checks_before": tl.get("checks_before") or [], "checks_after": tl.get("checks_after") or []}
        out["decision"] = rem.get("decision")
    return out


def selected(disp):
    """기준 판형(또는 영상)의 06 결과 한 덩어리."""
    if not disp:
        return None
    if disp["kind"] == "video":
        return disp
    p = disp["profiles"].get(disp.get("profile"))
    if p and disp["kind"] == "video_capture":
        p = {**p, "decision": disp.get("decision") or p["decision"], "timeline": disp.get("timeline")}
    return p


# ---------- 05 항목별 판정 ----------
def check_items(judge, src, kind, sel):
    if not judge:
        return [], []
    prof_checks = {c["id"]: c for c in (sel or {}).get("checks", [])} if kind == "image" else {}
    items = []
    for it in judge.get("items", []):
        cid = it.get("check_id")
        ck = src.checks.get(cid, {})
        v = it.get("verdict")
        e = {
            "check_id": cid,
            "item": it.get("item") or ck.get("item"),
            "area": ck.get("area") or "기타",
            "verdict": v,
            "verdict_05": v,
            "basis": "측정" if it.get("source") == "code" else "AI 판단",
            "reason": clean_reason(it.get("reason")),
            "measure": it.get("measure") or "",
            "ad_quote": it.get("ad_quote") or "",
            "quote": it.get("quote") or "",
            "evidence": evidence(it.get("card_ids"), src.cards, it.get("quote") or ""),
            "evidence_issue": it.get("issues") or None,
            "recheck": it.get("recheck") or None,
            "law": ck.get("law") or "",
            "rule": ck.get("our_rule") or "",
            "handled_by": None,
            "notes": [],
        }
        tag = re.match(r"^\s*\[([^\]]*)\]", it.get("reason") or "")
        if tag:
            e["notes"].append(f"05 표시: {tag.group(1)}")
        # 규칙 1: 이미지 A2·A3·A4는 기준 판형 측정값으로
        pc = prof_checks.get(cid)
        if pc and v in ("적합", "확인필요") and pc.get("pass_before") is not None:
            nv = "적합" if pc["pass_before"] else "확인필요"
            e["profile_value"] = {"value": pc["before"], "threshold": pc["threshold"], "label": pc["label"]}
            if nv != v:
                e["verdict"] = nv
                e["notes"].append(f"05 판정은 모바일 피드 기준 '{v}'이고, 이 리포트는 {sel.get('label')} 기준 측정값({pc['before']}, 기준 {pc['threshold']})으로 '{nv}'입니다.")
        # 규칙 3: C5 원인이 A 항목뿐이면 표시 방법 수정에서 다룸
        if cid == "C5" and e["verdict"] in ("위반", "확인필요") and "C3" not in e["measure"]:
            e["handled_by"] = "display_fix"
            e["notes"].append("원인이 표시 방법(A 항목)이라 표시 방법 수정안에서 함께 다룹니다.")
        if e["area"] == "표시 방법" and sel and any(c["id"] == cid for c in sel.get("checks", [])):
            e["handled_by"] = "display_fix"
        if cid == "A1" and sel and sel.get("decision") == "고지 없음":
            e["handled_by"] = "display_fix"
        if e["evidence_issue"]:
            e["notes"].append(f"근거 검증에 걸린 판정입니다 ({e['evidence_issue']}). 근거를 먼저 확인하세요.")
        items.append(e)
    judged = {i["check_id"] for i in items}
    not_applicable = [{"check_id": cid, "item": ck.get("item"), "area": ck.get("area")}
                      for cid, ck in src.checks.items() if cid not in judged]
    return items, not_applicable


def group_by_area(items):
    areas = AREA_ORDER + sorted({i["area"] for i in items} - set(AREA_ORDER))
    out = []
    for a in areas:
        xs = [i for i in items if i["area"] == a]
        if xs:
            xs.sort(key=lambda i: (VERDICTS.index(i["verdict"]) if i["verdict"] in VERDICTS else 9, i["check_id"]))
            out.append({"area": a, "counts": count_verdicts(xs), "items": xs})
    return out


def count_verdicts(items):
    c = {v: 0 for v in VERDICTS}
    for i in items:
        c[i["verdict"]] = c.get(i["verdict"], 0) + 1
    return c


# ---------- 문구 수정 제안 (05 suggest) ----------
def text_fix(sug, items):
    if not sug:
        return None
    issue = {i["check_id"]: i["evidence_issue"] for i in items}
    add = [{"check_id": m.get("check_id"), "item": m.get("item"), "verdict": m.get("verdict"),
            "text": m.get("추가할 문구"), "needs_input": "【" in (m.get("추가할 문구") or ""),
            "reason": m.get("reason"), "evidence_issue": issue.get(m.get("check_id"))}
           for m in sug.get("missing", [])]
    rewrite = []
    for r in sug.get("rewrite", []):
        rewrite.append({
            "check_id": r.get("check_id"), "item": r.get("item"), "verdict": r.get("verdict"),
            "original": r.get("원문"), "reason": r.get("reason"), "card_ids": r.get("card_ids") or [],
            "evidence_issue": issue.get(r.get("check_id")),
            "alternatives": [{"text": a.get("text"), "changed": a.get("바꾼 점"),
                              "fill": a.get("채워야 할 값") or [],
                              "recheck": (a.get("재검사") or {}).get("결과"),
                              "recheck_reason": (a.get("재검사") or {}).get("이유")}
                             for a in r.get("대안", [])],
        })
    skipped = [{"check_id": s.get("check_id"), "reason": s.get("이유")} for s in sug.get("skipped", [])]
    return {"add": add, "rewrite": rewrite, "skipped": skipped}


# ---------- 해야 할 일 ----------
def clean_reason(s):
    """05 보정 규칙이 붙인 '[LLM 종합 의견 · LLM 판정 …]' 같은 앞머리 표시를 뗌."""
    return re.sub(r"^\s*\[[^\]]*\]\s*", "", s or "")


def actions(items, txt, sel, kind):
    """조치 목록. type: replace_display · designer · add_notice · add_text · rewrite · review"""
    out = []
    add_by = {a["check_id"]: a for a in (txt or {}).get("add", [])}
    rw_by = {r["check_id"]: r for r in (txt or {}).get("rewrite", [])}

    def push(priority, type_, area, verb, name, detail, source, check_ids=(), needs_input=False,
             evidence_issue=None, section="checks"):
        out.append({"priority": priority, "rank": PRIORITY[priority], "type": type_, "area": area,
                    "verb": verb, "target": name, "title": f"{verb} · {name}" if name else verb,
                    "detail": detail, "source": source, "check_ids": list(check_ids),
                    "needs_input": needs_input, "evidence_issue": evidence_issue, "section": section})

    # 06 표시 방법
    if sel:
        d = sel.get("decision") or ""
        where = f"{sel.get('label')} 기준" if sel.get("label") else ""
        ids = [c["id"] for c in sel.get("checks", []) if c.get("pass_before") is False]
        if d.startswith("수정안"):
            how = [(sel.get("method") or {}).get("explain") or ""]
            how += (sel.get("timeline") or {}).get("notes") or []          # 영상 캡처: 노출 시간 조정
            how = " ".join(h for h in how if h) or sel.get("summary") or ""
            push("필수", "replace_display", "표시 방법", "위험고지 교체", f"수정안 적용 ({where})" if where else "수정안 적용",
                 how, "06", ids, needs_input=sel.get("needs_input", False), section="display_fix")
            if sel.get("grade") == "B" and sel.get("grade_reasons"):
                push("확인", "review", "표시 방법", "수정안 확인", "완성본에서 확인할 점", " / ".join(sel["grade_reasons"]),
                     "06", ids, section="display_fix")
        elif d == "디자이너 검토":
            brief = sel.get("designer_brief") or {}
            detail = brief.get("summary") if isinstance(brief, dict) else str(brief)
            push("디자이너", "designer", "표시 방법", "디자이너 요청", f"위험고지 공간 조정 ({where})" if where else "위험고지 공간 조정",
                 detail or sel.get("summary") or "", "06", ids, section="display_fix")
        elif d == "고지 없음":
            push("필수", "add_notice", "표시 방법", "위험고지 추가", "화면에 위험고지 없음",
                 sel.get("summary") or "화면에서 위험고지를 찾지 못했습니다.", "06", ids + ["A1"], section="display_fix")

    # 05 항목
    for i in items:
        v = i["verdict"]
        if v not in ("위반", "확인필요") or i["handled_by"]:
            continue
        cid, area, name = i["check_id"], i["area"], i["item"]
        pr = "필수" if v == "위반" and not i["evidence_issue"] else "확인"
        reason = clean_reason(i["reason"])
        if cid in add_by:
            a = add_by[cid]
            push(pr, "add_text", area, "문구 추가" if v == "위반" else "문구 확인", name, a["text"], "05", [cid],
                 needs_input=a["needs_input"], evidence_issue=i["evidence_issue"], section="text_fix")
        elif cid in rw_by:
            r = rw_by[cid]
            q = (r["original"] or "")[:40]
            n_ok = sum(1 for x in r["alternatives"] if x["recheck"] == "통과")
            detail = f"'{q}' — {reason}" + (f" (대안 {len(r['alternatives'])}개, 재검사 통과 {n_ok}개)" if r["alternatives"] else "")
            push(pr, "rewrite", area, "표현 수정" if v == "위반" else "표현 확인", name, detail, "05", [cid],
                 evidence_issue=i["evidence_issue"], section="text_fix")
        else:
            push(pr, "review", area, "수정" if v == "위반" else "확인", name, reason, "05", [cid],
                 evidence_issue=i["evidence_issue"])
    out.sort(key=lambda a: (a["rank"], AREA_ORDER.index(a["area"]) if a["area"] in AREA_ORDER else 9))
    for n, a in enumerate(out, 1):
        a["id"] = n
    return out


def overall(acts, items, sel, has_judge):
    n = {p: sum(1 for a in acts if a["priority"] == p) for p in PRIORITY}
    if n["필수"]:
        status, label = "fix", "수정 필요"
    elif n["디자이너"] or n["확인"]:
        status, label = "review", "확인 필요"
    elif has_judge or sel:
        status, label = "pass", "통과"
    else:
        status, label = "unknown", "결과 없음"
    parts = []
    if n["필수"]:
        parts.append(f"반드시 고쳐야 할 사항 {n['필수']}건")
    if n["디자이너"]:
        parts.append(f"디자이너 검토 {n['디자이너']}건")
    if n["확인"]:
        parts.append(f"확인할 사항 {n['확인']}건")
    headline = (", ".join(parts) + "이 있습니다.") if parts else (
        "점검한 항목에서 고칠 사항을 찾지 못했습니다." if status == "pass" else "점검 결과가 없습니다.")
    lines = []
    if sel and sel.get("summary"):
        lines.append(f"표시 방법: {sel['summary']}")
    if items:
        c = count_verdicts(items)
        lines.append(f"항목 판정: {len(items)}개 항목 중 위반 {c['위반']} · 확인필요 {c['확인필요']} · 적합 {c['적합']} · 해당없음 {c['해당없음']}")
    return {"status": status, "status_label": label, "headline": headline, "summary": lines,
            "action_counts": n}


# ---------- VLM (참고) ----------
def vlm_part(v):
    if not v or not v.get("ok") or not v.get("judgment"):
        return None
    j = v["judgment"]
    return {"product_type": j.get("product_type"),
            "claims": [{"text": c.get("text"), "role": c.get("role")} for c in j.get("claims") or []],
            "disclosures": [{"text": d.get("text"), "role": d.get("role")} for d in j.get("disclosures") or []],
            "warnings": v.get("warnings") or [],
            "note": "VLM이 읽은 문구라 오탈자가 있을 수 있습니다. 참고용입니다."}


# ---------- 광고 1건 ----------
def compose(ad_id, src, profile=None):
    judge, sug, rem, prep = src.judge(ad_id), src.suggest(ad_id), src.remediation(ad_id), src.prep(ad_id)
    kind = (rem or {}).get("kind") or ("video" if ad_id.startswith("V") else "image")
    meta06 = (rem or {}).get("meta") or {}
    media = (judge or {}).get("media") or (rem or {}).get("media") or (prep or {}).get("media")
    avail = list(((rem or {}).get("profiles") or {}).keys())
    pkey = pick_profile(kind, media, avail, profile)

    disp = display_fix(rem, kind, pkey)
    sel = selected(disp)
    items, na = check_items(judge, src, kind, sel)
    txt = text_fix(sug, items)
    acts = actions(items, txt, sel, kind)

    warnings = []
    if not judge:
        warnings.append("05 항목 판정 결과가 없습니다." + (" (기존 영상 캡처는 05 판정 대상이 아님)" if kind == "video_capture" else ""))
    if not rem:
        warnings.append("06 수정안 결과가 없습니다.")

    return {
        "schema_version": SCHEMA_VERSION,
        "id": ad_id,
        "kind": kind,
        "generated_at": now(),
        "ad": {
            "brand": (rem or {}).get("brand") or (sug or {}).get("brand") or (prep or {}).get("brand") or meta06.get("brand"),
            "title": meta06.get("title"),
            "link": meta06.get("link"),
            "product": (judge or {}).get("product") or (rem or {}).get("product") or meta06.get("product"),
            "product_by": (judge or {}).get("product_by") or meta06.get("product_source"),
            "product_reason": (judge or {}).get("product_reason"),
            "media": media,
            "size": (rem or {}).get("size") or (prep or {}).get("size"),
            "duration": (rem or {}).get("duration") or meta06.get("duration") or (prep or {}).get("duration"),
            "original_image": rel((prep or {}).get("image")),
            "thumb": _img((rem or {}).get("original")),
        },
        "overall": overall(acts, items, sel, bool(judge)),
        "actions": acts,
        "checks": {
            "counts": count_verdicts(items),
            "areas": group_by_area(items),
            "not_applicable": na,
        },
        "display_fix": disp,
        "text_fix": txt,
        "ai_opinion": [{"group": g, "label": OPINION_LABEL.get(g, g), "text": t}
                       for g, t in ((judge or {}).get("summaries") or {}).items() if t],
        "vlm": vlm_part(src.vlm(ad_id)),
        "meta": {
            "judge_model": (judge or {}).get("model"),
            "judged_at": (judge or {}).get("judged_at"),
            "suggest_created_at": (sug or {}).get("created_at"),
            "profile": pkey,
            "warnings": warnings,
            "disclaimer": DISCLAIMER,
        },
    }


def index_entry(r):
    sel = selected(r["display_fix"])
    return {
        "id": r["id"], "kind": r["kind"], "brand": r["ad"]["brand"], "title": r["ad"]["title"],
        "product": r["ad"]["product"], "media": r["ad"]["media"], "thumb": r["ad"]["thumb"],
        "status": r["overall"]["status"], "status_label": r["overall"]["status_label"],
        "headline": r["overall"]["headline"], "action_counts": r["overall"]["action_counts"],
        "verdict_counts": r["checks"]["counts"],
        "display_decision": (sel or {}).get("decision"), "grade": (sel or {}).get("grade"),
        "profile": r["meta"]["profile"],
        "file": f"ads/{r['id']}.json",
    }
