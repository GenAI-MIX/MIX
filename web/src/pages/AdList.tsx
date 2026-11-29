import { useEffect, useMemo, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { AppHeader, ResultsNav, AssetImage, Loading, StatusBadge } from '../components/ui'
import { KIND_LABEL, STATUS_LABEL, STATUS_ORDER, useIndex, useThumbs } from '../utils/data'
import type { IndexAd, Kind, Status } from '../utils/types'

const KINDS: Kind[] = ['image', 'video', 'video_capture']
const PAGE = 50
const KIND_SHORT: Record<Kind, string> = { image: '이미지', video: '영상', video_capture: '캡처' }

export default function AdList() {
  const { data, error } = useIndex()
  const thumbs = useThumbs()
  const nav = useNavigate()
  const [params, setParams] = useSearchParams()
  const kind = params.get('kind') ?? ''
  const status = params.get('status') ?? ''
  const product = params.get('product') ?? ''
  const q = params.get('q') ?? ''
  const view = params.get('view') === 'grid' ? 'grid' : 'table'
  const set = (k: string, v: string) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v); else p.delete(k)
    setParams(p, { replace: true })
  }

  const products = useMemo(() => {
    const c = new Map<string, number>()
    data?.ads.forEach(a => c.set(a.product ?? '미분류', (c.get(a.product ?? '미분류') ?? 0) + 1))
    return [...c.entries()].sort((a, b) => b[1] - a[1])
  }, [data])
  const statuses = useMemo(() => STATUS_ORDER.filter(s => data?.ads.some(a => a.status === s)), [data])

  const list = useMemo(() => {
    if (!data) return []
    const qq = q.trim().toLowerCase()
    return data.ads.filter(a =>
      (!kind || a.kind === kind) && (!status || a.status === status) &&
      (!product || (a.product ?? '미분류') === product) &&
      (!qq || a.id.toLowerCase().includes(qq) || (a.brand ?? '').toLowerCase().includes(qq)))
  }, [data, kind, status, product, q])
  const [shown, setShown] = useState(PAGE)
  useEffect(() => setShown(PAGE), [kind, status, product, q])
  const thumbOf = (a: IndexAd) => thumbs[a.id]?.src

  return (
    <>
      <AppHeader />
      <main className="page">
        <ResultsNav />
        <section className="hero hero-row" style={{ paddingBottom: 'var(--space-4)' }}>
          <div>
            <h1>광고 목록</h1>
            <p>{data ? (list.length === data.count ? `전체 ${data.count}건` : `${data.count}건 중 ${list.length}건`) : ''} · 행을 누르면 상세 리포트로 이동합니다.</p>
          </div>
        </section>

        <div className="toolbar" role="search">
          <Filter label="종류" value={kind} onChange={v => set('kind', v)} options={KINDS.map(k => [k, KIND_SHORT[k]])} />
          <Filter label="상태" value={status} onChange={v => set('status', v)} options={statuses.map(s => [s, STATUS_LABEL[s as Status]])} />
          <label className="select">
            <span>상품유형</span>
            <select value={product} onChange={e => set('product', e.target.value)}>
              <option value="">전체</option>
              {products.map(([p, n]) => <option key={p} value={p}>{p} ({n})</option>)}
            </select>
          </label>
          <div className="toolbar-right">
            <div className="seg" role="group" aria-label="보기">
              <button aria-pressed={view === 'table'} onClick={() => set('view', '')}>표</button>
              <button aria-pressed={view === 'grid'} onClick={() => set('view', 'grid')}>카드</button>
            </div>
            <input className="search" type="search" placeholder="ID·브랜드 검색 (예: AD01, 신한)" value={q}
                   onChange={e => set('q', e.target.value)} aria-label="ID·브랜드 검색" />
          </div>
        </div>

        {!data ? <Loading error={error} /> : list.length === 0 ? (
          <div className="empty">조건에 맞는 광고가 없어요.</div>
        ) : view === 'table' ? (
          <div className="table-wrap">
            <table className="ad-table">
              <thead>
                <tr>
                  <th style={{ width: 84 }}>썸네일</th><th>ID</th><th>브랜드</th><th>종류</th><th>상품유형</th>
                  <th>상태</th><th>한 줄 결론</th><th className="n">필수 / 확인</th>
                </tr>
              </thead>
              <tbody>
                {list.slice(0, shown).map(a => (
                  <tr key={a.id} onClick={() => nav(`/ads/${a.id}`)}>
                    <td><div className="mini-thumb"><AssetImage img={a.thumb} fallback={thumbOf(a)} alt={`${a.id} 썸네일`} placeholder="없음" fit /></div></td>
                    <td><Link to={`/ads/${a.id}`} onClick={e => e.stopPropagation()} className="id-link">{a.id}</Link></td>
                    <td>{a.brand ?? <span className="muted">정보 없음</span>}</td>
                    <td className="nowrap">{KIND_LABEL[a.kind]}</td>
                    <td className="nowrap">{a.product ?? <span className="muted">미분류</span>}</td>
                    <td><StatusBadge status={a.status} label={a.status_label} /></td>
                    <td className="headline-cell">{a.headline}{a.display_decision && <div className="muted tiny">{a.display_decision}</div>}</td>
                    <td className="n"><b>{a.action_counts.필수 ?? 0}</b> / {a.action_counts.확인 ?? 0}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <div className="ad-grid">
            {list.slice(0, shown).map(a => (
              <Link key={a.id} to={`/ads/${a.id}`} className="ad-card">
                <div className="thumb"><AssetImage img={a.thumb} fallback={thumbOf(a)} alt={`${a.id} 썸네일`} placeholder="썸네일 없음" fit /></div>
                <div className="body">
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <StatusBadge status={a.status} label={a.status_label} />
                    <span className="tiny muted">{a.id} · {KIND_LABEL[a.kind]}</span>
                  </div>
                  <div className="row-title">{a.brand ?? '브랜드 정보 없음'}</div>
                  <div className="meta">{a.product ?? '상품유형 미분류'}{a.display_decision ? ` · ${a.display_decision}` : ''}</div>
                  <div className="headline">{a.headline}</div>
                </div>
              </Link>
            ))}
          </div>
        )}
        {list.length > shown && (
          <button className="more" onClick={() => setShown(n => n + PAGE)}>더 보기 ({shown}/{list.length})</button>
        )}
      </main>
    </>
  )
}

function Filter({ label, value, options, onChange }: { label: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <div className="filter-inline" role="group" aria-label={label}>
      <span className="label">{label}</span>
      <div className="seg">
        <button aria-pressed={!value} onClick={() => onChange('')}>전체</button>
        {options.map(([v, t]) => <button key={v} aria-pressed={value === v} onClick={() => onChange(v)}>{t}</button>)}
      </div>
    </div>
  )
}
