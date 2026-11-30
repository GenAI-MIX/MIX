import { Link } from 'react-router-dom'
import { AppHeader, ResultsNav, Loading, StatusBadge } from '../components/ui'
import { KIND_LABEL, STATUS_LABEL, fmtDate, useSummary } from '../utils/data'
import type { Kind, Status } from '../utils/types'

const STATUSES: Status[] = ['fix', 'review', 'pass']
const KINDS: Kind[] = ['image', 'video', 'video_capture']
const STATUS_DESC: Record<string, string> = {
  fix: '반드시 고쳐야 할 사항이 있는 광고',
  review: '디자이너 검토나 확인할 사항만 있는 광고',
  pass: '고칠 사항이 없는 광고',
}

export default function Home() {
  const { data: s, error } = useSummary()
  const pct = (n: number) => (s ? Math.round((n / s.total) * 100) : 0)
  return (
    <>
      <AppHeader />
      <main className="page">
        <ResultsNav />
        <section className="hero hero-row">
          <div>
            <h1>금융 광고 {s ? `${s.total.toLocaleString()}건` : ''} 점검 결과</h1>
            <p>위험고지가 읽히는지, 필수 문구가 빠지지 않았는지 광고별로 판정하고 수정안을 만들었습니다.</p>
          </div>
          <Link to="/ads" className="btn">광고 목록 보기</Link>
        </section>
        {!s ? <Loading error={error} /> : (
          <>
            <section className="stat-row" aria-label="상태별 광고 수">
              {STATUSES.map(st => {
                const n = s.by_status[STATUS_LABEL[st]] ?? 0
                return (
                  <Link key={st} to={`/ads?status=${st}`} className="stat-card">
                    <StatusBadge status={st} />
                    <span className="value">{n}<small>건</small></span>
                    <span className="desc">전체의 {pct(n)}% · {STATUS_DESC[st]}</span>
                  </Link>
                )
              })}
            </section>

            <div className="two-col">
              <div>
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
                            <div className="bar" aria-hidden>
                              {STATUSES.map(st => <span key={st} className={st} style={{ width: `${((c[STATUS_LABEL[st]] ?? 0) / Math.max(n, 1)) * 100}%` }} />)}
                            </div>
                            <div className="row-sub">{STATUSES.map(st => `${STATUS_LABEL[st]} ${c[STATUS_LABEL[st]] ?? 0}`).join(' · ')}</div>
                          </div>
                          <span className="chev" aria-hidden>›</span>
                        </Link>
                      )
                    })}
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
              </div>

              <section className="section">
                <h2>자주 걸린 항목</h2>
                <p className="sub">위반·확인필요가 나온 광고 수 (위반이 많은 순)</p>
                <div className="rows">
                  {s.frequent_checks.slice(0, 10).map(c => (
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
            </div>

            <footer className="footer">
              clearline · 읽히는 고지가 신뢰를 만듭니다.<br />
              리포트 생성 {fmtDate(s.generated_at)} · 자동 점검 결과이며 최종 심의는 준법감시인이 합니다.
            </footer>
          </>
        )}
      </main>
    </>
  )
}
