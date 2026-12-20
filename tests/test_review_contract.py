from tronclass.review import plan_review_messages, answer_review_messages


def test_reviewer_gets_actual_plan_semantics_instead_of_inventing_them():
    messages=plan_review_messages([], '{"calls":[],"reply":""}',{},[],'2026-10-31T09:00:00+08:00')
    text=messages[0]['content']
    assert '<plan_contract>' in text
    assert 'retain' in text and 'replace' in text and 'clear' in text
    assert 'null' in text and 'reply' in text
    assert 'query 不是' in text


def test_answer_reviewer_is_told_to_compare_actual_claims_not_style():
    text=answer_review_messages([], '回答', '{}', [],'2026-10-31T09:00:00+08:00')[0]['content']
    assert 'homework_facts' in text
    assert '同一作業' in text
    assert '不要以假設' in text
