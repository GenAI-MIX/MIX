"""Preflight VLM 파트.

사용 예::

    from preflight_vlm import VLMAnalyzer, QwenVLBackend

    analyzer = VLMAnalyzer(QwenVLBackend())            # GPU 필요
    result = analyzer.analyze("ad.png", ocr_blocks=None)
    print(result.judgment.to_dict())
"""
from .schema import (
    AdJudgment, Claim, Disclosure, VisualRelation, Suspicion,
    PRODUCT_TYPES, CLAIM_ROLES, DISC_ROLES, LEGIBILITY, SUSPICION_TYPES, merge_judgments,
)
from .analyzer import VLMAnalyzer, AnalysisResult, AnalysisError
from .backends import VLMBackend, QwenVLBackend

__version__ = "0.2.0"
__all__ = [
    "AdJudgment", "Claim", "Disclosure", "VisualRelation", "Suspicion",
    "PRODUCT_TYPES", "CLAIM_ROLES", "DISC_ROLES", "LEGIBILITY", "SUSPICION_TYPES", "merge_judgments",
    "VLMAnalyzer", "AnalysisResult", "AnalysisError",
    "VLMBackend", "QwenVLBackend",
]
