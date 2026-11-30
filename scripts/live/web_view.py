"""06 웹 데이터 1건: remediation/export_web.py의 image_view를 광고 하나에 대해 부릅니다.

export_web.py 전체 실행은 285건 전체를 다시 쓰고, git에 없는 fixed/ 원본이 없으면 수정 후 이미지가 빠지므로 쓰지 않습니다.
출력: data/processed/remediation/web/ads/{id}.json, web/img/{id}/ (U###라 .gitignore로 제외)
"""
import argparse
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
REM_DIR = ROOT / 'remediation'
sys.path.insert(0, str(REM_DIR))
from export_web import image_view  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--id', required=True)
    ap.add_argument('--profiles', default='A4,mobile')
    a = ap.parse_args()
    cfg = yaml.safe_load((REM_DIR / 'config.yaml').read_text(encoding='utf-8'))
    root = (REM_DIR / cfg['paths']['repo_root']).resolve()
    rem = root / cfg['paths']['out']
    out = rem / 'web'
    ad = json.loads((root / cfg['paths']['ad_json'] / f'{a.id}.json').read_text(encoding='utf-8'))
    recs = {}
    for k in a.profiles.split(','):
        p = rem / k / 'json' / f'{a.id}.json'
        if p.exists():
            recs[k] = json.loads(p.read_text(encoding='utf-8'))
    if not recs:
        sys.exit(f'06 결과가 없습니다: {a.id} ({a.profiles})')
    v = image_view(ad, recs, root, out, cfg['profiles'])
    (out / 'ads').mkdir(parents=True, exist_ok=True)
    (out / 'ads' / f'{a.id}.json').write_text(json.dumps(v, ensure_ascii=False, indent=1), encoding='utf-8')
    res = {k: bool(p.get('result')) for k, p in v['profiles'].items()}
    print('RESULT ' + json.dumps({'ok': True, 'profiles': {k: p['decision'] for k, p in v['profiles'].items()},
                                  'result_image': res}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
