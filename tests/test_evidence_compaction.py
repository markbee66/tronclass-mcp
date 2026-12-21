from copy import deepcopy
from tronclass.database import serialize_snapshot
from tests.test_homework_facts import course_results


def test_repeated_notices_are_stored_once_without_losing_any_source_fields():
    from tronclass.evidence_compaction import compact_course_evidence
    original=course_results();before=deepcopy(original)
    packed=compact_course_evidence(original)
    restored=deepcopy(packed['tool_results'])
    for result in restored:
        for row in result.get('records',[]):
            if 'announcement_refs' in row:
                row['announcements']=[deepcopy(packed['announcement_index'][key]) for key in row.pop('announcement_refs')]
    assert restored==original and original==before
    assert len(serialize_snapshot(packed)) < len(serialize_snapshot(original))


def test_conflicting_versions_with_the_same_notice_id_are_both_preserved():
    from tronclass.evidence_compaction import compact_course_evidence
    first={'announcement_id':'A','course_id':'C01','content':'原文'}
    second={**first,'content':'不同版本'}
    original=[{'tool':'course_work','records':[{'announcements':[first,second]}]}]
    packed=compact_course_evidence(original)
    assert len(packed['announcement_index'])==2
    refs=packed['tool_results'][0]['records'][0]['announcement_refs']
    assert [packed['announcement_index'][key] for key in refs]==[first,second]


def test_official_notice_references_require_identical_content_and_order():
    from tronclass.evidence_compaction import compact_course_evidence
    notices = [{'announcement_id': 'A', 'content': '原文'}, {'announcement_id': 'B', 'content': '更正'}]
    raw = [{'tool': 'assignments', 'official_announcements': notices},
           {'tool': 'announcements', 'records': notices}]
    packed = compact_course_evidence(raw)['tool_results']
    assert packed[0]['official_announcements_from'] == 'tool_results[1].records'
    assert packed[1]['records'] == raw[0]['official_announcements']
    for different in (notices[::-1], [dict(notices[0], content='修改'), notices[1]]):
        raw[1]['records'] = different
        assert compact_course_evidence(raw)['tool_results'] == raw
