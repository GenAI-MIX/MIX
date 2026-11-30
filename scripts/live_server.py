"""실시간 분석 로컬 서버 (표준 라이브러리만 사용, 이 노트북에서만 접속: 127.0.0.1).

  .venv/bin/python scripts/live_server.py            # http://127.0.0.1:8765
  .venv/bin/python scripts/live_server.py --port 8765

API
  GET  /api/health                 서버·준비 상태 (OCR 환경, OpenAI 키 유무), 실행 중인 작업
  POST /api/analyze?media=&name=   요청 본문 = 이미지 파일 그대로 → 202 {id}. 실행 중이면 409 {busy}
  GET  /api/jobs/{id}              실제 단계 상태 (scripts/analyze_new.py가 쓰는 data/live/jobs/{id}.json)
  GET  /api/reports/{id}           리포트 JSON (data/live/report/ads/{id}.json)
  GET  /api/reports/{id}/extras    상세 화면의 번호 상자·고지 줄 위치 (web/scripts/sync_data.py와 같은 계산)
  GET  /files/{레포 기준 경로}      업로드 광고(U###)의 결과 이미지만
  GET  /                           web/dist가 있으면 빌드한 화면 (없으면 npm run dev 화면에서 이 서버를 부름)

한 번에 한 건만 분석합니다. 분석은 scripts/analyze_new.py를 별도 프로세스로 실행합니다.
"""
import argparse
import importlib.util
import json
import mimetypes
import re
import subprocess
import sys
import threading
import time
import traceback
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import analyze_new as A  # noqa: E402

_spec = importlib.util.spec_from_file_location('sync_data', ROOT / 'web/scripts/sync_data.py')
sync_data = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync_data)

DIST = ROOT / 'web' / 'dist'
INCOMING = A.LIVE / 'incoming'
MAX_BYTES = 30 * 1024 * 1024
MEDIA = {'poster', 'banner', 'sns_feed', 'newspaper', 'outdoor', 'web'}
LIVE_FILE = re.compile(r'(^|/)U\d{3,}([_./]|$)')
FILE_ROOTS = ('data/live/raw/', 'data/processed/image/', 'data/processed/remediation/')
VERSION = 1

state = {'id': None, 'proc': None}
state_lock = threading.Lock()


def job_path(ad_id):
    return A.JOBS_DIR / f'{ad_id}.json'


def read_job(ad_id):
    p = job_path(ad_id)
    if p.is_file():
        try:
            return json.loads(p.read_text(encoding='utf-8'))
        except json.JSONDecodeError:   # 쓰는 중 (원자적 교체라 드묾)
            time.sleep(0.05)
            return json.loads(p.read_text(encoding='utf-8'))
    return None


def busy():
    """실행 중인 작업 ID. 작업 파일 상태(queued·running)를 기준으로 봄."""
    ad_id = state['id']
    return ad_id if ad_id and read_job_running(ad_id) else None


def worker(ad_id, src, media, name):
    log = A.JOBS_DIR / f'{ad_id}.log'
    cmd = [sys.executable, str(ROOT / 'scripts/analyze_new.py'), str(src), '--id', ad_id, '--source-name', name]
    if media:
        cmd += ['--media', media]
    try:
        with open(log, 'w', encoding='utf-8') as fh:
            p = subprocess.Popen(cmd, cwd=ROOT, stdout=fh, stderr=subprocess.STDOUT)
            with state_lock:
                state['proc'] = p
            p.wait()
        j = read_job(ad_id)
        if not j or j.get('status') in ('queued', 'running'):   # 작업 파일을 마치지 못하고 끝남
            tail = '\n'.join(log.read_text(encoding='utf-8', errors='replace').splitlines()[-20:])
            stage = (j or {}).get('current') or 'register'
            label = dict(A.STAGES).get(stage, stage)
            j = j if j and j.get('stages') else {'id': ad_id, 'stages': [{'key': k, 'label': lb, 'status': 'pending'} for k, lb in A.STAGES]}
            j.update(status='failed', current=None, ended_at=A.now(),
                     error={'stage': stage, 'label': label, 'message': f'분석 프로세스가 비정상 종료했습니다 (코드 {p.returncode})', 'tail': tail})
            job_path(ad_id).write_text(json.dumps(j, ensure_ascii=False, indent=1), encoding='utf-8')
    finally:
        try:
            Path(src).unlink()
        except OSError:
            pass
        with state_lock:
            state['proc'] = None


def extras(ad_id):
    p = ROOT / 'data/processed/remediation/web/ads' / f'{ad_id}.json'
    if not p.is_file():
        return {'markers': None, 'notices': None}
    d = json.loads(p.read_text(encoding='utf-8'))
    return {'markers': sync_data.marker_entry(d), 'notices': sync_data.notice_entry(d)}


class Handler(BaseHTTPRequestHandler):
    server_version = 'clearline-live/1'

    def log_message(self, fmt, *args):
        if '/api/jobs/' not in (args[0] if args else ''):   # 진행 상태 조회는 너무 잦아서 생략
            sys.stderr.write('  %s %s\n' % (self.log_date_time_string(), fmt % args))

    # ---------- 응답 ----------
    def cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.send_header('Access-Control-Allow-Private-Network', 'true')

    def send_json(self, code, obj):
        body = json.dumps(obj, ensure_ascii=False).encode('utf-8')
        self.send_response(code)
        self.cors()
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, cache='no-cache'):
        data = path.read_bytes()
        self.send_response(200)
        self.cors()
        self.send_header('Content-Type', mimetypes.guess_type(path.name)[0] or 'application/octet-stream')
        self.send_header('Content-Length', str(len(data)))
        self.send_header('Cache-Control', cache)
        self.end_headers()
        self.wfile.write(data)

    def error(self, code, msg):
        self.send_json(code, {'error': msg})

    def do_OPTIONS(self):
        self.send_response(204)
        self.cors()
        self.end_headers()

    # ---------- GET ----------
    def do_GET(self):
        try:
            self.route_get(urlparse(self.path))
        except Exception as e:
            traceback.print_exc()
            self.error(500, f'{type(e).__name__}: {e}')

    def route_get(self, u):
        path = unquote(u.path)
        if path == '/api/health':
            return self.send_json(200, {'ok': True, 'version': VERSION, 'busy': busy(), **A.check_env(),
                                        'kinds': ['image'], 'video_message': A.VIDEO_MSG})
        m = re.fullmatch(r'/api/jobs/(U\d{3,})', path)
        if m:
            j = read_job(m.group(1))
            return self.send_json(200, j) if j else self.error(404, '작업이 없습니다')
        m = re.fullmatch(r'/api/reports/(U\d{3,})(/extras)?', path)
        if m:
            ad_id = m.group(1)
            if m.group(2):
                return self.send_json(200, extras(ad_id))
            p = A.REPORT_DIR / 'ads' / f'{ad_id}.json'
            return self.send_file(p) if p.is_file() else self.error(404, '리포트가 없습니다')
        if path.startswith('/files/'):
            rel = path[len('/files/'):]
            parts = Path(rel).parts
            p = (ROOT / rel).resolve()
            if ('..' in parts or rel.startswith('/') or not LIVE_FILE.search(rel)
                    or not rel.startswith(FILE_ROOTS) or not p.is_file() or ROOT not in p.parents):
                return self.error(404, '파일이 없습니다')
            return self.send_file(p)
        if path.startswith('/api/'):
            return self.error(404, '없는 API입니다')
        # 빌드한 화면 (선택)
        if not DIST.is_dir():
            return self.error(404, 'web/dist가 없습니다. web/에서 npm run build 하거나 npm run dev 화면을 쓰세요.')
        p = (DIST / path.lstrip('/')).resolve()
        if path in ('', '/') or not p.is_file() or DIST not in p.parents:
            p = DIST / 'index.html'
        return self.send_file(p)

    # ---------- POST ----------
    def do_POST(self):
        try:
            u = urlparse(self.path)
            if u.path != '/api/analyze':
                return self.error(404, '없는 API입니다')
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            n = int(self.headers.get('Content-Length') or 0)
            if n <= 0:
                return self.error(400, '파일이 비어 있습니다')
            if n > MAX_BYTES:
                return self.error(413, f'파일이 너무 큽니다 (최대 {MAX_BYTES // 1024 // 1024}MB)')
            name = Path(q.get('name') or 'upload').name
            ctype = (self.headers.get('Content-Type') or '').split(';')[0].strip().lower()
            kind = A.kind_of(name)
            if ctype.startswith('video/') or kind == 'video':
                self.rfile.read(n)
                return self.error(400, A.VIDEO_MSG)
            if kind is None:
                ext = mimetypes.guess_extension(ctype) if ctype.startswith('image/') else None
                if not ext or A.kind_of('x' + ext) != 'image':
                    self.rfile.read(n)
                    return self.error(400, '지원하지 않는 파일 형식입니다. JPG·PNG 이미지를 올려 주세요.')
                name += ext
            media = q.get('media') or None
            if media and media not in MEDIA:
                media = None
            data = self.rfile.read(n)
            with state_lock:
                if busy():
                    return self.send_json(409, {'error': f'다른 분석({state["id"]})이 실행 중입니다. 끝난 뒤 다시 시도해 주세요.',
                                                'busy': state['id']})
                ad_id = A.next_id()
                INCOMING.mkdir(parents=True, exist_ok=True)
                A.JOBS_DIR.mkdir(parents=True, exist_ok=True)
                src = INCOMING / f'{ad_id}{Path(name).suffix.lower()}'
                src.write_bytes(data)
                state['id'] = ad_id
                # 아직 프로세스 전: 작업 파일을 먼저 만들어 ID 중복과 '작업 없음'을 막음
                job_path(ad_id).write_text(json.dumps({
                    'id': ad_id, 'status': 'queued', 'source_name': name, 'current': None, 'error': None,
                    'stages': [{'key': k, 'label': lb, 'status': 'pending'} for k, lb in A.STAGES]},
                    ensure_ascii=False), encoding='utf-8')
                threading.Thread(target=worker, args=(ad_id, src, media, name), daemon=True).start()
            print(f'  분석 시작 {ad_id} · {name} · {n:,} bytes · media {media or "-"}', flush=True)
            return self.send_json(202, {'id': ad_id})
        except Exception as e:
            traceback.print_exc()
            self.error(500, f'{type(e).__name__}: {e}')


def read_job_running(ad_id):
    """프로세스 시작 직전(작업 파일만 만든 상태)도 실행 중으로 봄."""
    p = job_path(ad_id)
    try:
        return json.loads(p.read_text(encoding='utf-8')).get('status') in ('queued', 'running')
    except (OSError, json.JSONDecodeError):
        return False


def main():
    ap = argparse.ArgumentParser(description='실시간 분석 로컬 서버')
    ap.add_argument('--port', type=int, default=8765)
    ap.add_argument('--host', default='127.0.0.1')
    a = ap.parse_args()
    env = A.check_env()
    print(f'clearline 실시간 분석 서버 http://{a.host}:{a.port}')
    print(f"  OCR 환경 {'있음' if env['ocr_python_ok'] else '없음'} ({env['ocr_python']}) · OpenAI 키 {'있음' if env['openai_key'] else '없음'}")
    print(f"  화면: {'http://%s:%d/' % (a.host, a.port) if DIST.is_dir() else 'web/dist 없음 → web/에서 npm run dev'}")
    ThreadingHTTPServer((a.host, a.port), Handler).serve_forever()


if __name__ == '__main__':
    main()
