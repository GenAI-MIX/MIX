"""모델 출력 텍스트에서 JSON 객체를 꺼낸다 (코드블록·앞뒤 설명이 섞여도 처리)."""
from __future__ import annotations

import json
from typing import Any, Dict


def extract_json_object(text: str) -> Dict[str, Any]:
    s = (text or "").strip()
    start = s.find("{")
    if start < 0:
        raise ValueError("JSON 객체를 찾지 못했습니다")
    depth, in_str, esc = 0, False, False
    for i in range(start, len(s)):
        ch = s[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                obj = json.loads(s[start:i + 1])
                if not isinstance(obj, dict):
                    raise ValueError("JSON 최상위가 객체가 아닙니다")
                return obj
    raise ValueError("JSON 괄호가 닫히지 않았습니다 (출력이 잘렸을 수 있음)")
