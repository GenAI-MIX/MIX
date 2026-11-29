"""리포트 JSON과 이미지·데모 영상을 web/public/ 아래로 복사합니다.

JSON의 "src" 경로(레포 루트 기준 상대 경로)를 그대로 쓸 수 있게 같은 상대 경로로 복사합니다.

  python report/build_report.py --all     # 먼저 리포트 JSON 만들기
  python web/scripts/sync_data.py         # 레포 루트에서 실행

복사하는 것
  - data/processed/report/            → web/public/data/processed/report/
  - JSON 안의 모든 "src" 이미지        → web/public/{src} (없는 파일은 건너뛰고 개수만 셈)
  - 이미지 광고 원본(ad.original_image, data/raw) → web/public/{original_image}
      06 web/img 원본(original.jpg)이 없는 광고만 복사합니다. 화면에서 대신 보여 줄 원본입니다.
  - data/processed/remediation/demo/*.mp4 → web/public/data/processed/remediation/demo/
  - brand/*.png                         → web/public/brand/
  - 썸네일이 없는 광고(일반 영상)의 대체 썸네일 → web/public/data/thumbs.json
      thumb → 상세 JSON display_fix.keyframes[0].before → data/processed/video/frames/{id}_s00.png
      (프레임 PNG는 긴 변 640px JPEG로 줄여 web/public/data/thumbs/{id}.jpg로 저장) → 없으면 자리표시
  - 06 고지 줄 위치(data/processed/remediation/web/ads/{id}.json의 notices[].box, size) → web/public/data/notices.json
      리포트 JSON에는 좌표가 없어서, 상세 화면이 원본 이미지 위에 고지 줄 위치를 표시할 때만 씁니다 (읽기만 함).
  - 원본 파일 지문(SHA-256) → web/public/data/hashes.json ({sha256: ad_id})
      점검 시작 화면이 올린 파일을 브라우저에서 같은 방식으로 계산해, 미리 분석한 광고인지 찾는 데 씁니다.
      이미지 광고 원본(data/raw/images), 데모 영상 원본(remediation/demo/{ID}_원본.mp4),
      영상 광고 원본(data/raw/videos, data/meta/video_ads.csv의 source_file), 기존 영상 캡처(data/raw/video_caps/{ID}.*)
  - 문제 위치 상자(06 export의 profiles[].problems[].boxes와 notices[].box) → web/public/data/markers.json
      {id: {size, notice: [box], profiles: {판형: {check_id: [box]}}}} (06 원본 좌표계). 상세 화면의 ①②③ 번호 상자에 씁니다.
  - 점검 시작 화면의 샘플 광고(SAMPLES) 원본 파일 → web/public/data/samples/, 목록 → web/public/data/samples.json
      원본을 그대로 복사하므로 내려받아 다시 올리면 지문이 같아 결과로 이동합니다.
그리고 web/public/data/assets.json에 실제로 복사된 파일 목록과 데모 영상 ID를 적습니다.
목록에 없는 예전 복사본(예: 이제 필요 없는 data/raw 원본)은 web/public/data/ 아래에서 지웁니다.
화면은 이 목록에 없는 이미지를 불러오지 않고 바로 대체 화면을 보여 줍니다.
표준 라이브러리만으로 동작합니다. 프레임 축소는 Pillow가 있으면 Pillow, 없으면 macOS sips를 쓰고,
둘 다 없으면 PNG를 그대로 복사합니다.
"""
import csv
import hashlib
import json
import re
import unicodedata
import shutil
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PUBLIC = REPO / 'web' / 'public'
REPORT = Path('data/processed/report')
DEMO = Path('data/processed/remediation/demo')
BRAND = Path('brand')
RAW_VIDEOS = Path('data/raw/videos')
RAW_CAPS = Path('data/raw/video_caps')
VIDEO_META = Path('data/meta/video_ads.csv')
SAMPLES_DIR = Path('data/samples')    # web/public/ 아래
# 점검 시작 화면의 샘플 광고: (ID, 보여 줄 이름, 고른 이유). 조건은 아래 check_sample에서 데이터로 다시 확인
SAMPLES = [
    ('AD01', '수정 완성본', 'A4 인쇄 기준 위험고지를 고친 완성본이 있는 이미지'),
    ('AD45', '위반 있음', "필수 문구(원금손실 가능) 위반이 있는 이미지"),
    ('P001', '디자이너 검토', '자동으로 고칠 자리가 없어 디자이너 검토가 필요한 이미지'),
    ('AD04', '판형별 결과 다름', 'A4 인쇄는 수정안, 모바일 피드는 디자이너 검토로 판형마다 결과가 다른 이미지'),
    ('V102', '데모 영상', '위험고지 글자를 키운 수정 영상이 있는 영상 광고'),
    ('V110', '데모 영상', '위험고지 명암비·크기를 고친 수정 영상이 있는 영상 광고'),
    ('VC042', '기존 영상 캡처', '고지 화면과 노출 시간을 함께 고치는 기존 영상 캡처'),
]
HASH_CACHE = REPO / 'web' / 'node_modules' / '.cache' / 'clearline-hashes.json'   # 다시 계산하지 않게 (경로·크기·수정 시각)
EXPORT_ADS = Path('data/processed/remediation/web/ads')   # 06 export_web 결과 (고지 줄 좌표)
FRAMES = Path('data/processed/video/frames')
THUMBS = Path('data/thumbs')          # web/public/ 아래 (레포에는 없는 경로)
THUMB_MAX = 640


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


def shrink(src, dst):
    """src 이미지를 긴 변 THUMB_MAX px JPEG로 줄여 dst에 저장. 저장한 경로(상대)를 돌려줌."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and dst.stat().st_mtime >= src.stat().st_mtime:
        return dst
    try:
        from PIL import Image
        with Image.open(src) as im:
            im = im.convert('RGB')
            im.thumbnail((THUMB_MAX, THUMB_MAX))
            im.save(dst, 'JPEG', quality=82, optimize=True)
        return dst
    except ImportError:
        pass
    if shutil.which('sips'):
        r = subprocess.run(['sips', '-Z', str(THUMB_MAX), '-s', 'format', 'jpeg', str(src), '--out', str(dst)],
                           capture_output=True)
        if r.returncode == 0:
            return dst
    png = dst.with_suffix('.png')               # 줄일 도구가 없으면 원본 PNG 그대로
    shutil.copy2(src, png)
    return png


def make_thumbs(copied):
    """썸네일이 없는 광고의 대체 썸네일을 정해 {id: {src, by}}로 돌려줌."""
    have = set(copied)
    index = json.loads((REPO / REPORT / 'index.json').read_text(encoding='utf-8'))
    out = {}
    for a in index.get('ads', []):
        t = a.get('thumb') or {}
        if t.get('src') in have:
            continue
        ad_id = a['id']
        p = REPO / REPORT / (a.get('file') or f'ads/{ad_id}.json')
        d = json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}
        kf = ((d.get('display_fix') or {}).get('keyframes') or [{}])[0] or {}
        before = (kf.get('before') or {}).get('src')
        frame = REPO / FRAMES / f'{ad_id}_s00.png'
        if before in have:
            out[ad_id] = {'src': before, 'by': 'keyframe'}
        elif frame.is_file():
            dst = shrink(frame, PUBLIC / THUMBS / f'{ad_id}.jpg')
            out[ad_id] = {'src': dst.relative_to(PUBLIC).as_posix(), 'by': 'frame'}
        else:
            out[ad_id] = {'src': None, 'by': 'none'}
    return out


def make_notices():
    """광고별 고지 줄 위치 {id: {size: [w, h], boxes: [[x0, y0, x1, y1], ...]}} (06 원본 좌표계)."""
    out = {}
    index = json.loads((REPO / REPORT / 'index.json').read_text(encoding='utf-8'))
    for a in index.get('ads', []):
        p = REPO / EXPORT_ADS / f"{a['id']}.json"
        if not p.is_file():
            continue
        d = json.loads(p.read_text(encoding='utf-8'))
        size = d.get('size')
        boxes = [n['box'] for n in d.get('notices') or [] if isinstance(n.get('box'), list) and len(n['box']) == 4]
        if size and boxes:
            out[a['id']] = {'size': size, 'boxes': boxes}
    return out


def sha256_file(path, cache):
    st = path.stat()
    key = f'{path}|{st.st_size}|{int(st.st_mtime)}'
    if key not in cache:
        h = hashlib.sha256()
        with open(path, 'rb') as f:
            for chunk in iter(lambda: f.read(1 << 20), b''):
                h.update(chunk)
        cache[key] = h.hexdigest()
    return cache[key]


def nfc(s):
    return unicodedata.normalize('NFC', s)


def make_hashes():
    """원본 파일 지문 {sha256: ad_id}와 종류별 개수·못 찾은 수."""
    try:
        cache = json.loads(HASH_CACHE.read_text(encoding='utf-8'))
    except (FileNotFoundError, json.JSONDecodeError):
        cache = {}
    index = json.loads((REPO / REPORT / 'index.json').read_text(encoding='utf-8'))
    ids = {a['id']: a['kind'] for a in index.get('ads', [])}
    out, stats = {}, {}
    def add(kind, ad_id, path):
        s = stats.setdefault(kind, {'found': 0, 'missing': 0, 'missing_ids': []})
        if path is not None and path.is_file():
            out[sha256_file(path, cache)] = ad_id
            s['found'] += 1
        else:
            s['missing'] += 1
            s['missing_ids'].append(ad_id)
    # 이미지 광고: 리포트의 원본 경로
    for ad_id, kind in ids.items():
        if kind != 'image':
            continue
        d = json.loads((REPO / REPORT / 'ads' / f'{ad_id}.json').read_text(encoding='utf-8'))
        o = (d.get('ad') or {}).get('original_image')
        add('image', ad_id, REPO / o if o else None)
    # 데모 영상 원본
    for f in sorted((REPO / DEMO).glob('*_원본.mp4')) if (REPO / DEMO).is_dir() else []:
        add('demo', f.name.split('_')[0], f)
    # 영상 광고: video_ads.csv의 source_file (macOS 한글 파일 이름은 NFD라 NFC로 맞춰 찾음)
    raw = {nfc(p.name): p for p in (REPO / RAW_VIDEOS).rglob('*.mp4')}
    mismatch = []
    if (REPO / VIDEO_META).is_file():
        for r in csv.DictReader(open(REPO / VIDEO_META, encoding='utf-8-sig')):
            if r['ad_id'] not in ids:
                continue
            p = raw.get(nfc(r['source_file']))
            add('video', r['ad_id'], p)
            if p is not None and r.get('sha256') and sha256_file(p, cache) != r['sha256']:
                mismatch.append(r['ad_id'])
    stats.setdefault('video', {'found': 0, 'missing': 0, 'missing_ids': []})['csv_sha256_mismatch'] = mismatch
    # 기존 영상 캡처
    for ad_id, kind in ids.items():
        if kind == 'video_capture':
            hits = sorted((REPO / RAW_CAPS).glob(f'{ad_id}.*'))
            add('video_capture', ad_id, hits[0] if hits else None)
    HASH_CACHE.parent.mkdir(parents=True, exist_ok=True)
    HASH_CACHE.write_text(json.dumps(cache), encoding='utf-8')
    return out, stats


def make_markers():
    """광고별 문제 위치 상자. 판형별 check_id → 상자 목록, 고지 줄 상자(notice)."""
    out = {}
    index = json.loads((REPO / REPORT / 'index.json').read_text(encoding='utf-8'))
    for a in index.get('ads', []):
        p = REPO / EXPORT_ADS / f"{a['id']}.json"
        if not p.is_file():
            continue
        d = json.loads(p.read_text(encoding='utf-8'))
        size = d.get('size')
        if not size:
            continue
        ok = lambda b: isinstance(b, list) and len(b) == 4
        notice = [n['box'] for n in d.get('notices') or [] if ok(n.get('box'))]
        profiles = {}
        for key, prof in (d.get('profiles') or {}).items():
            by = {}
            for pr in prof.get('problems') or []:
                boxes = [b for b in pr.get('boxes') or [] if ok(b)]
                if pr.get('check') and boxes:
                    by.setdefault(pr['check'], []).extend(boxes)
            if by:
                profiles[key] = by
        if notice or profiles:
            out[a['id']] = {'size': size, 'notice': notice, 'profiles': profiles}
    return out


def check_sample(ad_id, d):
    """샘플이 고른 이유에 맞는지 데이터로 확인 (맞지 않으면 경고만)."""
    df = d.get('display_fix') or {}
    prof = df.get('profiles') or {}
    decisions = [m.get('decision') for m in df.get('matrix') or []]
    rules = {
        'AD01': lambda: (prof.get(df.get('profile')) or {}).get('has_result'),
        'AD45': lambda: (d.get('checks') or {}).get('counts', {}).get('위반', 0) > 0,
        'P001': lambda: prof and all(p.get('decision') == '디자이너 검토' for p in prof.values()),
        'AD04': lambda: len(set(decisions)) > 1,
        'V102': lambda: d.get('kind') == 'video', 'V110': lambda: d.get('kind') == 'video',
        'VC042': lambda: d.get('kind') == 'video_capture',
    }
    return bool(rules.get(ad_id, lambda: True)())


def make_samples(demos):
    """샘플 원본 파일을 복사하고 [{id, label, reason, file, filename, ok}] 목록을 만듦."""
    out, files = [], []
    raw = {nfc(p.name): p for p in (REPO / RAW_VIDEOS).rglob('*.mp4')}
    meta = {r['ad_id']: r for r in csv.DictReader(open(REPO / VIDEO_META, encoding='utf-8-sig'))} if (REPO / VIDEO_META).is_file() else {}
    for ad_id, label, reason in SAMPLES:
        p = REPO / REPORT / 'ads' / f'{ad_id}.json'
        if not p.is_file():
            print(f'  ※ 샘플 {ad_id}: 리포트 없음 — 건너뜀')
            continue
        d = json.loads(p.read_text(encoding='utf-8'))
        kind = d.get('kind')
        if kind == 'image':
            src = REPO / d['ad']['original_image']
        elif kind == 'video':
            src = REPO / DEMO / f'{ad_id}_원본.mp4' if ad_id in demos else raw.get(nfc(meta.get(ad_id, {}).get('source_file', '')))
        else:
            hits = sorted((REPO / RAW_CAPS).glob(f'{ad_id}.*'))
            src = hits[0] if hits else None
        item = {'id': ad_id, 'label': label, 'reason': reason, 'file': None, 'filename': None, 'ok': check_sample(ad_id, d)}
        if src is not None and src.is_file():
            dst = PUBLIC / SAMPLES_DIR / f'{ad_id}{src.suffix.lower()}'
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists() or dst.stat().st_size != src.stat().st_size:
                shutil.copy2(src, dst)
            item['file'] = dst.relative_to(PUBLIC).as_posix()
            item['filename'] = f'clearline_sample_{ad_id}{src.suffix.lower()}'
            files.append(item['file'])
        if not item['ok']:
            print(f'  ※ 샘플 {ad_id}: 고른 이유({label})와 데이터가 맞지 않습니다')
        out.append(item)
    return out, files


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
    srcs, originals = set(), {}
    for p in sorted((REPO / REPORT).rglob('*.json')):
        d = json.loads(p.read_text(encoding='utf-8'))
        walk_src(d, srcs)
        if not isinstance(d, dict):
            continue
        o = (d.get('ad') or {}).get('original_image')
        if isinstance(o, str):   # 이 광고의 06 원본 이미지 경로 (thumb · display_fix.original_image)
            web_orig = {(d.get('ad') or {}).get('thumb', {}) and d['ad']['thumb'].get('src'),
                        ((d.get('display_fix') or {}).get('original_image') or {}).get('src')} - {None}
            originals[o] = web_orig
    copied, missing = [], []
    for s in sorted(srcs):
        copy(s, copied, missing)
    have = set(copied)
    orig_copied, orig_missing, orig_skipped = [], [], 0
    for s, web_orig in sorted(originals.items()):
        if web_orig & have:          # 06 원본(긴 변 1600px)이 있으면 data/raw 원본은 복사하지 않음
            orig_skipped += 1
            continue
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

    # 5) 대체 썸네일
    thumbs = make_thumbs(copied)
    thumb_files = [v['src'] for v in thumbs.values() if v['by'] == 'frame']
    (PUBLIC / 'data').mkdir(parents=True, exist_ok=True)
    (PUBLIC / 'data' / 'thumbs.json').write_text(json.dumps(thumbs, ensure_ascii=False, indent=0), encoding='utf-8')
    samples, sample_files = make_samples(demos)
    (PUBLIC / 'data' / 'samples.json').write_text(json.dumps(samples, ensure_ascii=False, indent=1), encoding='utf-8')
    hashes, hash_stats = make_hashes()
    (PUBLIC / 'data' / 'hashes.json').write_text(json.dumps(hashes, separators=(',', ':')), encoding='utf-8')
    markers = make_markers()
    (PUBLIC / 'data' / 'markers.json').write_text(json.dumps(markers, separators=(',', ':')), encoding='utf-8')
    notices = make_notices()
    (PUBLIC / 'data' / 'notices.json').write_text(json.dumps(notices, separators=(',', ':')), encoding='utf-8')

    manifest = {'files': sorted(set(copied) | set(orig_copied) | set(thumb_files)), 'demos': demos}

    # 6) 예전 복사본 정리: web/public/data/ 아래에서 목록·데모·리포트·목록 파일이 아닌 것은 지움
    keep = set(manifest['files']) | set(demo_copied) | set(sample_files)
    removed = 0
    for f in sorted((PUBLIC / 'data').rglob('*')):
        rel = f.relative_to(PUBLIC).as_posix()
        if f.is_file() and rel not in keep and not rel.startswith(REPORT.as_posix() + '/') \
                and rel not in ('data/assets.json', 'data/thumbs.json', 'data/notices.json', 'data/hashes.json', 'data/samples.json', 'data/markers.json'):
            f.unlink()
            removed += 1
    for dpath in sorted((PUBLIC / 'data').rglob('*'), key=lambda x: -len(x.parts)):
        if dpath.is_dir() and not any(dpath.iterdir()):
            dpath.rmdir()
    (PUBLIC / 'data' / 'assets.json').write_text(json.dumps(manifest, ensure_ascii=False), encoding='utf-8')

    print(f'리포트 JSON {n_json}개 → {dst_report.relative_to(REPO)}')
    print(f'이미지(src) {len(srcs)}개 중 복사 {len(copied)} · 없음 {len(missing)}'
          + (' (data/processed/remediation/web/img/를 받으면 다시 실행하세요)' if missing else ''))
    print(f'이미지 광고 원본(data/raw) {len(originals)}개 중 복사 {len(orig_copied)} · 06 원본이 있어 건너뜀 {orig_skipped}'
          f' · 없음 {len(orig_missing)} · 예전 복사본 정리 {removed}개')
    print(f'데모 영상 {len(demo_copied)}개 ({len(demos)}편: {", ".join(sorted(demos))})')
    print(f'로고 {len(brand)}개 · 목록 {(PUBLIC / "data/assets.json").relative_to(REPO)}')
    by = {}
    for v in thumbs.values():
        by[v['by']] = by.get(v['by'], 0) + 1
    print(f'대체 썸네일 {len(thumbs)}건 ' + ' · '.join(f'{k} {n}' for k, n in sorted(by.items()))
          + ' (keyframe: 06 장면 · frame: 첫 프레임 640px · none: 자리표시) → web/public/data/thumbs.json')
    print(f"샘플 광고 {len(samples)}개 (원본 파일 {len(sample_files)}개): " + ', '.join(f"{x['id']}({x['label']}{'' if x['ok'] else ' · 조건 불일치'})" for x in samples))
    print(f'원본 파일 지문 {len(hashes)}개 → web/public/data/hashes.json')
    for k, v in hash_stats.items():
        extra = f" · CSV sha256과 다름 {len(v['csv_sha256_mismatch'])}" if 'csv_sha256_mismatch' in v else ''
        print(f"  {k}: 찾음 {v['found']} · 원본 없음 {v['missing']}" + (f" ({', '.join(v['missing_ids'][:8])})" if v['missing'] else '') + extra)
    print(f"문제 위치 상자 {len(markers)}건 (판형별 항목 상자 {sum(len(p) for m in markers.values() for p in m['profiles'].values())}개 · 고지 줄 상자가 있는 광고 {sum(bool(m['notice']) for m in markers.values())}건) → web/public/data/markers.json")
    print(f'고지 줄 위치 {len(notices)}건 (줄 {sum(len(v["boxes"]) for v in notices.values())}개) → web/public/data/notices.json')


if __name__ == '__main__':
    main()
