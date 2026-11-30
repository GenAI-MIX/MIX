import { useEffect, useMemo, useState } from 'react'
import { humanizeDeep } from './terms'
import type { AdReport, Assets, HashMap, IndexFile, Kind, Sample, Status, SummaryFile } from './types'

// JSON의 src는 레포 루트 기준 상대 경로이고, sync_data.py가 public/ 아래에 같은 경로로 복사합니다.
// base './' + HashRouter라 문서 위치 기준 상대 경로로 그대로 읽습니다.
export const REPORT_DIR = 'data/processed/report'

// 실시간 분석(로컬 서버 scripts/live_server.py): 업로드 광고 ID는 U001, U002 …
// 배포 사이트에서는 쓰지 않고, 이 노트북(localhost)에서 연 화면만 로컬 서버를 찾습니다.
export const LIVE_BASE = (import.meta as { env?: Record<string, string | undefined> }).env?.VITE_LIVE_SERVER || 'http://127.0.0.1:8765'
export const LIVE_ALLOWED = typeof location !== 'undefined' && ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
export const isLiveId = (id?: string | null) => !!id && /^U\d{3,}$/.test(id)
const LIVE_PATH = /(^|\/)U\d{3,}([_./]|$)/
export const isLivePath = (rel?: string | null) => !!rel && LIVE_PATH.test(rel)

export const url = (rel: string) =>
  /^https?:/.test(rel) ? rel : isLivePath(rel) ? `${LIVE_BASE}/files/${encodeURI(rel)}` : encodeURI(rel)

// 실시간 분석 광고의 번호 상자·고지 줄 위치 (서버 /api/reports/{id}/extras). useAd가 리포트와 함께 받아 둠
export const liveExtras: Record<string, { markers: unknown; notices: unknown }> = {}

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

export function useJSON<T>(rel: string | null, load: (rel: string) => Promise<T> = getJSON) {
  const [state, set] = useState<{ data: T | null; error: string | null }>({ data: null, error: null })
  useEffect(() => {
    if (!rel) return
    let alive = true
    set({ data: null, error: null })
    load(rel).then(d => alive && set({ data: d, error: null }), e => alive && set({ data: null, error: String(e.message ?? e) }))
    return () => { alive = false }
  }, [rel])
  return state
}

export const useIndex = () => useJSON<IndexFile>(`${REPORT_DIR}/index.json`)
export const useSummary = () => useJSON<SummaryFile>(`${REPORT_DIR}/summary.json`)
// 상세 리포트: 화면에 보여 줄 때 내부 표현(05·06·LLM 등)을 사용자용 말로 바꾼 사본 (원본 JSON은 그대로)
function getLiveAd(id: string): Promise<AdReport> {
  const key = `live:${id}`
  if (!cache.has(key)) {
    const failed = (what: string) => (r: Response) => {
      if (!r.ok) throw new Error(`${what}: ${r.status}`)
      return r.json()
    }
    cache.set(key, Promise.all([
      fetch(`${LIVE_BASE}/api/reports/${id}`).then(failed('리포트')),
      fetch(`${LIVE_BASE}/api/reports/${id}/extras`).then(failed('번호 상자')),
    ]).then(([r, x]) => { liveExtras[id] = x; return r }, e => {
      cache.delete(key)   // 서버를 켠 뒤 다시 열면 받을 수 있게
      throw new Error(`로컬 분석 서버에서 결과를 받지 못했습니다 (${String(e?.message ?? e)}). python scripts/live_server.py가 켜져 있는지 확인하세요.`)
    }))
  }
  return cache.get(key) as Promise<AdReport>
}

export function useAd(id: string | undefined) {
  const live = isLiveId(id)
  const st = useJSON<AdReport>(id ? (live ? id : `${REPORT_DIR}/ads/${id}.json`) : null, live ? getLiveAd : getJSON)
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
  // 실시간 분석 광고의 이미지는 로컬 서버가 줌 (assets.json에 없음)
  return { has: (src?: string | null) => !!src && (isLivePath(src) || !!assetSet?.has(src)), demos: a.demos, ready: !!data }
}

// 썸네일이 없는 광고의 대체 썸네일 (sync_data.py → public/data/thumbs.json): {id: {src, by}}
export type ThumbMap = Record<string, { src: string | null; by: 'keyframe' | 'frame' | 'none' }>
export function useThumbs(): ThumbMap {
  return useJSON<ThumbMap>('data/thumbs.json').data ?? {}
}

// 고지 줄 위치 (sync_data.py → public/data/notices.json, 06 원본 좌표계): {id: {size: [w, h], boxes}}
export type NoticeMap = Record<string, { size: [number, number]; boxes: [number, number, number, number][] }>
export function useNotices(): NoticeMap {
  const m = useJSON<NoticeMap>('data/notices.json').data ?? {}
  return withLive(m, 'notices')
}

// 정적 목록(sync_data.py)에 실시간 분석 광고 항목을 더함
export function withLive<T>(m: Record<string, T>, part: 'markers' | 'notices'): Record<string, T> {
  const ids = Object.keys(liveExtras)
  if (!ids.length) return m
  const out = { ...m }
  for (const id of ids) {
    const v = liveExtras[id][part] as T | null
    if (v) out[id] = v
  }
  return out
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
