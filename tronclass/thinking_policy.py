"""Heuristic thinking advice for two explicit model families; never calls a classifier."""
import re
from copy import copy
from dataclasses import replace

VERSION = 'thinking-advice:v3'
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
    # A verb, a long prompt or an existing conversation alone is not an escalation signal.
    signals = {
        'synthesis': r'比較|分析|整合|綜合|根據|依據|針對|對照',
        'inference': r'反推|推導|推論|推算|估算|預測|證明|找出原因',
        'constraints': r'衝突|限制條件|前置任務|相依|同時滿足|兼顧|時間不足',
        'decision': r'取捨|權衡|優先|最佳化|最適合|最大化|最小化|重新規劃|分配時間',
    }
    matched = [name for name,pattern in signals.items() if re.search(pattern,text)]
    demanding = (len(matched) >= 2 or
                 bool(re.search(r'(?:逐步|詳細|嚴格)(?:推導|證明)|(?:請|幫我)(?:證明|推導).{4,}', text)))
    # A definition question can mention a reasoning operation without requesting it.
    definition = re.search(r'是什麼意思|什麼是|何謂', text)
    level = 'complex' if demanding else 'standard' if matched and not definition else 'simple'
    mapped = {'qwen3.8-27b':{'simple':'off','standard':'low','complex':'medium'},
              'glm-4.7-flash':{'simple':'off','standard':'off','complex':'on'}}
    return {'policy':VERSION, 'supported':bool(profile), 'profile':profile, 'task_level':level,
            'recommended':mapped[profile][level] if profile else settings.thinking,
            'signals':matched,
            'reason':{'simple':'一般工作預設低負擔','standard':'單項推理需求','complex':'需要多步推理，僅撰寫回答時提高思考程度'}[level]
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
        backend = create_backend(effective,self.name,client=client,mcp_host=self.mcp_host)
        if self.name in ('assistant','system2') and advice['supported']:
            backend.automatic_baseline = ('low' if advice['profile']=='qwen3.8-27b' and
                                          advice['task_level'] != 'simple' else 'off')
        result = backend.answer(request,progress=progress)
        advice['applied'] = advice['supported'] and result.metadata.get('model_called',True)
        return replace(result,metadata={**result.metadata,'thinking_advice':advice,
                                      'requested_thinking':self.settings.thinking,'auto_thinking':True})
