"""새 이미지 광고 1건 전처리·OCR (OCR 전용 환경 MIX_OCR_PYTHON에서 실행).

preprocessing/image/preprocess.py는 실행할 때마다 원본 폴더 전체를 훑어
data/meta/image_ads.csv · summary.csv · duplicates.csv(커밋 파일)를 다시 씁니다.
업로드 광고는 이 CSV가 필요 없어서(다음 단계는 광고별 JSON만 읽음), 같은 모듈의
Pipeline.process를 광고 하나에 대해서만 부릅니다. 설정·계산식은 preprocessing/image/config.yaml 그대로입니다.

출력 (preprocess.py와 같은 자리, 파일 이름이 U###라 .gitignore로 제외):
  data/processed/image/{json,ocr_raw}/{id}.json, crops/{id}_risk_XX.png, viz/{id}.png (+ normalized/{id}.png)
마지막 줄에 결과를 JSON 한 줄로 출력합니다.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE_DIR = ROOT / 'preprocessing' / 'image'
sys.path.insert(0, str(CODE_DIR))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--id', required=True)
    ap.add_argument('--image', required=True, help='레포 안의 원본 경로')
    ap.add_argument('--media')
    ap.add_argument('--product')
    ap.add_argument('--brand')
    a = ap.parse_args()

    t = time.time()
    import yaml
    from image_prep.normalize import SourceImage
    from image_prep.pipeline import Pipeline
    t_import = time.time() - t

    cfg = yaml.safe_load((CODE_DIR / 'config.yaml').read_text(encoding='utf-8'))
    root = (CODE_DIR / cfg['paths']['repo_root']).resolve()
    path = Path(a.image).resolve()
    src = SourceImage(ad_id=a.id, path=path, sha256=hashlib.sha256(path.read_bytes()).hexdigest(), dhash='')
    meta = {k: v for k, v in {'media': a.media, 'product': a.product, 'brand': a.brand}.items() if v}

    pipe = Pipeline(cfg, root, CODE_DIR, redo_ocr=True)
    t = time.time()
    pipe.engine                      # 모델 로딩 (처음이면 ~/.paddlex에 내려받음)
    t_load = time.time() - t
    r = pipe.process(src, meta)
    out = {'ok': True, 'import_sec': round(t_import, 2), 'model_load_sec': round(t_load, 2),
           'ocr_sec': r['ocr_sec'], 'rest_sec': round(r['total_sec'] - r['ocr_sec'], 2),
           'blocks': r['blocks'], 'counts': r['counts'], 'crops': r['crops']}
    print('RESULT ' + json.dumps(out, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
