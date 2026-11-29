"""명령줄 도구.

    python -m preflight_vlm.cli prepare    --zip data.zip --out data/
    python -m preflight_vlm.cli run        --data-dir data/ --out outputs/ --limit-video 5 --limit-ad 3
    python -m preflight_vlm.cli eval-video --data-dir data/ --out outputs/
    python -m preflight_vlm.cli label-sheet --out outputs/
    python -m preflight_vlm.cli eval-roles  --out outputs/

팀 OCR JSON(OCR 모드)으로 실행:
    python -m preflight_vlm.cli run-json --json-dir <이미지 JSON 폴더> [<영상 JSON 폴더> ...] --repo-root <팀 저장소 루트> --out outputs/vlm_json
    python -m preflight_vlm.cli eval-prominence --out outputs/vlm_json
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from .batch import run_batch, run_json_batch
from .data.dataset import load_ad_index, load_video_index, unzip_decoded
from .evaluation.metrics import (build_label_sheet, evaluate_prominence, evaluate_roles,
                                 evaluate_video_numbers, summarize_video_eval)


def _items(data_dir: Path, limit_video: int, limit_ad: int):
    videos, ads = load_video_index(data_dir), load_ad_index(data_dir)
    items = [("video", int(r["번호"]), r["path"]) for _, r in videos.head(limit_video).iterrows()]
    items += [("ad", int(r["번호"]), r["path"]) for _, r in ads.head(limit_ad).iterrows()]
    return items


def cmd_prepare(a):
    done = unzip_decoded(a.zip, a.out)
    print("압축 해제 완료:" if done else "이미 풀려 있어요:", a.out)


def _make_analyzer(a):
    from .analyzer import VLMAnalyzer
    from .backends import DEFAULT_MODEL_ID, QwenVLBackend

    backend = QwenVLBackend(a.model_id or DEFAULT_MODEL_ID, dtype=a.dtype)
    return VLMAnalyzer(backend)


def _progress(total):
    try:
        from tqdm.auto import tqdm
        bar = tqdm(total=total)
        return lambda k, n, s: bar.update(1)
    except ImportError:
        return lambda k, n, s: print(f"  {k} {n}: {s}")


def cmd_run_json(a):
    paths = []
    for d in a.json_dir:  # 이미지 JSON 폴더와 영상 JSON 폴더를 한 번에 줄 수 있다
        paths += sorted(Path(d).glob("*.json"))
    names = [p.name for p in paths]
    dup = {n for n in names if names.count(n) > 1}
    if dup:  # 출력은 파일명으로 저장되므로 이름이 겹치면 서로 덮어쓴다
        raise SystemExit(f"폴더들 사이에 같은 이름의 JSON이 있어요: {sorted(dup)[:5]}")
    if a.limit:
        paths = paths[: a.limit]
    print(f"OCR JSON {len(paths)}건 (이미 vlm_judgment가 채워진 건은 건너뜀)")
    if not paths:
        print("JSON 파일을 찾지 못했어요. --json-dir 경로를 확인하세요.")
        return
    analyzer = _make_analyzer(a)
    status = run_json_batch(analyzer, paths, a.out, repo_root=a.repo_root, image_root=a.image_root,
                            keep_raw=a.keep_raw, max_screens=a.max_screens, on_item=_progress(len(paths)))
    print(dict(status))
    if status.get("fail"):
        print("실패한 건은 결과 JSON의 vlm_error를 확인하세요.")


def cmd_eval_prominence(a):
    r = evaluate_prominence(a.out, thr=a.threshold)
    if not r["n_compared"]:
        print("비교할 결과가 없어요 (OCR 모드 결과 + block_ids + h_px 필요).")
        return
    print(f"VLM 판단 vs 측정값(헤드라인÷고지 글자 높이 > {a.threshold}) 일치: "
          f"{int(r['details']['agree'].sum())}/{r['n_compared']} = {r['agreement']:.0%}")
    r["details"].to_csv(Path(a.out) / "eval_prominence.csv", index=False, encoding="utf-8-sig")


def cmd_run(a):
    analyzer = _make_analyzer(a)
    items = _items(Path(a.data_dir), a.limit_video, a.limit_ad)
    print(f"처리 대상 {len(items)}건 (이미 끝난 건은 건너뜀)")
    status = run_batch(analyzer, items, Path(a.out) / "pred", ocr_dir=a.ocr_dir, on_item=_progress(len(items)))
    print(dict(status))


def cmd_eval_video(a):
    ev = evaluate_video_numbers(load_video_index(a.data_dir), Path(a.out) / "pred")
    ev.to_csv(Path(a.out) / "eval_video.csv", index=False, encoding="utf-8-sig")
    print(json.dumps(summarize_video_eval(ev), ensure_ascii=False, indent=2))
    print("틀린 사례 → eval_video.csv에서 number_hit == False 확인")


def cmd_label_sheet(a):
    out = Path(a.out)
    info = build_label_sheet(out / "pred", out / "labeling_sheet.csv", out / "predictions.csv", overwrite=a.overwrite)
    if info["sheet_created"]:
        print(f"라벨링 시트 생성: {out / 'labeling_sheet.csv'} ({info['n_items']}행)")
    else:
        print("labeling_sheet.csv가 이미 있어서 덮어쓰지 않았어요. 새로 만들려면 --overwrite")
    print("역할 선택지 → claim:", info["claim_roles"], "| disclosure:", info["disclosure_roles"])


def cmd_eval_roles(a):
    out = Path(a.out)
    r = evaluate_roles(out / "labeling_sheet.csv", out / "predictions.csv")
    if not r["n_items"]:
        print("gold_role을 먼저 채워주세요.")
        return
    print(f"라벨 항목 {r['n_items']}개 / 광고 {r['n_ads']}건")
    for name, key in (("규칙 기반", "rule"), ("VLM", "vlm")):
        m = r[key]
        print(f"[{name}] 정확도 {m['accuracy']:.0%} | macro-F1 {m['macro_f1']:.2f} | other 비율 {m['other_ratio']:.0%}")
    print(r["vlm_report"])
    if r["link_accuracy"] is not None:
        print(f"Claim–Disclosure 연결 정확도: {r['link_accuracy']:.0%} ({r['n_link_items']}개 주장)")
    r["wrong"].to_csv(out / "eval_roles_wrong.csv", index=False, encoding="utf-8-sig")
    print("틀린 사례 저장:", out / "eval_roles_wrong.csv")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="preflight_vlm")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("prepare", help="zip 압축 해제(한글 파일명 복원)")
    p.add_argument("--zip", required=True); p.add_argument("--out", required=True); p.set_defaults(fn=cmd_prepare)

    p = sub.add_parser("run", help="VLM 일괄 실행(이어하기 지원)")
    p.add_argument("--data-dir", required=True); p.add_argument("--out", required=True)
    p.add_argument("--limit-video", type=int, default=5); p.add_argument("--limit-ad", type=int, default=3)
    p.add_argument("--ocr-dir", default=None, help="팀원 OCR JSON 폴더(없으면 VLM 대체 모드)")
    p.add_argument("--model-id", default=None); p.add_argument("--dtype", default="float16")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("eval-video", help="평가 A: 영상 캡처 심의번호 일치율")
    p.add_argument("--data-dir", required=True); p.add_argument("--out", required=True); p.set_defaults(fn=cmd_eval_video)

    p = sub.add_parser("label-sheet", help="평가 B용 라벨링 시트 생성")
    p.add_argument("--out", required=True); p.add_argument("--overwrite", action="store_true"); p.set_defaults(fn=cmd_label_sheet)

    p = sub.add_parser("eval-roles", help="평가 B: 역할 분류·연결 정확도(라벨 채운 뒤)")
    p.add_argument("--out", required=True); p.set_defaults(fn=cmd_eval_roles)

    p = sub.add_parser("run-json", help="팀 OCR JSON → vlm_judgment가 채워진 JSON 저장 (OCR 모드)")
    p.add_argument("--json-dir", required=True, nargs="+",
                   help="OCR JSON 폴더 (여러 개 가능: 이미지용 data/processed/image/json, 영상용 data/processed/video/json)")
    p.add_argument("--out", required=True); p.add_argument("--repo-root", default=".", help="JSON의 image 경로 기준 폴더(팀 저장소 루트)")
    p.add_argument("--image-root", default=None, help="image 경로로 못 찾을 때 파일명으로 검색할 폴더")
    p.add_argument("--limit", type=int, default=0, help="처음 N건만 (0=전체)"); p.add_argument("--keep-raw", action="store_true")
    p.add_argument("--max-screens", type=int, default=0, help="영상 JSON: 영상당 분석할 장면 수 (0=전부, 위험고지 대표 장면 우선)")
    p.add_argument("--model-id", default=None)
    p.add_argument("--dtype", default="float16"); p.set_defaults(fn=cmd_run_json)

    p = sub.add_parser("eval-prominence", help="평가 C: VLM의 강조 판단 vs 팀 측정값(run-json 결과 폴더)")
    p.add_argument("--out", required=True); p.add_argument("--threshold", type=float, default=6.7); p.set_defaults(fn=cmd_eval_prominence)

    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
