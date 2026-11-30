import { useRef, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { AppHeader, AssetImage, StatusBadge } from '../components/ui'
import { KIND_LABEL, LIVE_ALLOWED, url, useHashes, useIndex, useSamples, useThumbs } from '../utils/data'
import { LiveAnalyze, useLiveHealth } from './LiveAnalyze'

// 점검 시작: 올린 파일의 지문(SHA-256)을 브라우저에서 계산해 미리 분석한 광고인지 찾습니다.
// 미리 분석한 원본이 아니면, 이 노트북에서 연 화면이고 로컬 분석 서버(scripts/live_server.py)가 켜져 있을 때만
// 실제로 분석합니다(LiveAnalyze). 진행 표시는 서버가 기록한 실제 단계 상태만 보여 줍니다.
const HONEST = LIVE_ALLOWED
  ? '미리 분석한 광고 원본은 바로 결과를 불러옵니다. 그 밖의 이미지 광고는 로컬 분석 서버가 켜져 있으면 이 노트북에서 실제로 분석합니다.'
  : '시연용: 미리 분석한 광고 원본 파일만 결과를 불러옵니다. 배포 사이트에서는 새 광고의 실시간 분석을 지원하지 않습니다.'
const LOCAL = LIVE_ALLOWED
  ? '파일 지문은 이 브라우저 안에서 계산합니다. 실제로 분석할 때만 파일을 이 노트북의 로컬 서버(127.0.0.1)로 보냅니다.'
  : '올린 파일은 서버로 보내지 않고, 이 브라우저 안에서 파일 지문만 계산해 비교합니다.'
const SERVER_CMD = '.venv/bin/python scripts/live_server.py'

const STEPS: [string, string][] = [
  ['업로드', '광고 이미지·영상 원본 파일을 올립니다.'],
  ['분석', '글자와 위험고지 문단을 찾고, 광고의 상품 유형을 정합니다.'],
  ['측정', '고지 글자의 크기·명암비·노출 시간·읽기 속도를 잽니다.'],
  ['근거', '검사 항목마다 규정 조항을 찾아 판정하고 근거를 붙입니다.'],
  ['수정', '표시 방법 수정안과 문구 수정 제안을 만듭니다.'],
]

type Status =
  | { s: 'idle' }
  | { s: 'checking'; name: string }
  | { s: 'notfound'; name: string; file: File }
  | { s: 'error'; msg: string }

async function sha256Hex(file: File) {
  const buf = await file.arrayBuffer()
  const dig = await crypto.subtle.digest('SHA-256', buf)
  return [...new Uint8Array(dig)].map(b => b.toString(16).padStart(2, '0')).join('')
}

export default function Start() {
  const nav = useNavigate()
  const { data: hashes } = useHashes()
  const { data: samples } = useSamples()
  const { data: index } = useIndex()
  const thumbs = useThumbs()
  const [status, setStatus] = useState<Status>({ s: 'idle' })
  const [over, setOver] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)
  const live = useLiveHealth(status.s === 'notfound')

  async function check(file: File | undefined) {
    if (!file) return
    if (!window.crypto?.subtle) { setStatus({ s: 'error', msg: '이 브라우저에서는 파일 지문을 계산할 수 없습니다 (https 또는 localhost에서 열어 주세요).' }); return }
    setStatus({ s: 'checking', name: file.name })
    try {
      const hex = await sha256Hex(file)
      const id = hashes?.[hex]
      if (id) nav(`/ads/${id}`, { state: { from: 'start' } })   // 상세에서 '점검 시작 › ID'로 보이게
      else setStatus({ s: 'notfound', name: file.name, file })
    } catch (e) {
      setStatus({ s: 'error', msg: `파일을 읽지 못했습니다: ${String((e as Error)?.message ?? e)}` })
    }
  }

  const adOf = (id: string) => index?.ads.find(a => a.id === id)

  return (
    <>
      <AppHeader />
      <main className="page start">
        <section className="start-hero">
          <img src="brand/clearline_symbol.png" alt="" className="start-symbol" />
          <h1>clearline</h1>
          <p className="start-slogan">읽히는 고지가 신뢰를 만듭니다.</p>
          <p className="muted">금융 광고의 위험고지가 읽히는지, 필수 문구가 빠지지 않았는지 점검하고 고칠 곳·근거 조항·수정안을 한 장의 리포트로 보여 줍니다.</p>
        </section>

        <section aria-labelledby="upload-title">
          <h2 id="upload-title" className="visually-hidden">광고 파일 올리기</h2>
          <div
            className={`dropzone${over ? ' over' : ''}`}
            onDragOver={e => { e.preventDefault(); setOver(true) }}
            onDragLeave={() => setOver(false)}
            onDrop={e => { e.preventDefault(); setOver(false); check(e.dataTransfer.files?.[0]) }}
          >
            <p className="dz-title">광고 이미지나 영상 파일을 여기에 끌어다 놓으세요</p>
            <p className="muted small">JPG·PNG 이미지, MP4 영상</p>
            <button className="btn" style={{ flex: 'none', padding: '0 var(--space-6)', marginTop: 'var(--space-4)' }}
                    onClick={() => inputRef.current?.click()}>파일 선택</button>
            <input ref={inputRef} type="file" accept="image/*,video/*" hidden onChange={e => { check(e.target.files?.[0]); e.target.value = '' }} />
            {status.s === 'checking' && <p className="dz-status" role="status">파일 지문을 확인하는 중입니다 · {status.name}</p>}
          </div>
          <p className="honest" role="note"><b>{HONEST}</b><br /><span className="muted">{LOCAL}</span></p>
          {status.s === 'notfound' && (
            <div className="notfound" role="alert">
              <p className="row-title">미리 분석한 광고 원본이 아닙니다 · {status.name}</p>
              {live.state === 'checking' && <p className="small" style={{ marginTop: 4 }} role="status">이 노트북의 로컬 분석 서버를 찾는 중입니다.</p>}
              {live.state === 'deployed' && <p className="small" style={{ marginTop: 4 }}><b>실시간 분석 미지원(배포 사이트)</b> · {HONEST}</p>}
              {live.state === 'off' && (
                <p className="small" style={{ marginTop: 4 }}>
                  <b>로컬 분석 서버가 없습니다.</b> 실시간 분석은 이 노트북에서만 됩니다. 레포 루트에서 <code>{SERVER_CMD}</code>를 실행한 뒤 파일을 다시 올려 주세요.
                </p>
              )}
              {live.state !== 'ready' && <p className="small" style={{ marginTop: 4 }}>아래 샘플 광고로 체험해 보세요. 샘플의 원본 파일을 내려받아 다시 올려 볼 수도 있습니다.</p>}
            </div>
          )}
          {status.s === 'notfound' && live.state === 'ready' && live.health && <LiveAnalyze key={status.name + status.file.size} file={status.file} health={live.health} />}
          {status.s === 'error' && <div className="notfound" role="alert"><p className="small">{status.msg}</p></div>}
        </section>

        <section className="section" aria-labelledby="sample-title">
          <h2 id="sample-title">샘플 광고로 체험하기</h2>
          <p className="sub">하나를 고르면 바로 사전 점검 결과를 볼 수 있습니다.</p>
          <div className="sample-grid">
            {(samples ?? []).map(x => {
              const a = adOf(x.id)
              return (
                <div key={x.id} className="sample-card">
                  <Link to={`/ads/${x.id}`} state={{ from: 'start' }} className="sample-main" aria-label={`${x.id} ${x.label} 결과 보기`}>
                    <div className="thumb"><AssetImage img={a?.thumb} fallback={thumbs[x.id]?.src} alt={`${x.id} 썸네일`} placeholder="썸네일 없음" fit /></div>
                    <div className="body">
                      <div className="chips">
                        <span className="chip">{x.label}</span>
                        {a && <StatusBadge status={a.status} label={a.status_label} />}
                      </div>
                      <div className="row-title" style={{ marginTop: 6 }}>{[x.id, a?.brand].filter(Boolean).join(' · ')}</div>
                      <div className="tiny muted">{a ? KIND_LABEL[a.kind] : ''}{a?.product ? ` · ${a.product}` : ''}</div>
                      <p className="small" style={{ marginTop: 6 }}>{x.reason}</p>
                    </div>
                  </Link>
                  <div className="sample-actions">
                    <Link to={`/ads/${x.id}`} state={{ from: 'start' }} className="btn" style={{ height: 36, fontSize: 'var(--fs-small)' }}>결과 보기</Link>
                    {x.file && <a className="btn secondary" style={{ height: 36, fontSize: 'var(--fs-small)' }} href={url(x.file)} download={x.filename ?? undefined}>원본 내려받기</a>}
                  </div>
                </div>
              )
            })}
          </div>
        </section>

        <section className="section" aria-labelledby="steps-title">
          <h2 id="steps-title">점검 단계</h2>
          <p className="sub">시연에서는 아래 단계를 미리 실행해 둔 결과를 불러옵니다.</p>
          <ol className="steps">
            {STEPS.map(([t, d], i) => (
              <li key={t}><span className="step-no">{i + 1}</span><b>{t}</b><span className="small muted">{d}</span></li>
            ))}
          </ol>
        </section>
      </main>
    </>
  )
}
