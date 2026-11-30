"""새 이미지 광고 한 장을 전처리·OCR → 05 판정·문구 제안 → 06 수정안 → 리포트까지 실행합니다.

  .venv/bin/python scripts/analyze_new.py <이미지 경로> [--media poster] [--brand 회사] [--product ETF]

- 업로드 광고는 기존과 겹치지 않는 ID(U001, U002 …)를 받습니다. 결과 파일은 모두 .gitignore로 제외됩니다.
- 각 모듈의 기존 명령·함수를 그대로 부르고, 모듈 코드는 고치지 않습니다.
  · 전처리·OCR: preprocessing/image의 Pipeline.process (OCR 환경 MIX_OCR_PYTHON, 기본 ~/.venvs/mix-ocr/bin/python)
  · 05: rag/run_judge.py --ids, rag/suggest.py의 suggest_ad (전체 요약 suggest_report.md는 다시 쓰지 않음)
  · 06: remediation/remediate.py --ids --profiles A4,mobile, export_web.py의 image_view (광고 1건)
  · 리포트: report/build_report.py --ids --out data/live/report (공용 리포트 폴더의 index·summary를 덮지 않음)
- VLM(GPU)은 실행하지 않습니다. 리포트의 AI 이미지 인식 결과는 비어 있습니다.
- 영상은 지원하지 않습니다.
- 단계별 상태·시간은 data/live/jobs/{ID}.json에 기록합니다 (로컬 서버와 화면이 이 파일을 읽음).
"""
import argparse
import datetime
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
OCR_PY = os.environ.get('MIX_OCR_PYTHON') or str(Path.home() / '.venvs/mix-ocr/bin/python')
LIVE = ROOT / 'data' / 'live'
RAW_DIR = LIVE / 'raw'
JOBS_DIR = LIVE / 'jobs'
REPORT_DIR = LIVE / 'report'
LOCK = LIVE / '.lock'
JUDGE_MODEL = 'gpt-6-luna'
PROFILES = 'A4,mobile'
IMAGE_EXT = {'.jpg', '.jpeg', '.png', '.webp', '.bmp', '.tif', '.tiff', '.gif'}
VIDEO_EXT = {'.mp4', '.mov', '.m4v', '.avi', '.mkv', '.webm'}
VIDEO_MSG = '영상 실시간 분석은 지원하지 않습니다. 이미지(JPG·PNG) 광고만 분석할 수 있습니다.'
ID_RE = re.compile(r'^U(\d{3,})$')

STAGES = [
    ('register', '등록'),
    ('ocr', '전처리·OCR'),
    ('judge', '판정·문구 제안'),
    ('remediate', '수정안'),
    ('report', '리포트'),
]
SECRET = re.compile(r'sk-[A-Za-z0-9_\-]{8,}')


def now():
    return datetime.datetime.now().isoformat(timespec='seconds')


class StageError(Exception):
    def __init__(self, msg, tail=''):
        super().__init__(msg)
        self.tail = tail


# ---------- ID ----------
def used_ids():
    """이미 쓰인 U### 번호 (원본·작업·전처리·판정·리포트 어디에든 있으면 사용 중)."""
    dirs = [RAW_DIR, JOBS_DIR, REPORT_DIR / 'ads', ROOT / 'data/processed/image/json', ROOT / 'rag/outputs',
            ROOT / 'data/processed/report/ads', ROOT / 'data/processed/remediation/web/ads']
    ids = set()
    for d in dirs:
        if d.is_dir():
            for p in d.iterdir():
                m = re.match(r'U(\d{3,})(?=[._]|$)', p.name)
                if m:
                    ids.add(int(m.group(1)))
    return ids


def next_id():
    used = used_ids()
    n = 1
    while n in used:
        n += 1
    return f'U{n:03d}'


def kind_of(path):
    ext = Path(path).suffix.lower()
    if ext in VIDEO_EXT:
        return 'video'
    return 'image' if ext in IMAGE_EXT else None


def has_openai_key():
    """05는 OpenAI 키가 필요. 값은 읽기만 하고 절대 출력하지 않음."""
    if os.environ.get('OPENAI_API_KEY', '').strip():
        return True
    env = ROOT / 'rag/.env'
    if not env.is_file():
        return False
    m = re.search(r'^\s*OPENAI_API_KEY\s*=\s*(\S+)', env.read_text(encoding='utf-8'), re.M)
    return bool(m and m.group(1).strip('"\''))


_ocr_ok = {}


def ocr_ready():
    """OCR 환경 파이썬이 있고 paddleocr를 찾을 수 있는지 (경로별로 한 번만 확인)."""
    if OCR_PY not in _ocr_ok:
        ok = Path(OCR_PY).is_file()
        if ok:
            code = 'import importlib.util as u, sys; sys.exit(0 if u.find_spec("paddleocr") and u.find_spec("yaml") else 1)'
            try:
                ok = subprocess.run([OCR_PY, '-c', code], capture_output=True, timeout=30).returncode == 0
            except (OSError, subprocess.TimeoutExpired):
                ok = False
        _ocr_ok[OCR_PY] = ok
    return _ocr_ok[OCR_PY]


def check_env():
    """실행 전 준비 상태 (서버 health에서도 씀). 키 값은 다루지 않고 있는지만."""
    return {'ocr_python': OCR_PY, 'ocr_python_ok': ocr_ready(), 'openai_key': has_openai_key()}


# ---------- 작업 파일 ----------
class Job:
    def __init__(self, ad_id, source_name):
        self.path = JOBS_DIR / f'{ad_id}.json'
        self.d = {'id': ad_id, 'kind': 'image', 'source_name': source_name, 'status': 'running',
                  'created_at': now(), 'started_at': now(), 'ended_at': None, 'elapsed_sec': None,
                  'current': None, 'error': None, 'sha256': None, 'vlm': '실행 안 함 (GPU 필요)',
                  'stages': [{'key': k, 'label': lb, 'status': 'pending', 'started_at': None, 'ended_at': None,
                              'sec': None, 'detail': {}} for k, lb in STAGES]}
        self._t0 = time.time()
        self.save()

    def stage(self, key):
        return next(s for s in self.d['stages'] if s['key'] == key)

    def save(self):
        JOBS_DIR.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix('.tmp')
        tmp.write_text(json.dumps(self.d, ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(self.path)

    def start(self, key):
        s = self.stage(key)
        s.update(status='running', started_at=now())
        s['_t'] = time.time()
        self.d['current'] = key
        self.save()
        print(f'▶ {s["label"]}  ({s["started_at"]})', flush=True)

    def done(self, key, detail):
        s = self.stage(key)
        s.update(status='done', ended_at=now(), sec=round(time.time() - s.pop('_t'), 1), detail=detail)
        self.save()
        print(f'✔ {s["label"]}  {s["sec"]}초  {json.dumps(detail, ensure_ascii=False)}', flush=True)

    def fail(self, key, err):
        s = self.stage(key)
        if '_t' in s:
            s.update(status='failed', ended_at=now(), sec=round(time.time() - s.pop('_t'), 1))
        self.d['error'] = {'stage': key, 'label': s['label'], 'message': str(err),
                           'tail': getattr(err, 'tail', '')}
        self.finish('failed')
        print(f'✖ {s["label"]} 실패: {err}', flush=True)

    def finish(self, status):
        self.d.update(status=status, ended_at=now(), current=None, elapsed_sec=round(time.time() - self._t0, 1))
        self.save()


# ---------- 실행 ----------
def run(cmd, cwd, label, timeout=900):
    """명령 실행. 출력은 들여 써서 보여 주고 마지막 30줄을 남김. 실패하면 StageError."""
    print(f'  $ (cd {Path(cwd).relative_to(ROOT) if Path(cwd) != ROOT else "."}) '
          + ' '.join(str(c) if ' ' not in str(c) else repr(str(c)) for c in cmd), flush=True)
    env = dict(os.environ, PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1')
    try:
        p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, env=env)
    except OSError as e:
        raise StageError(f'{label}: 실행하지 못했습니다 ({e})')
    lines, t0 = [], time.time()
    for line in p.stdout:
        line = SECRET.sub('sk-***', line.rstrip('\n'))
        lines.append(line)
        print('    ' + line, flush=True)
        if time.time() - t0 > timeout:
            p.kill()
            raise StageError(f'{label}: {timeout}초가 넘어 멈췄습니다', '\n'.join(lines[-30:]))
    p.wait()
    if p.returncode != 0:
        raise StageError(f'{label}: 종료 코드 {p.returncode}', '\n'.join(lines[-30:]))
    return lines


def result_line(lines, label):
    for line in reversed(lines):
        if line.startswith('RESULT '):
            return json.loads(line[7:])
    raise StageError(f'{label}: 결과를 읽지 못했습니다', '\n'.join(lines[-30:]))


def stage_ocr(ad_id, raw, meta):
    if not ocr_ready():
        raise StageError(f'OCR 환경이 없거나 paddleocr가 설치돼 있지 않습니다: {OCR_PY} '
                         '(MIX_OCR_PYTHON으로 지정하거나 README의 실시간 분석 준비를 따르세요)')
    cmd = [OCR_PY, ROOT / 'scripts/live/ocr_one.py', '--id', ad_id, '--image', raw]
    for k in ('media', 'product', 'brand'):
        if meta.get(k):
            cmd += [f'--{k}', meta[k]]
    r = result_line(run(cmd, ROOT, '전처리·OCR'), '전처리·OCR')
    ad = json.loads((ROOT / f'data/processed/image/json/{ad_id}.json').read_text(encoding='utf-8'))
    paras = ad.get('paragraphs', [])
    return {'model_load_sec': r['model_load_sec'], 'ocr_sec': r['ocr_sec'], 'rest_sec': r['rest_sec'],
            'blocks': r['blocks'], 'paragraphs': len(paras),
            'risk_paragraphs': sum(p['type'] == 'risk_notice' for p in paras), 'crops': r['crops']}


def stage_judge(ad_id):
    if not has_openai_key():
        raise StageError('OpenAI 키가 없습니다. rag/.env에 OPENAI_API_KEY를 넣어 주세요.')
    t = time.time()
    run([PY, 'run_judge.py', '--ids', ad_id], ROOT / 'rag', '05 판정')
    t_judge = time.time() - t
    rec_p = ROOT / f'rag/outputs/{ad_id}__{JUDGE_MODEL}.json'
    if not rec_p.is_file():
        raise StageError(f'05 판정 결과 파일이 없습니다: {rec_p.relative_to(ROOT)}')
    t = time.time()
    # suggest.py의 main은 끝에 전체 요약(rag/outputs/suggest_report.md, 커밋 파일)을 다시 쓰므로 광고 1건 함수만 부름
    code = ('import json, suggest; o = suggest.suggest_ad(%r); '
            'print("RESULT " + json.dumps({"missing": len(o["missing"]), "rewrite": len(o["rewrite"]), '
            '"tokens": o["tokens"]}))' % ad_id)
    s = result_line(run([PY, '-c', code], ROOT / 'rag', '문구 제안'), '문구 제안')
    rec = json.loads(rec_p.read_text(encoding='utf-8'))
    c = Counter(it['verdict'] for it in rec.get('items', []))
    return {'judge_sec': round(t_judge, 1), 'suggest_sec': round(time.time() - t, 1),
            'product': rec.get('product'), 'verdicts': {k: c.get(k, 0) for k in ('위반', '확인필요', '적합', '해당없음')},
            'add_phrases': s['missing'], 'rewrites': s['rewrite']}


def stage_remediate(ad_id):
    run([PY, 'remediate.py', '--ids', ad_id, '--profiles', PROFILES], ROOT / 'remediation', '06 수정안')
    r = result_line(run([PY, ROOT / 'scripts/live/web_view.py', '--id', ad_id, '--profiles', PROFILES], ROOT,
                        '06 웹 데이터'), '06 웹 데이터')
    return {'decisions': r['profiles'], 'result_image': r['result_image']}


def stage_report(ad_id):
    run([PY, ROOT / 'report/build_report.py', '--ids', ad_id, '--out', REPORT_DIR], ROOT, '리포트')
    p = REPORT_DIR / 'ads' / f'{ad_id}.json'
    if not p.is_file():
        raise StageError('리포트 파일이 만들어지지 않았습니다')
    r = json.loads(p.read_text(encoding='utf-8'))
    return {'status': r['overall']['status_label'], 'actions': len(r.get('actions', [])),
            'action_counts': r['overall'].get('action_counts')}


def analyze(src, ad_id=None, meta=None, source_name=None):
    """한 장 분석. 반환: 작업 dict. 실패해도 작업 파일에 기록하고 반환."""
    meta = meta or {}
    LIVE.mkdir(parents=True, exist_ok=True)
    lock = open(LOCK, 'w')
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit('다른 분석이 실행 중입니다. 끝난 뒤 다시 실행해 주세요.')
    try:
        ad_id = ad_id or next_id()
        if not ID_RE.match(ad_id):
            raise SystemExit(f'업로드 광고 ID는 U001 형식이어야 합니다: {ad_id}')
        src = Path(src)
        job = Job(ad_id, source_name or src.name)
        key = 'register'
        try:
            job.start(key)
            kind = kind_of(src)
            if kind == 'video':
                raise StageError(VIDEO_MSG)
            if kind is None:
                raise StageError(f'지원하지 않는 파일 형식입니다: {src.suffix or "(확장자 없음)"}. JPG·PNG 이미지를 올려 주세요.')
            if not src.is_file():
                raise StageError(f'파일이 없습니다: {src}')
            RAW_DIR.mkdir(parents=True, exist_ok=True)
            raw = RAW_DIR / f'{ad_id}{src.suffix.lower()}'
            if src.resolve() != raw.resolve():
                shutil.copyfile(src, raw)
            sha = hashlib.sha256(raw.read_bytes()).hexdigest()
            job.d['sha256'] = sha
            job.done(key, {'file': str(raw.relative_to(ROOT)), 'bytes': raw.stat().st_size, 'meta': meta})
            for key, fn in (('ocr', lambda: stage_ocr(ad_id, raw, meta)), ('judge', lambda: stage_judge(ad_id)),
                            ('remediate', lambda: stage_remediate(ad_id)), ('report', lambda: stage_report(ad_id))):
                job.start(key)
                job.done(key, fn())
            job.finish('done')
            print(f'완료 {ad_id} · {job.d["elapsed_sec"]}초 · 리포트 {(REPORT_DIR / "ads" / (ad_id + ".json")).relative_to(ROOT)}')
        except StageError as e:
            job.fail(key, e)
        except Exception as e:  # 예상 못 한 오류도 어느 단계인지 남김
            job.fail(key, StageError(f'{type(e).__name__}: {e}'))
        return job.d
    finally:
        fcntl.flock(lock, fcntl.LOCK_UN)
        lock.close()


def main():
    ap = argparse.ArgumentParser(description='새 이미지 광고 한 장 전 단계 실행 (업로드 ID U###)')
    ap.add_argument('image', help='광고 이미지 파일 (JPG·PNG 등)')
    ap.add_argument('--id', help='업로드 ID (기본: 비어 있는 다음 U 번호)')
    ap.add_argument('--media', help='매체 (poster, banner, sns_feed …). 기본 없음')
    ap.add_argument('--product', help='상품 (ETF, 펀드 …). 기본 없음 (05가 추정)')
    ap.add_argument('--brand', help='회사 이름. 기본 없음')
    ap.add_argument('--source-name', help='작업 기록에 남길 원래 파일 이름')
    a = ap.parse_args()
    meta = {k: v for k, v in {'media': a.media, 'product': a.product, 'brand': a.brand}.items() if v}
    d = analyze(a.image, a.id, meta, a.source_name)
    sys.exit(0 if d['status'] == 'done' else 1)


if __name__ == '__main__':
    main()
