import { useEffect, useRef, useState, type MutableRefObject, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Link, useLocation, useParams } from 'react-router-dom'
import {
  AppHeader, AssetImage, Blanks, Figure, Loading, RecheckBadge, StatusBadge, TimelineBars, VerdictBadge,
} from '../components/ui'
import { KIND_LABEL, LIVE_BASE, fmtDate, fmtNum, isLiveId, url, useAd, useAssets, useJSON, useNotices, useThumbs } from '../utils/data'
import { circled, numberActions, useMarkers, type AdMarkers, type Numbered } from '../utils/markers'
import type { Action, AdReport, CheckItem, DisplayFix, FixCheck, Img, Profile, Section, TextFix, TimelineCheck } from '../utils/types'

const PRIORITY_ORDER = { 필수: 0, 디자이너: 1, 확인: 2 } as const
const SECTION_ID: Record<Section, string> = { checks: 'sec-checks', display_fix: 'sec-display', text_fix: 'sec-text' }
// 섹션으로 이동: '자세히 보기' 등 접힌 곳을 먼저 펼침
function scrollToId(id: string) {
  const el = document.getElementById(id)
  if (!el) return
  for (let p: HTMLElement | null = el; p; p = p.parentElement) if (p instanceof HTMLDetailsElement) p.open = true
  el.scrollIntoView({ behavior: 'auto', block: 'start' })
}
const scrollTo = (s: Section | null) => s && scrollToId(SECTION_ID[s])
// ③의 항목으로 이동: 접힌 영역·'적합 N건 보기'를 펼치고 잠깐 강조
function scrollToCheck(checkId: string) {
  const el = document.getElementById(`chk-${checkId}`)
  if (!el) return
  for (let p = el.parentElement; p; p = p.parentElement) if (p instanceof HTMLDetailsElement) p.open = true
  // 접힌 곳을 연 직후라 높이가 바뀌므로 부드러운 스크롤 대신 바로 이동하고, 강조로 위치를 알려 줌
  el.scrollIntoView({ behavior: 'auto', block: 'start' })
  el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash')
}
// ②·⑤에서 쓰는 한 줄 설명 + '자세히'(③의 해당 항목으로)
function OneLine({ text, checkId, has }: { text?: string | null; checkId?: string; has: (id: string) => boolean }) {
  if (!text) return null
  return (
    <div className="one-line">
      <span className="clamp1" title={text}><Blanks text={text} /></span>
      {checkId && has(checkId) && <button className="more-link" onClick={e => { e.stopPropagation(); scrollToCheck(checkId) }}>자세히</button>}
    </div>
  )
}

export default function AdDetail() {
  const { id } = useParams()
  const { data: r, error } = useAd(id)
  // 점검 시작(샘플·업로드)에서 왔으면 '점검 시작 › ID', 그 밖(목록·직접 주소)은 '전체 결과 › 광고 목록 › ID'
  const fromStart = (useLocation().state as { from?: string } | null)?.from === 'start'
  return (
    <>
      <AppHeader section={fromStart ? 'start' : 'results'} />
      <main className="page">
        <nav className="crumb" aria-label="위치">
          {fromStart
            ? <><Link to="/">점검 시작</Link><span aria-hidden>›</span><b>{id}</b></>
            : <><Link to="/results">전체 결과</Link><span aria-hidden>›</span><Link to="/ads">광고 목록</Link><span aria-hidden>›</span><b>{id}</b></>}
        </nav>
        {isLiveId(id) && <LiveBadge id={id!} />}
        {!r ? <Loading error={error} /> : <Report key={r.id} r={r} />}
      </main>
    </>
  )
}

// 실시간 분석한 광고(U###): 로컬 서버의 작업 기록(원본 파일 이름·걸린 시간)과 함께 표시
const liveJob = (id: string) => fetch(`${LIVE_BASE}/api/jobs/${id}`, { cache: 'no-store' })
  .then(r => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
function LiveBadge({ id }: { id: string }) {
  const { data: j } = useJSON<{ source_name?: string; elapsed_sec?: number | null; ended_at?: string | null }>(id, liveJob)
  return (
    <div className="live-badge" role="note">
      <span className="chip dark">이 노트북에서 실시간 분석한 결과</span>
      <span className="small">
        {[j?.source_name, j?.elapsed_sec != null ? `분석 ${Math.round(j.elapsed_sec)}초` : null, j?.ended_at ? fmtDate(j.ended_at) : null].filter(Boolean).join(' · ')}
      </span>
      <span className="small muted">AI 이미지 인식 결과 없음 (GPU가 필요해 실시간 분석에서는 실행하지 않습니다)</span>
    </div>
  )
}

// 판형 순서: 기준 판형 먼저
function profileKeys(d: DisplayFix | null) {
  const keys = Object.keys(d?.profiles ?? {})
  return d?.profile && keys.includes(d.profile) ? [d.profile, ...keys.filter(k => k !== d.profile)] : keys
}

function Report({ r }: { r: AdReport }) {
  const keys = profileKeys(r.display_fix)
  const [profile, setProfile] = useState(keys[0] ?? '')   // 왼쪽 이미지와 ④ 수치가 같은 판형을 봄
  const [active, setActive] = useState<number | null>(null)   // 강조할 번호 (카드에 마우스·초점)
  const [pinned, setPinned] = useState<number | null>(null)   // 카드를 눌러 고정한 번호
  const openCompare = useRef<(() => void) | null>(null)       // [수정안 보기] → 확대 보기 나란히
  const checkIds = new Set((r.checks?.areas ?? []).flatMap(a => a.items.map(it => it.check_id)))
  const hasCheck = (id: string) => checkIds.has(id)
  const markers = useMarkers()[r.id]
  const numbered = numberActions(r, markers, profile)
  const shown = active ?? pinned
  usePrintExpand()   // 브라우저 인쇄(Ctrl+P)로 저장해도 펼쳐진 리포트가 나오게
  usePrintParam()
  return (
    <>
      {/* 인쇄할 때만: 머리말 */}
      <header className="print-only print-head">
        <img src="brand/clearline_logo.png" alt="clearline" />
        <div>
          <b>사전 점검 리포트</b>
          <span>{[r.id, r.ad.brand].filter(Boolean).join(' · ')}</span>
        </div>
        <span className="print-date">리포트 기준일 {fmtDate(r.generated_at)}</span>
      </header>

      {/* 첫 화면: 왼쪽 광고와 ①②③ 상자, 오른쪽 사전 점검 결과와 같은 번호의 문제 카드 */}
      <div className="report-first">
        <aside className="rf-media" aria-label="광고와 문제 위치">
          <MediaPanel r={r} keys={keys} profile={profile} setProfile={setProfile}
                      markers={markers} numbered={numbered} active={shown} setActive={setActive} openCompare={openCompare} />
        </aside>
        <ResultPanel r={r} numbered={numbered} active={shown} setActive={setActive}
                     pinned={pinned} setPinned={setPinned} openCompare={openCompare} />
      </div>

      {/* 자세히 보기: 기존 섹션 (기본은 접힘) */}
      <details className="more-details" id="sec-more">
        <summary>
          <b>자세히 보기</b>
          <span className="muted small">해야 할 일 전체 {r.actions.length}건 · 항목별 판정 · 표시 방법 수정안 · 문구 수정 제안{r.display_fix?.kind === 'video' ? ' · 데모 영상' : ''}</span>
        </summary>
        <div className="more-body">
          <Actions actions={r.actions} has={hasCheck} />
          <ChecksSection r={r} />
          <DisplaySection r={r} d={r.display_fix} keys={keys} profile={profile} setProfile={setProfile} />
          <TextSection t={r.text_fix} has={hasCheck} />
        </div>
      </details>

      {/* 인쇄할 때만(요약 리포트): 이미지·상태·번호 카드·검토 항목 표·수정 전후 수치 */}
      <SummaryPrint r={r} numbered={numbered} markers={markers} profile={profile} />

      <footer className="footer screen-only">
        {r.meta.disclaimer}<br />
        판정 모델 {r.meta.judge_model ?? '-'} · 판정 {fmtDate(r.meta.judged_at)}
        {r.meta.suggest_created_at ? ` · 문구 제안 ${fmtDate(r.meta.suggest_created_at)}` : ''}
        {r.generated_at ? ` · 리포트 ${fmtDate(r.generated_at)}` : ''}
      </footer>
      {/* 인쇄할 때만: 꼬리말 */}
      <footer className="print-only print-foot">
        <p><b>본 리포트는 정식 심의 전 사전 점검 결과이며, 최종 판단은 담당자가 합니다.</b></p>
        <p>판정 모델 {r.meta.judge_model ?? '-'} · 판정 {fmtDate(r.meta.judged_at)}
          {r.meta.suggest_created_at ? ` · 문구 제안 ${fmtDate(r.meta.suggest_created_at)}` : ''} · 리포트 기준일 {fmtDate(r.generated_at)} · clearline</p>
      </footer>
    </>
  )
}

// 영상 시각 00:12
const mmss = (t: number) => `${String(Math.floor(t / 60)).padStart(2, '0')}:${String(Math.floor(t % 60)).padStart(2, '0')}`
function noticeTimes(d: DisplayFix | null) {
  // 겹치는 구간은 하나로 합쳐 보여 줌
  const segs = [...(d?.timeline?.before ?? [])].sort((a, b) => a.start - b.start)
  const merged: [number, number][] = []
  for (const x of segs) {
    const last = merged[merged.length - 1]
    if (last && x.start <= last[1]) last[1] = Math.max(last[1], x.end)
    else merged.push([x.start, x.end])
  }
  return merged.map(([a, b]) => `${mmss(a)}–${mmss(b)}`)
}

// 리포트 내보내기: 요약본·전체본 중 골라 인쇄 창(PDF로 저장)을 엶.
// 인쇄 모드는 body[data-print]로 정함: summary = 요약 리포트, 없음 = 전체 리포트(지금까지의 인쇄 그대로, Ctrl+P도 같음)
type PrintMode = 'summary' | 'full'
function printReport(mode: PrintMode) {
  if (mode === 'summary') document.body.dataset.print = 'summary'
  else delete document.body.dataset.print
  const clear = () => { delete document.body.dataset.print; window.removeEventListener('afterprint', clear) }
  window.addEventListener('afterprint', clear)
  window.print()
}
// 주소에 ?print=summary 가 있으면 그 화면의 인쇄는 요약본 (요약본 바로 가기 링크·확인용)
function usePrintParam() {
  const { search } = useLocation()
  useEffect(() => {
    const m = new URLSearchParams(search).get('print')
    if (m === 'summary') document.body.dataset.print = 'summary'
    return () => { delete document.body.dataset.print }
  }, [search])
}
// 전체 리포트를 인쇄할 때는 접힌 곳을 모두 펼치고, 끝나면 원래대로 (요약 리포트는 펼치지 않음)
function usePrintExpand() {
  useEffect(() => {
    let closed: HTMLDetailsElement[] = []
    const before = () => {
      if (document.body.dataset.print === 'summary') return
      closed = [...document.querySelectorAll('details')].filter(d => !d.open); closed.forEach(d => { d.open = true })
    }
    const after = () => { closed.forEach(d => { d.open = false }); closed = [] }
    window.addEventListener('beforeprint', before)
    window.addEventListener('afterprint', after)
    return () => { window.removeEventListener('beforeprint', before); window.removeEventListener('afterprint', after) }
  }, [])
}

// 문제 카드의 근거 조항: action의 check_ids 항목 근거를 모두 모으고(같은 조항은 한 번만),
// 없으면 표시 방법 조치는 표시 방법 수정안이 다루는 항목(handled_by=display_fix, 없으면 '표시 방법' 영역)의 근거를 씀
const DISPLAY_TYPES = new Set(['replace_display', 'designer', 'add_notice'])
function evidenceFor(a: Action, items: Map<string, CheckItem>) {
  const collect = (its: CheckItem[]) => {
    const seen = new Set<string>()
    const list: NonNullable<CheckItem['evidence']> = []
    const from: string[] = []
    for (const it of its) {
      const ev = (it.evidence ?? []).filter(e => !seen.has(e.card_id))
      if ((it.evidence?.length ?? 0) > 0) from.push(it.check_id)
      ev.forEach(e => { seen.add(e.card_id); list.push(e) })
    }
    return { list, from }
  }
  const own = collect(a.check_ids.map(c => items.get(c)).filter((x): x is CheckItem => !!x))
  if (own.list.length || !(DISPLAY_TYPES.has(a.type) || a.area === '표시 방법')) return own
  const all = [...items.values()]
  const disp = all.filter(it => it.handled_by === 'display_fix')
  return collect(disp.length ? disp : all.filter(it => it.area === '표시 방법'))
}

// 리포트 내보내기 선택: 요약(기본) / 전체
function ExportChooser({ onClose }: { onClose: () => void }) {
  const [mode, setMode] = useState<PrintMode>('summary')
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') onClose() }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [onClose])
  return (
    <div className="export-chooser no-print" id="export-chooser" role="group" aria-label="리포트 내보내기">
      <fieldset>
        <legend>어떤 리포트를 내보낼까요?</legend>
        <label className={mode === 'summary' ? 'on' : ''}>
          <input type="radio" name="print-mode" value="summary" checked={mode === 'summary'} onChange={() => setMode('summary')} />
          <span><b>요약 리포트 (1~2쪽)</b><span className="tiny muted">광고 이미지와 번호 상자, 문제 카드(조항 이름), 검토할 항목 표, 수정 전/후 수치</span></span>
        </label>
        <label className={mode === 'full' ? 'on' : ''}>
          <input type="radio" name="print-mode" value="full" checked={mode === 'full'} onChange={() => setMode('full')} />
          <span><b>전체 리포트 (근거 조항 원문·전체 판정 포함)</b><span className="tiny muted">화면의 모든 내용과 '자세히 보기' 섹션을 펼쳐서 담습니다</span></span>
        </label>
      </fieldset>
      <div className="export-actions">
        <button className="btn" onClick={() => { onClose(); printReport(mode) }}>인쇄 창 열기</button>
        <button className="btn secondary" onClick={onClose}>취소</button>
      </div>
    </div>
  )
}

// 요약 리포트(인쇄 전용): 화면 상태와 상관없이 '수정 전' 원본에 번호 상자, 조항은 이름만
function SummaryPrint({ r, numbered, markers, profile }: { r: AdReport; numbered: Numbered[]; markers?: AdMarkers; profile: string }) {
  const items = new Map((r.checks?.areas ?? []).flatMap(a => a.items).map(it => [it.check_id, it]))
  const d = r.display_fix
  const video = d?.kind === 'video'
  const p = d?.profiles?.[profile]
  const k = d?.keyframes?.[0]
  const thumbs = useThumbs()
  const shot: Shot = video
    ? { img: k?.before ?? (r.ad.thumb as Img | null), fallback: [thumbs[r.id]?.src], tag: '수정 전', placeholder: '이미지 없음', caption: k?.label }
    : { img: d?.original_image ?? r.ad.thumb, fallback: [r.ad.original_image], tag: '수정 전', placeholder: '이미지 없음', caption: p?.label }
  const review = (r.checks?.areas ?? []).flatMap(a => a.items).filter(it => it.verdict === '위반' || it.verdict === '확인필요')
  const names = (it: CheckItem) => [...new Set((it.evidence ?? []).map(e => e.citation))]
  const fixChecks: FixCheck[] = (video ? d?.checks : p?.checks) ?? []
  const hasAfter = video ? !!d?.has_result : !!p?.has_result
  const times = video ? noticeTimes(d) : []
  return (
    <section className="print-summary" aria-hidden>
      <div className="ps-top">
        <div className="ps-image">
          <Figure tag={shot.tag} caption={shot.caption}>
            <div className="notice-host">
              <AssetImage img={shot.img} fallback={shot.fallback} alt="광고" placeholder={shot.placeholder} />
              {!video && markers && <NumberBoxes m={markers} items={numbered} />}
            </div>
          </Figure>
          {video && <p className="ps-small">위험고지 노출 구간 {times.length ? times.join(', ') : '측정된 구간 없음'}</p>}
        </div>
        <div className="ps-status">
          <div className="rf-head"><h1>사전 점검 결과</h1><StatusBadge status={r.overall.status} label={r.overall.status_label} /></div>
          <p className="ps-small">{[r.id, r.ad.brand, KIND_LABEL[r.kind], r.ad.product].filter(Boolean).join(' · ')}</p>
          <p className="rf-headline">{r.overall.headline}</p>
          <p className="ps-small">{(['필수', '디자이너', '확인'] as const).map(x => `${x} ${r.overall.action_counts[x] ?? 0}`).join(' · ')}</p>
        </div>
      </div>

      {numbered.length > 0 && (
        <>
          <h2 className="ps-h">고칠 곳</h2>
          <ol className="ps-cards">
            {numbered.map(n => {
              const a = n.action
              const cites = [...new Set(evidenceFor(a, items).list.map(e => e.citation))]
              return (
                <li key={n.no}>
                  <span className={`pc-no ${a.priority === '필수' ? 'must' : 'check'}`}>{n.no}</span>
                  <div>
                    <div className="ps-card-title"><b>{a.title}</b> <span className={`chip ${a.priority === '필수' ? 'dark' : ''}`}>{a.priority}</span></div>
                    {a.detail && <div className="ps-reason"><Blanks text={a.detail} /></div>}
                    <div className="ps-small">근거 조항: {cites.length ? cites.join(' · ') : '연결된 근거 조항 없음'}</div>
                  </div>
                </li>
              )
            })}
          </ol>
        </>
      )}

      {review.length > 0 && (
        <>
          <h2 className="ps-h">검토할 항목 (위반·확인필요 {review.length}개)</h2>
          <table className="ps-table">
            <thead><tr><th>항목</th><th>판정</th><th>근거 조항</th></tr></thead>
            <tbody>
              {review.map(it => (
                <tr key={it.check_id}>
                  <td>{it.check_id} {it.item}</td>
                  <td className="nowrap"><VerdictBadge verdict={it.verdict} /></td>
                  <td>{names(it).join(' · ') || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      {fixChecks.length > 0 && (
        <>
          <h2 className="ps-h">표시 방법 수정안 · 수정 전/후 수치{!video && p ? ` (${p.label})` : ''}{p?.decision || d?.decision ? ` · ${(video ? d?.decision : p?.decision) ?? ''}` : ''}</h2>
          <table className="ps-table">
            <thead><tr><th>항목</th><th>기준</th><th>수정 전</th><th>수정 후</th></tr></thead>
            <tbody>
              {fixChecks.map(c => (
                <tr key={c.id}>
                  <td>{c.label}</td>
                  <td className="nowrap">{c.op} {fmtNum(c.threshold)}</td>
                  <td className="nowrap">{fmtNum(c.before)} {c.pass_before === null ? '' : c.pass_before ? '통과' : '미달'}</td>
                  <td className="nowrap">{c.after === null ? (hasAfter ? '—' : '완성본 없음') : <><span className={c.after !== c.before ? 'after-val' : ''}>{fmtNum(c.after)}</span> {c.pass_after === null ? '' : c.pass_after ? '통과' : '미달'}</>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  )
}

// 오른쪽: 사전 점검 결과 + 번호 문제 카드 + 버튼
function ResultPanel({ r, numbered, active, setActive, pinned, setPinned, openCompare }: {
  r: AdReport; numbered: Numbered[]; active: number | null; setActive: (n: number | null) => void
  pinned: number | null; setPinned: (n: number | null) => void; openCompare: MutableRefObject<(() => void) | null>
}) {
  const items = new Map((r.checks?.areas ?? []).flatMap(a => a.items).map(it => [it.check_id, it]))
  const [chooser, setChooser] = useState(false)
  const rest = r.actions.length - numbered.length
  const times = r.display_fix?.kind === 'video' ? noticeTimes(r.display_fix) : []
  const hasResult = r.display_fix?.kind === 'video' ? !!r.display_fix?.keyframes?.length
    : Object.values(r.display_fix?.profiles ?? {}).some(p => p.has_result)
  return (
    <div className="rf-result">
      <div className="rf-head">
        <h1>사전 점검 결과</h1>
        <StatusBadge status={r.overall.status} label={r.overall.status_label} />
      </div>
      <p className="muted small">{[r.id, r.ad.brand, KIND_LABEL[r.kind], r.ad.product].filter(Boolean).join(' · ')}</p>
      <div className="rf-counts" aria-label="조치 수">
        {(['필수', '디자이너', '확인'] as const).map(p => (
          <span key={p} className="count-badge"><span className={`prio ${p}`} aria-hidden />{p} <b>{r.overall.action_counts[p] ?? 0}</b></span>
        ))}
      </div>
      <p className="rf-headline">{r.overall.headline}</p>
      {r.meta.warnings.length > 0 && <p className="tiny muted">{r.meta.warnings.join(' · ')}</p>}

      {numbered.length === 0 ? <div className="card muted small">고칠 곳이 없습니다.</div> : (
        <ol className="problem-cards">
          {numbered.map(n => {
            const a = n.action
            const ev = evidenceFor(a, items)
            return (
              <li key={n.no}
                  className={`problem-card${active === n.no ? ' on' : ''}${pinned === n.no ? ' pinned' : ''}`}
                  onMouseEnter={() => setActive(n.no)} onMouseLeave={() => setActive(null)}
                  onFocus={() => setActive(n.no)} onBlur={() => setActive(null)}>
                <button className="pc-main" onClick={() => setPinned(pinned === n.no ? null : n.no)}
                        aria-pressed={pinned === n.no} aria-label={`${circled(n.no)} ${a.title}. 광고 위 위치 강조`}>
                  <span className={`pc-no ${a.priority === '필수' ? 'must' : 'check'}`} aria-hidden>{n.no}</span>
                  <span className="pc-body">
                    <span className="pc-line">
                      <span className="pc-title">{a.title}</span>
                      <span className={`chip ${a.priority === '필수' ? 'dark' : ''}`}>{a.priority}</span>
                      {a.needs_input && <span className="chip outline">값 입력 필요</span>}
                      {a.evidence_issue && <span className="chip outline">근거 확인 필요</span>}
                    </span>
                    {a.detail && <span className="pc-reason clamp1" title={a.detail}><Blanks text={a.detail} /></span>}
                  </span>
                </button>
                <div className="pc-foot">
                  <span className="tiny muted">
                    {a.area}{a.check_ids.length ? ` · ${a.check_ids.join(', ')}` : ''} · {n.boxes.length > 0 ? (n.by === 'notice' ? '위치: 광고의 위험고지 줄' : '위치: 광고 위 같은 번호 상자')
                      : times.length > 0 && a.area === '표시 방법' ? `위험고지 노출 구간 ${times.join(', ')}` : '위치 표시 없음'}
                  </span>
                <details className="pc-evidence">
                  <summary>근거 조항 보기</summary>
                  {ev.list.length > 0 ? (
                    <>
                      <p className="tiny muted" style={{ marginTop: 6 }}>{ev.from.join(' · ')} 항목의 근거 조항</p>
                      {ev.list.map(e => (
                        <div key={e.card_id} className="evidence">
                          <div className="cite">{e.citation}</div>
                          {e.text && <pre>{e.text}</pre>}
                          {e.url && <a className="tiny" href={e.url} target="_blank" rel="noreferrer">원문 보기 ↗</a>}
                        </div>
                      ))}
                    </>
                  ) : <p className="tiny muted" style={{ marginTop: 6 }}>연결된 근거 조항 없음{r.kind === 'video_capture' ? ' (기존 영상 캡처는 항목별 판정 대상이 아님)' : ''}</p>}
                </details>
                </div>
              </li>
            )
          })}
        </ol>
      )}
      {rest > 0 && (
        <p className="small" style={{ marginTop: 'var(--space-2)' }}>
          외 {rest}건은 <button className="more-link" onClick={() => scrollToId('sec-actions')}>자세히 보기의 해야 할 일</button>에서 볼 수 있습니다.
        </p>
      )}
      <div className="rf-buttons no-print">
        <button className="btn" onClick={() => (hasResult && openCompare.current ? openCompare.current() : scrollToId(SECTION_ID.display_fix))}>수정안 보기</button>
        <button className="btn secondary" aria-expanded={chooser} aria-controls="export-chooser" onClick={() => setChooser(v => !v)}>리포트 내보내기</button>
      </div>
      {chooser && <ExportChooser onClose={() => setChooser(false)} />}
      <p className="tiny muted no-print" style={{ marginTop: 'var(--space-2)' }}>[리포트 내보내기]는 인쇄 창을 엽니다. 대상에서 'PDF로 저장'을 고르세요.</p>
    </div>
  )
}

// ---------- 왼쪽: 광고 이미지 영역 (스크롤해도 고정) ----------
// 기본은 '수정 후' 한 장(완성본이 없으면 '수정 전'). 이미지를 누르면 확대 보기, '나란히'는 확대 보기 안에서만.
type Side = 'before' | 'after'
type Mode = Side | 'both'
type NoticeInfo = { size: [number, number]; boxes: [number, number, number, number][] }
type Shot = { img?: Img | null; fallback?: (string | null | undefined)[]; tag: string; after?: boolean; note?: string; placeholder: string; caption?: string }

type FirstProps = {
  markers?: AdMarkers; numbered: Numbered[]; active: number | null; setActive: (n: number | null) => void
  openCompare: MutableRefObject<(() => void) | null>
}

function MediaPanel({ r, keys, profile, setProfile, ...first }: { r: AdReport; keys: string[]; profile: string; setProfile: (k: string) => void } & FirstProps) {
  const d = r.display_fix
  const thumbs = useThumbs()
  const fallback = r.ad.original_image ?? null
  // 썸네일 대체 순서: thumb → 장면(keyframes[0].before) → 첫 프레임(thumbs.json) → 이미지 원본 → 자리표시
  const heroFallback = [d?.keyframes?.[0]?.before?.src, thumbs[r.id]?.src, fallback]
  if (!d) {
    return <Figure tag="광고"><AssetImage img={r.ad.thumb} fallback={heroFallback} alt={`${r.id} 광고`} placeholder="이미지 없음" /></Figure>
  }
  return (
    <div className="media-panel">
      {d.kind === 'video'
        ? <VideoFirst r={r} d={d} openCompare={first.openCompare} />
        : <ImageMedia r={r} d={d} keys={keys} profile={profile} setProfile={setProfile} fallback={fallback} {...first} />}
    </div>
  )
}

function SideSwitch({ side, setSide, afterOk, labels = ['수정 전', '수정 후'] }: { side: Side; setSide: (s: Side) => void; afterOk: boolean; labels?: [string, string] }) {
  return (
    <div className="view-switch" role="group" aria-label="수정 전·후">
      <button aria-pressed={side === 'before'} onClick={() => setSide('before')}>{labels[0]}</button>
      <button aria-pressed={side === 'after'} disabled={!afterOk} onClick={() => setSide('after')}>{afterOk ? labels[1] : `${labels[1]} 없음`}</button>
    </div>
  )
}

function ImageMedia({ r, d, keys, profile, setProfile, fallback, markers, numbered, active, setActive, openCompare }: {
  r: AdReport; d: DisplayFix; keys: string[]; profile: string; setProfile: (k: string) => void; fallback: string | null
} & FirstProps) {
  const p = d.profiles?.[profile]
  const orig = d.original_image?.src ?? null
  const notices = useNotices()[r.id]
  const [showNotice, setShowNotice] = useState(false)          // 첫 화면은 번호 상자가 기본, 고지 줄은 켜서 봄
  const [pick, setPick] = useState<Side>('before')             // 첫 화면 기본은 '수정 전' 원본
  const afterOk = !!p?.has_result
  const side: Side = pick === 'after' && afterOk ? 'after' : 'before'
  const [box, setBox] = useState<{ mode: Mode; zoom: number | null } | null>(null)   // 확대 보기
  const before: Shot = {
    img: d.original_image, fallback: [fallback], tag: '수정 전', placeholder: '원본 이미지 없음',
    caption: notices ? `위험고지 줄 ${notices.boxes.length}개 위치 표시` : undefined,
  }
  const after: Shot | null = p && afterOk ? {
    img: p.result_image, fallback: [orig, fallback], tag: '수정 후', after: true, note: '완성본 준비 중', placeholder: '완성본 준비 중',
    caption: p.method?.label,
  } : null
  const shot = side === 'after' && after ? after : before
  openCompare.current = afterOk ? () => setBox({ mode: 'both', zoom: null }) : null
  return (
    <>
      {keys.length > 1 && (
        <div className="tabs" role="tablist" aria-label="판형">
          {keys.map(k => (
            <button key={k} role="tab" aria-selected={profile === k} onClick={() => setProfile(k)}>
              {d.profiles![k].label}{k === d.profile ? ' · 기준' : ''}
            </button>
          ))}
        </div>
      )}
      {keys.length === 1 && p && <p className="tiny muted" style={{ marginBottom: 'var(--space-2)' }}>판형: {p.label}</p>}
      <SideSwitch side={side} setSide={setPick} afterOk={afterOk} />
      {!afterOk && p && <p className="tiny muted" style={{ marginTop: 6 }}>이 판형은 완성본이 없습니다 · {p.decision ?? ''}</p>}
      <ShotView shot={shot} zoomable onOpen={() => setBox({ mode: side, zoom: null })}
                notices={side === 'before' && showNotice ? notices : undefined}
                onPickBox={i => setBox({ mode: 'before', zoom: i })}
                overlay={side === 'before' && markers ? <NumberBoxes m={markers} items={numbered} active={active} onHover={setActive} /> : null} />
      {side === 'before' && numbered.some(n => n.boxes.length) && (
        <p className="tiny muted" style={{ marginTop: 6 }}>번호 상자: <span className="legend-must" aria-hidden /> 수정 필요 · <span className="legend-check" aria-hidden /> 확인·디자이너 검토<span className="no-print"> · 오른쪽 카드에 마우스를 올리면 같은 번호가 강조됩니다.</span></p>
      )}
      {notices && (
        <label className="check-toggle">
          <input type="checkbox" checked={showNotice} onChange={e => setShowNotice(e.target.checked)} />
          <span className="legend-swatch" aria-hidden /> 고지 줄 위치도 표시 (누르면 그 줄 확대)
        </label>
      )}
      {box && (
        <Lightbox title={`${r.id} · ${p?.label ?? ''}`} before={before} after={after} notices={notices}
                  initialMode={box.mode} initialZoom={box.zoom} onClose={() => setBox(null)} />
      )}
    </>
  )
}

// ①②③ 문제 위치 상자: 수정 필요(필수) = 잉크 실선, 그 밖(디자이너·확인) = 흑연 점선, 강조할 때만 라임
export function NumberBoxes({ m, items, active, onHover }: {
  m: AdMarkers; items: Numbered[]; active?: number | null; onHover?: (no: number | null) => void
}) {
  const [w, h] = m.size
  const pct = (v: number, t: number) => `${(v / t) * 100}%`
  // 번호 표시는 첫 상자의 왼쪽 위에 두고, 앞 번호와 겹치면(가까우면) 오른쪽으로 한 칸씩 비킴
  const placed: { x: number; y: number }[] = []
  const labels = items.filter(it => it.boxes.length > 0).map(it => {
    const [x, y] = it.boxes[0]
    const near = (p: { x: number; y: number }) => Math.abs(p.x - x) < w * 0.06 && Math.abs(p.y - y) < h * 0.035
    let shift = 0
    while (placed.some(p => near({ x: p.x - shift * w * 0.06, y: p.y }))) shift++
    placed.push({ x: x + shift * w * 0.06, y })
    return { it, x, y, shift }
  })
  return (
    <div className="num-boxes">
      {items.flatMap(it => it.boxes.map((b, j) => (
        <span key={`${it.no}-${j}`} aria-hidden
              className={`numbox ${it.action.priority === '필수' ? 'must' : 'check'}${active === it.no ? ' on' : ''}`}
              style={{ left: pct(b[0], w), top: pct(b[1], h), width: pct(b[2] - b[0], w), height: pct(b[3] - b[1], h) }}
              onMouseEnter={() => onHover?.(it.no)} onMouseLeave={() => onHover?.(null)} />
      )))}
      {labels.map(({ it, x, y, shift }) => (
        <b key={it.no} role="img" aria-label={`${circled(it.no)} ${it.action.title}`}
           className={`numbox-no ${it.action.priority === '필수' ? 'must' : 'check'}${active === it.no ? ' on' : ''}`}
           style={{ left: pct(x, w), top: pct(y, h), transform: `translate(calc(-50% + ${shift * 26}px), -50%)` }}
           onMouseEnter={() => onHover?.(it.no)} onMouseLeave={() => onHover?.(null)}>{it.no}</b>
      ))}
    </div>
  )
}

// 한 장 보기: 누르면 확대 보기. 수정 전 원본이면 고지 줄 위치를 겹쳐 보여 주고, 줄을 누르면 그 줄 확대
function ShotView({ shot, notices, onPickBox, zoomable, onOpen, overlay }: {
  shot: Shot; notices?: NoticeInfo; onPickBox?: (i: number) => void; zoomable?: boolean; onOpen?: () => void; overlay?: ReactNode
}) {
  return (
    <Figure tag={shot.tag} after={shot.after} caption={shot.caption}>
      <div className="notice-host">
        {zoomable ? (
          <button className="zoom-btn" onClick={onOpen} aria-label={`${shot.tag} 이미지 크게 보기`}>
            <AssetImage img={shot.img} fallback={shot.fallback} alt={shot.tag} note={shot.note} placeholder={shot.placeholder} />
            <span className="zoom-hint" aria-hidden>⤢ 크게 보기</span>
          </button>
        ) : <AssetImage img={shot.img} fallback={shot.fallback} alt={shot.tag} note={shot.note} placeholder={shot.placeholder} />}
        {overlay}
        {notices && <NoticeBoxes n={notices} onPick={onPickBox} />}
      </div>
    </Figure>
  )
}

// 원본 이미지 위 고지 줄 위치 (06 좌표계 → 비율). onPick이 있으면 줄을 눌러 확대
function NoticeBoxes({ n, onPick, active }: { n: NoticeInfo; onPick?: (i: number) => void; active?: number | null }) {
  const [w, h] = n.size
  return (
    <div className="notice-boxes">
      {n.boxes.map((b, i) => {
        const style = { left: `${(b[0] / w) * 100}%`, top: `${(b[1] / h) * 100}%`, width: `${((b[2] - b[0]) / w) * 100}%`, height: `${((b[3] - b[1]) / h) * 100}%` }
        return onPick
          ? <button key={i} className={`nb${active === i ? ' active' : ''}`} style={style} onClick={e => { e.stopPropagation(); onPick(i) }} aria-label={`위험고지 줄 ${i + 1} 확대`} />
          : <span key={i} className="nb" style={style} aria-hidden />
      })}
    </div>
  )
}

// 실제로 보여 줄 이미지 경로 (복사된 파일 중 첫 번째)
function useResolved(shot: Shot) {
  const { has } = useAssets()
  return [shot.img?.src, ...(shot.fallback ?? [])].find(s => s && has(s)) ?? null
}

// 고지 줄 확대: 줄 주변을 잘라 화면 폭에 맞춰 보여 줌
function NoticeZoom({ src, n, i }: { src: string; n: NoticeInfo; i: number }) {
  const [W, H] = n.size
  const [x0, y0, x1, y1] = n.boxes[i]
  const padX = (x1 - x0) * 0.04 + 8
  let bx0 = Math.max(0, x0 - padX), bx1 = Math.min(W, x1 + padX)
  let by0 = Math.max(0, y0 - 12), by1 = Math.min(H, y1 + 12)
  const minH = (bx1 - bx0) / 6                     // 아주 납작한 줄은 위아래를 조금 더 보여 줌
  if (by1 - by0 < minH) { const c = (by0 + by1) / 2; by0 = Math.max(0, c - minH / 2); by1 = Math.min(H, c + minH / 2) }
  const bw = bx1 - bx0, bh = by1 - by0
  return (
    <div className="nzoom" style={{ aspectRatio: `${bw} / ${bh}` }}>
      <img src={url(src)} alt={`위험고지 줄 ${i + 1} 확대`}
           style={{ width: `${(W / bw) * 100}%`, left: `${(-bx0 / bw) * 100}%`, top: `${(-by0 / bh) * 100}%` }} />
      <span className="nb active" aria-hidden
            style={{ left: `${((x0 - bx0) / bw) * 100}%`, top: `${((y0 - by0) / bh) * 100}%`, width: `${((x1 - x0) / bw) * 100}%`, height: `${((y1 - y0) / bh) * 100}%` }} />
    </div>
  )
}

// 확대 보기 (모달): 수정 전/후/나란히, 고지 줄 켜고 끄기, 줄 확대, ESC로 닫기
function Lightbox({ title, before, after, notices, initialMode, initialZoom, onClose }: {
  title: string; before: Shot; after: Shot | null; notices?: NoticeInfo
  initialMode: Mode; initialZoom?: number | null; onClose: () => void
}) {
  const [mode, setMode] = useState<Mode>(after ? initialMode : 'before')
  const [showNotice, setShowNotice] = useState(true)
  const [zoom, setZoom] = useState<number | null>(initialZoom ?? null)
  const closeRef = useRef<HTMLButtonElement>(null)
  const onCloseRef = useRef(onClose)
  onCloseRef.current = onClose
  const beforeSrc = useResolved(before)
  useEffect(() => {   // 열릴 때 한 번: 닫기 버튼에 초점, ESC로 닫기, 뒤 화면 스크롤 막기 → 닫히면 원래 초점으로
    const prev = document.activeElement as HTMLElement | null
    closeRef.current?.focus()
    const onKey = (e: KeyboardEvent) => { if (e.key === 'Escape') { e.preventDefault(); onCloseRef.current() } }
    document.addEventListener('keydown', onKey)
    const ov = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => { document.removeEventListener('keydown', onKey); document.body.style.overflow = ov; prev?.focus?.() }
  }, [])
  const nb = showNotice ? notices : undefined
  // 왼쪽 이미지 영역(sticky)은 쌓임 맥락을 만들어 헤더·섹션 바로가기 아래에 깔리므로 body에 바로 그림
  return createPortal(
    <div className="lightbox" role="dialog" aria-modal="true" aria-label={`${title} 크게 보기`} onClick={onClose}>
      <div className="lb-bar" onClick={e => e.stopPropagation()}>
        <b className="lb-title">{title}</b>
        <div className="view-switch lb-seg" role="group" aria-label="보기">
          {([['before', '수정 전'], ['after', '수정 후'], ['both', '나란히']] as [Mode, string][]).map(([m, t]) => (
            <button key={m} aria-pressed={mode === m && zoom === null} disabled={m !== 'before' && !after}
                    onClick={() => { setMode(m); setZoom(null) }}>{t}</button>
          ))}
        </div>
        {notices && (
          <label className="check-toggle lb-check">
            <input type="checkbox" checked={showNotice} onChange={e => setShowNotice(e.target.checked)} />
            <span className="legend-swatch" aria-hidden /> 고지 줄 표시
          </label>
        )}
        <button ref={closeRef} className="lb-close" onClick={onClose} aria-label="닫기 (ESC)">✕ 닫기</button>
      </div>
      <div className="lb-body" onClick={e => e.stopPropagation()}>
        {zoom !== null && notices && beforeSrc ? (
          <div className="lb-zoom">
            <div className="lb-zoom-head">
              <button className="chip outline" onClick={() => setZoom(null)}>← 전체 보기</button>
              <span>위험고지 줄 {zoom + 1} / {notices.boxes.length} (수정 전 원본)</span>
              <div className="chips">
                {notices.boxes.map((_, i) => (
                  <button key={i} className={`chip ${i === zoom ? 'dark' : 'outline'}`} onClick={() => setZoom(i)}>줄 {i + 1}</button>
                ))}
              </div>
            </div>
            <NoticeZoom src={beforeSrc} n={notices} i={zoom} />
          </div>
        ) : (
          <div className={mode === 'both' ? 'lb-pair' : 'lb-single'}>
            {mode !== 'after' && <ShotView shot={before} notices={nb} onPickBox={i => setZoom(i)} />}
            {mode !== 'before' && after && <ShotView shot={after} />}
          </div>
        )}
      </div>
    </div>,
    document.body,
  )
}

// 영상 첫 화면: 대표 장면(수정 전) + 위험고지 노출 구간 시간. 장면을 누르면 확대 보기
function VideoFirst({ r, d, openCompare }: { r: AdReport; d: DisplayFix; openCompare: MutableRefObject<(() => void) | null> }) {
  const thumbs = useThumbs()
  const k = d.keyframes?.[0]
  const [open, setOpen] = useState(false)
  const times = noticeTimes(d)
  const before: Shot = k ? { img: k.before, tag: '수정 전', placeholder: '장면 이미지 준비 중', caption: k.label }
    : { img: r.ad.thumb as Img | null, fallback: [thumbs[r.id]?.src], tag: '대표 장면', placeholder: '이미지 없음' }
  const after: Shot | null = k ? { img: k.after, tag: '수정 후', after: true, placeholder: '장면 이미지 준비 중', caption: k.label } : null
  openCompare.current = after ? () => setOpen(true) : null
  return (
    <>
      <p className="media-label">대표 장면 <span className="muted tiny">누르면 크게 보기</span></p>
      <ShotView shot={before} zoomable onOpen={() => setOpen(true)} />
      <div className="time-box">
        <b>위험고지 노출 구간</b>
        <span>{times.length ? times.join(', ') : '측정된 구간 없음'}</span>
        {d.timeline?.duration ? <span className="muted tiny">영상 {mmss(d.timeline.duration)} · 1/3 기준 {d.timeline.required_seconds?.toFixed(1)}초</span> : null}
      </div>
      {open && <Lightbox title={`${r.id} · ${k?.label ?? '대표 장면'}`} before={before} after={after} initialMode={after ? 'both' : 'before'} onClose={() => setOpen(false)} />}
    </>
  )
}

function VideoMedia({ r, d }: { r: AdReport; d: DisplayFix }) {
  const { demos, has } = useAssets()
  const demo = demos[r.id]
  const kfs = d.keyframes ?? []
  const poster = (src?: string | null) => (src && has(src) ? url(src) : undefined)   // 재생 전 첫 장면
  const thumbs = useThumbs()
  const [side, setSide] = useState<Side>('after')
  const [open, setOpen] = useState<number | null>(null)
  const kfShot = (k: typeof kfs[number], s: Side): Shot => s === 'before'
    ? { img: k.before, tag: '수정 전', placeholder: '장면 이미지 준비 중', caption: k.label }
    : { img: k.after, tag: '수정 후', after: true, placeholder: '장면 이미지 준비 중', caption: k.label }
  if (!demo && kfs.length === 0) {
    return <Figure tag="광고"><AssetImage img={r.ad.thumb as Img | null} fallback={[thumbs[r.id]?.src]} alt={`${r.id} 광고`} placeholder="이미지 없음" /></Figure>
  }
  return (
    <>
      <SideSwitch side={side} setSide={setSide} afterOk labels={['원본 (수정 전)', '수정안 (수정 후)']} />
      {demo && (
        <div style={{ margin: 'var(--space-3) 0 var(--space-4)' }}>
          <p className="media-label">데모 영상</p>
          {side === 'before'
            ? <Figure tag="원본"><video key="b" src={url(demo.before)} poster={poster(kfs[0]?.before?.src)} controls muted playsInline preload="metadata" /></Figure>
            : <Figure tag="수정안" after><video key="a" src={url(demo.after)} poster={poster(kfs[0]?.after?.src)} controls muted playsInline preload="metadata" /></Figure>}
        </div>
      )}
      {kfs.length > 0 && (
        <>
          <p className="media-label" style={{ marginTop: demo ? 0 : 'var(--space-3)' }}>장면 비교 <span className="muted tiny">이미지를 누르면 크게 보기</span></p>
          {kfs.map((k, i) => (
            <div key={i} style={{ marginTop: i ? 'var(--space-3)' : 0 }}>
              <ShotView shot={kfShot(k, side)} zoomable onOpen={() => setOpen(i)} />
            </div>
          ))}
          {open !== null && (
            <Lightbox title={`${r.id} · ${kfs[open].label}`} before={kfShot(kfs[open], 'before')} after={kfShot(kfs[open], 'after')}
                      initialMode={side} onClose={() => setOpen(null)} />
          )}
        </>
      )}
    </>
  )
}

// ② 해야 할 일
function Actions({ actions, has }: { actions: Action[]; has: (id: string) => boolean }) {
  const list = [...actions].sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.rank - b.rank || a.id - b.id)
  return (
    <section className="section" id="sec-actions">
      <h2><span className="step">②</span>해야 할 일 <span className="muted small">{list.length}건</span></h2>
      {list.length === 0 ? <div className="card muted">해야 할 일이 없어요.</div> : (
        <div className="rows">
          {list.map(a => (
            <div key={a.id} className="row action-row">
              <span className={`prio ${a.priority}`} aria-hidden />
              <div className="grow">
                <button className="row-main" onClick={() => scrollTo(a.section)} aria-label={`${a.priority}: ${a.title}. 관련 섹션으로 이동`}>
                  <div className="chips" style={{ marginBottom: 4 }}>
                    <span className={`chip ${a.priority === '필수' ? 'dark' : ''}`}>{a.priority}</span>
                    {a.needs_input && <span className="chip outline">값 입력 필요</span>}
                    {a.evidence_issue && <span className="chip outline" title={a.evidence_issue}>근거 확인 필요</span>}
                    <span className="tiny" style={{ color: 'var(--text-muted)', alignSelf: 'center' }}>{a.area}{a.check_ids.length ? ` · ${a.check_ids.join(', ')}` : ''}</span>
                  </div>
                  <div className="row-title">{a.title}</div>
                </button>
                <OneLine text={a.detail} checkId={a.check_ids[0]} has={has} />
                {a.evidence_issue && <div className="row-sub clamp1" title={a.evidence_issue}>근거 확인: {a.evidence_issue}</div>}
              </div>
              {a.section && <span className="chev" aria-hidden>›</span>}
            </div>
          ))}
        </div>
      )}
    </section>
  )
}

// ③ 항목별 판정
function ChecksSection({ r }: { r: AdReport }) {
  const c = r.checks
  const areas = c?.areas ?? []
  return (
    <section className="section" id={SECTION_ID.checks}>
      <h2><span className="step">③</span>항목별 판정</h2>
      {c && areas.length > 0 && (
        <p className="sub">{(['위반', '확인필요', '적합', '해당없음'] as const).map(v => `${v} ${c.counts[v] ?? 0}`).join(' · ')}</p>
      )}
      {areas.length === 0 ? (
        <div className="card muted small">{r.meta.warnings[0] ?? '항목 판정 결과가 없어요.'}</div>
      ) : areas.map(a => {
        // 검토할 항목(위반·확인필요)만 펼치고, 적합·해당없음은 '적합 N건 보기'로 접음
        const review = a.items.filter(it => it.verdict === '위반' || it.verdict === '확인필요')
        const rest = a.items.filter(it => it.verdict !== '위반' && it.verdict !== '확인필요')
        const nOk = rest.filter(it => it.verdict === '적합').length
        const nNa = rest.length - nOk
        const restLabel = [nOk ? `적합 ${nOk}건` : '', nNa ? `해당없음 ${nNa}건` : ''].filter(Boolean).join(' · ')
        return (
          <details key={a.area} className="fold" open={review.length > 0}>
            <summary>
              {a.area}
              <span className="tiny" style={{ color: 'var(--text-muted)', fontWeight: 400 }}>
                {review.length ? `검토 ${review.length}건` : '검토할 항목 없음'}
                {(['위반', '확인필요', '적합'] as const).filter(v => a.counts[v]).map(v => ` · ${v} ${a.counts[v]}`).join('')}
              </span>
            </summary>
            <div className="fold-body">
              {review.map(it => <CheckRow key={it.check_id} it={it} />)}
              {rest.length > 0 && (review.length === 0
                ? rest.map(it => <CheckRow key={it.check_id} it={it} />)
                : (
                  <details className="inline rest-items">
                    <summary>{restLabel} 보기</summary>
                    {rest.map(it => <CheckRow key={it.check_id} it={it} />)}
                  </details>
                ))}
            </div>
          </details>
        )
      })}
      {(r.ai_opinion?.length ?? 0) > 0 && (
        <details className="fold">
          <summary>AI 종합 의견</summary>
          <div className="fold-body small">
            {r.ai_opinion!.map(o => <p key={o.group} style={{ marginBottom: 8 }}><b>{o.label}</b> · {o.text}</p>)}
          </div>
        </details>
      )}
      {c && c.not_applicable.length > 0 && (
        <details className="fold">
          <summary>검사 대상 아님 <span className="tiny" style={{ color: 'var(--text-muted)', fontWeight: 400 }}>{c.not_applicable.length}개 · 상품 유형·매체상</span></summary>
          <div className="fold-body small">
            {c.not_applicable.map(n => <div key={n.check_id} style={{ padding: '4px 0' }}><b>{n.check_id}</b> {n.item} <span className="muted">· {n.area}</span></div>)}
          </div>
        </details>
      )}
    </section>
  )
}

function CheckRow({ it }: { it: CheckItem }) {
  return (
    <div className="item" id={`chk-${it.check_id}`}>
      <div className="item-head">
        <VerdictBadge verdict={it.verdict} />
        <span className="name">{it.check_id} {it.item}</span>
        <span className="chip outline">{it.basis}</span>
      </div>
      {it.reason && <p className="small" style={{ marginTop: 8 }}>{it.reason}</p>}
      {it.measure && <p className="tiny muted" style={{ marginTop: 4 }}>측정: {it.measure}</p>}
      {it.profile_value && (
        <p className="tiny muted">기준 판형 {it.profile_value.label}: {fmtNum(it.profile_value.value)} (기준 {fmtNum(it.profile_value.threshold)})</p>
      )}
      {it.ad_quote && <div className="quote notice-line"><span className="tiny muted">광고 문구</span><br />{it.ad_quote}</div>}
      {it.verdict_05 && it.verdict_05 !== it.verdict && <p className="tiny muted" style={{ marginTop: 4 }}>모바일 피드 기준 원래 판정: {it.verdict_05}</p>}
      {it.handled_by === 'display_fix' && <p className="tiny muted" style={{ marginTop: 4 }}>표시 방법 수정안에서 함께 다룹니다.</p>}
      {it.evidence_issue && <p className="tiny" style={{ marginTop: 4 }}><b>근거 확인 필요</b> · {it.evidence_issue}</p>}
      {it.recheck && <p className="tiny muted">재확인: {it.recheck}</p>}
      {it.notes?.map((n, i) => <p key={i} className="tiny muted" style={{ marginTop: 4 }}>{n}</p>)}
      {(it.evidence?.length ?? 0) > 0 && (
        <details className="inline">
          <summary>근거 조항 {it.evidence!.length}개 · {it.evidence![0].citation}</summary>
          {it.evidence!.map(e => (
            <div key={e.card_id} className="evidence">
              <div className="cite">{e.citation}{e.quoted ? ' · 인용' : ''}</div>
              {e.article_title && <div className="tiny muted">{e.article_title}{e.effective ? ` · 시행 ${e.effective}` : ''}</div>}
              {e.text && <pre>{e.text}</pre>}
              {e.url && <a className="tiny" href={e.url} target="_blank" rel="noreferrer">원문 보기 ↗</a>}
            </div>
          ))}
          {it.law && <p className="tiny muted" style={{ marginTop: 6 }}>법 기준: {it.law}</p>}
          {it.rule && <p className="tiny muted">판정 규칙: {it.rule}</p>}
        </details>
      )}
    </div>
  )
}

// ④ 표시 방법 수정안 (오른쪽: 수치·브리프. 이미지·영상은 왼쪽 영역)
function DisplaySection({ r, d, keys, profile, setProfile }: { r: AdReport; d: DisplayFix | null; keys: string[]; profile: string; setProfile: (k: string) => void }) {
  return (
    <section className="section" id={SECTION_ID.display_fix}>
      <h2><span className="step">④</span>표시 방법 수정안</h2>
      {!d ? <div className="card muted">표시 방법 수정안이 없어요.</div>
        : d.kind === 'video' ? (
          <div className="video-more">
            <div className="card"><p className="row-title" style={{ marginBottom: 'var(--space-3)' }}>데모 영상·장면 비교</p><VideoMedia r={r} d={d} /></div>
            <VideoFix d={d} />
          </div>
        ) : <ImageFix d={d} keys={keys} profile={profile} setProfile={setProfile} />}
    </section>
  )
}

function ImageFix({ d, keys, profile, setProfile }: { d: DisplayFix; keys: string[]; profile: string; setProfile: (k: string) => void }) {
  const p = d.profiles?.[profile]
  return (
    <>
      {keys.length > 1 && (
        <div className="tabs" role="tablist" aria-label="판형 (왼쪽 이미지와 함께 바뀜)">
          {keys.map(k => (
            <button key={k} role="tab" aria-selected={profile === k} onClick={() => setProfile(k)}>
              {d.profiles![k].label}{k === d.profile ? ' · 기준' : ''}
            </button>
          ))}
        </div>
      )}
      {!p ? <div className="card muted">표시 방법 수정안이 없어요.</div> : (
        <div className="card">
          <div className="chips" style={{ marginBottom: 'var(--space-3)' }}>
            {p.decision && <span className="chip dark">{p.decision}</span>}
            {p.grade && <span className="chip">등급 {p.grade}</span>}
            {p.needs_input && <span className="chip outline">값 입력 필요</span>}
            <span className="chip outline">{p.label}</span>
          </div>
          {p.summary && <p className="small">{p.summary}</p>}
          {p.method && <p className="tiny muted" style={{ marginTop: 4 }}>방법: {p.method.label}{p.method.explain ? ` — ${p.method.explain}` : ''}</p>}
          {p.grade_reasons && p.grade_reasons.length > 0 && <ul className="list tiny muted">{p.grade_reasons.map((g, i) => <li key={i}>{g}</li>)}</ul>}
          <FixChecks checks={p.checks} hasResult={p.has_result} />
          <ProfileDetails p={p} />
        </div>
      )}
      {d.timeline && <TimelineCard t={d.timeline} title="고지 노출 구간 (영상 타임라인)" />}
      {d.matrix && d.matrix.length > 1 && (
        <p className="tiny muted" style={{ marginTop: 'var(--space-3)' }}>
          판형별 결정: {d.matrix.map(m => `${m.label} ${m.decision ?? '-'}${m.grade ? `(${m.grade})` : ''}`).join(' · ')}
        </p>
      )}
    </>
  )
}

function FixChecks({ checks, hasResult }: { checks: FixCheck[]; hasResult: boolean }) {
  if (!checks?.length) return null
  const ok = (v: boolean | null) => (v === null ? '' : v ? '통과' : '미달')
  return (
    <>
      <div className="hr" />
      <table className="mtable">
        <thead><tr><th>항목</th><th>기준</th><th>수정 전</th><th>수정 후</th></tr></thead>
        <tbody>
          {checks.map(c => (
            <tr key={c.id}>
              <td><b>{c.label}</b><div className="tiny muted">{c.help}</div></td>
              <td className="n">{c.op} {fmtNum(c.threshold)}</td>
              <td className="n">{fmtNum(c.before)}<div className={c.pass_before ? 'ok' : 'ng'}>{ok(c.pass_before)}</div></td>
              <td className="n">
                {c.after === null ? <span className="muted">{hasResult ? '—' : '완성본 없음'}</span> : <span className={c.after !== c.before ? 'after-val' : ''}>{fmtNum(c.after)}</span>}
                <div className={c.pass_after ? 'ok' : 'ng'}>{ok(c.pass_after)}</div>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </>
  )
}

function ProfileDetails({ p }: { p: Profile }) {
  const b = p.designer_brief
  return (
    <>
      {p.problems && p.problems.length > 0 && (
        <><div className="hr" /><p className="row-title small">남은 문제</p>
          <ul className="list small">{p.problems.map((x, i) => <li key={i}><b>{x.check} {x.label}</b> · {x.text}</li>)}</ul></>
      )}
      {p.added_text && p.added_text.length > 0 && (
        <><div className="hr" /><p className="row-title small">수정안에 넣은 고지 문구</p>
          {p.added_text.map((x, i) => <div key={i} className="quote notice-line"><span className="tiny muted">{x.check}</span><br /><Blanks text={x.text} /></div>)}</>
      )}
      {b && (
        <><div className="hr" /><p className="row-title">디자이너 검토 요청</p>
          {b.summary && <p className="small" style={{ marginTop: 6 }}>{b.summary}</p>}
          <BriefList title="해야 할 일" items={b.todo} />
          <BriefList title="필요한 공간" items={b.space} />
          <BriefList title="자동으로 못 한 이유" items={b.why_not_auto} />
          <BriefList title="아이디어" items={b.ideas} />
          <BriefList title="지켜야 할 것" items={b.keep} /></>
      )}
      {p.alternatives && p.alternatives.length > 0 && (
        <details className="inline">
          <summary>시도한 방법 {p.alternatives.length}가지</summary>
          <ul className="list small">
            {p.alternatives.map(a => (
              <li key={a.name}><b>{a.label}</b> · {a.recommended ? '추천' : a.passed ? '통과' : '미통과'}
                {a.why_not.length > 0 && <span className="muted"> — {a.why_not.join(', ')}</span>}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}
function BriefList({ title, items }: { title: string; items?: string[] }) {
  if (!items?.length) return null
  return <><p className="tiny muted" style={{ marginTop: 10 }}>{title}</p><ul className="list small"><Lines items={items} /></ul></>
}
const Lines = ({ items }: { items: string[] }) => <>{items.map((t, i) => <li key={i}><Blanks text={t} /></li>)}</>

function VideoFix({ d }: { d: DisplayFix }) {
  return (
    <>
      <div className="card">
        <div className="chips" style={{ marginBottom: 'var(--space-3)' }}>
          {d.decision && <span className="chip dark">{d.decision}</span>}
          {d.grade && <span className="chip">등급 {d.grade}</span>}
          {d.needs_input && <span className="chip outline">값 입력 필요</span>}
        </div>
        {d.summary && <p className="small">{d.summary}</p>}
        <FixChecks checks={d.checks ?? []} hasResult={!!d.has_result} />
        {d.edit_steps && d.edit_steps.length > 0 && (<><div className="hr" /><p className="row-title small">고친 내용</p><ul className="list small"><Lines items={d.edit_steps} /></ul></>)}
        {d.why_not && d.why_not.length > 0 && (<><div className="hr" /><p className="row-title small">자동으로 고치지 못한 이유</p><ul className="list small"><Lines items={d.why_not} /></ul></>)}
      </div>
      {d.timeline && <TimelineCard t={d.timeline} title="고지 노출 구간" />}
    </>
  )
}

function TimelineCard({ t, title }: { t: NonNullable<DisplayFix['timeline']>; title: string }) {
  const duration = t.duration ?? Math.max(1, ...[...t.before, ...t.after].map(s => s.end))
  const tc = (xs?: TimelineCheck[]) => xs?.map(c => `${c.name} ${fmtNum(c.value)} (${c.op} ${fmtNum(c.threshold)}, ${c.ok ? '통과' : '미달'})`).join(' · ')
  return (
    <div className="card">
      <p className="row-title">{title}</p>
      <TimelineBars duration={duration} before={t.before} after={t.after} required={t.required_seconds}
                    afterLabel={t.after_applied === false ? '수정 후*' : '수정 후'} />
      {t.after_applied === false && <p className="tiny muted">* 수정 후 구간은 이번 수정안에 적용되지 않았습니다.</p>}
      {t.checks_before && <p className="tiny muted" style={{ marginTop: 6 }}>수정 전: {tc(t.checks_before)}</p>}
      {t.checks_after && <p className="tiny" style={{ marginTop: 2 }}>수정 후: {tc(t.checks_after)}</p>}
      {t.notes && t.notes.length > 0 && <ul className="list tiny muted"><Lines items={t.notes} /></ul>}
    </div>
  )
}

// ⑤ 문구 수정 제안
function TextSection({ t: t0, has }: { t: TextFix | null; has: (id: string) => boolean }) {
  const t = t0 ?? { add: [], rewrite: [], skipped: [] }
  const empty = !t.add.length && !t.rewrite.length
  return (
    <section className="section" id={SECTION_ID.text_fix}>
      <h2><span className="step">⑤</span>문구 수정 제안</h2>
      <p className="sub">제안만 합니다. 광고에 자동으로 적용하지 않아요. <mark className="blank">【 】</mark>는 채워야 할 값입니다.</p>
      {empty && <div className="card muted">문구 수정 제안이 없어요.</div>}
      {t.add.length > 0 && (
        <div className="card">
          <p className="row-title" style={{ marginBottom: 'var(--space-2)' }}>추가할 문구 {t.add.length}개</p>
          {t.add.map((a, i) => (
            <div key={i} className="item">
              <div className="item-head">
                <VerdictBadge verdict={a.verdict} /><span className="name">{a.check_id} {a.item}</span>
                {a.needs_input && <span className="chip outline">값 입력 필요</span>}
                {a.evidence_issue && <span className="chip outline">근거 확인 필요</span>}
              </div>
              <div className="quote notice-line"><Blanks text={a.text} /></div>
              <OneLine text={a.reason} checkId={a.check_id} has={has} />
            </div>
          ))}
        </div>
      )}
      {t.rewrite.map((w, i) => (
        <div key={i} className="card">
          <div className="item-head">
            <VerdictBadge verdict={w.verdict} /><span className="name">{w.check_id} {w.item}</span>
            {w.evidence_issue && <span className="chip outline">근거 확인 필요</span>}
          </div>
          <div className="quote"><span className="tiny muted">원문</span><br />{w.original}</div>
          <OneLine text={w.reason} checkId={w.check_id} has={has} />
          {w.alternatives.map((a, j) => (
            <div key={j} style={{ marginTop: 'var(--space-3)' }}>
              <div className="item-head"><span className="tiny muted">대안 {j + 1}</span><RecheckBadge value={a.recheck} /></div>
              <div className="quote notice-line" style={{ fontSize: 'var(--fs-body)' }}><Blanks text={a.text} /></div>
              <p className="tiny muted" style={{ marginTop: 4 }}>{a.changed}{a.recheck_reason ? ` · ${a.recheck_reason}` : ''}</p>
              {a.fill.length > 0 && <p className="tiny" style={{ marginTop: 2 }}>채울 값: {a.fill.join(', ')}</p>}
            </div>
          ))}
        </div>
      ))}
      {t.skipped.length > 0 && (
        <details className="inline"><summary style={{ color: 'var(--text-muted)' }}>제안하지 않은 항목 {t.skipped.length}개</summary>
          <ul className="list tiny muted">{t.skipped.map((s, i) => <li key={i}>{s.check_id}: {s.reason}</li>)}</ul>
        </details>
      )}
    </section>
  )
}
