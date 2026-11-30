import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { LIVE_ALLOWED, LIVE_BASE } from '../utils/data'

// 실시간 분석: 이 노트북의 로컬 서버(scripts/live_server.py)로 올려 실제 단계를 실행합니다.
// 진행 표시는 서버의 작업 파일(data/live/jobs/{id}.json)에 기록된 실제 단계 상태와 실제로 지난 시간만 보여 줍니다.

export interface Health {
  ok: boolean; busy: string | null; ocr_python_ok: boolean; openai_key: boolean; video_message: string
}
type StageStatus = 'pending' | 'running' | 'done' | 'failed'
interface Stage { key: string; label: string; status: StageStatus; sec?: number | null; started_at?: string | null }
interface Job {
  id: string; status: 'queued' | 'running' | 'done' | 'failed'; source_name?: string; current: string | null
  started_at?: string; elapsed_sec?: number | null; stages: Stage[]
  error: { stage: string; label: string; message: string; tail?: string } | null
}

export type LiveState = 'checking' | 'deployed' | 'off' | 'ready'

/** 로컬 서버가 켜져 있는지 (배포 사이트에서는 찾지 않음). */
export function useLiveHealth(enabled: boolean) {
  const [st, setSt] = useState<{ state: LiveState; health: Health | null }>({ state: LIVE_ALLOWED ? 'checking' : 'deployed', health: null })
  useEffect(() => {
    if (!enabled || !LIVE_ALLOWED) return
    let alive = true
    const ac = new AbortController()
    const t = setTimeout(() => ac.abort(), 2000)
    setSt({ state: 'checking', health: null })
    fetch(`${LIVE_BASE}/api/health`, { signal: ac.signal, cache: 'no-store' })
      .then(r => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((h: Health) => alive && setSt({ state: h.ok ? 'ready' : 'off', health: h }))
      .catch(() => alive && setSt({ state: 'off', health: null }))
      .finally(() => clearTimeout(t))
    return () => { alive = false; ac.abort(); clearTimeout(t) }
  }, [enabled])
  return st
}

const MEDIA: [string, string][] = [
  ['', '지정 안 함 (모바일 화면 기준)'],
  ['poster', '포스터·지면 (A4 인쇄 기준)'],
  ['banner', '가로 배너'],
  ['sns_feed', 'SNS 피드'],
]
const STAGE_ICON: Record<StageStatus, string> = { pending: '○', running: '●', done: '✓', failed: '✕' }
const STAGE_TEXT: Record<StageStatus, string> = { pending: '대기', running: '진행 중', done: '완료', failed: '실패' }

const fmtSec = (s: number) => (s < 60 ? `${Math.floor(s)}초` : `${Math.floor(s / 60)}분 ${Math.floor(s % 60)}초`)

export function LiveAnalyze({ file, health }: { file: File; health: Health }) {
  const nav = useNavigate()
  const [media, setMedia] = useState('')
  const [phase, setPhase] = useState<'idle' | 'uploading' | 'polling'>('idle')
  const [jobId, setJobId] = useState<string | null>(null)
  const [job, setJob] = useState<Job | null>(null)
  const [msg, setMsg] = useState<{ text: string; busy?: string } | null>(null)
  const [t0, setT0] = useState<number | null>(null)
  const [now, setNow] = useState(Date.now())
  const timer = useRef<number>()

  const isVideo = file.type.startsWith('video/') || /\.(mp4|mov|m4v|avi|mkv|webm)$/i.test(file.name)
  const missing = [!health.ocr_python_ok && 'OCR 환경(MIX_OCR_PYTHON)', !health.openai_key && 'OpenAI 키(rag/.env)'].filter(Boolean)

  // 작업 상태: 1초마다 서버의 실제 단계 상태를 읽음
  useEffect(() => {
    if (phase !== 'polling' || !jobId) return
    let alive = true
    const tick = async () => {
      try {
        const r = await fetch(`${LIVE_BASE}/api/jobs/${jobId}`, { cache: 'no-store' })
        if (!r.ok) throw new Error(`작업 상태 ${r.status}`)
        const j: Job = await r.json()
        if (!alive) return
        setJob(j)
        if (j.status === 'done') { nav(`/ads/${j.id}`, { state: { from: 'start' } }); return }
        if (j.status === 'failed') { setPhase('idle'); return }
      } catch (e) {
        if (!alive) return
        setMsg({ text: `로컬 분석 서버와 연결이 끊겼습니다: ${String((e as Error).message ?? e)}` })
        setPhase('idle'); return
      }
      timer.current = window.setTimeout(tick, 1000)
    }
    tick()
    return () => { alive = false; clearTimeout(timer.current) }
  }, [phase, jobId, nav])

  // 지난 시간 표시용 시계 (진행 중일 때만)
  useEffect(() => {
    if (phase === 'idle') return
    const t = window.setInterval(() => setNow(Date.now()), 500)
    return () => clearInterval(t)
  }, [phase])

  async function start() {
    setMsg(null); setJob(null); setPhase('uploading'); setT0(Date.now()); setNow(Date.now())
    try {
      const q = new URLSearchParams({ name: file.name, ...(media ? { media } : {}) })
      const r = await fetch(`${LIVE_BASE}/api/analyze?${q}`, { method: 'POST', body: file, headers: { 'Content-Type': file.type || 'application/octet-stream' } })
      const d = await r.json().catch(() => ({}))
      if (r.status === 409) { setMsg({ text: d.error ?? '다른 분석이 실행 중입니다.', busy: d.busy }); setPhase('idle'); return }
      if (!r.ok || !d.id) { setMsg({ text: d.error ?? `업로드 실패 (${r.status})` }); setPhase('idle'); return }
      setJobId(d.id); setPhase('polling')
    } catch (e) {
      setMsg({ text: `로컬 분석 서버에 올리지 못했습니다: ${String((e as Error).message ?? e)}` }); setPhase('idle')
    }
  }

  function watch(id: string) {   // 실행 중인 다른 작업의 진행 상황 보기
    setMsg(null); setJob(null); setJobId(id); setT0(null); setPhase('polling')
  }

  if (isVideo) {
    return <div className="notfound" role="alert"><p className="row-title">{health.video_message}</p></div>
  }

  const started = job?.started_at ? Date.parse(job.started_at) : t0
  const elapsed = started ? Math.max(0, (now - started) / 1000) : 0
  const failed = job?.status === 'failed' ? job.error : null

  return (
    <div className="live-panel">
      {phase === 'idle' && !failed && (
        <>
          <p className="row-title">이 노트북의 로컬 분석 서버가 켜져 있습니다 · {file.name}</p>
          <p className="small muted" style={{ marginTop: 4 }}>전처리·글자 인식 → 항목별 판정·문구 제안 → 표시 방법 수정안 → 리포트를 이 노트북에서 실제로 실행합니다. AI 이미지 인식(GPU 필요)은 실행하지 않습니다.</p>
          <div className="live-actions">
            <label className="small">광고 매체
              <select value={media} onChange={e => setMedia(e.target.value)}>
                {MEDIA.map(([v, l]) => <option key={v} value={v}>{l}</option>)}
              </select>
            </label>
            <button className="btn" onClick={start} disabled={missing.length > 0 || !!health.busy}>이 노트북에서 실제로 분석하기 (약 2분)</button>
          </div>
          {missing.length > 0 && <p className="small" style={{ marginTop: 8 }}>준비가 덜 됐습니다: {missing.join(' · ')}. README의 실시간 분석 준비를 확인하세요.</p>}
          {health.busy && !msg && <p className="small" style={{ marginTop: 8 }}>다른 분석({health.busy})이 실행 중입니다. 한 번에 한 건만 분석합니다. <button className="linklike" onClick={() => watch(health.busy!)}>진행 상황 보기</button></p>}
        </>
      )}
      {phase === 'uploading' && <p className="row-title" role="status">파일을 로컬 분석 서버로 올리는 중 · {fmtSec(elapsed)}</p>}
      {(phase === 'polling' || failed) && job && (
        <>
          <p className="row-title" role="status">
            {failed ? `${job.id} 분석 실패` : `${job.id} 분석 중`}{job.source_name ? ` · ${job.source_name}` : ''}
            {!failed && <span className="muted"> · 지난 시간 {fmtSec(elapsed)}</span>}
            {failed && job.elapsed_sec != null && <span className="muted"> · {fmtSec(job.elapsed_sec)}</span>}
          </p>
          <ol className="live-stages" aria-label="분석 단계">
            {job.stages.map(s => (
              <li key={s.key} className={s.status}>
                <span className="ic" aria-hidden>{STAGE_ICON[s.status]}</span>
                <b>{s.label}</b>
                <span className="small muted">
                  {STAGE_TEXT[s.status]}
                  {s.status === 'done' && s.sec != null ? ` · ${fmtSec(s.sec)}` : ''}
                  {s.status === 'running' && s.started_at ? ` · ${fmtSec(Math.max(0, (now - Date.parse(s.started_at)) / 1000))}` : ''}
                </span>
              </li>
            ))}
          </ol>
        </>
      )}
      {phase === 'polling' && !job && <p className="row-title" role="status">작업 상태를 불러오는 중</p>}
      {failed && (
        <div className="live-error" role="alert">
          <p><b>{failed.label} 단계에서 실패했습니다.</b> {failed.message}</p>
          {failed.tail && <details><summary className="small">마지막 출력</summary><pre>{failed.tail}</pre></details>}
          <button className="btn secondary" style={{ marginTop: 8 }} onClick={() => { setJob(null); setJobId(null) }}>다시 시도</button>
        </div>
      )}
      {msg && (
        <p className="small live-error" role="alert">{msg.text}
          {msg.busy && <> <button className="linklike" onClick={() => watch(msg.busy!)}>진행 상황 보기</button></>}
        </p>
      )}
    </div>
  )
}
