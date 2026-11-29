"""05 판정 결과로 '무엇이 부족한지'와 '추천 멘트'를 광고별 파일로 만듭니다 (제안만, 광고에 자동 적용하지 않음).

저장된 rag/outputs/{ad_id}__gpt-6-luna.json을 읽습니다 (05 재판정 없음).
  (가) missing: B1~B12·D1이 위반/확인필요 → remediation/rules/phrases.yaml의 표준 문구 (LLM 호출 없음, 【 】는 그대로)
  (나) rewrite: C1~C4·E1이 위반/확인필요이고 ad_quote가 실제 광고 문구 → gpt-6-luna 1회 호출로 대안 2개
  (다) 재검사: 대안에 최상급·단정 표현이나 예상·목표수익률이 남으면 '불통과', 【 】가 있으면 '근거 필요', 아니면 '통과'
       (LLM 재판정 없음. 【 】 안의 글자, '보장하지 않'·'비보장' 같은 부정 표현, '최초 입금' 같은 '처음'의 뜻은 검사에서 뺌)

  python suggest.py --all --workers 6          # rag/ 폴더에서. 205건 전체
  python suggest.py --ids AD01,V136            # 지정한 광고만
  python suggest.py --report-only              # 저장된 결과로 suggest_report.md만 다시

결과: rag/outputs/suggest/{ad_id}.json, 요약 rag/outputs/suggest_report.md
"""
import argparse
import datetime
import json
import os
import re
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv

RAG_DIR = Path(__file__).resolve().parent
REPO_DIR = RAG_DIR.parent
OUT_DIR = RAG_DIR / 'outputs'
SUG_DIR = OUT_DIR / 'suggest'
PHRASES = yaml.safe_load((REPO_DIR / 'remediation/rules/phrases.yaml').read_text(encoding='utf-8'))
JUDGE_MODEL = 'gpt-6-luna'      # 읽을 05 판정 결과의 모델
MODEL = 'gpt-6-luna'            # 대안 문구 생성 모델
PRICE = (0.10, 0.50)            # 1M 토큰당 달러 (입력, 출력)
ACT = ('위반', '확인필요')
MISSING_IDS = [f'B{i}' for i in range(1, 13)] + ['D1']
REWRITE_IDS = ['C1', 'C2', 'C3', 'C4', 'E1']
load_dotenv(RAG_DIR / '.env')

cards = pd.read_csv(RAG_DIR / 'data/cards.csv', encoding='utf-8-sig').fillna('').set_index('id')


def load_ad(ad_id):
    for kind in ('image', 'video'):
        p = REPO_DIR / 'data/processed' / kind / 'json' / f'{ad_id}.json'
        if p.exists():
            return json.loads(p.read_text(encoding='utf-8'))
    return {}


def ad_text_norm(ad):
    texts = [p.get('text') for p in ad.get('paragraphs', [])] + [c.get('text') for c in ad.get('cards', [])]
    texts += [b.get('text') for b in ad.get('ocr_blocks', [])]
    return re.sub(r'\s+', '', ' '.join(t for t in texts if t))


# ---------- (가) 필수 문구 ----------
def phrase_for(cid, ptype, brand):
    rule = PHRASES['add'].get(cid)
    if rule is None:
        return None
    if 'text' in rule:
        if rule.get('products') and ptype not in rule['products']:
            return None
        text = rule['text']
    else:                                       # 상품유형별 문구 (B6)
        text = rule.get(ptype, rule.get('default'))
    return text.replace('{brand}', brand or '【판매회사명】')


# ---------- (나) 대안 문구 ----------
SYSTEM = '''당신은 한국 금융광고의 카피를 심의 기준에 맞게 고치는 담당자입니다.
문제가 된 광고 문구, 판정 이유, 근거 조항 원문, 고칠 방향을 받아 대안 문구 2개를 제안합니다.

규칙
1. 수익률·순위·출처·기준일·수치 등 확인이 필요한 사실은 지어내지 말고 【 】로 비워 둡니다. 예: 【기준일】, 【출처】, 【수익률】
2. 길이와 말투는 원문과 비슷하게 합니다. 광고 카피로 바로 쓸 수 있는 한 문장(또는 원문과 같은 줄 수)으로 씁니다.
3. 최고·최초·유일·1위·No.1·Only·보장·확정 같은 최상급·단정 표현과 예상·목표 수익률 표현은 쓰지 않습니다. 근거를 붙여야만 쓸 수 있는 표현이면 근거 자리를 【 】로 둡니다.
4. 대안 2개는 서로 다른 방향으로 씁니다 (예: 표현 완화 / 근거 표시).
5. 아래 JSON 형식으로만 답합니다. "채워야 할 값"에는 text 안의 【 】 자리마다 무엇을 채워야 하는지 적습니다(없으면 빈 목록).

{"대안": [{"text": "...", "바꾼 점": "한 문장", "채워야 할 값": ["..."]}, {"text": "...", "바꾼 점": "...", "채워야 할 값": []}]}'''


def card_texts(card_ids, maxlen=600, n=3):
    out = []
    for c in (card_ids or [])[:n]:
        if c in cards.index:
            r = cards.loc[c]
            body = r['본문'] if len(r['본문']) <= maxlen else r['본문'][:maxlen] + '…'
            out.append(f"[{c}] {r['문서명']} {r['조']} {r['조 제목']}\n{body}")
    return out


_usage_lock = threading.Lock()
usage = {'in': 0, 'out': 0, 'calls': 0}


def call_llm(user):
    from openai import OpenAI
    r = OpenAI().chat.completions.create(
        model=MODEL, response_format={'type': 'json_object'},
        messages=[{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': user}])
    with _usage_lock:
        usage['in'] += r.usage.prompt_tokens; usage['out'] += r.usage.completion_tokens; usage['calls'] += 1
    text = re.sub(r'^```(json)?|```$', '', r.choices[0].message.content.strip(), flags=re.M)
    return json.loads(text[text.find('{'):text.rfind('}') + 1]), (r.usage.prompt_tokens, r.usage.completion_tokens)


def rewrite(it, ptype, brand):
    user = json.dumps({
        '상품유형': ptype, '브랜드': brand, '검사 항목': f"{it['check_id']} {it.get('item', '')}",
        '판정': it['verdict'], '문제가 된 광고 문구(원문)': it['ad_quote'], '판정 이유': it.get('reason', ''),
        '고칠 방향': PHRASES['suggest'].get(it['check_id'], ''),
        '근거 조항 원문': card_texts(it.get('card_ids')),
    }, ensure_ascii=False, indent=1)
    out, tok = call_llm(user)
    alts = []
    for a in out.get('대안', [])[:2]:
        text = str(a.get('text', '')).strip()
        fill = a.get('채워야 할 값', [])
        alts.append({'text': text, '바꾼 점': a.get('바꾼 점', ''),
                     '채워야 할 값': fill if isinstance(fill, list) else [fill], '재검사': recheck(text)})
    return alts, tok


# ---------- (다) 재검사 ----------
BAN_RE = re.compile(r'최고|최초|유일|1\s*위|No\.?\s*1|Only|보장|확정|(예상|목표|기대)\s*(수익률|수익|이율)', re.I)
NEG_RE = re.compile(r'보장(하지|되지|하는\s*것은?\s*아니|을\s*하지)\s*않|보장되지|보장하지|비보장|원리금보장형'
                    r'|최초\s*(입금|가입|이체|거래|납입|신청|1회)')   # 부정 표현·상품 이름·'처음'의 뜻은 금지 표현이 아님


def recheck(text):
    plain = re.sub(r'【[^】]*】', '', text)          # 【 】 안은 채울 자리라 검사에서 뺌
    plain = NEG_RE.sub('', plain)                      # '미래 수익을 보장하지 않습니다' 같은 부정 표현은 뺌
    if BAN_RE.search(plain):
        return {'결과': '불통과', '이유': '남은 표현: ' + ', '.join(sorted({m.group(0) for m in BAN_RE.finditer(plain)}))}
    if '【' in text:
        return {'결과': '근거 필요', '이유': '【 】 자리를 채워야 함'}
    return {'결과': '통과', '이유': ''}


# ---------- 광고 1건 ----------
def suggest_ad(ad_id):
    rec = json.loads((OUT_DIR / f'{ad_id}__{JUDGE_MODEL}.json').read_text(encoding='utf-8'))
    ad = load_ad(ad_id)
    ptype, brand = rec.get('product', ''), ad.get('brand')
    norm = ad_text_norm(ad)
    missing, rewrites, skipped, tok = [], [], [], [0, 0]
    for it in rec['items']:
        cid, v = it['check_id'], it['verdict']
        if v not in ACT:
            continue
        if cid in MISSING_IDS:
            text = phrase_for(cid, ptype, brand)
            if text is None:
                skipped.append({'check_id': cid, '이유': f'phrases.yaml에 {ptype}용 문구 없음'})
                continue
            missing.append({'check_id': cid, 'item': it.get('item', ''), 'verdict': v, 'reason': it.get('reason', ''),
                            '추가할 문구': text})
        elif cid in REWRITE_IDS:
            q = str(it.get('ad_quote', '')).strip()
            if not q or any(re.sub(r'\s+', '', p) not in norm for p in q.split(' / ') if p.strip()):
                skipped.append({'check_id': cid, '이유': '광고 문구 인용 없음' if not q else '인용한 문구가 광고에 없음'})
                continue
            alts, t = rewrite(it, ptype, brand)
            tok[0] += t[0]; tok[1] += t[1]
            rewrites.append({'check_id': cid, 'item': it.get('item', ''), 'verdict': v, '원문': q,
                             'reason': it.get('reason', ''), 'card_ids': it.get('card_ids', []), '대안': alts})
    out = {'ad_id': ad_id, 'product': ptype, 'brand': brand, 'media': rec.get('media'), 'judge_model': rec.get('model'),
           'missing': missing, 'rewrite': rewrites, 'skipped': skipped,
           'suggest_model': MODEL if rewrites else None, 'tokens': tok, 'created_at': str(datetime.datetime.now())}
    SUG_DIR.mkdir(parents=True, exist_ok=True)
    (SUG_DIR / f'{ad_id}.json').write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
    return out


# ---------- 요약 ----------
def recheck_saved():
    """저장된 파일의 재검사 결과를 지금 규칙으로 다시 계산 (LLM 호출 없음)."""
    for p in sorted(SUG_DIR.glob('*.json')):
        r = json.loads(p.read_text(encoding='utf-8'))
        for w in r['rewrite']:
            for a in w['대안']:
                a['재검사'] = recheck(a['text'])
        p.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding='utf-8')


def report():
    R = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(SUG_DIR.glob('*.json'))]
    mis = Counter(m['check_id'] for r in R for m in r['missing'])
    rw = Counter(w['check_id'] for r in R for w in r['rewrite'])
    alts = [(r, w, a) for r in R for w in r['rewrite'] for a in w['대안']]
    rc = Counter(a['재검사']['결과'] for _, _, a in alts)
    sk = Counter(s['이유'] for r in R for s in r['skipped'])
    tin, tout = sum(r['tokens'][0] for r in R), sum(r['tokens'][1] for r in R)
    kind = lambda r: '영상' if r['ad_id'].startswith('V') else '이미지'
    n_kind = Counter(kind(r) for r in R)
    L = ['# 추천 멘트 요약 (05 판정 → 부족한 문구 · 대안 문구)', '',
         f'- 생성일: {datetime.date.today()} · 입력: `rag/outputs/{{ad_id}}__{JUDGE_MODEL}.json` (05 재판정 없음) · 결과: `rag/outputs/suggest/{{ad_id}}.json`',
         '- **제안만 합니다. 광고에 자동으로 적용하지 않습니다.** 【 】는 담당자가 채워야 하는 자리입니다.',
         f"- 대상 광고: {len(R)}건 (이미지 {n_kind['이미지']} · 영상 {n_kind['영상']})",
         f"  - 추가할 문구가 있는 광고 {sum(bool(r['missing']) for r in R)}건 · 대안 문구가 있는 광고 {sum(bool(r['rewrite']) for r in R)}건",
         f"- 비용: 대안 생성 {sum(bool(r['rewrite']) for r in R)}건, 토큰 입력 {tin:,} / 출력 {tout:,} · 약 ${(tin * PRICE[0] + tout * PRICE[1]) / 1e6:.3f} ({MODEL}, 정가)",
         '', '## 1. 필수 문구 누락 → 추가할 문구 (LLM 호출 없음)', '',
         f'B1~B12·D1이 위반/확인필요인 항목에 `remediation/rules/phrases.yaml`의 표준 문구를 상품유형에 맞게 붙였습니다. 모두 {sum(mis.values())}개입니다.', '',
         '| 항목 | 건수 | 이미지 | 영상 |', '|---|---|---|---|']
    for c in sorted(mis, key=lambda c: (-mis[c], c)):
        ni = sum(m['check_id'] == c for r in R if kind(r) == '이미지' for m in r['missing'])
        L.append(f'| {c} | {mis[c]} | {ni} | {mis[c] - ni} |')
    L += ['', '## 2. 문제 표현 → 대안 문구 (gpt-6-luna 1회 호출 / 표현)', '',
          f'C1~C4·E1이 위반/확인필요이고 `ad_quote`가 실제 광고 문구인 표현 {sum(rw.values())}개에 대안을 2개씩 만들었습니다(대안 {len(alts)}개).', '',
          '| 항목 | 표현 수 |', '|---|---|'] + [f'| {c} | {n} |' for c, n in rw.most_common()]
    L += ['', '**재검사 결과 (대안 문구, LLM 재판정 없음)**', '',
          '| 결과 | 대안 수 | 뜻 |', '|---|---|---|',
          f"| 통과 | {rc['통과']} | 최상급·단정·예상수익률 표현 없음, 채울 자리 없음 |",
          f"| 근거 필요 | {rc['근거 필요']} | 금지 표현은 없지만 【 】(출처·기준일 등)를 채워야 함 |",
          f"| 불통과 | {rc['불통과']} | 최고·최초·유일·1위·No.1·Only·보장·확정 또는 예상·목표수익률 표현이 남음 |",
          '', '- 재검사는 정규식 검사입니다. 【 】 안의 글자, "보장하지 않습니다"·"원리금비보장형" 같은 부정 표현, "최초 입금" 같은 \'처음\'의 뜻은 검사에서 뺍니다. 문맥은 보지 않으므로 사람이 다시 확인해야 합니다.',
          '- 불통과는 대부분 "【출처】·【기준일】 기준 1위/최초/유일"처럼 근거 자리를 붙인 최상급 표현입니다. phrases.yaml의 C3 방향("○○ 기준 1위(출처, 기준일)")에 맞는 형태라, 근거를 확인할 수 있으면 쓸 수 있습니다. 담당자가 근거를 확인한 뒤 고르거나 다른 대안을 씁니다.',
          '- 제안하지 않은 항목의 "인용한 문구가 광고에 없음"은 05의 `ad_quote`가 광고 문구(공백 제거)와 정확히 맞지 않는 경우입니다. 원문을 확정할 수 없어 대안을 만들지 않았습니다.']
    bad = [(r, w, a) for r, w, a in alts if a['재검사']['결과'] == '불통과']
    if bad:
        L += ['', '불통과 대안', '', '| 광고 | 항목 | 대안 | 남은 표현 |', '|---|---|---|---|']
        L += [f"| {r['ad_id']} | {w['check_id']} | {a['text'].replace('|', '/')} | {a['재검사']['이유']} |" for r, w, a in bad]
    if sk:
        L += ['', '**제안하지 않은 항목**', ''] + [f'- {k}: {v}개' for k, v in sk.most_common()]
    # 예시 5개: 항목이 겹치지 않게, 통과/근거 필요를 우선
    ex, seen = [], Counter()
    for r, w in [(r, w) for r in R for w in r['rewrite']]:
        if seen[w['check_id']] < 2 and len(ex) < 5:
            ex.append((r, w)); seen[w['check_id']] += 1
    L += ['', '## 3. 예시 (원문 → 대안)', '']
    for r, w in ex:
        L += [f"**{r['ad_id']} · {w['check_id']} ({w['verdict']})** — {r['product']} · {r.get('brand') or '-'}", '',
              f"- 원문: {w['원문']}", f"- 판정 이유: {w['reason']}"]
        for i, a in enumerate(w['대안'], 1):
            fill = f" (채울 값: {', '.join(a['채워야 할 값'])})" if a['채워야 할 값'] else ''
            L.append(f"- 대안 {i}: {a['text']} — {a['바꾼 점']}{fill} → **{a['재검사']['결과']}**")
        L.append('')
    L += ['## 4. 파일 형식', '',
          '`rag/outputs/suggest/{ad_id}.json`',
          '- `missing[]`: `check_id`, `item`, `verdict`, `reason`, `추가할 문구`',
          '- `rewrite[]`: `check_id`, `item`, `verdict`, `원문`, `reason`, `card_ids`, `대안[]`(`text`, `바꾼 점`, `채워야 할 값`, `재검사`{`결과`, `이유`})',
          '- `skipped[]`: 위반/확인필요인데 제안하지 않은 항목과 이유 · `tokens`: 대안 생성 토큰', '']
    (OUT_DIR / 'suggest_report.md').write_text('\n'.join(L), encoding='utf-8')
    return L


def main():
    ap = argparse.ArgumentParser(description='05 판정 결과로 추가할 문구·대안 문구를 광고별로 만듭니다.')
    ap.add_argument('--ids', help='쉼표로 구분한 광고 ID')
    ap.add_argument('--all', action='store_true', help=f'rag/outputs의 *__{JUDGE_MODEL}.json 전체')
    ap.add_argument('--skip-existing', action='store_true', help='outputs/suggest/{ad_id}.json이 있으면 건너뜀')
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--report-only', action='store_true')
    args = ap.parse_args()
    if args.report_only:
        recheck_saved()
    else:
        if not os.getenv('OPENAI_API_KEY'):
            sys.exit('OPENAI_API_KEY가 없습니다. rag/.env에 설정하세요.')
        ids = [s.strip() for s in (args.ids or '').split(',') if s.strip()]
        if args.all:
            ids += sorted(p.name.split('__')[0] for p in OUT_DIR.glob(f'*__{JUDGE_MODEL}.json'))
        ids = list(dict.fromkeys(ids))
        if args.skip_existing:
            ids = [i for i in ids if not (SUG_DIR / f'{i}.json').exists()]
        print(f'대상 {len(ids)}건 (동시 {args.workers})', flush=True)
        fails = []
        with ThreadPoolExecutor(args.workers) as ex:
            futs = {ex.submit(suggest_ad, a): a for a in ids}
            for k, f in enumerate(as_completed(futs), 1):
                a = futs[f]
                try:
                    o = f.result()
                    if o['missing'] or o['rewrite']:
                        print(f"[{k:>3}/{len(ids)}] {a:<6} 추가 문구 {len(o['missing'])} · 대안 {len(o['rewrite'])}표현", flush=True)
                except Exception as e:
                    fails.append(a)
                    print(f'[{k:>3}/{len(ids)}] {a:<6} 실패: {type(e).__name__}: {e}', flush=True)
        print(f"LLM 호출 {usage['calls']}회 · 토큰 {usage['in']:,}/{usage['out']:,}")
        if fails:
            print('실패 (다시 돌리려면 --skip-existing): ' + ','.join(fails))
    L = report()
    print('\n'.join(L[:8]))


if __name__ == '__main__':
    main()
