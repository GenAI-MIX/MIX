import { useState, type ReactNode } from 'react'
import { Link, NavLink, useLocation } from 'react-router-dom'
import { STATUS_LABEL, fmtDate, url, useAssets, useSummary } from '../utils/data'
import type { Img, Segment, Status, Verdict } from '../utils/types'

// ---------- 배지: 색만으로 구분하지 않도록 아이콘 + 글자 ----------
const STATUS_ICON: Record<Status, string> = { fix: '!', review: '?', pass: '✓', unknown: '–' }
export function StatusBadge({ status, label }: { status: Status; label?: string }) {
  return (
    <span className={`badge ${status}`} aria-label={`상태: ${label ?? STATUS_LABEL[status]}`}>
      <span className="ic" aria-hidden>{STATUS_ICON[status]}</span>{label ?? STATUS_LABEL[status]}
    </span>
  )
}

// 항목 판정(위반·확인필요·적합·해당없음)은 상태 배지 3종에 맞춰 보여 줍니다.
const VERDICT_STATUS: Record<string, Status> = { 위반: 'fix', 확인필요: 'review', 적합: 'pass', 해당없음: 'unknown' }
export function VerdictBadge({ verdict }: { verdict: Verdict | string }) {
  return <StatusBadge status={VERDICT_STATUS[verdict] ?? 'unknown'} label={verdict} />
}

const RECHECK_STATUS: Record<string, Status> = { 통과: 'pass', '근거 필요': 'review', 불통과: 'fix' }
export function RecheckBadge({ value }: { value: string }) {
  return <StatusBadge status={RECHECK_STATUS[value] ?? 'unknown'} label={`재검사 ${value}`} />
}

// ---------- 【 】 빈칸을 라임으로 ----------
export function Blanks({ text }: { text?: string | null }) {
  if (!text) return null
  const parts = text.split(/(【[^】]*】)/g)
  return <>{parts.map((p, i) => (p.startsWith('【') && p.endsWith('】') ? <mark key={i} className="blank">{p}</mark> : <span key={i}>{p}</span>))}</>
}

// ---------- 이미지: 파일이 없으면 깨지지 않게 대체 ----------
// 1) src가 복사된 파일 목록에 있으면 그 이미지
// 2) 없거나 불러오기에 실패하면 fallback(원본 등) + 안내 문구
// 3) 그것도 없으면 회색 자리표시
export function AssetImage({ img, fallback, alt, note, placeholder = '이미지 준비 중', fit }: {
  img?: Img | null; fallback?: string | null | (string | null | undefined)[]; alt: string; note?: string; placeholder?: string
  fit?: boolean   // 정해진 크기의 틀(썸네일) 안을 채움: 원본 비율을 쓰지 않음
}) {
  const { has, ready } = useAssets()
  const [failed, setFailed] = useState<Record<string, boolean>>({})
  const main = img?.src && has(img.src) && !failed[img.src] ? img.src : null
  const fbs = (Array.isArray(fallback) ? fallback : [fallback]).filter((f): f is string => !!f)
  const alt2 = main ? null : fbs.find(f => has(f) && !failed[f]) ?? null
  const src = main ?? alt2
  const ratio = !fit && img?.w && img?.h ? `${img.w} / ${img.h}` : undefined
  if (!ready || !src) {
    return (
      <div className="ph" style={{ aspectRatio: ratio }} role="img" aria-label={`${alt} (${placeholder})`}>
        <span aria-hidden>▢</span><span>{placeholder}</span>
      </div>
    )
  }
  return (
    <>
      <img src={url(src)} alt={alt} loading="lazy" style={{ aspectRatio: ratio }}
           onError={() => setFailed(f => ({ ...f, [src]: true }))} />
      {!main && note && <div className="overlay">{note}</div>}
    </>
  )
}

export function Figure({ tag, after, children, caption }: { tag: string; after?: boolean; children: ReactNode; caption?: ReactNode }) {
  return (
    <div>
      <div className={`figure${after ? ' after' : ''}`}>{children}<span className="tag">{tag}</span></div>
      {caption && <div className="cap">{caption}</div>}
    </div>
  )
}

// ---------- 타임라인 막대 (영상 고지 구간) ----------
export function TimelineBars({ duration, before, after, required, afterLabel = '수정 후' }: {
  duration: number; before: Segment[]; after: Segment[]; required?: number; afterLabel?: string
}) {
  const pct = (s: number) => `${Math.max(0, Math.min(100, (s / duration) * 100))}%`
  const total = (segs: Segment[]) => mergeLen(segs)
  const row = (label: string, segs: Segment[], cls: string) => (
    <div className="tl-row">
      <span className="tiny muted">{label}</span>
      <div className="tl-track" role="img" aria-label={`${label}: 고지 ${total(segs).toFixed(1)}초 / 영상 ${duration.toFixed(1)}초`}>
        {segs.map((s, i) => (
          <span key={i} className={`tl-seg ${cls}`} style={{ left: pct(s.start), width: `calc(${pct(s.end)} - ${pct(s.start)})` }} title={`${s.label} ${s.start}~${s.end}초`} />
        ))}
      </div>
    </div>
  )
  return (
    <div className="tl">
      {row('수정 전', before, 'before')}
      {row(afterLabel, after, 'after')}
      <div className="tl-axis"><span>0초</span><span>{duration.toFixed(1)}초</span></div>
      <p className="tiny muted" style={{ marginTop: 6 }}>
        고지 노출 {total(before).toFixed(1)}초 → <b>{total(after).toFixed(1)}초</b>
        {required ? ` · 필요 ${required.toFixed(1)}초 (영상의 1/3)` : ''}
      </p>
    </div>
  )
}
function mergeLen(segs: Segment[]) {
  const s = [...segs].sort((a, b) => a.start - b.start)
  let len = 0, cur: [number, number] | null = null
  for (const x of s) {
    if (!cur || x.start > cur[1]) { if (cur) len += cur[1] - cur[0]; cur = [x.start, x.end] }
    else cur[1] = Math.max(cur[1], x.end)
  }
  if (cur) len += cur[1] - cur[0]
  return len
}

// ---------- 상단 고정 헤더 (데스크톱): 로고 · 메뉴 · 슬로건과 리포트 기준일 ----------
// section: 이 화면이 속한 메뉴. 상세는 들어온 경로(점검 시작/전체 결과)에 따라 정해 줌
export function AppHeader({ section }: { section?: 'start' | 'results' } = {}) {
  const { data: s } = useSummary()
  const { pathname } = useLocation()
  const inResults = section ? section === 'results' : pathname.startsWith('/results') || pathname.startsWith('/ads')
  const inStart = section ? section === 'start' : pathname === '/'
  return (
    <header className="app-header">
      <div className="app-header-inner">
        <Link to="/" className="brand" aria-label="clearline 점검 시작">
          <img src="brand/clearline_logo.png" alt="clearline" />
        </Link>
        <nav className="nav" aria-label="주 메뉴">
          <Link to="/" className={inStart ? 'active' : ''} aria-current={inStart ? 'page' : undefined}>점검 시작</Link>
          <Link to="/results" className={inResults ? 'active' : ''} aria-current={inResults ? 'page' : undefined}>전체 결과</Link>
        </nav>
        <div className="header-meta">
          <span className="slogan">읽히는 고지가 신뢰를 만듭니다.</span>
          {s && <span className="date">리포트 기준일 {fmtDate(s.generated_at)}</span>}
        </div>
      </div>
    </header>
  )
}

// '전체 결과' 아래 하위 메뉴: 현황 · 광고 목록
export function ResultsNav() {
  return (
    <nav className="sub-nav" aria-label="전체 결과">
      <NavLink to="/results">현황</NavLink>
      <NavLink to="/ads">광고 목록</NavLink>
    </nav>
  )
}

export function Loading({ error }: { error?: string | null }) {
  return (
    <div className="empty">
      {error ? <>데이터를 불러오지 못했습니다.<br /><span className="tiny">{error}</span><br /><span className="tiny">레포 루트에서 python report/build_report.py --all → python web/scripts/sync_data.py 를 실행했는지 확인하세요.</span></> : '불러오는 중…'}
    </div>
  )
}
