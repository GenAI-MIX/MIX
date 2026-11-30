import { useEffect, useMemo, useState } from 'react'
import { humanizeDeep } from './terms'
import type { AdReport, Assets, HashMap, IndexFile, Kind, Sample, Status, SummaryFile } from './types'

// JSON의 src는 레포 루트 기준 상대 경로이고, sync_data.py가 public/ 아래에 같은 경로로 복사합니다.
// base './' + HashRouter라 문서 위치 기준 상대 경로로 그대로 읽습니다.
export const REPORT_DIR = 'data/processed/report'

export const url = (rel: string) => encodeURI(rel)

const cache = new Map<string, Promise<unknown>>()
export function getJSON<T>(rel: string): Promise<T> {
  if (!cache.has(rel)) {
    cache.set(rel, fetch(url(rel)).then(r => {
      if (!r.ok) throw new Error(`${rel}: ${r.status}`)
      return r.json()
    }))
  }
  return cache.get(rel) as Promise<T>
}

export function useJSON<T>(rel: string | null) {
  const [state, set] = useState<{ data: T | null; error: string | null }>({ data: null, error: null })
  useEffect(() => {
    if (!rel) return
    let alive = true
    set({ data: null, error: null })
    getJSON<T>(rel).then(d => alive && set({ data: d, error: null }), e => alive && set({ data: null, error: String(e.message ?? e) }))
    return () => { alive = false }
  }, [rel])
  return state
}

export const useIndex = () => useJSON<IndexFile>(`${REPORT_DIR}/index.json`)
export const useSummary = () => useJSON<SummaryFile>(`${REPORT_DIR}/summary.json`)
// 상세 리포트: 화면에 보여 줄 때 내부 표현(05·06·LLM 등)을 사용자용 말로 바꾼 사본 (원본 JSON은 그대로)
export function useAd(id: string | undefined) {
  const st = useJSON<AdReport>(id ? `${REPORT_DIR}/ads/${id}.json` : null)
  const data = useMemo(() => (st.data ? humanizeDeep(st.data) : null), [st.data])
  return { data, error: st.error }
}

// 실제로 복사된 파일 목록 (sync_data.py → public/data/assets.json). 없으면 빈 목록 → 모두 대체 화면
const EMPTY: Assets = { files: [], demos: {} }
let assetSet: Set<string> | null = null
export function useAssets() {
  const { data } = useJSON<Assets>('data/assets.json')
  const a = data ?? EMPTY
  if (data && !assetSet) assetSet = new Set(a.files)
  return { has: (src?: string | null) => !!src && !!assetSet?.has(src), demos: a.demos, ready: !!data }
}

// 썸네일이 없는 광고의 대체 썸네일 (sync_data.py → public/data/thumbs.json): {id: {src, by}}
export type ThumbMap = Record<string, { src: string | null; by: 'keyframe' | 'frame' | 'none' }>
export function useThumbs(): ThumbMap {
  return useJSON<ThumbMap>('data/thumbs.json').data ?? {}
}

// 고지 줄 위치 (sync_data.py → public/data/notices.json, 06 원본 좌표계): {id: {size: [w, h], boxes}}
export type NoticeMap = Record<string, { size: [number, number]; boxes: [number, number, number, number][] }>
export function useNotices(): NoticeMap {
  return useJSON<NoticeMap>('data/notices.json').data ?? {}
}

export const useSamples = () => useJSON<Sample[]>('data/samples.json')
export const useHashes = () => useJSON<HashMap>('data/hashes.json')

export const KIND_LABEL: Record<Kind, string> = { image: '이미지', video: '영상', video_capture: '기존 영상 캡처' }
export const STATUS_LABEL: Record<Status, string> = { fix: '수정 필요', review: '확인 필요', pass: '통과', unknown: '결과 없음' }
export const STATUS_ORDER: Status[] = ['fix', 'review', 'pass', 'unknown']
export const labelToStatus = (label: string): Status =>
  (Object.entries(STATUS_LABEL).find(([, v]) => v === label)?.[0] as Status) ?? 'unknown'

export const fmtDate = (s?: string | null) => (s ? s.slice(0, 10) : '-')
export function fmtNum(v: number | null | undefined) {
  if (v === null || v === undefined) return '—'
  return Number.isInteger(v) ? String(v) : String(Math.round(v * 1000) / 1000)
}
