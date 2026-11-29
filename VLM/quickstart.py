"""이미지 1장을 분석해서 JSON 구조(+선택 확장)로 출력한다.

    python scripts/quickstart.py --image ad.png                         # 실제 Qwen3-VL (기본값, NVIDIA GPU 필요)
    python scripts/quickstart.py --image ad.png --ocr-json AD01.json    # 팀 OCR 결과와 함께(OCR 모드)
    python scripts/quickstart.py --image ad.png --backend fake          # (선택) GPU 없이 배선만 확인하는 가짜 응답

기본은 실제 모델이다. `--backend fake`는 필수가 아닌 개발용 옵션이며, 출력은 고정된 가짜 응답이라 성능과 무관하다.
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))   # pip install -e 없이도 실행되게

from preflight_vlm import FakeBackend, VLMAnalyzer  # noqa: E402
from preflight_vlm.ocr_io import load_ocr_blocks  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", required=True)
    ap.add_argument("--ocr-json", default=None, help="팀 OCR JSON (있으면 OCR 모드)")
    ap.add_argument("--backend", choices=["fake", "qwen"], default="qwen")
    ap.add_argument("--model-id", default=None)
    ap.add_argument("--dtype", default="float16", help="GPU가 bfloat16을 지원하면 bfloat16도 가능")
    ap.add_argument("--show-raw", action="store_true", help="모델 원문 출력도 보기(프롬프트 디버깅용)")
    a = ap.parse_args()

    image = Path(a.image)
    if not image.exists():
        sys.exit(f"이미지를 찾지 못했어요: {image}")

    if a.backend == "fake":
        backend = FakeBackend()
    else:
        from preflight_vlm import QwenVLBackend
        from preflight_vlm.backends import DEFAULT_MODEL_ID
        backend = QwenVLBackend(a.model_id or DEFAULT_MODEL_ID, dtype=a.dtype)

    blocks = load_ocr_blocks(a.ocr_json) if a.ocr_json else None
    if a.ocr_json and not blocks:
        print(f"(경고) OCR JSON에서 ocr_blocks를 읽지 못해 대체 모드로 진행합니다: {a.ocr_json}")

    result = VLMAnalyzer(backend).analyze(image, ocr_blocks=blocks)
    print(json.dumps(result.to_dict(), ensure_ascii=False, indent=2))
    if a.show_raw:
        print("\n--- 모델 원문 ---")
        for i, raw in enumerate(result.raw_outputs):
            print(f"[{i}] {raw}")


if __name__ == "__main__":
    main()
