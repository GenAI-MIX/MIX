"""판정 뒤 보정 규칙 (LLM 판정·위반 재확인 다음 단계).

judge.py(05 판정)와 eval/evaluate.py(저장된 결과 재계산)가 함께 씁니다. 모델을 불러오지 않는 가벼운 모듈입니다.

1) 범위밖 광고(카드·브랜드 홍보 등)는 특정 금융상품 광고가 아니므로 B1~B12 → 해당없음
2) 영상에서 화면 위험고지가 0건으로 측정되고(A1 확인필요), B '위반'인데 ad_quote가 비어 있는 경우 → 확인필요
   - 원본 CSV(ad['csv']['intervals'], data/meta/video_ads.csv)에 고지 구간이 있음 → '[측정 누락 가능]'
   - CSV에도 고지 구간이 없고 음성이 있음(has_audio) → '[화면 고지 없음 · 음성 고지 미확인: STT 없음]'
   화면 위험고지가 1건 이상 측정된 영상의 B 위반은 그대로 둡니다 (음성만으로 낮추지 않음).

바뀐 항목에는 post_rule('규칙: 이전→이후')과 보정 전 판정·이유(pre_rule_verdict, pre_rule_reason)를 남깁니다.
apply_post_rules는 먼저 이전 보정을 되돌린 뒤 다시 적용하므로, 규칙을 고친 뒤 여러 번 적용해도 결과가 같습니다.
"""
import re

TAG_OUT_OF_SCOPE = '[범위밖: 특정 금융상품 광고 아님]'
TAG_MEASURE = '[측정 누락 가능]'
TAG_NO_SCREEN = '[화면 고지 없음 · 음성 고지 미확인: STT 없음]'
B_RE = re.compile(r'B\d+')


def _restore(it):
    """이전 보정을 되돌립니다. pre_rule_* 필드가 없는 예전 보정은 reason 문자열에서 복원."""
    pr = it.get('post_rule')
    if not pr:
        return
    if it.get('pre_rule_verdict'):
        it['verdict'], it['reason'] = it['pre_rule_verdict'], it.get('pre_rule_reason', '')
    else:
        rule, change = pr.split(': ', 1)
        it['verdict'] = change.split('→')[0]
        reason = str(it.get('reason', ''))
        if rule == 'out_of_scope':
            m = re.search(r'\(보정 전 [^:]+: (.*)\)$', reason, re.S)
            it['reason'] = m.group(1) if m else reason
        else:
            it['reason'] = re.sub(r'^(\[[^\]]*\])+ ', '', reason)
    it['post_rule'] = it['pre_rule_verdict'] = it['pre_rule_reason'] = ''


def apply_post_rules(items, ad, ptype):
    """items(판정 dict 목록)를 그 자리에서 고치고, 바뀐 내역 목록을 돌려줍니다."""
    for it in items:
        _restore(it)
    by_id = {it['check_id']: it for it in items}
    video = 'duration' in ad
    a1_missing = (by_id.get('A1') or {}).get('verdict') == '확인필요'
    csv_notice = bool((ad.get('csv') or {}).get('intervals'))
    audio = bool(ad.get('has_audio'))
    log = []
    for it in items:
        cid, before = str(it['check_id']), it['verdict']
        if not B_RE.fullmatch(cid):
            continue
        reason = str(it.get('reason', ''))
        if ptype == '범위밖':
            if before == '해당없음':
                continue
            rule, after = 'out_of_scope', '해당없음'
            new_reason = (f'{TAG_OUT_OF_SCOPE} 카드·브랜드 홍보 등 특정 금융상품 광고가 아니므로 필수 내용(B) 항목은 적용하지 않음.'
                          f' (보정 전 {before}: {reason})')
        elif video and a1_missing and before == '위반' and not str(it.get('ad_quote', '')).strip():
            if csv_notice:
                rule, tag = 'measure_missing', TAG_MEASURE
            elif audio:
                rule, tag = 'no_screen_no_stt', TAG_NO_SCREEN
            else:
                continue
            after, new_reason = '확인필요', f'{tag} {reason}'
        else:
            continue
        it.update(verdict=after, reason=new_reason, post_rule=f'{rule}: {before}→{after}',
                  pre_rule_verdict=before, pre_rule_reason=reason)
        log.append({'check_id': cid, 'rule': rule, 'before': before, 'after': after})
    return log
