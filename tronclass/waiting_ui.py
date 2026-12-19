"""Waiting feedback without polling the backend or changing model streaming."""
import json
import streamlit as st
import streamlit.components.v1 as components
from tronclass.i18n import tr


def clock_html(label):
    # Localized static text is encoded as data, never interpolated as HTML.
    encoded = json.dumps(label, ensure_ascii=True).replace('<', r'\u003c')
    return f'''<!doctype html><html><body style="margin:0;color:#888;font:14px system-ui">
<span id="waiting-clock" role="timer"></span>
<script>
const label = {encoded};
const started = performance.now();
const target = document.getElementById('waiting-clock');
function tick() {{ target.textContent = label.replace('{{seconds}}', ((performance.now()-started)/1000).toFixed(1)); }}
tick();
const timer = setInterval(tick, 100);
window.addEventListener('pagehide', () => clearInterval(timer));
</script></body></html>'''


class WaitingIndicator:
    def __init__(self, container):
        self.totals = {}
        with container:
            self.clock = st.empty()
            with self.clock:
                components.html(clock_html(tr('已等待 {seconds} 秒', seconds='{seconds}')), height=30)
            self.usage = st.empty()
        self._render_usage()

    def _render_usage(self):
        pending = tr('模型尚未回報本次請求的 token 用量。')
        if self.totals:
            pending = tr('已完成請求回報：輸入 {prompt} / 輸出 {completion} token。',
                         prompt=self.totals.get('prompt_tokens', tr('未回報')),
                         completion=self.totals.get('completion_tokens', tr('未回報'))) + ' ' + pending
        self.usage.caption(pending)

    def observe(self, event):
        # Usage belongs to a completed model response. Tools and stage starts
        # cannot contribute token estimates, and absent fields remain unknown.
        if event['state'] == 'done' and isinstance(event.get('usage'), dict):
            for key in ('prompt_tokens', 'completion_tokens'):
                value = event['usage'].get(key)
                if type(value) is int and value >= 0:
                    self.totals[key] = self.totals.get(key, 0) + value
        self._render_usage()

    def stop(self):
        self.clock.empty()
        self.usage.empty()
