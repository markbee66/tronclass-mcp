"""VERIFICATION_LOG.md quotes these replays, so a change in behaviour must show up here."""
import pytest

from evaluation.replay_system1 import CASES, replay

BY_ID = {case['id']: case for case in CASES}


@pytest.mark.review_agent
@pytest.mark.parametrize(('case_id', 'route', 'evidence'), [
    ('outdated-deadline', 'evidence_blocked', '有效期限 11/5 13:40'),
    ('wrong-total', 'evidence_blocked', '實得 13.05 分'),
    ('invented-date', 'insufficient_evidence', '找不到「資料結構 作業五」'),
    ('unknown-course', 'evidence_blocked', '找不到的「資料科學」'),
])
def test_recorded_system1_mistakes_are_stopped_even_when_the_reviewer_approves(case_id, route, evidence):
    result = replay(BY_ID[case_id])
    assert result['stopped'] and result['route'] == route
    assert evidence in result['answer']
