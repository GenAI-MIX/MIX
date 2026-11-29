"""규정 카드 ID → 화면에 보여줄 근거 조항."""


def cite(card):
    """'금융소비자 보호에 관한 법률 시행령 제18조 ①' 형태."""
    parts = [card.get("문서명", ""), card.get("조", ""), card.get("항", "")]
    return " ".join(p for p in parts if p).strip()


def evidence(card_ids, cards, quote=""):
    """05 판정의 card_ids를 근거 목록으로. 카드에 없는 ID도 남겨 둠 (found=False)."""
    if isinstance(card_ids, str):
        card_ids = [c.strip() for c in card_ids.replace(";", ",").split(",") if c.strip()]
    out = []
    for cid in card_ids or []:
        c = cards.get(cid)
        if not c:
            out.append({"card_id": cid, "found": False})
            continue
        out.append({
            "card_id": cid,
            "found": True,
            "doc_type": c.get("문서종류"),
            "doc": c.get("문서명"),
            "article": c.get("조"),
            "article_title": c.get("조 제목"),
            "clause": c.get("항"),
            "citation": cite(c),
            "text": c.get("본문"),
            "url": c.get("출처URL") or None,
            "effective": c.get("시행일") or None,
        })
    # 05가 카드 원문에서 인용한 문장이 어느 카드에 있는지 표시
    if quote:
        for e in out:
            e["quoted"] = bool(e.get("text")) and quote.strip()[:30] in e["text"]
    return out
