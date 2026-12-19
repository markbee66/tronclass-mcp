"""Heuristic thinking advice for two explicit model families; never calls a classifier."""
import re
from copy import copy
from dataclasses import replace

VERSION = 'thinking-advice:v1'
PROFILES = ('qwen3.8-27b', 'glm-4.7-flash')
MODELS = {
    '@cf/qwen/qwen3.8-27b':'qwen3.8-27b', 'qwen3.8:27b':'qwen3.8-27b',
    '@cf/zai-org/glm-4.7-flash':'glm-4.7-flash', 'glm-4.7-flash':'glm-4.7-flash',
}


def model_profile(settings):
    if settings.provider == 'cloudflare':
        return None
    # A native Workers model's identity always wins over a stale UI profile.
    return MODELS.get(settings.model) or (settings.thinking_profile if settings.provider == 'ollama' else None)


def recommend_thinking(settings, question, history=()):
    profile = model_profile(settings)
    text = re.sub(r'\s+', '', question).rstrip('？?。!！')
    complex_work = bool(re.search(r'比較|計算|分析|規劃|排程|衝突|權衡|推導|證明|更新|修改|新增|刪除|標記|更正|延期', text))
    simple = bool(re.fullmatch(r'(?:我有哪些課程|我的課程清單|你好|早安|hello|hi|[^，。；;]+(?:教室在哪裡|在哪裡上課|老師是誰|教師是誰|助教是誰))', text, re.I))
    level = 'complex' if complex_work else 'simple' if simple and not history else 'standard'
    mapped = {'qwen3.8-27b':{'simple':'low','standard':'medium','complex':'xhigh'},
              'glm-4.7-flash':{'simple':'off','standard':'on','complex':'on'}}
    return {'policy':VERSION, 'supported':bool(profile), 'profile':profile, 'task_level':level,
            'recommended':mapped[profile][level] if profile else settings.thinking,
            'reason':{'simple':'明確的單項查詢或寒暄','standard':'一般問答、追問或未明確分類的工作','complex':'包含分析、計算、規劃或資料修改'}[level]
                     if profile else '尚未確認模型種類，保留手動設定',
            'classifier_model_calls':0, 'applied':False}


class ThinkingBackend:
    """Per-turn settings and a client copy; no global/session credential mutation."""
    def __init__(self,settings,name,client,mcp_host):
        self.settings,self.name,self.client,self.mcp_host=settings,name,client,mcp_host

    def answer(self,request,progress=None):
        from tronclass.factory import create_backend
        from tronclass.llm import create_model_client
        advice = recommend_thinking(self.settings,request.question,request.history)
        effective = replace(self.settings,auto_thinking=False,
                            thinking=advice['recommended'] if advice['supported'] else self.settings.thinking)
        client = copy(self.client) if self.client is not None else create_model_client(effective)
        client.settings = effective
        result = create_backend(effective,self.name,client=client,mcp_host=self.mcp_host).answer(request,progress=progress)
        advice['applied'] = advice['supported'] and result.metadata.get('model_called',True)
        return replace(result,metadata={**result.metadata,'thinking_advice':advice,
                                      'requested_thinking':self.settings.thinking,'auto_thinking':True})
