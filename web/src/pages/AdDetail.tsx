import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  AssetImage, Blanks, BottomBar, Figure, Loading, RecheckBadge, StatusBadge, TimelineBars, TopBar, VerdictBadge,
} from '../components/ui'
import { KIND_LABEL, fmtDate, fmtNum, url, useAd, useAssets, useThumbs } from '../utils/data'
import type { Action, AdReport, CheckItem, DisplayFix, FixCheck, Profile, Section, TextFix, TimelineCheck } from '../utils/types'

const PRIORITY_ORDER = { 필수: 0, 디자이너: 1, 확인: 2 } as const
const SECTION_ID: Record<Section, string> = { checks: 'sec-checks', display_fix: 'sec-display', text_fix: 'sec-text' }
const scrollTo = (s: Section | null) => s && document.getElementById(SECTION_ID[s])?.scrollIntoView({ behavior: 'smooth', block: 'start' })

export default function AdDetail() {
  const { id } = useParams()
  const { data: r, error } = useAd(id)
  return (
    <>
      <TopBar back title={id} />
      <main className="page">
        {!r ? <Loading error={error} /> : <Report r={r} />}
      </main>
      <BottomBar>
        <button className="btn secondary" onClick={() => window.scrollTo({ top: 0, behavior: 'smooth' })} aria-label="맨 위로">↑</button>
        <Link to="/ads" className="btn">목록으로</Link>
      </BottomBar>
    </>
  )
}

function Report({ r }: { r: AdReport }) {
  const fallback = r.ad.original_image ?? null
  const thumbs = useThumbs()
  // 썸네일 대체 순서: thumb → 06 장면(keyframes[0].before) → 첫 프레임(thumbs.json) → 이미지 원본 → 자리표시
  const heroFallback = [r.display_fix?.keyframes?.[0]?.before?.src, thumbs[r.id]?.src, fallback]
  return (
    <>
      {/* ① 요약 */}
      <section className="hero on-ink" style={{ paddingBottom: 'var(--space-5)' }}>
        <div className="chips" style={{ marginBottom: 'var(--space-3)' }}>
          <StatusBadge status={r.overall.status} label={r.overall.status_label} />
          <span className="chip outline" style={{ color: 'var(--muted-on-ink)', borderColor: 'var(--ink-3)' }}>{KIND_LABEL[r.kind]}</span>
          {r.ad.product && <span className="chip outline" style={{ color: 'var(--muted-on-ink)', borderColor: 'var(--ink-3)' }}>{r.ad.product}</span>}
        </div>
        <h1 style={{ fontSize: 'var(--fs-title)' }}>{r.overall.headline}</h1>
        <p>{r.ad.brand ?? '브랜드 정보 없음'}{r.ad.title ? ` · ${r.ad.title}` : ''}{r.ad.media ? ` · ${r.ad.media}` : ''}{r.ad.duration ? ` · ${r.ad.duration.toFixed(1)}초` : ''}</p>
      </section>
      <div className="card">
        <div className="figure" style={{ marginBottom: 'var(--space-4)' }}>
          <AssetImage img={r.ad.thumb} fallback={heroFallback} alt={`${r.id} 광고`} placeholder="이미지 없음" />
        </div>
        <div className="stats">
          {(['필수', '디자이너', '확인'] as const).map(p => (
            <div key={p} className="stat" style={{ background: 'var(--paper-3)' }}>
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

      <Actions actions={r.actions} />
      <ChecksSection r={r} />
      {r.display_fix && <DisplaySection d={r.display_fix} id={r.id} fallback={fallback} />}
      {r.text_fix && <TextSection t={r.text_fix} />}

      <footer className="footer">
        {r.meta.disclaimer}<br />
        판정 모델 {r.meta.judge_model ?? '-'} · 판정 {fmtDate(r.meta.judged_at)}
        {r.meta.suggest_created_at ? ` · 문구 제안 ${fmtDate(r.meta.suggest_created_at)}` : ''}
        {r.generated_at ? ` · 리포트 ${fmtDate(r.generated_at)}` : ''}
      </footer>
    </>
  )
}

// ② 해야 할 일
function Actions({ actions }: { actions: Action[] }) {
  const list = [...actions].sort((a, b) => PRIORITY_ORDER[a.priority] - PRIORITY_ORDER[b.priority] || a.rank - b.rank || a.id - b.id)
  return (
    <section className="section">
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
                  <span className="tiny" style={{ color: 'var(--muted-on-paper)', alignSelf: 'center' }}>{a.area}{a.check_ids.length ? ` · ${a.check_ids.join(', ')}` : ''}</span>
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
      ) : areas.map(a => (
        <details key={a.area} className="fold" open={(a.counts.위반 ?? 0) + (a.counts.확인필요 ?? 0) > 0}>
          <summary>
            {a.area}
            <span className="tiny" style={{ color: 'var(--muted-on-paper)', fontWeight: 400 }}>
              {(['위반', '확인필요', '적합'] as const).filter(v => a.counts[v]).map(v => `${v} ${a.counts[v]}`).join(' · ')}
            </span>
          </summary>
          <div className="fold-body">{a.items.map(it => <CheckRow key={it.check_id} it={it} />)}</div>
        </details>
      ))}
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
          <summary>검사 대상 아님 <span className="tiny" style={{ color: 'var(--muted-on-paper)', fontWeight: 400 }}>{c.not_applicable.length}개 · 상품 유형·매체상</span></summary>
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

// ④ 표시 방법 수정안
function DisplaySection({ d, id, fallback }: { d: DisplayFix; id: string; fallback: string | null }) {
  const { demos } = useAssets()
  const demo = demos[id]
  return (
    <section className="section" id={SECTION_ID.display_fix}>
      <h2><span className="step">④</span>표시 방법 수정안</h2>
      {demo && (
        <div className="card" style={{ marginBottom: 'var(--space-3)' }}>
          <p className="row-title" style={{ marginBottom: 'var(--space-3)' }}>데모 영상</p>
          <div className="video-pair">
            <Figure tag="원본"><video src={url(demo.before)} controls muted playsInline preload="metadata" /></Figure>
            <Figure tag="수정안" after><video src={url(demo.after)} controls muted playsInline preload="metadata" /></Figure>
          </div>
        </div>
      )}
      {d.kind === 'video' ? <VideoFix d={d} /> : <ImageFix d={d} fallback={fallback} />}
    </section>
  )
}

function ImageFix({ d, fallback }: { d: DisplayFix; fallback: string | null }) {
  const keys = Object.keys(d.profiles ?? {})
  const ordered = d.profile && keys.includes(d.profile) ? [d.profile, ...keys.filter(k => k !== d.profile)] : keys
  const [tab, setTab] = useState(ordered[0])
  const p = tab ? d.profiles?.[tab] : undefined
  const orig = d.original_image?.src ?? null
  return (
    <>
      {ordered.length > 1 && (
        <div className="tabs" role="tablist" aria-label="판형">
          {ordered.map(k => (
            <button key={k} role="tab" aria-selected={tab === k} onClick={() => setTab(k)}>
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
            {ordered.length === 1 && <span className="chip outline">{p.label}</span>}
          </div>
          {p.summary && <p className="small" style={{ marginBottom: 'var(--space-4)' }}>{p.summary}</p>}
          <div className="compare">
            <Figure tag="원본">
              <AssetImage img={d.original_image} fallback={fallback} alt="원본" placeholder="원본 이미지 없음" />
            </Figure>
            {/* 완성본이 원래 없는 판형(디자이너 검토 등)은 원본을 흐리게 대신 보여 주고, 라임 '수정 후' 테두리는 쓰지 않음 */}
            <Figure tag={p.has_result ? '수정 후' : '수정 후 없음'} after={p.has_result} caption={p.method?.label}>
              {p.has_result ? (
                <AssetImage img={p.result_image} fallback={[orig, fallback]} alt="수정 후" note="완성본 준비 중" placeholder="완성본 준비 중" />
              ) : (
                <AssetImage img={null} fallback={[orig, fallback]} alt="완성본 없음" note={`완성본 없음 · ${p.decision ?? ''}`} placeholder={`완성본 없음 · ${p.decision ?? ''}`} />
              )}
            </Figure>
          </div>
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
      {d.keyframes && d.keyframes.length > 0 && (
        <div className="card">
          <p className="row-title" style={{ marginBottom: 'var(--space-3)' }}>장면 비교</p>
          {d.keyframes.map((k, i) => (
            <div key={i} style={{ marginTop: i ? 'var(--space-4)' : 0 }}>
              <div className="compare">
                <Figure tag="수정 전"><AssetImage img={k.before} alt={`${k.label} 수정 전`} placeholder="장면 이미지 준비 중" /></Figure>
                <Figure tag="수정 후" after><AssetImage img={k.after} alt={`${k.label} 수정 후`} placeholder="장면 이미지 준비 중" /></Figure>
              </div>
              <div className="cap">{k.label}</div>
            </div>
          ))}
        </div>
      )}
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
function TextSection({ t }: { t: TextFix }) {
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
        <details className="inline"><summary style={{ color: 'var(--muted-on-ink)' }}>제안하지 않은 항목 {t.skipped.length}개</summary>
          <ul className="list tiny muted">{t.skipped.map((s, i) => <li key={i}>{s.check_id}: {s.reason}</li>)}</ul>
        </details>
      )}
    </section>
  )
}
