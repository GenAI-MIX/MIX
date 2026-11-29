"""여러 이미지 일괄 실행. 결과를 1건당 JSON 1개로 저장하고, 끊겨도 이어서 실행한다(resume)."""
from __future__ import annotations

import copy
import json
from collections import Counter
from pathlib import Path
from typing import Callable, Iterable, Optional, Tuple, Union

from .analyzer import VLMAnalyzer
from .ocr_io import (load_ocr_blocks, load_ocr_json, normalize_blocks, record_kind, resolve_image_path,
                     resolve_path, screen_blocks, select_screens)
from .prompts import VIDEO_HINT
from .schema import AdJudgment, merge_judgments

Item = Tuple[str, int, Path]  # (kind: 'video'|'ad', 번호, 이미지 경로)


def pred_path(pred_dir: Union[str, Path], kind: str, num: int) -> Path:
    name = f"video_{int(num):03d}.json" if kind == "video" else f"ad_{int(num):02d}.json"
    return Path(pred_dir) / name


def run_batch(
    analyzer: VLMAnalyzer,
    items: Iterable[Item],
    pred_dir: Union[str, Path],
    ocr_dir: Optional[Union[str, Path]] = None,
    on_item: Optional[Callable[[str, int, str], None]] = None,
) -> Counter:
    pred_dir = Path(pred_dir)
    pred_dir.mkdir(parents=True, exist_ok=True)
    status: Counter = Counter()
    for kind, num, path in items:
        out = pred_path(pred_dir, kind, num)
        if out.exists():
            try:
                if json.loads(out.read_text(encoding="utf-8")).get("ok"):
                    status["skip"] += 1
                    if on_item:
                        on_item(kind, num, "skip")
                    continue
            except ValueError:
                pass  # 깨진 파일은 다시 만든다
        path = Path(path)
        rec = {"id": int(num), "kind": kind, "file": path.name, "ok": False}
        try:
            blocks = load_ocr_blocks(Path(ocr_dir) / f"{path.stem}.json") if ocr_dir else None
            result = analyzer.analyze(path, ocr_blocks=blocks)
            rec.update(ok=True, ocr_mode=result.ocr_mode, n_tiles=result.n_tiles,
                       judgment=result.judgment.to_dict(), warnings=result.warnings, raw=result.raw_outputs)
        except Exception as e:  # 한 장 실패가 전체 배치를 멈추지 않게
            rec["error"] = f"{type(e).__name__}: {e}"
        out.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
        state = "ok" if rec["ok"] else "fail"
        status[state] += 1
        if on_item:
            on_item(kind, num, state)
    return status


def _image_done(prev: dict) -> bool:
    return prev.get("vlm_judgment") is not None


def _process_image(analyzer, record, repo_root, image_root, keep_raw) -> dict:
    res = dict(record)
    try:
        img = resolve_image_path(record, repo_root=repo_root, image_root=image_root)
        if img is None:
            raise FileNotFoundError(f"이미지를 찾지 못했어요: {record.get('image')}")
        result = analyzer.analyze(img, ocr_blocks=normalize_blocks(record))
        res["vlm_judgment"] = result.judgment.to_dict()
        res["vlm_meta"] = {"ocr_mode": result.ocr_mode, "n_tiles": result.n_tiles, "warnings": result.warnings}
        if keep_raw:
            res["vlm_raw"] = result.raw_outputs
    except Exception as e:
        res["vlm_judgment"] = None
        res["vlm_error"] = f"{type(e).__name__}: {e}"
    return res


def _video_todo(record: dict, prev: dict, max_screens: int) -> list:
    """아직 결과가 없는 장면 목록. 비어 있으면 이 영상은 이미 끝난 것."""
    prev_done = {s.get("id") for s in prev.get("screens", []) if isinstance(s, dict) and s.get("vlm_judgment") is not None}
    return [s for s in select_screens(record, max_screens) if s["id"] not in prev_done]


def _process_video(analyzer, record, prev, repo_root, image_root, max_screens, keep_raw) -> dict:
    """영상 광고: 선택한 장면(대표 프레임)마다 분석한다.

    - 장면별 결과는 `screens[i].vlm_judgment` 에 저장 (block_ids는 그 장면 안의 블록 id 기준)
    - 최상위 `vlm_judgment` 는 장면 결과를 합친 것 (같은 문구는 한 번만, 고지 id는 다시 매김, block_ids는 장면마다
      id가 겹치므로 비움, visual_relation은 null)
    - 이전 실행에서 끝난 장면은 다시 분석하지 않는다(이어하기).
    """
    res = copy.deepcopy(record)
    prev_by_id = {s.get("id"): s for s in prev.get("screens", []) if isinstance(s, dict)}
    selected = select_screens(record, max_screens)
    selected_ids = {s["id"] for s in selected}
    failed = {}
    for s in res["screens"]:
        sid = s["id"]
        if sid not in selected_ids:
            continue
        old = prev_by_id.get(sid, {})
        if old.get("vlm_judgment") is not None:           # 이전에 끝난 장면 재사용
            s["vlm_judgment"], s["vlm_meta"] = old["vlm_judgment"], old.get("vlm_meta")
            continue
        try:
            frame = resolve_path(s.get("frame"), repo_root, image_root)
            if frame is None:
                raise FileNotFoundError(f"프레임 이미지를 찾지 못했어요: {s.get('frame')}")
            result = analyzer.analyze(frame, ocr_blocks=screen_blocks(record, sid), hint=VIDEO_HINT)
            s["vlm_judgment"] = result.judgment.to_dict()
            s["vlm_meta"] = {"ocr_mode": result.ocr_mode, "n_tiles": result.n_tiles, "warnings": result.warnings}
            if keep_raw:
                s["vlm_raw"] = result.raw_outputs
        except Exception as e:
            s["vlm_judgment"] = None
            failed[sid] = f"{type(e).__name__}: {e}"
    parts = [AdJudgment.from_dict(s["vlm_judgment"]) for s in res["screens"]
             if s["id"] in selected_ids and s.get("vlm_judgment") is not None]
    if parts:
        merged = merge_judgments(parts)
        for item in list(merged.claims) + list(merged.disclosures):
            item.block_ids = []
        res["vlm_judgment"] = merged.to_dict()
    else:
        res["vlm_judgment"] = None
    res["vlm_meta"] = {"unit": "screen", "screens_selected": [s["id"] for s in selected],
                       "screens_failed": failed}
    if failed:
        res["vlm_error"] = f"{len(failed)}개 장면 실패: " + "; ".join(f"screen {k}: {v}" for k, v in failed.items())
    return res


def run_json_batch(
    analyzer: VLMAnalyzer,
    json_paths: Iterable[Union[str, Path]],
    out_dir: Union[str, Path],
    repo_root: Union[str, Path] = ".",
    image_root: Optional[Union[str, Path]] = None,
    keep_raw: bool = False,
    max_screens: int = 0,
    on_item: Optional[Callable[[str, int, str], None]] = None,
) -> Counter:
    """OCR JSON(이미지·영상 모두) → (같은 JSON + `vlm_judgment` 채움) 을 out_dir에 저장한다. 원본 파일은 건드리지 않는다.

    이미지: `image` 경로의 이미지 1장을 분석.  영상: 장면(`screens[].frame`)별로 분석 (`max_screens`로 개수 제한, 0=전부).
    이어하기: 이미지는 `vlm_judgment`가 있으면, 영상은 선택된 장면이 모두 끝났으면 건너뛴다.
    실패한 건은 `vlm_error`에 원인이 남고 다음 실행에서 해당 부분만 다시 시도된다.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    status: Counter = Counter()

    def report(k, state):
        status[state] += 1
        if on_item:
            on_item("json", k, state)

    for k, jp in enumerate(json_paths):
        jp = Path(jp)
        out = out_dir / jp.name
        record = load_ocr_json(jp)
        if record is None:
            report(k, "fail")
            continue
        prev: dict = {}
        if out.exists():
            try:
                prev = json.loads(out.read_text(encoding="utf-8"))
            except ValueError:
                prev = {}
        video = record_kind(record) == "video"
        if prev and ((not _video_todo(record, prev, max_screens)) if video else _image_done(prev)):
            report(k, "skip")
            continue
        if video:
            res = _process_video(analyzer, record, prev, repo_root, image_root, max_screens, keep_raw)
        else:
            res = _process_image(analyzer, record, repo_root, image_root, keep_raw)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
        report(k, "fail" if res.get("vlm_error") else "ok")
    return status
