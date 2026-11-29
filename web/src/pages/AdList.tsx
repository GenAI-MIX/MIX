import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { AssetImage, Loading, StatusBadge, TopBar } from '../components/ui'
import { KIND_LABEL, STATUS_LABEL, STATUS_ORDER, useIndex, useThumbs } from '../utils/data'
import type { Kind, Status } from '../utils/types'

const KINDS: Kind[] = ['image', 'video', 'video_capture']
const PAGE = 40
const KIND_SHORT: Record<Kind, string> = { image: '이미지', video: '영상', video_capture: '캡처' }

export default function AdList() {
  const { data, error } = useIndex()
  const thumbs = useThumbs()
  const [params, setParams] = useSearchParams()
  const kind = params.get('kind') ?? ''
  const status = params.get('status') ?? ''
  const product = params.get('product') ?? ''
  const q = params.get('q') ?? ''
  const set = (k: string, v: string) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v); else p.delete(k)
    setParams(p, { replace: true })
  }

  const products = useMemo(() => {
    const c = new Map<string, number>()
    data?.ads.forEach(a => c.set(a.product ?? '미분류', (c.get(a.product ?? '미분류') ?? 0) + 1))
    return [...c.entries()].sort((a, b) => b[1] - a[1]).map(([p]) => p)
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

  return (
    <>
      <TopBar back title="광고 목록" />
      <main className="page">
        <section className="hero" style={{ paddingBottom: 'var(--space-4)' }}>
          <h1>광고 {data ? `${list.length}건` : ''}</h1>
          {data && list.length !== data.count && <p>전체 {data.count}건 중</p>}
        </section>
        <input className="search" type="search" placeholder="ID·브랜드 검색 (예: AD01, 신한)" value={q}
               onChange={e => set('q', e.target.value)} aria-label="ID·브랜드 검색" />
        <Filter label="종류" value={kind} onChange={v => set('kind', v)}
                options={KINDS.map(k => [k, KIND_SHORT[k]])} />
        <Filter label="상태" value={status} onChange={v => set('status', v)}
                options={statuses.map(s => [s, STATUS_LABEL[s as Status]])} />
        <Filter label="상품유형" value={product} onChange={v => set('product', v)}
                options={products.map(p => [p, p])} />

        {!data ? <Loading error={error} /> : list.length === 0 ? (
          <div className="empty">조건에 맞는 광고가 없어요.</div>
        ) : (
          <div className="ad-grid">
            {list.slice(0, shown).map(a => (
              <Link key={a.id} to={`/ads/${a.id}`} className="ad-card">
                <div className="thumb"><AssetImage img={a.thumb} fallback={thumbs[a.id]?.src} alt={`${a.id} 썸네일`} placeholder="썸네일 없음" fit /></div>
                <div className="body">
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <StatusBadge status={a.status} label={a.status_label} />
                    <span className="tiny muted" style={{ color: 'var(--muted-on-paper)' }}>{a.id} · {KIND_LABEL[a.kind]}</span>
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
    <div className="filter-group" role="group" aria-label={label}>
      <div className="label">{label}</div>
      <div className="seg">
        <button aria-pressed={!value} onClick={() => onChange('')}>전체</button>
        {options.map(([v, t]) => <button key={v} aria-pressed={value === v} onClick={() => onChange(v)}>{t}</button>)}
      </div>
    </div>
  )
}
