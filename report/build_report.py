"""리포트 JSON 생성 (프론트 화면용).

  python report/build_report.py --all                 # 전체 → data/processed/report/
  python report/build_report.py --ids AD01,P021,V110  # 일부 (index·summary는 만든 것만으로)
  python report/build_report.py --all --profile A4    # 이미지 기준 판형 지정 (기본: 포스터=A4, 그 밖=모바일)

출력
  ads/{id}.json   광고 1건 리포트
  index.json      목록 화면용 (광고별 상태·한 줄 결론·조치 수)
  summary.json    전체 요약 (상태·결정 분포, 자주 걸린 항목)
"""
import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from compose import SCHEMA_VERSION, compose, index_entry, now  # noqa: E402
from sources import ROOT, Sources  # noqa: E402


def summarize(reports, src):
    by_status = collections.Counter(r["overall"]["status_label"] for r in reports)
    by_kind = collections.defaultdict(collections.Counter)
    decisions = collections.defaultdict(collections.Counter)
    hits = collections.defaultdict(collections.Counter)
    acts = collections.Counter()
    needs_input = evidence_issue = 0
    for r in reports:
        by_kind[r["kind"]][r["overall"]["status_label"]] += 1
        d = r["display_fix"]
        if d:
            sel = d if d["kind"] == "video" else d["profiles"].get(d.get("profile")) or {}
            decisions[r["kind"]][(d.get("decision") if d["kind"] == "video_capture" else None) or sel.get("decision") or "-"] += 1
        for a in r["checks"]["areas"]:
            for i in a["items"]:
                if i["verdict"] in ("위반", "확인필요"):
                    hits[i["check_id"]][i["verdict"]] += 1
        for a in r["actions"]:
            acts[a["priority"]] += 1
            needs_input += a["needs_input"]
            evidence_issue += bool(a["evidence_issue"])
    top = sorted(hits.items(), key=lambda kv: -(kv[1]["위반"] * 1000 + kv[1]["확인필요"]))
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now(),
        "total": len(reports),
        "by_status": dict(by_status),
        "by_kind": {k: dict(v) for k, v in by_kind.items()},
        "display_decisions": {k: dict(v) for k, v in decisions.items()},
        "actions": {"by_priority": dict(acts), "needs_input": needs_input, "evidence_issue": evidence_issue},
        "frequent_checks": [{"check_id": cid, "item": src.checks.get(cid, {}).get("item"),
                             "area": src.checks.get(cid, {}).get("area"),
                             "위반": c["위반"], "확인필요": c["확인필요"]} for cid, c in top],
    }


def main():
    ap = argparse.ArgumentParser(description="리포트 JSON 생성")
    ap.add_argument("--ids", help="쉼표로 구분한 광고 ID")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--profile", help="이미지 기준 판형 (mobile, A4 등)")
    ap.add_argument("--judge-model", default="gpt-6-luna")
    ap.add_argument("--out", default=str(ROOT / "data" / "processed" / "report"))
    args = ap.parse_args()
    if not args.ids and not args.all:
        ap.error("--ids 또는 --all")

    src = Sources(judge_model=args.judge_model)
    ids = src.all_ids() if args.all else [i.strip() for i in args.ids.split(",") if i.strip()]
    out = Path(args.out)
    (out / "ads").mkdir(parents=True, exist_ok=True)

    reports, failed = [], []
    for ad_id in ids:
        try:
            r = compose(ad_id, src, args.profile)
        except Exception as e:  # 한 건이 실패해도 나머지는 계속
            failed.append((ad_id, repr(e)))
            continue
        (out / "ads" / f"{ad_id}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        reports.append(r)

    index = {"schema_version": SCHEMA_VERSION, "generated_at": now(), "count": len(reports),
             "profiles": src.web_index.get("profiles", {}), "ads": [index_entry(r) for r in reports]}
    (out / "index.json").write_text(json.dumps(index, ensure_ascii=False, indent=1), encoding="utf-8")
    summ = summarize(reports, src)
    (out / "summary.json").write_text(json.dumps(summ, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"{out}  리포트 {len(reports)}건 · 실패 {len(failed)}건")
    print("  상태:", summ["by_status"])
    for ad_id, err in failed:
        print("  실패", ad_id, err)
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
