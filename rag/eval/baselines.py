"""판단 단계 기준 시스템(Baseline) 비교.

같은 평가셋(labels.csv 80건)을 두 기준 시스템으로 판정하고, 지금 시스템(3회 반복, 판정 뒤 보정 규칙 적용 후)과 비교합니다.

  A  LLM 단독  : RAG 카드·코드 판정·키워드 선검사·위반 재확인·보정 규칙 없이, 검사 항목 목록(30개)과 광고 정보만 주고
                 LLM 1회 호출로 30개 항목을 전부 판정
  B  RAG 제외  : 지금 시스템(judge_ad)에서 규정 카드만 뺌 (judge_ad(use_cards=False)). 나머지 단계는 같음

  python eval/baselines.py --judge A,B          # rag/ 폴더에서 실행. 판정(결과가 있으면 재사용) + 보고서
  python eval/baselines.py --report-only        # 있는 결과로 보고서만

결과: eval/runs/{model}/baseline_A/, baseline_B/ ({variant_id}__{model}.json · .csv, results.csv)
보고서: eval/baseline_comparison.md
"""
import argparse
import datetime
import json
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

EVAL_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL_DIR))
import evaluate as E   # noqa: E402  (rag/를 sys.path에 넣고 PRICES, post_rules를 불러옴)

COND_NAME = {'S': '지금 시스템', 'A': 'Baseline A: LLM 단독', 'B': 'Baseline B: RAG 제외'}

SYSTEM_A = '''당신은 한국 금융광고 사전 심의를 돕는 검토자입니다.
광고 정보와 검사 항목 목록을 받아 모든 검사 항목을 판정합니다.

규칙
1. 판정은 "위반", "확인필요", "적합", "해당없음" 중 하나입니다.
   - 위반: 법 기준이 명확하고 광고가 그것을 어긴 경우
   - 확인필요: 법에 수치가 없어 우리 서비스 기준으로 걸렸거나, 생략이 허용될 수 있거나, 문구가 OCR로 일부만 읽혀 판단이 불확실한 경우
   - 적합: 기준을 충족한 경우
   - 해당없음: 이 광고에 적용되지 않는 항목 (예: 운용실적 표시가 없는데 운용실적 요건 항목)
2. 검사 항목의 "적용 상품"과 "적용 매체"가 이 광고의 상품유형·매체와 맞지 않으면 "해당없음"입니다.
   "적용 상품"의 "전체"는 모든 상품, "!대출성"은 대출성을 뺀 모든 상품입니다. "적용 매체"의 all은 모든 매체입니다.
3. 수치 기준(명암비, 글자 크기, 노출 시간, 초당 글자 수 등)은 광고 정보의 "측정값"을 "우리 서비스 기준"과 비교해 판정합니다.
4. 근거 법령 조항을 card_ids에 "법령명 제N조" 형식으로 적고, quote에는 그 조항의 문장을 알고 있는 그대로 옮깁니다(40~150자). 모르면 빈 문자열("")로 두고, 없는 문장을 만들지 마세요.
5. 광고 문구는 OCR 결과라 띄어쓰기·오타가 있을 수 있습니다. 뜻이 같으면 포함된 것으로 봅니다.
6. reason에는 광고의 어떤 문구(또는 측정값) 때문에 그렇게 판정했는지 1~3문장으로 씁니다.
7. 같은 뜻의 표현이면 포함된 것으로 봅니다. 예: "(간이)투자설명서·집합투자규약 필독"은 설명서를 읽어볼 것을 권유한 것입니다.
8. "위반"은 (가) 법 기준이 명확하고 (나) 광고 문구로 어긴 것이 확실할 때만 씁니다.
   표현의 강도가 애매하거나(예: "독보적", "대표") 화면 속 예시 이미지의 숫자처럼 해석이 갈리면 "확인필요"입니다.
9. ad_quote에는 판정의 근거가 된 광고 문구를 광고 정보에서 그대로 옮깁니다. 필요한 문구가 없어서 내린 판정이면 빈 문자열("")로 둡니다.
10. 아래 JSON 형식으로만 답합니다. items에는 검사 항목을 하나도 빠짐없이 넣습니다.

{"items": [{"check_id": "...", "verdict": "...", "card_ids": ["..."], "quote": "...", "ad_quote": "...", "reason": "..."}],
 "summary": "판단 요약 1~2문장"}'''


def judge_llm_only(J, ad_id, model, out_dir):
    """Baseline A: 검사 항목 30개 + 광고 정보만으로 LLM 1회 판정."""
    ad = J.load_ad(ad_id)
    pinfo = J.infer_product_detail(ad)
    ptype = pinfo['product']
    info = J.summarize_ad(ad, ptype)
    ad_norm = J.ad_text_norm(ad, info)
    items = [{'check_id': r['check_id'], '검사 항목': r['item'], '적용 상품': r['products'], '적용 매체': r['media'],
              '법 기준': r['law'], '우리 서비스 기준': r['our_rule'], '가능한 판정': r['verdicts']}
             for _, r in J.checks.iterrows()]
    prompt = ('# 광고 정보\n' + json.dumps(info, ensure_ascii=False, indent=1) +
              '\n\n# 검사 항목\n' + json.dumps(items, ensure_ascii=False, indent=1) +
              '\n\n위 검사 항목 전부에 대해 JSON으로 답하세요.')
    out, u = J.call_llm('openai', SYSTEM_A, prompt, model)
    got = {it.get('check_id'): it for it in out.get('items', [])}
    results = []
    for _, r in J.checks.iterrows():
        cid = r['check_id']
        it = got.get(cid) or {'check_id': cid, 'verdict': '확인필요', 'card_ids': [], 'quote': '', 'ad_quote': '',
                              'reason': 'LLM 답변에 이 항목이 없음', 'missing': True}
        if not isinstance(it.get('card_ids'), list):
            it['card_ids'] = [it['card_ids']] if it.get('card_ids') else []
        it = J.validate(it, [], {}, ad_norm)
        it.update(item=r['item'], source='llm', measure='', recheck='')
        results.append(it)
    record = {'ad_id': ad_id, 'condition': 'A', 'product': ptype, 'product_by': pinfo['by'], 'media': J.media_of(ad),
              'model': u['model'], 'tokens': (u['input_tokens'], u['output_tokens']), 'llm_calls': 1,
              'summaries': {'all': out.get('summary', '')}, 'items': results, 'judged_at': str(datetime.datetime.now())}
    name = J.output_name(ad_id, record['model'])
    (out_dir / name).write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding='utf-8')
    pd.DataFrame(results).reindex(columns=J.RESULT_COLUMNS[:11]).fillna('').to_csv(
        out_dir / name.replace('.json', '.csv'), index=False, encoding='utf-8-sig')
    return record


def run_judging(conds, model, workers, labels, dirs):
    print('판정 모듈 불러오는 중…', flush=True)
    import judge as J
    J.set_ad_dir(EVAL_DIR / 'variants')
    jobs = [(c, r['variant_id']) for c in conds for r in labels if E.load_rec(dirs[c], r['variant_id'], model) is None]
    if not jobs:
        print('판정할 변형이 없습니다 (모두 결과 있음).')
        return
    def one(c, vid):
        if c == 'A':
            return judge_llm_only(J, vid, model, dirs['A'])
        return J.judge_ad(vid, 'openai', model, verbose=False, out_dir=dirs['B'], return_record=True, use_cards=False)[1]
    t0, done, fails = time.time(), 0, []
    print(f'판정 {len(jobs)}건 (동시 {workers})', flush=True)
    with ThreadPoolExecutor(workers) as ex:
        futs = {ex.submit(one, c, v): (c, v) for c, v in jobs}
        for f in as_completed(futs):
            done += 1
            c, v = futs[f]
            try:
                rec = f.result()
                vc = Counter(it['verdict'] for it in rec['items'])
                print(f"[{done:>3}/{len(jobs)}] {c} {v:<16} 위반 {vc['위반']} 확인필요 {vc['확인필요']} | {(time.time() - t0) / 60:.1f}분", flush=True)
            except Exception as e:
                fails.append((c, v))
                print(f'[{done:>3}/{len(jobs)}] {c} {v:<16} 실패: {type(e).__name__}: {e}', flush=True)
    if fails:
        sys.exit(f'실패 {len(fails)}건 — 같은 명령을 다시 실행하면 실패한 것만 판정합니다')


# ---------- 지표 ----------
def cite_stats(recs):
    """근거 인용: 해당없음이 아닌 항목 중
    - cite: 카드 ID가 있고(cards.csv에 있는 ID) 인용 문장이 그 카드 원문에 있음
    - any_card: 인용 문장이 어느 규정 카드 원문에든 있음 (카드 ID와 무관, 기억으로 옮긴 법령 문장의 정확도)
    - has_quote: 인용 문장을 적음"""
    from judge import card_by_id, quote_in_cards
    all_ids = list(card_by_id.index)
    n = cite = anyc = hq = 0
    for x in recs.values():
        for it in x['items']:
            if it['verdict'] == '해당없음':
                continue
            n += 1
            ids = [c for c in (it.get('card_ids') or []) if isinstance(c, str)]
            q = str(it.get('quote') or '').strip()
            hq += bool(q)
            if q and ids and all(c in card_by_id.index for c in ids) and quote_in_cards(q, ids):
                cite += 1
            if q and quote_in_cards(q, all_ids):
                anyc += 1
    return {'n_items': n, 'cite': cite / n, 'any_card': anyc / n, 'has_quote': hq / n}


def summarize(labels, recs, model):
    s = E.run_summary(labels, recs, model)
    s.update(cite_stats(recs))
    s['calls'] = sum(x['llm_calls'] for x in recs.values()) / len(recs)
    s['tin'] = sum(x['tokens'][0] for x in recs.values()) / len(recs)
    s['tout'] = sum(x['tokens'][1] for x in recs.values()) / len(recs)
    s['missing'] = sum(bool(it.get('missing')) for x in recs.values() for it in x['items'])
    s['n_vio'] = sum(it['verdict'] == '위반' for x in recs.values() for it in x['items'])
    s['n_chk'] = sum(it['verdict'] == '확인필요' for x in recs.values() for it in x['items'])
    s['bad_verdict'] = [(v, it['check_id'], it['verdict']) for v, x in recs.items() for it in x['items']
                        if it['verdict'] not in ('위반', '확인필요', '적합', '해당없음')]
    return s


GROUP_NAME = {'A': 'A 표시 방법', 'B': 'B 필수 내용', 'C': 'C 금지 표현', 'D': 'D 심의 표시', 'E': 'E 추천·보증'}


def agreement(X, Y):
    """두 조건에서 둘 다 판정한 항목의 판정 일치율 (전체·항목 묶음별)과 불일치 목록."""
    tot, grp, diff = [0, 0], {}, Counter()
    for vid in X:
        a = {it['check_id']: it['verdict'] for it in X[vid]['items']}
        b = {it['check_id']: it['verdict'] for it in Y[vid]['items']}
        for c in a.keys() & b.keys():
            g = grp.setdefault(c[0], [0, 0])
            same = a[c] == b[c]
            tot[0] += same; tot[1] += 1; g[0] += same; g[1] += 1
            if not same:
                diff[(c, b[c], a[c])] += 1
    return tot[0] / tot[1], {k: v[0] / v[1] for k, v in grp.items()}, diff


def load_all(labels, d, model, post=False):
    recs = {r['variant_id']: E.load_rec(d, r['variant_id'], model) for r in labels}
    missing = [v for v, x in recs.items() if x is None]
    if missing:
        sys.exit(f'{d}: 판정 결과가 없는 변형 {len(missing)}건 ({", ".join(missing[:5])} …)')
    return {v: E.with_post_rules(x) for v, x in recs.items()} if post else recs


def report(labels, model, run_dir, dirs):
    S_runs = [summarize(labels, load_all(labels, run_dir / 'x3' / f'r{i}', model, post=True), model) for i in (1, 2, 3)]
    A = summarize(labels, load_all(labels, dirs['A'], model), model)
    S_recs = [load_all(labels, run_dir / 'x3' / f'r{i}', model, post=True) for i in (1, 2, 3)]
    A_recs = load_all(labels, dirs['A'], model)
    B_recs = load_all(labels, dirs['B'], model, post=True)
    B = summarize(labels, B_recs, model)
    for c, s in (('A', A), ('B', B)):
        pd.DataFrame(s['rows']).to_csv(dirs[c] / 'results.csv', index=False, encoding='utf-8-sig')
    avg = lambda k: sum(s[k] for s in S_runs) / len(S_runs)
    rng = lambda k, f: f"{f(min(s[k] for s in S_runs))} ~ {f(max(s[k] for s in S_runs))}"
    n = A['n']
    pct = lambda v: f'{v:.1%}'
    rate = lambda s, k: s[k] / n
    S = {k: avg(k) for k in ('exact', 'flag', 'side', 'pass', 'cite', 'any_card', 'has_quote', 'cost', 'calls', 'tin', 'tout', 'n_vio', 'n_chk', 'down')}
    S['fp'] = avg_fp = sum(len(s['fp']) for s in S_runs) / 3

    L = ['# 판단 단계 기준 시스템(Baseline) 비교 — gpt-6-luna', '',
         f'- 실행일: {datetime.date.today()} · 평가셋: `rag/eval/labels.csv` 80건 (원본 10 + 변형 70), 입력 `rag/eval/variants/`',
         '- 지금 시스템: 저장된 3회 반복 판정(`runs/gpt-6-luna/x3/r1~r3`)에 판정 뒤 보정 규칙을 적용한 결과, 3회 평균',
         '- Baseline A·B: 각 1회 판정 (`runs/gpt-6-luna/baseline_A/`, `baseline_B/`). 판정 모델은 모두 gpt-6-luna',
         '', '## 비교한 조건', '',
         '| 단계 | 지금 시스템 | Baseline B: RAG 제외 | Baseline A: LLM 단독 |', '|---|---|---|---|',
         '| 상품유형·적용 항목 선별 (상품·매체별) | O | O | X (30개 항목 전부를 주고 LLM이 해당없음 판단) |',
         '| 검사 항목의 법 기준·우리 서비스 기준 문구 | O | O | O |',
         '| 광고 정보 (문구·측정값) | O | O | O (같은 `summarize_ad`) |',
         '| 코드 판정 (A1~A8·D1·D2 측정값 판정, C5 종합) | O | O | X (측정값을 보고 LLM이 판정) |',
         '| 키워드 선검사 (B1·B3·B5·B6) | O | O | X |',
         '| 규정 카드 검색·제공 (RAG) | O | **X** | X |',
         '| 묶음별 호출 (AD·B·CE 3회) | O | O | X (1회 호출로 30개) |',
         '| 위반 재확인 (2차 호출) | O | O | X |',
         '| 판정 뒤 보정 규칙 | O | O | X |',
         '', '- 카드가 없는 B·A는 근거 조항을 "법령명 제N조" 형식으로, 조항 문장을 알고 있는 그대로 적게 했습니다(모르면 빈 문자열).',
         '', '## 결과', '',
         '| 지표 | 지금 시스템 (3회 평균) | Baseline B: RAG 제외 | Baseline A: LLM 단독 |', '|---|---|---|---|',
         f"| **정확 판정률** (변형 70건) | **{pct(S['exact'] / n)}** ({rng('exact', lambda v: pct(v / n))}) | {pct(rate(B, 'exact'))} | {pct(rate(A, 'exact'))} |",
         f"| **검토 전달률** | **{pct(S['flag'] / n)}** ({rng('flag', lambda v: pct(v / n))}) | {pct(rate(B, 'flag'))} | {pct(rate(A, 'flag'))} |",
         f"| 원본 오탐 (원본 10건의 위반 항목 수) | {avg_fp:g} | {len(B['fp'])} | {len(A['fp'])} |",
         f"| 부작용 (target·연관 항목 외 변화 / 변형 1건) | {S['side']:.2f} | {B['side']:.2f} | {A['side']:.2f} |",
         f"| **근거 조항 인용률** (카드 ID + 인용 문장이 그 카드 원문에 있음) | **{pct(S['cite'])}** | {pct(B['cite'])} | {pct(A['cite'])} |",
         f"| 인용 문장이 규정 원문(카드 전체)에 있음 | {pct(S['any_card'])} | {pct(B['any_card'])} | {pct(A['any_card'])} |",
         f"| 인용 문장을 적은 비율 | {pct(S['has_quote'])} | {pct(B['has_quote'])} | {pct(A['has_quote'])} |",
         f"| 위반 재확인으로 낮춘 target | {S['down']:g} | {B['down']} | - |",
         f"| 전체 위반 판정 수 (80건) | {S['n_vio']:g} | {B['n_vio']} | {A['n_vio']} |",
         f"| 전체 확인필요 판정 수 (80건, 사람 검토량) | {S['n_chk']:.0f} | {B['n_chk']} | {A['n_chk']} |",
         f"| 판정값 이상 (4가지 판정 외의 값) | 0 | {len(B['bad_verdict'])} | {len(A['bad_verdict'])} |",
         f"| LLM 호출 / 광고 1건 | {S['calls']:.2f} | {B['calls']:.2f} | {A['calls']:.2f} |",
         f"| 토큰 입력 / 출력 (광고 1건 평균) | {S['tin']:,.0f} / {S['tout']:,.0f} | {B['tin']:,.0f} / {B['tout']:,.0f} | {A['tin']:,.0f} / {A['tout']:,.0f} |",
         f"| **비용** (80건 1회, 정가) | **${S['cost']:.3f}** | ${B['cost']:.3f} | ${A['cost']:.3f} |",
         '', '- 근거 조항 인용률 등 인용 지표의 분모는 해당없음이 아닌 판정 항목입니다 '
         f"(지금 시스템 1회 평균 {avg('n_items'):,.0f}개, B {B['n_items']:,}개, A {A['n_items']:,}개).",
         (f"- A에서 LLM 답변에 빠진 항목: {A['missing']}개 (확인필요로 채움)" if A['missing'] else '- A에서 LLM 답변에 빠진 항목: 없음'),
         '', '## 변형 종류별 (정확 판정 / 검토 전달, 건수)', '',
         '| 변형 | 내용 | target | 건수 | 지금 시스템 (3회 평균) | B: RAG 제외 | A: LLM 단독 |', '|---|---|---|---|---|---|---|']
    for m in list(E.MUT_DESC):
        rs = [[x for x in s['rows'] if x['mutation'] == m] for s in S_runs]
        if not rs[0]:
            continue
        k = len(rs[0])
        se = sum(sum(x['detected'] for x in r) for r in rs) / 3
        sf = sum(sum(x['flagged'] for x in r) for r in rs) / 3
        cell = lambda s: f"{sum(x['detected'] for x in s['rows'] if x['mutation'] == m)} / {sum(x['flagged'] for x in s['rows'] if x['mutation'] == m)}"
        L.append(f"| {m} | {E.MUT_DESC[m]} | {rs[0][0]['target_check']} | {k} | {se:g} / {sf:g} | {cell(B)} | {cell(A)} |")
    L.append(f"| **전체** | | | {n} | {S['exact']:g} / {S['flag']:g} | {B['exact']} / {B['flag']} | {A['exact']} / {A['flag']} |")

    noise = [agreement(S_recs[0], S_recs[i]) for i in (1, 2)]
    agB, agA = agreement(B_recs, S_recs[0]), agreement(A_recs, S_recs[0])
    gs = sorted(agB[1])
    L += ['', '## 항목별 판정 일치율 (지금 시스템 1회차 기준, 80건의 모든 항목)', '',
          '변형 target만 보는 탐지율과 달리, 80건에서 둘 다 판정한 모든 항목의 판정이 같은지 봅니다. '
          '지금 시스템의 1회차와 2·3회차 사이 일치율이 LLM 흔들림 기준선입니다.', '',
          '| 비교 | 전체 | ' + ' | '.join(GROUP_NAME[g] for g in gs) + ' |', '|---|---|' + '---|' * len(gs),
          f"| 지금 시스템 1회 vs 2·3회 (흔들림 기준선) | {pct(sum(x[0] for x in noise) / 2)} | "
          + ' | '.join(pct(sum(x[1].get(g, 1) for x in noise) / 2) for g in gs) + ' |',
          f"| B: RAG 제외 vs 지금 시스템 | {pct(agB[0])} | " + ' | '.join(pct(agB[1][g]) for g in gs) + ' |',
          f"| A: LLM 단독 vs 지금 시스템 | {pct(agA[0])} | " + ' | '.join(pct(agA[1].get(g, 0)) for g in gs) + ' |']
    for c, ag in (('B', agB), ('A', agA)):
        L += ['', f'{COND_NAME[c]}와 지금 시스템(1회차)의 판정이 다른 항목 (많은 순, 상위 12)', '',
              '| 항목 | 지금 시스템 | ' + COND_NAME[c].split(': ')[1] + ' | 건수 |', '|---|---|---|---|']
        L += [f'| {cid} | {sv} | {bv} | {k} |' for (cid, sv, bv), k in ag[2].most_common(12)]

    for c, s in (('B', B), ('A', A)):
        miss = [x for x in s['rows'] if not x['detected']]
        L += ['', f'## {COND_NAME[c]}: 정확 판정을 놓친 변형 ({len(miss)}건)', '']
        if miss:
            L += ['| 변형 | target | 기대 | 판정 | 검토 전달 | 이유 (05 reason) |', '|---|---|---|---|---|---|']
            L += [f"| {x['variant_id']} | {x['target_check']} | {x['expected'].replace('|', '·')} | {x['got']} | {'O' if x['flagged'] else 'X'} | "
                  f"{str(x['reason'] or x['measure']).replace('|', '/').replace(chr(10), ' ')[:160]} |" for x in miss]
        else:
            L.append('없음')
        L += ['', f'원본 오탐 ({len(s["fp"])}건)', '']
        if s['fp']:
            L += ['| 원본 | 항목 | 이유 |', '|---|---|---|']
            L += [f"| {b} | {cid} {it['item']} | {str(it['reason']).replace('|', '/').replace(chr(10), ' ')[:160]} |" for b, cid, it in s['fp']]
        else:
            L.append('없음')
    return L, {'S': S, 'S_runs': S_runs, 'A': A, 'B': B}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--judge', default='', help='판정할 기준 시스템 (A, B, A,B). 결과가 있는 변형은 건너뜀')
    ap.add_argument('--report-only', action='store_true')
    ap.add_argument('--model', default='gpt-6-luna')
    ap.add_argument('--workers', type=int, default=6)
    ap.add_argument('--interpretation', default=str(EVAL_DIR / 'baseline_interpretation.md'),
                    help="보고서 맨 위(조건 표 앞)에 넣을 요약·해석(md) 파일. 수치를 보고 사람이 쓴 글 (기본 eval/baseline_interpretation.md)")
    args = ap.parse_args()
    labels = E.load_labels()
    run_dir = EVAL_DIR / 'runs' / args.model
    dirs = {c: run_dir / f'baseline_{c}' for c in 'AB'}
    for d in dirs.values():
        d.mkdir(parents=True, exist_ok=True)
    conds = [c.strip() for c in args.judge.split(',') if c.strip()]
    if conds and not args.report_only:
        run_judging(conds, args.model, args.workers, labels, dirs)
    L, res = report(labels, args.model, run_dir, dirs)
    if args.interpretation and Path(args.interpretation).exists():
        i = L.index('## 비교한 조건')
        L = L[:i] + [Path(args.interpretation).read_text(encoding='utf-8').rstrip(), ''] + L[i:]
    out = EVAL_DIR / 'baseline_comparison.md'
    out.write_text('\n'.join(x for x in L if x is not None) + '\n', encoding='utf-8')
    print(f'\n보고서: {out}')
    print('\n'.join(L[L.index('## 결과'):L.index('## 결과') + 18]))


if __name__ == '__main__':
    main()
