import { useEffect, useState, type ReactNode } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AppHeader, AssetImage, Blanks, Figure, Loading, RecheckBadge, StatusBadge, TimelineBars, VerdictBadge,
} from '../components/ui'
import { KIND_LABEL, fmtDate, fmtNum, url, useAd, useAssets, useNotices, useThumbs } from '../utils/data'
import type { Action, AdReport, CheckItem, DisplayFix, FixCheck, Img, Profile, Section, TextFix, TimelineCheck } from '../utils/types'

const PRIORITY_ORDER = { 필수: 0, 디자이너: 1, 확인: 2 } as const
const SECTION_ID: Record<Section, string> = { checks: 'sec-checks', display_fix: 'sec-display', text_fix: 'sec-text' }
const NAV: [string, string][] = [
  ['sec-summary', '① 요약'], ['sec-actions', '② 해야 할 일'], ['sec-checks', '③ 항목별 판정'],
  ['sec-display', '④ 표시 방법'], ['sec-text', '⑤ 문구 제안'],
]
const scrollToId = (id: string) => document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
const scrollTo = (s: Section | null) => s && scrollToId(SECTION_ID[s])

export default function AdDetail() {
  const { id } = useParams()
  const { data: r, error } = useAd(id)
  return (
    <>
      <AppHeader />
      <main className="page">
        <nav className="crumb" aria-label="위치"><Link to="/ads">광고 목록</Link><span aria-hidden>›</span><b>{id}</b></nav>
        {!r ? <Loading error={error} /> : <Report key={r.id} r={r} />}
      </main>
    </>
  )
}

// 판형 순서: 기준 판형 먼저
function profileKeys(d: DisplayFix | null) {
  const keys = Object.keys(d?.profiles ?? {})
  return d?.profile && keys.includes(d.profile) ? [d.profile, ...keys.filter(k => k !== d.profile)] : keys
}

function Report({ r }: { r: AdReport }) {
  const keys = profileKeys(r.display_fix)
  const [profile, setProfile] = useState(keys[0] ?? '')   // 왼쪽 이미지와 오른쪽 ④ 수치가 같은 판형을 봄
  return (
    <div className="detail">
      <aside className="detail-media" aria-label="광고 이미지">
        <MediaPanel r={r} keys={keys} profile={profile} setProfile={setProfile} />
      </aside>
      <div className="detail-report">
        <SectionNav count={r.actions.length} />
        {/* ① 요약 */}
        <section className="section first" id="sec-summary">
          <div className="chips" style={{ marginBottom: 'var(--space-3)' }}>
            <StatusBadge status={r.overall.status} label={r.overall.status_label} />
            <span className="chip outline">{KIND_LABEL[r.kind]}</span>
            {r.ad.product && <span className="chip outline">{r.ad.product}</span>}
            {r.ad.media && <span className="chip outline">{r.ad.media}</span>}
          </div>
          <h1 className="detail-title">{r.overall.headline}</h1>
          <p className="muted" style={{ marginTop: 6 }}>
            <b style={{ color: 'var(--text)' }}>{r.id}</b> · {r.ad.brand ?? '브랜드 정보 없음'}{r.ad.title ? ` · ${r.ad.title}` : ''}{r.ad.duration ? ` · ${r.ad.duration.toFixed(1)}초` : ''}
          </p>
          <div className="card" style={{ marginTop: 'var(--space-4)' }}>
            <div className="stats">
              {(['필수', '디자이너', '확인'] as const).map(p => (
                <div key={p} className="stat" style={{ background: 'var(--bg)' }}>
                  <span className="label"><span className={`prio ${p}`} style={{ height: 12, alignSelf: 'center' }} aria-hidden />{p}</span>
                  <span className="value" style={{ display: 'block' }}>{r.overall.action_counts[p] ?? 0}</span>
                </div>
              ))}
            </div>
            {r.overall.summary.length > 0 && (
              <ul className="list small" style={{ marginTop: 'var(--space-4)' }}>{r.overall.summary.map((s, i) => <li key={i}>{s}</li>)}</ul>
            )}
            {r.meta.warnings.length > 0 && (
              <ul className="list small muted" style={{ marginTop: 'var(--space-2)' }}>{r.meta.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
            )}
          </div>
        </section>

        <Actions actions={r.actions} />
        <ChecksSection r={r} />
        <DisplaySection d={r.display_fix} keys={keys} profile={profile} setProfile={setProfile} />
        <TextSection t={r.text_fix} />

        <footer className="footer">
          {r.meta.disclaimer}<br />
          판정 모델 {r.meta.judge_model ?? '-'} · 판정 {fmtDate(r.meta.judged_at)}
          {r.meta.suggest_created_at ? ` · 문구 제안 ${fmtDate(r.meta.suggest_created_at)}` : ''}
          {r.generated_at ? ` · 리포트 ${fmtDate(r.generated_at)}` : ''}
        </footer>
      </div>
    </div>
  )
}

// 오른쪽 위 섹션 바로가기 (보이는 섹션 표시)
function SectionNav({ count }: { count: number }) {
  const [active, setActive] = useState(NAV[0][0])
  useEffect(() => {
    const els = NAV.map(([id]) => document.getElementById(id)).filter((e): e is HTMLElement => !!e)
    const io = new IntersectionObserver(es => {
      const vis = es.filter(e => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)
      if (vis[0]) setActive(vis[0].target.id)
    }, { rootMargin: '-140px 0px -60% 0px' })
    els.forEach(e => io.observe(e))
    return () => io.disconnect()
  }, [])
  return (
    <nav className="section-nav" aria-label="섹션 바로가기">
      {NAV.map(([id, label]) => (
        <button key={id} aria-current={active === id ? 'true' : undefined} onClick={() => scrollToId(id)}>
          {label}{id === 'sec-actions' ? ` ${count}` : ''}
        </button>
      ))}
    </nav>
  )
}

// ---------- 왼쪽: 광고 이미지 영역 (스크롤해도 고정) ----------
type View = 'both' | 'before' | 'after'

function MediaPanel({ r, keys, profile, setProfile }: { r: AdReport; keys: string[]; profile: string; setProfile: (k: string) => void }) {
  const d = r.display_fix
  const thumbs = useThumbs()
  const fallback = r.ad.original_image ?? null
  // 썸네일 대체 순서: thumb → 06 장면(keyframes[0].before) → 첫 프레임(thumbs.json) → 이미지 원본 → 자리표시
  const heroFallback = [d?.keyframes?.[0]?.before?.src, thumbs[r.id]?.src, fallback]
  const [view, setView] = useState<View>('both')
  if (!d) {
    return <Figure tag="광고"><AssetImage img={r.ad.thumb} fallback={heroFallback} alt={`${r.id} 광고`} placeholder="이미지 없음" /></Figure>
  }
  return (
    <div className="media-panel">
      {d.kind === 'video'
        ? <VideoMedia r={r} d={d} view={view} />
        : <ImageMedia r={r} d={d} keys={keys} profile={profile} setProfile={setProfile} view={view} fallback={fallback} />}
      <div className="view-switch" role="group" aria-label="보기">
        {([['both', '나란히'], ['before', '수정 전'], ['after', '수정 후']] as [View, string][]).map(([v, t]) => (
          <button key={v} aria-pressed={view === v} onClick={() => setView(v)}>{t}</button>
        ))}
      </div>
    </div>
  )
}

function ImageMedia({ r, d, keys, profile, setProfile, view, fallback }: {
  r: AdReport; d: DisplayFix; keys: string[]; profile: string; setProfile: (k: string) => void; view: View; fallback: string | null
}) {
  const p = d.profiles?.[profile]
  const orig = d.original_image?.src ?? null
  const notices = useNotices()[r.id]
  const [showNotice, setShowNotice] = useState(true)
  const before = (
    <Figure tag="수정 전" caption={notices ? `위험고지 줄 ${notices.boxes.length}개 위치 표시` : undefined}>
      <div className="notice-host">
        <AssetImage img={d.original_image} fallback={fallback} alt="수정 전 원본" placeholder="원본 이미지 없음" />
        {notices && showNotice && <NoticeBoxes n={notices} />}
      </div>
    </Figure>
  )
  const after = !p ? null : (
    // 완성본이 원래 없는 판형(디자이너 검토 등)은 원본에 '완성본 없음'을 붙이고 라임 테두리는 쓰지 않음
    <Figure tag={p.has_result ? '수정 후' : '수정 후 없음'} after={p.has_result} caption={p.method?.label}>
      {p.has_result
        ? <AssetImage img={p.result_image} fallback={[orig, fallback]} alt="수정 후" note="완성본 준비 중" placeholder="완성본 준비 중" />
        : <AssetImage img={null} fallback={[orig, fallback]} alt="완성본 없음" note={`완성본 없음 · ${p.decision ?? ''}`} placeholder={`완성본 없음 · ${p.decision ?? ''}`} />}
    </Figure>
  )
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
      <div className={view === 'both' ? 'compare' : 'single'}>
        {view !== 'after' && before}
        {view !== 'before' && after}
      </div>
      {notices && (
        <label className="check-toggle">
          <input type="checkbox" checked={showNotice} onChange={e => setShowNotice(e.target.checked)} />
          <span className="legend-swatch" aria-hidden /> 고지 줄 위치 표시 (수정 전 원본)
        </label>
      )}
    </>
  )
}

// 원본 이미지 위 고지 줄 위치 (06 좌표계 → 비율)
function NoticeBoxes({ n }: { n: { size: [number, number]; boxes: [number, number, number, number][] } }) {
  const [w, h] = n.size
  return (
    <div className="notice-boxes" aria-hidden>
      {n.boxes.map((b, i) => (
        <span key={i} style={{ left: `${(b[0] / w) * 100}%`, top: `${(b[1] / h) * 100}%`, width: `${((b[2] - b[0]) / w) * 100}%`, height: `${((b[3] - b[1]) / h) * 100}%` }} />
      ))}
    </div>
  )
}

function VideoMedia({ r, d, view }: { r: AdReport; d: DisplayFix; view: View }) {
  const { demos, has } = useAssets()
  const demo = demos[r.id]
  const kfs = d.keyframes ?? []
  const poster = (src?: string | null) => (src && has(src) ? url(src) : undefined)   // 재생 전 첫 장면
  const thumbs = useThumbs()
  const pair = (a: ReactNode, b: ReactNode) => (
    <div className={view === 'both' ? 'compare' : 'single'}>{view !== 'after' && a}{view !== 'before' && b}</div>
  )
  return (
    <>
      {demo && (
        <div style={{ marginBottom: 'var(--space-4)' }}>
          <p className="media-label">데모 영상</p>
          {pair(
            <Figure tag="원본"><video src={url(demo.before)} poster={poster(kfs[0]?.before?.src)} controls muted playsInline preload="metadata" /></Figure>,
            <Figure tag="수정안" after><video src={url(demo.after)} poster={poster(kfs[0]?.after?.src)} controls muted playsInline preload="metadata" /></Figure>,
          )}
        </div>
      )}
      {kfs.length > 0 ? (
        <>
          <p className="media-label">장면 비교</p>
          {kfs.map((k, i) => (
            <div key={i} style={{ marginTop: i ? 'var(--space-3)' : 0 }}>
              {pair(
                <Figure tag="수정 전"><AssetImage img={k.before} alt={`${k.label} 수정 전`} placeholder="장면 이미지 준비 중" /></Figure>,
                <Figure tag="수정 후" after><AssetImage img={k.after} alt={`${k.label} 수정 후`} placeholder="장면 이미지 준비 중" /></Figure>,
              )}
              <div className="cap">{k.label}</div>
            </div>
          ))}
        </>
      ) : !demo && <Figure tag="광고"><AssetImage img={r.ad.thumb as Img | null} fallback={thumbs[r.id]?.src} alt={`${r.id} 광고`} placeholder="이미지 없음" /></Figure>}
    </>
  )
}

// ② 해야 할 일
function Actions({ actions }: { actions: Action[] }) {
  const list = [...actions].sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.rank - b.rank || a.id - b.id)
  return (
    <section className="section" id="sec-actions">
      <h2><span className="step">②</span>해야 할 일 <span className="muted small">{list.length}건</span></h2>
      {list.length === 0 ? <div className="card muted">해야 할 일이 없어요.</div> : (
        <div className="rows">
          {list.map(a => (
            <button key={a.id} className="row" onClick={() => scrollTo(a.section)} aria-label={`${a.priority}: ${a.title}. 자세히 보기로 이동`}>
              <span className={`prio ${a.priority}`} aria-hidden />
              <div className="grow">
                <div className="chips" style={{ marginBottom: 4 }}>
                  <span className={`chip ${a.priority === '필수' ? 'dark' : ''}`}>{a.priority}</span>
                  {a.needs_input && <span className="chip outline">값 입력 필요</span>}
                  {a.evidence_issue && <span className="chip outline" title={a.evidence_issue}>근거 확인 필요</span>}
                  <span className="tiny" style={{ color: 'var(--text-muted)', alignSelf: 'center' }}>{a.area}{a.check_ids.length ? ` · ${a.check_ids.join(', ')}` : ''}</span>
                </div>
                <div className="row-title">{a.title}</div>
                {a.detail && <div className="row-sub"><Blanks text={a.detail} /></div>}
                {a.evidence_issue && <div className="row-sub">근거 확인: {a.evidence_issue}</div>}
              </div>
              {a.section && <span className="chev" aria-hidden>›</span>}
            </button>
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
    <div className="item">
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
      {it.verdict_05 && it.verdict_05 !== it.verdict && <p className="tiny muted" style={{ marginTop: 4 }}>05 원래 판정: {it.verdict_05}</p>}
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
function DisplaySection({ d, keys, profile, setProfile }: { d: DisplayFix | null; keys: string[]; profile: string; setProfile: (k: string) => void }) {
  return (
    <section className="section" id={SECTION_ID.display_fix}>
      <h2><span className="step">④</span>표시 방법 수정안</h2>
      {!d ? <div className="card muted">표시 방법 수정안이 없어요.</div>
        : d.kind === 'video' ? <VideoFix d={d} /> : <ImageFix d={d} keys={keys} profile={profile} setProfile={setProfile} />}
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
function TextSection({ t: t0 }: { t: TextFix | null }) {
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
              {a.reason && <p className="tiny muted" style={{ marginTop: 6 }}>{a.reason}</p>}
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
          {w.reason && <p className="tiny muted" style={{ marginTop: 6 }}>{w.reason}</p>}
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
