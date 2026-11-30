// report/README.md의 구조를 그대로 옮긴 타입. index.json·summary.json은 build_report.py 실제 출력 기준.
// 없는 파트는 null 또는 빈 배열이라 대부분 선택(?)·null 허용으로 둡니다.

export type Kind = 'image' | 'video' | 'video_capture'
export type Status = 'fix' | 'review' | 'pass' | 'unknown'
export type Verdict = '위반' | '확인필요' | '적합' | '해당없음'
export type Priority = '필수' | '디자이너' | '확인'
export type Section = 'checks' | 'display_fix' | 'text_fix'

export interface Img { src: string; w?: number; h?: number }
export type VerdictCounts = Partial<Record<Verdict, number>>
export type ActionCounts = Partial<Record<Priority, number>>

// ---------- index.json ----------
export interface IndexAd {
  id: string; kind: Kind; brand: string | null; title: string | null; product: string | null; media: string | null
  thumb: Img | null; status: Status; status_label: string; headline: string
  action_counts: ActionCounts; verdict_counts: VerdictCounts
  display_decision: string | null; grade: string | null; profile: string | null; file: string
}
export interface IndexFile { schema_version: string; generated_at: string; count: number; profiles: Record<string, string>; ads: IndexAd[] }

// ---------- summary.json ----------
export interface FrequentCheck { check_id: string; item: string; area: string; 위반: number; 확인필요: number }
export interface SummaryFile {
  schema_version: string; generated_at: string; total: number
  by_status: Record<string, number>
  by_kind: Record<string, Record<string, number>>
  display_decisions: Record<string, Record<string, number>>
  actions: { by_priority: Record<string, number>; needs_input: number; evidence_issue: number }
  frequent_checks: FrequentCheck[]
}

// ---------- ads/{id}.json ----------
export interface Action {
  id: number; priority: Priority; rank: number; type: string; area: string
  verb: string; target: string; title: string; detail: string; source: string
  check_ids: string[]; needs_input: boolean; evidence_issue: string | null; section: Section | null
}
export interface Evidence {
  card_id: string; found?: boolean; citation: string; doc?: string; doc_type?: string; article?: string
  article_title?: string; clause?: string; text?: string; url?: string; effective?: string; quoted?: boolean
}
export interface CheckItem {
  check_id: string; item: string; area: string; verdict: Verdict; verdict_05?: string | null; basis: string
  reason?: string; measure?: string; ad_quote?: string; quote?: string; evidence?: Evidence[]
  law?: string; rule?: string; evidence_issue?: string | null; recheck?: string | null
  profile_value?: { value: number | null; threshold: number | null; label: string } | null
  handled_by?: string | null; notes?: string[]
}
export interface Area { area: string; counts: VerdictCounts; items: CheckItem[] }
export interface Checks { counts: VerdictCounts; areas: Area[]; not_applicable: { check_id: string; item: string; area: string }[] }

export interface FixCheck {
  id: string; label: string; help?: string; threshold: number | null; op: string
  before: number | null; after: number | null; pass_before: boolean | null; pass_after: boolean | null
}
export interface DesignerBrief { summary?: string; todo?: string[]; space?: string[]; why_not_auto?: string[]; ideas?: string[]; keep?: string[] }
export interface Profile {
  label: string; decision: string | null; summary?: string; grade: string | null; grade_reasons?: string[]
  needs_input?: boolean; has_result: boolean; checks: FixCheck[]
  problems?: { check: string; label: string; text: string }[]
  method?: { name: string; label: string; explain: string } | null
  alternatives?: { name: string; label: string; passed: boolean; recommended: boolean; explain: string; why_not: string[]; image: Img | null }[]
  added_text?: { check: string; text: string; needs_input?: boolean }[]
  designer_brief?: DesignerBrief | null
  result_image?: Img | null
}
export interface Segment { start: number; end: number; kind: string; label: string }
export interface TimelineCheck { id: string; name: string; value: number | null; threshold: number | null; op: string; ok: boolean | null }
export interface Timeline {
  duration?: number; required_seconds?: number; before: Segment[]; after: Segment[]; after_applied?: boolean
  notes?: string[]; checks_before?: TimelineCheck[]; checks_after?: TimelineCheck[]
}
export interface Keyframe { t: number; label: string; segment_kind: string; before: Img | null; after: Img | null }
export interface DisplayFix {
  kind: Kind
  // 이미지·영상 캡처
  profile?: string; profile_label?: string; original_image?: Img | null
  profiles?: Record<string, Profile>; matrix?: { profile: string; label: string; decision: string | null; grade: string | null }[]
  // 영상 캡처(timeline) · 영상(한 덩어리)
  decision?: string | null; summary?: string; grade?: string | null; grade_reasons?: string[]; needs_input?: boolean
  has_result?: boolean; checks?: FixCheck[]; timeline?: Timeline | null; keyframes?: Keyframe[]
  edit_steps?: string[]; why_not?: string[]
}
export interface Alternative { text: string; changed: string; fill: string[]; recheck: string; recheck_reason?: string }
export interface TextFix {
  add: { check_id: string; item: string; verdict: string; text: string; needs_input: boolean; reason: string; evidence_issue: string | null }[]
  rewrite: { check_id: string; item: string; verdict: string; original: string; reason: string; card_ids: string[]; evidence_issue: string | null; alternatives: Alternative[] }[]
  skipped: { check_id: string; reason: string }[]
}
export interface AdReport {
  schema_version: string; id: string; kind: Kind; generated_at?: string
  ad: { brand: string | null; title: string | null; link: string | null; product: string | null; product_by?: string | null
        product_reason?: string | null; media: string | null; size?: number[] | null; duration?: number | null
        original_image?: string | null; thumb: Img | null }
  overall: { status: Status; status_label: string; headline: string; summary: string[]; action_counts: ActionCounts }
  actions: Action[]
  checks: Checks | null
  display_fix: DisplayFix | null
  text_fix: TextFix | null
  ai_opinion?: { group: string; label: string; text: string }[]
  meta: { judge_model: string | null; judged_at: string | null; suggest_created_at?: string | null; profile?: string | null; warnings: string[]; disclaimer: string }
}

export interface Assets { files: string[]; demos: Record<string, { before: string; after: string }> }

// 점검 시작 화면 (sync_data.py → public/data/samples.json, hashes.json)
export interface Sample { id: string; label: string; reason: string; file: string | null; filename: string | null; ok: boolean }
export type HashMap = Record<string, string>
