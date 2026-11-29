"""VLM 분석기: 이미지(+선택적으로 OCR 블록) → AdJudgment.

통합 담당자가 쓰는 진입점은 `VLMAnalyzer.analyze()` 하나이다.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .backends import VLMBackend
from .imaging import ImageLike, prepare_images
from .ocr_io import normalize_blocks
from .parsing import extract_json_object
from .prompts import RETRY_HINT, build_prompt
from .schema import AdJudgment, merge_judgments


class AnalysisError(RuntimeError):
    """모든 시도에서 유효한 JSON을 얻지 못했을 때."""


@dataclass
class AnalysisResult:
    judgment: AdJudgment
    raw_outputs: List[str] = field(default_factory=list)
    ocr_mode: bool = False
    n_tiles: int = 1
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "judgment": self.judgment.to_dict(),
            "ocr_mode": self.ocr_mode,
            "n_tiles": self.n_tiles,
            "warnings": self.warnings,
        }


class VLMAnalyzer:
    def __init__(self, backend: VLMBackend, max_side: int = 2048, max_tiles: int = 12,
                 max_new_tokens: int = 2000, max_retries: int = 1):
        self.backend = backend
        self.max_side = max_side
        self.max_tiles = max_tiles
        self.max_new_tokens = max_new_tokens
        self.max_retries = max_retries

    def analyze(self, image: ImageLike, ocr_blocks: Optional[List[Dict]] = None,
                hint: Optional[str] = None) -> AnalysisResult:
        """
        image:      파일 경로 또는 PIL 이미지
        ocr_blocks: OCR 파트 결과 블록 리스트(순서 유지). 없으면 VLM이 글자를 직접 읽는 '대체 모드'.
        hint:       프롬프트에 덧붙일 참고 문장(예: 영상 프레임임을 알리는 문장)
        """
        blocks = normalize_blocks(ocr_blocks) if ocr_blocks else None
        ocr_mode = bool(blocks)
        # OCR 블록 번호는 화면 전체 기준이므로 OCR 모드에서는 조각내지 않는다.
        images, _ = prepare_images(image, max_side=self.max_side, max_tiles=self.max_tiles, allow_tiling=not ocr_mode)
        whole = len(images) == 1
        prompt = build_prompt(blocks, whole_image=whole, hint=hint)

        parts: List[AdJudgment] = []
        raws: List[str] = []
        warnings: List[str] = []
        for k, img in enumerate(images):
            judgment = self._ask(img, prompt, raws, warnings, tile_idx=k)
            if judgment is not None:
                # OCR 블록이 없으면 block_ids는 의미가 없다(모델이 예시 숫자를 베끼는 경우가 있어 제거)
                self._drop_invalid_block_ids(judgment, {b["id"] for b in blocks} if blocks else set())
                parts.append(judgment)
        if not parts:
            raise AnalysisError("유효한 JSON 출력을 얻지 못했습니다: " + "; ".join(warnings[-3:]))

        merged = parts[0] if len(parts) == 1 else merge_judgments(parts)
        if len(images) > 1:
            merged.visual_relation = None
        return AnalysisResult(judgment=merged, raw_outputs=raws, ocr_mode=ocr_mode,
                              n_tiles=len(images), warnings=warnings)

    def _ask(self, img, prompt: str, raws: List[str], warnings: List[str], tile_idx: int) -> Optional[AdJudgment]:
        for attempt in range(self.max_retries + 1):
            text = prompt if attempt == 0 else prompt + RETRY_HINT
            raw = self.backend.generate(img, text, max_new_tokens=self.max_new_tokens)
            raws.append(raw)
            try:
                return AdJudgment.from_dict(extract_json_object(raw))
            except (ValueError, json.JSONDecodeError) as e:
                warnings.append(f"tile {tile_idx} attempt {attempt}: {e}")
        return None

    @staticmethod
    def _drop_invalid_block_ids(j: AdJudgment, valid_ids: set) -> None:
        for item in list(j.claims) + list(j.disclosures):
            item.block_ids = [i for i in item.block_ids if i in valid_ids]
