"""Client-side waiting clock and truthful completed-request token totals."""
from contextlib import nullcontext

class Placeholder:
    def __init__(self):
        self.values = []
        self.cleared = False
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def caption(self, value): self.values.append(value)
    def empty(self): self.cleared = True

def test_wait_clock_runs_in_browser_and_is_removed_on_completion(monkeypatch):
    import tronclass.waiting_ui as ui
    holders, html = [], []
    def empty():
        result = Placeholder(); holders.append(result); return result
    monkeypatch.setattr(ui.st, 'empty', empty)
    monkeypatch.setattr(ui.components, 'html', lambda value, **kwargs: html.append(value))
    monkeypatch.setattr(ui, 'tr', lambda value, **kwargs: value.format(**kwargs))
    waiting = ui.WaitingIndicator(nullcontext())
    assert len(html) == 1
    assert 'performance.now()' in html[0] and 'setInterval' in html[0]
    assert 'textContent' in html[0]
    # Stage transitions must not recreate/reset the clock.
    waiting.observe({'state':'start'})
    waiting.observe({'state':'done', 'usage':{'prompt_tokens':120,'completion_tokens':8}})
    waiting.observe({'state':'start'})
    assert len(html) == 1
    assert '120' in holders[1].values[-1] and '8' in holders[1].values[-1]
    assert waiting.totals == {'prompt_tokens':120, 'completion_tokens':8}
    waiting.stop()
    assert all(x.cleared for x in holders)

def test_unknown_usage_never_becomes_zero_or_an_estimated_live_counter(monkeypatch):
    import tronclass.waiting_ui as ui
    monkeypatch.setattr(ui.st, 'empty', Placeholder)
    monkeypatch.setattr(ui.components, 'html', lambda *args, **kwargs: None)
    monkeypatch.setattr(ui, 'tr', lambda value, **kwargs: value.format(**kwargs))
    waiting = ui.WaitingIndicator(nullcontext())
    assert waiting.totals == {}
    waiting.observe({'state':'done','usage':None})
    waiting.observe({'state':'done','usage':{'prompt_tokens':30}})
    waiting.observe({'state':'done','usage':{'prompt_tokens':20,'completion_tokens':4}})
    assert waiting.totals == {'prompt_tokens':50,'completion_tokens':4}
    waiting.observe({'state':'start','usage':{'prompt_tokens':999}})
    assert waiting.totals['prompt_tokens'] == 50


def test_browser_clock_advances_without_another_backend_event():
    import json, re, shutil, subprocess
    import pytest
    from tronclass.waiting_ui import clock_html
    node = shutil.which('node')
    if not node:
        pytest.skip('Node is unavailable for the isolated browser-clock simulation')
    script = re.search(r'<script>(.*?)</script>', clock_html('Waiting {seconds} seconds'), re.S).group(1)
    harness = """
let now = 1000, callback;
const element = {textContent: ''};
const performance = {now: () => now};
const document = {getElementById: () => element};
const window = {addEventListener: () => {}};
function setInterval(fn) { callback = fn; return 1; }
function clearInterval() {}
""" + script + """
const first = element.textContent;
now += 12300; callback();
console.log(JSON.stringify([first, element.textContent]));
"""
    result = subprocess.run([node, '-e', harness], capture_output=True, text=True, check=True)
    assert json.loads(result.stdout) == ['Waiting 0.0 seconds', 'Waiting 12.3 seconds']


def test_backend_progress_reports_only_usage_returned_by_completed_requests():
    import pytest
    from scripted_model import Scripted, approve, plan
    from tronclass.config import Settings
    from tronclass.contracts import AnswerRequest
    from tronclass.factory import create_backend
    from tronclass.llm import Completion

    class Measured(Scripted):
        def complete(self, *args, **kwargs):
            result = super().complete(*args, **kwargs)
            return Completion(result.text, result.model,
                              {**result.metadata, 'usage':{'prompt_tokens':11,'completion_tokens':3}})

    model = Measured([plan([{'tool':'courses','course_id':'C01'}])], answers=['請參考資料結構課程資料。'])
    settings = Settings()
    events = []
    result = create_backend(settings, client=model).answer(
        AnswerRequest('資料結構的教室在哪裡？', settings.student_id, settings.reference_time), progress=events.append)
    completed = [e for e in events if isinstance(e.get('usage'), dict)]
    assert len(completed) == 2
    assert all(e['state'] == 'done' for e in completed)
    assert sum(e['usage']['prompt_tokens'] for e in completed) == result.metadata['usage']['prompt_tokens']
    assert not any('usage' in e for e in events if e['state'] == 'start')
