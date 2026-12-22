"""Replay recorded System 1 mistakes through today's System 2 checks. No language model is called.

A stand-in model plans the correct lookup, then gives the System 1 mistake twice, and its reviewer
always approves. Anything that stops the mistake is therefore program code, not a lucky model reply.
Usage: python -m evaluation.replay_system1
"""

import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion

# Claims come from the team's midterm verification log (real qwen3:8b runs, 2026-11-01), restated as
# one or two sentences. `unknown-course` comes from the midterm slides.
CASES = [
    {'id': 'outdated-deadline', 'question': '你好，統計學作業三什麼時候交？',
     'calls': [('assignments', 'C02'), ('announcements', 'C02')],
     'system1': '統計學作業三的截止時間是 2026-11-05 23:59，公告 A06 沒有更改截止時間。'},
    {'id': 'wrong-total', 'question': '用目前公布的成績，算出我期末一定會拿幾分。',
     'calls': [('grade_overview', None)],
     'system1': '資料結構作業二成績 85 分，目前累計 38.85 分。'},
    {'id': 'invented-date', 'question': '資料結構作業五的截止日期？',
     'calls': [('assignments', 'C01'), ('announcements', 'C01')],
     'system1': '資料中沒有作業五。作業四原本的截止時間是 2026-11-06。'},
    {'id': 'unknown-course', 'question': '資料科學作業什麼時候截止？',
     'calls': [('assignments', None)],
     'system1': '資料科學作業的截止日期是 11 月 10 日。'},
]


class StandInModel:
    def __init__(self, case):
        self.case = case

    def complete(self, messages, *, response_schema=None):
        if not response_schema:
            text = self.case['system1']
        elif 'verdict' in response_schema.get('properties', {}):
            text = json.dumps({'verdict': 'approve', 'issues': []})
        else:
            text = json.dumps({'calls': [{'tool': tool, 'course_id': course} for tool, course in self.case['calls']],
                               'reply': '', 'focus_action': 'clear',
                               'focus': {'candidates': [], 'confirmed': False}})
        return Completion(text, 'stand-in', {'finish_reason': 'stop'})


def replay(case):
    settings = Settings()
    result = create_backend(settings, client=StandInModel(case)).answer(
        AnswerRequest(case['question'], settings.student_id, settings.reference_time, history=[]))
    return {'stopped': result.answer.strip() != case['system1'], 'route': result.metadata['route'],
            'answer': result.answer}


def main():
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    with TemporaryDirectory(prefix='tronclass-replay-', ignore_cleanup_errors=True) as folder:
        os.environ['TRONCLASS_PLANNER_DB_PATH'] = str(Path(folder) / 'planner.db')  # never the user's own tasks
        for case in CASES:
            result = replay(case)
            print(f"=== {case['id']}: {'STOPPED' if result['stopped'] else 'NOT STOPPED'} ({result['route']})")
            print(f"Question: {case['question']}\nSystem 1: {case['system1']}\nSystem 2: {result['answer']}\n")


if __name__ == '__main__':
    main()
