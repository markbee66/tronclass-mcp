"""Evidence checks: correction notices, grade arithmetic, empty or missing data, and failed tools."""
import json

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.evidence import assignment_short_name, unmatched_mentions
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError
from tronclass.mcp_bridge import call_mcp
from tronclass.mcp_host import McpHost


def records(tool, course_id=None):
    return {row.get('assignment_id', row.get('course_id')): row
            for row in call_mcp(Settings(), tool, {'course_id': course_id})[0]['records']}


def test_short_names_come_before_the_colon():
    assert assignment_short_name('作業三：二元搜尋樹') == '作業三'
    assert assignment_short_name('Lab 6：Fetch API') == 'Lab 6'
    assert assignment_short_name('期中報告初稿') == '期中報告初稿'


def test_assignments_link_related_notices_in_time_order():
    rows = records('assignments', 'C01')
    hw3 = rows['C01-HW3']
    assert [n['announcement_id'] for n in hw3['related_announcements']] == ['A02', 'A04']
    assert hw3['latest_related_announcement_id'] == 'A04'
    assert all(n['mentions_schedule_change'] for n in hw3['related_announcements'])
    assert '公告' in hw3['evidence_note']
    assert rows['C01-HW1']['related_announcements'] == [] and rows['C01-HW1']['latest_related_announcement_id'] is None
    assert [n['announcement_id'] for n in records('assignments', 'C02')['C02-HW3']['related_announcements']] == ['A06']
    assert [n['announcement_id'] for n in records('assignments', 'C03')['C03-LAB6']['related_announcements']] == ['A07']
    work = records('course_work', 'C01')['C01-HW3']
    assert work['latest_related_announcement_id'] == 'A04'


def test_grade_overview_shows_each_contribution_and_unpublished_items():
    c03 = records('grade_overview', 'C03')['C03']
    assert c03['earned_points'] == 27.5 and c03['published_weight_percent'] == 30
    calculation = {item['grade_item_id']: item['calculation'] for item in c03['items']}
    assert calculation['GI-C03-ATT'] == '75 × 10% = 7.5'
    assert calculation['GI-C03-LAB5'] == '100 × 20% = 20'
    assert [item['grade_item_id'] for item in c03['unpublished_items']] == ['GI-C03-LAB6', 'GI-Q-C03-02']


def test_unmatched_mentions_use_the_named_course():
    entities = [{'type': 'course', 'course_id': 'C01', 'entity_id': 'C01', 'title': '資料結構'},
                {'type': 'course', 'course_id': 'C03', 'entity_id': 'C03', 'title': '網頁程式設計'},
                {'type': 'assignment', 'course_id': 'C01', 'entity_id': 'C01-HW3', 'title': '作業三：二元搜尋樹'},
                {'type': 'assignment', 'course_id': 'C03', 'entity_id': 'C03-LAB6', 'title': 'Lab 6：Fetch API'}]
    assert unmatched_mentions('資料結構作業五的截止時間？', entities) == [{'mention': '資料結構 作業五', 'course_id': 'C01'}]
    assert unmatched_mentions('資料結構作業三的截止時間？', entities) == []
    assert unmatched_mentions('網頁程式設計 lab 6 怎麼交？', entities) == []
    assert unmatched_mentions('Lab 9 什麼時候交？', entities) == [{'mention': 'Lab 9', 'course_id': None}]


class Model:
    def __init__(self, calls, answer='依資料回答。'):
        self.plan, self.answer, self.requests = calls, answer, []

    def complete(self, messages, *, response_schema=None):
        self.requests.append(messages)
        if response_schema:
            return Completion(json.dumps({'calls': self.plan, 'reply': '', 'focus_action': 'clear',
                                          'focus': {'candidates': [], 'confirmed': False}}), 'fixture', {})
        return Completion(self.answer, 'fixture', {})


def ask(model, question, **kwargs):
    s = Settings()
    return create_backend(s, client=model, **kwargs).answer(AnswerRequest(question, s.student_id, s.reference_time))


def test_missing_assignment_gets_a_data_insufficient_answer_instead_of_a_model_answer():
    # Usage feedback: the answer said "作業五 11/20 截止" and then a notice said 作業五 could not be found.
    model = Model([{'tool': 'assignments', 'course_id': 'C01'}], '資料結構作業五在 11/20 截止。')
    result = ask(model, '資料結構作業五的截止時間？')
    assert result.metadata['evidence']['unmatched_mentions'] == [{'mention': '資料結構 作業五', 'course_id': 'C01'}]
    assert len(model.requests) == 1 and not result.tool_calls  # the planner only: no query, no answer model
    assert result.metadata['route'] == 'insufficient_evidence'
    assert result.metadata['insufficient']['skipped_calls'] == [{'tool': 'assignments', 'course_id': 'C01'}]
    assert '11/20' not in result.answer
    assert '找不到「資料結構 作業五」' in result.answer and '不推定' in result.answer
    assert '作業三：二元搜尋樹' in result.answer  # what the course does have, to pick the right name


def test_empty_results_are_stated():
    result = ask(Model([{'tool': 'learning_goals', 'course_id': None}], '目前沒有學習目標。'), '我目前保存了什麼學習目標？')
    assert result.metadata['evidence']['calls'] == [
        {'tool': 'learning_goals', 'course_id': None, 'records': 0, 'status': 'empty'}]
    assert 'learning_goals' in result.answer and '0 筆' in result.answer


def test_direct_reply_about_a_missing_assignment_is_flagged():
    class Direct(Model):
        def complete(self, messages, *, response_schema=None):
            return Completion(json.dumps({'calls': [], 'reply': '作業五在 11/20 截止。', 'focus_action': 'clear',
                                          'focus': {'candidates': [], 'confirmed': False}}), 'fixture', {})
    result = ask(Direct([]), '資料結構作業五什麼時候截止？')
    assert '找不到「資料結構 作業五」' in result.answer and '11/20' not in result.answer


class FailingHost(McpHost):
    """Real local MCP, except one query tool fails."""

    def gateway(self, settings):
        inner = super().gateway(settings)

        class Gateway:
            async def __aenter__(self):
                self.inner = await inner.__aenter__()
                return self

            async def __aexit__(self, *args):
                return await inner.__aexit__(*args)

            def __getattr__(self, name):
                return getattr(self.inner, name)

            async def call(self, name, arguments):
                if name == 'grade_overview':
                    raise ModelError('MCP 工具 grade_overview 執行失敗，請檢查輸入與資料。')
                return await self.inner.call(name, arguments)
        return Gateway()


def test_failed_query_tool_stops_before_the_answer_model():
    model = Model([{'tool': 'grade_overview', 'course_id': 'C03'}, {'tool': 'announcements', 'course_id': 'C03'}])
    with FailingHost(Settings()) as host:
        result = ask(model, '網頁程式設計目前成績？', mcp_host=host)
    assert len(model.requests) == 1
    assert result.metadata['route'] == 'tool_failure' and result.metadata['answer_source'] == 'tool_failure'
    assert 'grade_overview' in result.answer and '未呼叫回答模型' in result.answer
    statuses = {call['tool']: call['status'] for call in result.metadata['evidence']['calls']}
    assert statuses == {'grade_overview': 'failed', 'announcements': 'ok'}
