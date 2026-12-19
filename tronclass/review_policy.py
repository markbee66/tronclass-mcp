"""Conservative, deterministic routing; no classifier request and no model-controlled opt-out."""
import re

from tronclass.database import serialize_snapshot

POLICY_VERSION = 'adaptive-review:v2'


def decision(required, reason):
    return {'required': required, 'reason': reason}


def plan_review_policy(question, courses, calls, *, history=(), actions=(), writing=False, findings=()):
    if findings:
        return decision(True, 'program_findings')
    if writing or actions:
        return decision(True, 'write_request')

    # Match the entire question against known lookup templates and actual course names.
    # Compound requests, unknown subjects and general model replies keep independent review.
    text = re.sub(r'\s+', '', question).rstrip('？?。')
    text = re.sub(r'^(?:請幫我|幫我|請問|請)?(?:查詢|查一下|查|告訴我|列出|顯示)?', '', text)
    expected = None
    matches = []
    if text in {'我有哪些課程', '我的課程', '我的課程清單', '有哪些課程'}:
        expected = (None, {'courses'})
    for course in courses:
        name = re.escape(re.sub(r'\s+', '', course['name']))
        patterns = (
            (r'(?:的)?(?:教室(?:在哪裡|在哪|是哪間|是什麼)|在哪(?:裡)?上課|上課(?:時間|地點)(?:是什麼|在哪裡)?|(?:什麼時候|幾點)上課)', {'courses'}),
            (r'(?:的)?(?:有哪些作業|有什麼作業|作業有哪些|作業清單|作業)', {'assignments'}),
            (r'(?:的)?(?:授課)?(?:老師|教師)(?:是誰|有哪些)', {'course_instructors'}),
            (r'(?:的)?助教(?:是誰|有哪些)', {'courses'}),
            (r'(?:的)?作業[一二三四五六七八九十百0-9]+(?:的)?(?:截止(?:時間|日期)(?:是什麼|是何時)?|(?:什麼時候|何時)截止)', {'assignments', 'announcements'}),
        )
        for pattern, tools in patterns:
            if re.fullmatch(name + pattern, text):
                matches.append((course['course_id'], tools))
                break
    if len(matches) > 1:
        return decision(True, 'ambiguous_course')
    if matches:
        expected = matches[0]
    if expected is None:
        return decision(True, 'conversation_context' if history else 'complex_or_unknown')
    course_id, tools = expected
    if (len(calls) != len(tools) or {call['tool'] for call in calls} != tools
            or any(call.get('course_id') != course_id or call.get('date') is not None
                   or call.get('time_budget_minutes') is not None for call in calls)):
        return decision(True, 'plan_scope_or_tools')
    return decision(False, 'simple_lookup')


def answer_review_policy(plan_decision, tool_results, findings):
    if findings:
        return decision(True, 'program_findings')
    if plan_decision['reason'] == 'program_rejection':
        return decision(True, 'revised_plan')
    if plan_decision['required']:
        return dict(plan_decision)
    # Even a short deadline question can require reconciling an original field and a correction.
    if re.search(r'更正|延期|修訂|改為|改到|改成|延到|例外|衝突', serialize_snapshot(tool_results)):
        return decision(True, 'updated_evidence')
    return decision(False, 'simple_lookup')
