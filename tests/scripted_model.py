"""A scripted model for tests that run the real reviewer agent (marked review_agent).

The planner, the reviewer agent and the answerer each read from their own queue, so a test states what
each role returns and checks the order of requests that actually went out. A revision goes back to the
role's own queue: a plan revision carries the plan schema, an answer revision carries none.
"""
import json

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion

CLEAR = {'candidates': [], 'confirmed': False}


def plan(calls=(), reply='', **fields):
    return {'calls': list(calls), 'reply': reply, 'focus_action': 'clear', 'focus': CLEAR, **fields}


def approve():
    return {'verdict': 'approve', 'issues': []}


def revise(code, detail):
    return {'verdict': 'revise', 'issues': [{'code': code, 'detail': detail}]}


def truncated(text):
    """A completion the service cut off at its output limit."""
    return Completion(text, 'fixture', {'finish_reason': 'length'})


class Scripted:
    def __init__(self, plans=(), reviews=(), answers=()):
        self.queues = {'plan': list(plans), 'review': list(reviews), 'answer': list(answers)}
        self.kinds, self.requests = [], []

    def complete(self, messages, *, response_schema=None):
        reviewing = bool(response_schema) and 'verdict' in response_schema.get('properties', {})
        kind = 'review' if reviewing else 'plan' if response_schema else 'answer'
        self.kinds.append(kind)
        self.requests.append(messages)
        assert self.queues[kind], f'unscripted {kind} request #{self.kinds.count(kind)}'
        item = self.queues[kind].pop(0)
        if isinstance(item, Exception):
            raise item
        if isinstance(item, Completion):
            return item
        text = item if isinstance(item, str) else json.dumps(item, ensure_ascii=False)
        return Completion(text, 'fixture', {'finish_reason': 'stop'})


def ask(model, question, *, history=(), saved_plans=(), focus=None):
    settings = Settings()
    request = AnswerRequest(question, settings.student_id, settings.reference_time, history=list(history),
                            saved_plans=list(saved_plans), **({'focus': focus} if focus is not None else {}))
    return create_backend(settings, client=model).answer(request)


def decisions(result, role):
    return [(record['attempt'], record['decision']) for record in result.metadata['handoffs'] if record['role'] == role]
