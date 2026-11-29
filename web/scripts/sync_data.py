"""리포트 JSON과 이미지·데모 영상을 web/public/ 아래로 복사합니다.

JSON의 "src" 경로(레포 루트 기준 상대 경로)를 그대로 쓸 수 있게 같은 상대 경로로 복사합니다.

  python report/build_report.py --all     # 먼저 리포트 JSON 만들기
  python web/scripts/sync_data.py         # 레포 루트에서 실행

복사하는 것
  - data/processed/report/            → web/public/data/processed/report/
  - JSON 안의 모든 "src" 이미지        → web/public/{src} (없는 파일은 건너뛰고 개수만 셈)
  - 이미지 광고 원본(ad.original_image) → web/public/{original_image}
      수정 후 이미지·썸네일이 아직 없을 때 화면에서 대신 보여 줄 원본입니다.
  - data/processed/remediation/demo/*.mp4 → web/public/data/processed/remediation/demo/
  - brand/*.png                         → web/public/brand/
그리고 web/public/data/assets.json에 실제로 복사된 파일 목록과 데모 영상 ID를 적습니다.
화면은 이 목록에 없는 이미지를 불러오지 않고 바로 대체 화면을 보여 줍니다.
표준 라이브러리만 사용합니다.
"""
import json
import re
import shutil
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PUBLIC = REPO / 'web' / 'public'
REPORT = Path('data/processed/report')
DEMO = Path('data/processed/remediation/demo')
BRAND = Path('brand')


def walk_src(o, out):
    if isinstance(o, dict):
        for k, v in o.items():
            if k == 'src' and isinstance(v, str):
                out.add(v)
            else:
                walk_src(v, out)
    elif isinstance(o, list):
        for x in o:
            walk_src(x, out)


def copy(rel, copied, missing):
    rel = Path(rel)
    if rel.is_absolute() or '..' in rel.parts:
        missing.append(str(rel))
        return
    src, dst = REPO / rel, PUBLIC / rel
    if not src.is_file():
        missing.append(str(rel))
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not dst.exists() or dst.stat().st_size != src.stat().st_size or dst.stat().st_mtime < src.stat().st_mtime:
        shutil.copy2(src, dst)
    copied.append(rel.as_posix())


def main():
    if not (REPO / REPORT / 'index.json').exists():
        sys.exit(f'{REPORT}/index.json이 없습니다. 먼저 python report/build_report.py --all 을 실행하세요.')

    # 1) 리포트 JSON (이전 복사본은 지우고 새로 복사 — 지워진 광고가 남지 않게)
    dst_report = PUBLIC / REPORT
    if dst_report.exists():
        shutil.rmtree(dst_report)
    shutil.copytree(REPO / REPORT, dst_report)
    n_json = len(list(dst_report.rglob('*.json')))

    # 2) 이미지: 모든 "src" + 이미지 광고 원본
    srcs, originals = set(), set()
    for p in sorted((REPO / REPORT).rglob('*.json')):
        d = json.loads(p.read_text(encoding='utf-8'))
        walk_src(d, srcs)
        o = (d.get('ad') or {}).get('original_image') if isinstance(d, dict) else None
        if isinstance(o, str):
            originals.add(o)
    copied, missing = [], []
    for s in sorted(srcs):
        copy(s, copied, missing)
    orig_copied, orig_missing = [], []
    for s in sorted(originals):
        copy(s, orig_copied, orig_missing)

    # 3) 데모 영상 {ID}_원본.mp4 · {ID}_수정안.mp4
    demo_copied, demo_ids = [], {}
    for f in sorted((REPO / DEMO).glob('*.mp4')) if (REPO / DEMO).is_dir() else []:
        copy(DEMO / f.name, demo_copied, [])
        m = re.match(r'(.+)_(원본|수정안)\.mp4$', f.name)
        if m:
            demo_ids.setdefault(m.group(1), {})['before' if m.group(2) == '원본' else 'after'] = (DEMO / f.name).as_posix()
    demos = {k: v for k, v in demo_ids.items() if 'before' in v and 'after' in v}

    # 4) 로고
    brand = []
    for f in sorted((REPO / BRAND).glob('*.png')):
        copy(BRAND / f.name, brand, [])

    manifest = {'files': sorted(set(copied) | set(orig_copied)), 'demos': demos}
    (PUBLIC / 'data').mkdir(parents=True, exist_ok=True)
    (PUBLIC / 'data' / 'assets.json').write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')

    print(f'리포트 JSON {n_json}개 → {dst_report.relative_to(REPO)}')
    print(f'이미지(src) {len(srcs)}개 중 복사 {len(copied)} · 없음 {len(missing)}'
          + (' (data/processed/remediation/web/img/를 받으면 다시 실행하세요)' if missing else ''))
    print(f'이미지 광고 원본 {len(originals)}개 중 복사 {len(orig_copied)} · 없음 {len(orig_missing)}')
    print(f'데모 영상 {len(demo_copied)}개 ({len(demos)}편: {", ".join(sorted(demos))})')
    print(f'로고 {len(brand)}개 · 목록 {(PUBLIC / "data/assets.json").relative_to(REPO)}')


if __name__ == '__main__':
    main()
