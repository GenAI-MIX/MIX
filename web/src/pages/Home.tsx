import { Link } from 'react-router-dom'
import { BottomBar, Loading, StatusBadge, TopBar } from '../components/ui'
import { KIND_LABEL, STATUS_LABEL, fmtDate, useSummary } from '../utils/data'
import type { Kind, Status } from '../utils/types'

const STATUSES: Status[] = ['fix', 'review', 'pass']
const KINDS: Kind[] = ['image', 'video', 'video_capture']

export default function Home() {
  const { data: s, error } = useSummary()
  return (
    <>
      <TopBar />
      <main className="page">
        <section className="hero">
          <h1>읽히는 고지가<br />신뢰를 만듭니다.</h1>
          <p>금융 광고 {s ? s.total.toLocaleString() : ''}건의 위험고지와 필수 문구를 점검했어요.</p>
        </section>
        {!s ? <Loading error={error} /> : (
          <>
            <section className="card" aria-labelledby="total">
              <p id="total" className="muted small">전체 광고</p>
              <p className="big-number" style={{ marginTop: 6 }}>{s.total}<span style={{ fontSize: 18, marginLeft: 4 }}>건</span></p>
              <StatusBar counts={s.by_status} total={s.total} />
              <div className="stats" style={{ marginTop: 'var(--space-4)' }}>
                {STATUSES.map(st => (
                  <Link key={st} to={`/ads?status=${st}`} className="stat" style={{ textDecoration: 'none', background: 'var(--surface-2)' }}>
                    <span className="label"><StatusBadge status={st} /></span>
                    <span className="value" style={{ display: 'block' }}>{s.by_status[STATUS_LABEL[st]] ?? 0}</span>
                  </Link>
                ))}
              </div>
            </section>

            <section className="section">
              <h2>종류별 현황</h2>
              <div className="rows">
                {KINDS.map(k => {
                  const c = s.by_kind[k] ?? {}
                  const n = Object.values(c).reduce((a, b) => a + b, 0)
                  return (
                    <Link key={k} to={`/ads?kind=${k}`} className="row">
                      <div className="grow">
                        <div className="row-title">{KIND_LABEL[k]} <span className="muted small">{n}건</span></div>
                        <div className="row-sub">
                          {STATUSES.map(st => `${STATUS_LABEL[st]} ${c[STATUS_LABEL[st]] ?? 0}`).join(' · ')}
                        </div>
                      </div>
                      <span className="chev" aria-hidden>›</span>
                    </Link>
                  )
                })}
              </div>
            </section>

            <section className="section">
              <h2>자주 걸린 항목</h2>
              <p className="sub">위반·확인필요가 나온 광고 수 (위반이 많은 순)</p>
              <div className="rows">
                {s.frequent_checks.slice(0, 8).map(c => (
                  <div key={c.check_id} className="row">
                    <span className="chip dark">{c.check_id}</span>
                    <div className="grow">
                      <div className="row-title">{c.item}</div>
                      <div className="row-sub">{c.area}</div>
                    </div>
                    <div style={{ textAlign: 'right' }} className="small">
                      <div><b>위반 {c.위반}</b></div>
                      <div className="muted">확인필요 {c.확인필요}</div>
                    </div>
                  </div>
                ))}
              </div>
            </section>

            <section className="section">
              <h2>해야 할 일</h2>
              <div className="rows">
                {(['필수', '디자이너', '확인'] as const).map(p => (
                  <div key={p} className="row">
                    <span className={`prio ${p}`} aria-hidden />
                    <div className="grow row-title">{p}</div>
                    <span className="num">{s.actions.by_priority[p] ?? 0}건</span>
                  </div>
                ))}
                <div className="row"><div className="grow">값 입력 필요 (【 】)</div><span className="num">{s.actions.needs_input}건</span></div>
                <div className="row"><div className="grow">근거 확인 필요</div><span className="num">{s.actions.evidence_issue}건</span></div>
              </div>
            </section>

            <footer className="footer">
              <img src="brand/clearline_symbol.png" alt="" width={20} height={20} style={{ marginBottom: 8, opacity: .8 }} />
              clearline · 읽히는 고지가 신뢰를 만듭니다.<br />
              리포트 생성 {fmtDate(s.generated_at)} · 자동 점검 결과이며 최종 심의는 준법감시인이 합니다.
            </footer>
          </>
        )}
      </main>
      <BottomBar><Link to="/ads" className="btn">광고 목록 보기</Link></BottomBar>
    </>
  )
}

function StatusBar({ counts, total }: { counts: Record<string, number>; total: number }) {
  return (
    <>
      <div className="bar" aria-hidden>
        {STATUSES.map(st => <span key={st} className={st} style={{ width: `${((counts[STATUS_LABEL[st]] ?? 0) / total) * 100}%` }} />)}
      </div>
      <p className="tiny muted">{STATUSES.map(st => `${STATUS_LABEL[st]} ${Math.round(((counts[STATUS_LABEL[st]] ?? 0) / total) * 100)}%`).join(' · ')}</p>
    </>
  )
}
