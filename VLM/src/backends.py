"""VLM 백엔드. 분석 로직(analyzer)은 백엔드 종류를 몰라도 되도록 `generate()` 하나만 요구한다.

다른 모델(OpenAI/Claude API 등)을 비교하려면 `VLMBackend`를 만족하는 클래스를 하나 더 만들면 된다.
"""
from __future__ import annotations

from typing import Protocol

from PIL import Image

DEFAULT_MODEL_ID = "Qwen/Qwen3-VL-4B-Instruct"


class VLMBackend(Protocol):
    def generate(self, image: Image.Image, prompt: str, max_new_tokens: int = 2000) -> str:
        ...


class QwenVLBackend:
    """Hugging Face transformers로 Qwen3-VL을 직접 실행한다 (API 키 불필요, GPU 필요)."""

    def __init__(self, model_id: str = DEFAULT_MODEL_ID, dtype: str = "float16", device_map: str = "auto"):
        # 무거운 import는 여기서만 (GPU 없는 환경에서도 패키지 import/테스트가 되도록)
        import torch
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration

        self._torch = torch
        self.model_id = model_id
        torch_dtype = getattr(torch, dtype)
        try:  # 최신 transformers는 dtype=, 구버전은 torch_dtype=
            self.model = Qwen3VLForConditionalGeneration.from_pretrained(
                model_id, dtype=torch_dtype, device_map=device_map
            )
        except TypeError:
            self.model = Qwen3VLForConditionalGeneration.from_pretrained(
                model_id, torch_dtype=torch_dtype, device_map=device_map
            )
        self.processor = AutoProcessor.from_pretrained(model_id)

    def generate(self, image: Image.Image, prompt: str, max_new_tokens: int = 2000) -> str:
        messages = [{"role": "user", "content": [
            {"type": "image", "image": image},
            {"type": "text", "text": prompt},
        ]}]
        inputs = self.processor.apply_chat_template(
            messages, tokenize=True, add_generation_prompt=True,
            return_dict=True, return_tensors="pt",
        ).to(self.model.device)
        inputs.pop("token_type_ids", None)  # 공식 예시와 동일하게 제거
        with self._torch.inference_mode():
            out = self.model.generate(**inputs, max_new_tokens=max_new_tokens, do_sample=False)
        trimmed = [o[len(i):] for i, o in zip(inputs.input_ids, out)]
        return self.processor.batch_decode(
            trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False
        )[0]
