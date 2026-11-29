// 화면에 보여 줄 때만 내부 표현을 사용자용 말로 바꿉니다. 원본 JSON은 그대로 둡니다.
// 규칙은 순서대로 적용합니다(긴 표현을 먼저). 숫자 '05'처럼 다른 뜻과 겹칠 수 있는 말은 문맥이 있는 표현만 바꿉니다.
export const TERMS: [RegExp, string][] = [
  [/LLM 종합 의견/g, 'AI 종합 의견'],
  [/LLM 판정/g, 'AI 판단'],
  [/LLM 답변/g, 'AI 답변'],
  [/\bLLM\b/g, 'AI'],
  [/05 표시: /g, '참고: '],
  [/05 항목 판정/g, '항목별 판정'],
  [/05 판정/g, '항목별 판정'],
  [/\(05·/g, '(항목별 판정·'],
  [/\(05: /g, '(항목별 판정: '],
  [/06 수정안/g, '표시 방법 수정안'],
  [/06 측정/g, '표시 방법 측정'],
  [/ ?\(inputs\/notice_text\)/g, ''],
  [/\(VLM\)/g, '(AI 이미지 인식)'],
  [/\bVLM\b/g, 'AI 이미지 인식'],
  [/STT 없음/g, '음성 인식 결과 없음'],
  [/\bOCR\b/g, '글자 인식'],
]

export function humanize(text: string): string {
  let t = text
  for (const [re, to] of TERMS) t = t.replace(re, to)
  return t
}

// 원문 그대로 보여 줘야 하는 값(근거 조항 원문·인용, 광고 문구, 경로·ID·모델 이름)은 바꾸지 않음
const KEEP = new Set([
  'src', 'url', 'file', 'id', 'card_id', 'card_ids', 'check_id', 'check_ids', 'source', 'judge_model', 'original_image',
  'quote', 'ad_quote', 'original', 'text_raw', 'citation', 'doc', 'article', 'article_title', 'clause', 'law', 'evidence',
])
const KEEP_IN_TEXT = new Set(['evidence'])   // evidence[].text는 조항 원문

export function humanizeDeep<T>(v: T, key = ''): T {
  if (typeof v === 'string') return (KEEP.has(key) ? v : humanize(v)) as T
  if (Array.isArray(v)) return v.map(x => humanizeDeep(x, key)) as T
  if (v && typeof v === 'object') {
    if (KEEP_IN_TEXT.has(key)) return v
    const out: Record<string, unknown> = {}
    for (const [k, x] of Object.entries(v as Record<string, unknown>)) out[k] = KEEP.has(k) && k !== 'evidence' ? x : humanizeDeep(x, k)
    return out as T
  }
  return v
}
