"""The answer flow as fixed roles: who may call which tool, in which order, and what each step did.

`planner`, `answerer` and the two reviewer agents are model requests; the rest is program code.
Each model stage is checked by the program; complex stages are also judged by a reviewer agent. Problems go back to the
same role once (the only step allowed to return to an earlier role), then the program checks again.
"""
import time
from copy import deepcopy
from contextlib import contextmanager
from dataclasses import dataclass

from tronclass.database import serialize_snapshot
from tronclass.evidence import result_count
from tronclass.fingerprints import sha256
from tronclass.llm import ModelError

READ_ONLY = 'read_only'  # whatever the MCP server annotates with read_only_hint


@dataclass(frozen=True)
class Role:
    kind: str  # 'program' or 'model'
    tools: frozenset | str
    duty: str


ROLES = {
    'context': Role('program', frozenset({'courses', 'assignments', 'personal_tasks', 'planning_state', 'course_work'}),
                    '讀取規劃需要的課程、作業與待辦；有修改要求時另讀可編輯狀態與課程作業。'),
    'planner': Role('model', frozenset(), '提出查詢、寫入與對話焦點；不直接呼叫工具。可依查核意見修正一次。'),
    'plan_checker': Role('program', frozenset(), '核對方案：寫入對象、數值與欄位綁定、要求的欄位是否齊全、回顧與無依據的直接回覆。'),
    'plan_reviewer': Role('model', frozenset(), '獨立查核代理：只看方案與證據，判斷是否需要修正並指出問題；不改寫、不呼叫工具。'),
    'write_guard': Role('program', frozenset(), '保存前最後核對採用的操作；不符時改為澄清，不寫入。'),
    'writer': Role('program', frozenset({'apply_learning_updates', 'log_denied_operation'}),
                   '以資料版本檢查一次保存已核對的操作。'),
    'retriever': Role('program', READ_ONLY, '執行查詢計畫；只能使用伺服器標示為唯讀的工具。'),
    'answerer': Role('model', frozenset(), '依查詢結果與證據撰寫回答；不呼叫工具。可依查核意見修正一次。'),
    'answer_checker': Role('program', frozenset(), '核對回答中的期限、成績數值與查無項目是否符合本輪工具資料。'),
    'answer_reviewer': Role('model', frozenset(), '獨立查核代理：只看回答與本輪資料，判斷是否需要修正並指出問題。'),
    'renderer': Role('program', frozenset(), '由程式產生排程、工作負擔、回顧、澄清、資料不足、攔截、失敗說明與保存確認。'),
}
# Who checks each model role; the reviewed role may be sent back once, right after its check or review.
REVIEWED_BY = {'planner': ('plan_checker', 'plan_reviewer'), 'answerer': ('answer_checker', 'answer_reviewer')}
ORDER = tuple(ROLES)


def allowed(role, tool, tools):
    permitted = ROLES[role].tools
    if permitted == READ_ONLY:
        annotations = getattr(tools.get(tool), 'annotations', None)
        return bool(annotations and annotations.read_only_hint)
    return tool in permitted and tool in tools


class Trace:
    """Steps in execution order. Roles may repeat but never go back to an earlier stage, except one
    revision: a model role sent back by its own checker or reviewer, once."""

    def __init__(self):
        self.steps = []

    def record(self, role, action, *, tool=None, decision='allowed', outcome='succeeded', seconds=None, summary=None,
               revision=False):
        if self.steps and ORDER.index(role) < ORDER.index(self.steps[-1]['role']):
            sent_back = (revision and self.steps[-1]['role'] in REVIEWED_BY.get(role, ())
                         and not any(step['role'] == role and step['action'] == 'revise' for step in self.steps))
            if not sent_back:
                raise RuntimeError(f'協作順序錯誤：{role} 不能在 {self.steps[-1]["role"]} 之後執行。')
        step = dict(role=role, kind=ROLES[role].kind, action=action, tool=tool, decision=decision, outcome=outcome,
                    seconds=None if seconds is None else round(seconds, 4), summary=summary or {})
        self.steps.append(step)
        return step

    @contextmanager
    def timed(self, role, action, **fields):
        """Time a program step; a raised error marks it failed and still propagates."""
        started = time.perf_counter()
        summary = dict(fields.pop('summary', {}))
        try:
            yield summary
        except Exception as exc:
            summary.setdefault('error', str(exc) if isinstance(exc, ModelError) else type(exc).__name__)
            self.record(role, action, outcome='failed', seconds=time.perf_counter() - started, summary=summary, **fields)
            raise
        self.record(role, action, seconds=time.perf_counter() - started, summary=summary, **fields)


class Progress:
    """Reports the real stages (context, planning, reviewing, revising, saving, tools, answering) to an optional callback.
    It only observes: what is sent to tools or models never depends on it."""

    def __init__(self, callback=None, started=None):
        self.callback, self.started = callback, time.perf_counter() if started is None else started
        self.current = self.last = None

    def _emit(self, stage, state, **detail):
        if self.callback is not None:
            self.callback(dict(stage=stage, state=state, elapsed=round(time.perf_counter() - self.started, 3), **detail))

    def start(self, stage, **detail):
        self.current = self.last = stage
        self._emit(stage, 'start', **detail)

    def done(self, **detail):
        if self.current:
            self._emit(self.current, 'done', **detail)
        self.current = None

    def fail(self, error):
        self._emit(self.current or self.last or 'context', 'failed', error=error)
        self.current = None


def role_seconds(steps, role):
    """Total tool time of one role; None when that role made no tool call (unknown, not zero)."""
    timed = [step['seconds'] for step in steps if step['role'] == role and step['tool'] and step['seconds'] is not None]
    return round(sum(timed), 4) if timed else None


INPUT_FIELDS = ('course_id', 'date', 'time_budget_minutes')


def output_summary(tool, data):
    summary = {'sha256': sha256(serialize_snapshot(data))}
    if tool == 'apply_learning_updates':
        summary['saved'] = [item.get('task_id') or item.get('goal_id') or item.get('slot_id')
                            for item in data.get('updates', [])]
    elif any(key in data for key in ('records', 'scheduled', 'tasks')):
        summary['records'] = result_count(data)
    return summary


class RoleGateway:
    """A gateway view for one role: calls outside the role's permission are refused before reaching MCP."""

    def __init__(self, gateway, role, trace, *, turn_reads=None):
        self.gateway, self.role, self.trace = gateway, role, trace
        self.turn_reads = turn_reads

    @property
    def tools(self):
        return self.gateway.tools

    async def call(self, tool, arguments):
        inputs = {key: arguments[key] for key in INPUT_FIELDS if arguments.get(key) is not None}
        if not allowed(self.role, tool, self.gateway.tools):
            self.trace.record(self.role, 'call', tool=tool, decision='denied', outcome='not_run', summary={'input': inputs})
            raise ModelError(f'角色 {self.role} 無權使用工具 {tool}，未執行。')
        # Permission checks precede reuse. Only the current answer's context may seed this map.
        reusable = self.turn_reads is not None and tool in {'courses', 'assignments', 'personal_tasks'}
        if reusable:
            key = (tool, serialize_snapshot(arguments))
            if self.role == 'retriever' and key in self.turn_reads:
                data = deepcopy(self.turn_reads[key])
                self.trace.record(self.role, 'reuse', tool=tool,
                                  summary={'input': inputs, 'reused_from': 'context', **output_summary(tool, data)})
                return data
        with self.trace.timed(self.role, 'call', tool=tool, summary={'input': inputs}) as summary:
            data = await self.gateway.call(tool, arguments)
            summary.update(output_summary(tool, data))
            if reusable and self.role == 'context':
                self.turn_reads[key] = data
        return data
