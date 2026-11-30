"""판정(05) → 수정안(06) → 리포트 통합 → 웹 동기화 → 웹 빌드를 명령 하나로 이어 실행합니다.

각 모듈의 기존 명령을 그대로 subprocess로 부릅니다(모듈 코드는 고치지 않음).
전처리(PaddleOCR)와 VLM(GPU)은 환경이 달라 포함하지 않습니다. 이미 만들어진 결과를 입력으로 씁니다.

  python scripts/run_pipeline.py                         # 안전 모드: report(--all) · sync · build만
  python scripts/run_pipeline.py --ids AD01,AD45         # 지정한 광고만 judge · remediate를 다시 하고 report · sync · build
  python scripts/run_pipeline.py --ids AD01 --dry-run    # 실행할 명령만 출력
  python scripts/run_pipeline.py --stages report,sync    # 원하는 단계만

단계와 명령 (작업 폴더)
  judge      05 판정 + 문구 제안       rag/         run_judge.py --ids …  →  suggest.py --ids …
  remediate  06 수정안                 remediation/ remediate.py(이미지) · remediate_video.py(영상) ·
                                                    remediate.py --profiles video_screen + remediate_caps.py(기존 영상 캡처)
                                                    → export_web.py(웹 데이터, 수정 완성본 원본 fixed/가 모두 있을 때만)
  report     리포트 통합               레포 루트    report/build_report.py --all
  sync       웹 데이터 동기화          레포 루트    web/scripts/sync_data.py
  build      웹 빌드                   web/         npm run build
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable                      # 이 스크립트를 실행한 파이썬(레포 .venv 권장)을 각 모듈에도 씀
STAGES = ['judge', 'remediate', 'report', 'sync', 'build']
SAFE_STAGES = ['report', 'sync', 'build']
WEB_PROFILES = ['A4', 'mobile']          # export_web.py 기본 판형

IMAGE_JSON = ROOT / 'data/processed/image/json'
VIDEO_JSON = ROOT / 'data/processed/video/json'
CAPS_JSON = ROOT / 'data/processed/video_caps/json'
REM = ROOT / 'data/processed/remediation'


class StageError(Exception):
    pass


def log(msg=''):
    print(msg, flush=True)


def now():
    return datetime.now().strftime('%H:%M:%S')


# ---------- 광고 ID 나누기 ----------
def split_ids(ids):
    """ID를 이미지·영상·기존 영상 캡처로 나눔. 어디에도 없는 ID는 unknown."""
    out = {'image': [], 'video': [], 'caps': [], 'unknown': []}
    for i in ids:
        if (IMAGE_JSON / f'{i}.json').is_file():
            out['image'].append(i)
        elif (VIDEO_JSON / f'{i}.json').is_file():
            out['video'].append(i)
        elif (CAPS_JSON / f'{i}.json').is_file():
            out['caps'].append(i)
        else:
            out['unknown'].append(i)
    return out


# ---------- 사전 점검 ----------
def has_openai_key():
    """05는 OpenAI 키가 필요. 값은 읽기만 하고 절대 출력하지 않음."""
    if os.environ.get('OPENAI_API_KEY', '').strip():
        return True
    env = ROOT / 'rag/.env'
    if not env.is_file():
        return False
    m = re.search(r'^\s*OPENAI_API_KEY\s*=\s*(\S+)', env.read_text(encoding='utf-8'), re.M)
    return bool(m and m.group(1).strip('"\''))


def missing_fixed():
    """export_web.py가 쓰는 수정 완성본 원본(fixed/) 중 없는 파일 수.
    fixed/는 git에 없어서, 없는 환경에서 export_web.py를 돌리면 웹 데이터의 수정 후 이미지가 빠진다."""
    need = missing = 0
    pairs = [(REM / k / 'json', REM / k / 'fixed') for k in WEB_PROFILES]
    pairs.append((REM / 'video_caps/video_screen/json', REM / 'video_screen/fixed'))
    for jdir, fdir in pairs:
        for p in sorted(jdir.glob('*.json')) if jdir.is_dir() else []:
            rec = json.loads(p.read_text(encoding='utf-8'))
            for c in rec.get('candidates', []):
                if c.get('recommended'):
                    need += 1
                    missing += not (fdir / f'{p.stem}.png').is_file()
                if c.get('passed'):
                    need += 1
                    missing += not (fdir / f"{p.stem}_{c['name']}.png").is_file()
    return need, missing


# ---------- 명령 실행 ----------
def run(cmd, cwd, dry, label):
    shown = ' '.join(str(c) for c in cmd)
    rel = os.path.relpath(cwd, ROOT)
    log(f'  $ (cd {rel}) {shown}')
    if dry:
        return []
    tail = []
    p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                         text=True, bufsize=1)
    for line in p.stdout:
        line = line.rstrip('\n')
        print(f'    {line}', flush=True)
        tail.append(line)
        tail = tail[-30:]
    code = p.wait()
    if code != 0:
        raise StageError(f'{label} 명령이 실패했습니다 (종료 코드 {code}). 마지막 출력:\n      ' + '\n      '.join(tail[-12:]))
    return tail


# ---------- 단계 ----------
def stage_judge(ids, dry):
    groups = split_ids(ids)
    targets = groups['image'] + groups['video']
    if groups['caps']:
        log(f"  ※ 기존 영상 캡처는 05 판정 대상이 아니라 건너뜀: {', '.join(groups['caps'])}")
    if not targets:
        log('  05 판정할 광고가 없습니다.')
        return 0
    if not has_openai_key():
        msg = 'OPENAI_API_KEY가 없습니다. rag/.env에 설정한 뒤 다시 실행하세요. (키 값은 출력하지 않습니다)'
        if not dry:
            raise StageError(msg)
        log(f'  ⚠ 실제 실행이면 여기서 멈춥니다: {msg}')
    csv = ','.join(targets)
    run([PY, 'run_judge.py', '--ids', csv], ROOT / 'rag', dry, '05 판정(run_judge.py)')
    run([PY, 'suggest.py', '--ids', csv], ROOT / 'rag', dry, '05 문구 제안(suggest.py)')
    return len(targets)


def stage_remediate(ids, dry):
    groups = split_ids(ids)
    n = 0
    if groups['image']:
        run([PY, 'remediate.py', '--ids', ','.join(groups['image'])], ROOT / 'remediation', dry, '06 이미지(remediate.py)')
        n += len(groups['image'])
    if groups['video']:
        if not shutil.which('ffmpeg'):
            msg = '영상 수정안(remediate_video.py)에는 ffmpeg가 필요합니다. ffmpeg를 설치한 뒤 다시 실행하세요.'
            if not dry:
                raise StageError(msg)
            log(f'  ⚠ 실제 실행이면 여기서 멈춥니다: {msg}')
        run([PY, 'remediate_video.py', '--ids', ','.join(groups['video'])], ROOT / 'remediation', dry, '06 영상(remediate_video.py)')
        n += len(groups['video'])
    if groups['caps']:
        run([PY, 'remediate.py', '--ad-json', 'data/processed/video_caps/json', '--ids', ','.join(groups['caps']),
             '--profiles', 'video_screen', '--out', str(REM / 'video_caps'), '--judge-dir', 'none'],
            ROOT / 'remediation', dry, '06 기존 영상 캡처 화면(remediate.py)')
        run([PY, 'remediate_caps.py'], ROOT / 'remediation', dry, '06 기존 영상 캡처 타임라인(remediate_caps.py)')
        n += len(groups['caps'])
    # 웹 데이터: export_web.py는 전체 광고를 다시 쓰고, 수정 후 이미지는 fixed/ 원본에서 만든다.
    need, missing = missing_fixed()
    if missing:
        log(f'  ⚠ 경고: 수정 완성본 원본(fixed/) {need}개 중 {missing}개가 없어 export_web.py를 건너뜁니다.')
        log('    (fixed/는 git에 없음. 이대로 돌리면 웹 데이터의 수정 후 이미지가 빠집니다.)')
        log('    리포트는 기존 웹 데이터(data/processed/remediation/web)로 만들어지므로, 이번 06 결과는 리포트에 반영되지 않습니다.')
        log('    반영하려면 remediate.py --all로 fixed/를 모두 만든 환경에서 export_web.py를 실행하세요.')
    else:
        run([PY, 'export_web.py'], ROOT / 'remediation', dry, '06 웹 데이터(export_web.py)')
    return n


def stage_report(dry):
    tail = run([PY, 'report/build_report.py', '--all'], ROOT, dry, '리포트 통합(build_report.py)')
    m = next((re.search(r'리포트 (\d+)건', l) for l in tail if '리포트' in l and '건' in l), None)
    return int(m.group(1)) if m else len(list((ROOT / 'data/processed/report/ads').glob('*.json')))


def stage_sync(dry):
    run([PY, 'web/scripts/sync_data.py'], ROOT, dry, '웹 동기화(sync_data.py)')
    return len(list((ROOT / 'web/public/data/processed/report/ads').glob('*.json')))


def stage_build(dry):
    if not shutil.which('npm'):
        raise StageError('npm이 없습니다. Node.js를 설치하세요.')
    if not (ROOT / 'web/node_modules').is_dir() and not dry:
        raise StageError('web/node_modules가 없습니다. cd web && npm install 을 먼저 실행하세요.')
    run(['npm', 'run', 'build'], ROOT / 'web', dry, '웹 빌드(npm run build)')
    return sum(1 for p in (ROOT / 'web/dist').rglob('*') if p.is_file())


UNIT = {'judge': '광고', 'remediate': '광고', 'report': '리포트', 'sync': '리포트 JSON', 'build': 'dist 파일'}


def main():
    ap = argparse.ArgumentParser(description='05 판정 → 06 수정안 → 리포트 → 웹을 이어 실행합니다.')
    ap.add_argument('--ids', help='쉼표로 구분한 광고 ID. 주면 이 광고만 judge·remediate를 다시 실행 (예: AD01,AD45)')
    ap.add_argument('--stages', help='쉼표로 구분한 단계 (judge,remediate,report,sync,build). '
                                     '기본: --ids가 있으면 전부, 없으면 report,sync,build')
    ap.add_argument('--dry-run', action='store_true', help='실행할 명령만 출력')
    args = ap.parse_args()

    ids = [s.strip() for s in (args.ids or '').split(',') if s.strip()]
    stages = [s.strip() for s in args.stages.split(',')] if args.stages else (STAGES if ids else SAFE_STAGES)
    bad = [s for s in stages if s not in STAGES]
    if bad:
        ap.error(f"모르는 단계: {', '.join(bad)} (가능: {', '.join(STAGES)})")
    stages = [s for s in STAGES if s in stages]            # 항상 정해진 순서로
    if {'judge', 'remediate'} & set(stages) and not ids:
        ap.error('judge·remediate 단계는 --ids가 필요합니다 (공용 결과 전체를 다시 쓰지 않도록)')
    if ids:
        unknown = split_ids(ids)['unknown']
        if unknown:
            ap.error(f"전처리 JSON이 없는 ID: {', '.join(unknown)}")

    log(f"clearline 파이프라인 · 단계 {' → '.join(stages)}" + (f" · 광고 {', '.join(ids)}" if ids else ' · 안전 모드(공용 판정·수정안은 다시 쓰지 않음)')
        + (' · dry-run' if args.dry_run else ''))
    log(f'파이썬 {PY}')
    results = []
    t_all = time.time()
    for st in stages:
        t0 = time.time()
        log(f'\n▶ [{st}] 시작 {now()}')
        try:
            if st == 'judge':
                n = stage_judge(ids, args.dry_run)
            elif st == 'remediate':
                n = stage_remediate(ids, args.dry_run)
            elif st == 'report':
                n = stage_report(args.dry_run)
            elif st == 'sync':
                n = stage_sync(args.dry_run)
            else:
                n = stage_build(args.dry_run)
        except StageError as e:
            dt = time.time() - t0
            results.append((st, '실패', dt, None))
            log(f'✖ [{st}] 실패 {now()} ({dt:.1f}초)\n  이유: {e}')
            summary(results, time.time() - t_all, args.dry_run)
            sys.exit(1)
        dt = time.time() - t0
        results.append((st, '성공' if not args.dry_run else '명령 확인', dt, n))
        log(f"✔ [{st}] {'성공' if not args.dry_run else '명령 확인'} {now()} ({dt:.1f}초)" + (f' · {UNIT[st]} {n}' if n is not None and not args.dry_run else ''))
    summary(results, time.time() - t_all, args.dry_run)


def summary(results, total, dry):
    log('\n== 요약')
    for st, status, dt, n in results:
        cnt = f' · {UNIT[st]} {n}' if n is not None and not dry else ''
        log(f'  {st:<10} {status:<6} {dt:6.1f}초{cnt}')
    log(f'  합계 {total:.1f}초')


if __name__ == '__main__':
    main()
