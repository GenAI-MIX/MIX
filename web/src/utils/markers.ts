import { useJSON, withLive } from './data'
import type { Action, AdReport } from './types'

// 문제 위치 상자 (sync_data.py → public/data/markers.json, 06 원본 좌표계)
export type Box = [number, number, number, number]
export interface AdMarkers { size: [number, number]; notice: Box[]; profiles: Record<string, Record<string, Box[]>> }
export type MarkerMap = Record<string, AdMarkers>
export const useMarkers = (): MarkerMap => withLive(useJSON<MarkerMap>('data/markers.json').data ?? {}, 'markers')

export const MAX_NUMBERED = 5
const PRIORITY_ORDER = { 필수: 0, 디자이너: 1, 확인: 2 } as const
// 표시 방법(위험고지 자체) 조치는 항목 상자가 없으면 고지 줄 위치를 씀
const DISPLAY_TYPES = new Set(['replace_display', 'designer', 'add_notice'])

export interface Numbered { no: number; action: Action; boxes: Box[]; by: 'check' | 'notice' | null }

export function sortActions(actions: Action[]) {
  return [...actions].sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.rank - b.rank || a.id - b.id)
}

/** 우선순위 상위 최대 5개 조치에 ①②③… 번호를 붙이고, 판형별 위치 상자를 찾습니다. */
export function numberActions(r: AdReport, m: AdMarkers | undefined, profile: string): Numbered[] {
  const by = m?.profiles?.[profile] ?? {}
  return sortActions(r.actions).slice(0, MAX_NUMBERED).map((a, i) => {
    const cid = a.check_ids.find(c => (by[c]?.length ?? 0) > 0)
    if (cid) return { no: i + 1, action: a, boxes: by[cid], by: 'check' as const }
    if ((DISPLAY_TYPES.has(a.type) || a.area === '표시 방법') && (m?.notice?.length ?? 0) > 0) {
      return { no: i + 1, action: a, boxes: m!.notice, by: 'notice' as const }
    }
    return { no: i + 1, action: a, boxes: [], by: null }
  })
}

export const circled = (n: number) => '①②③④⑤⑥⑦⑧⑨⑩'[n - 1] ?? String(n)
