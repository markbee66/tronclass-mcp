"""Plans saved in a chat room's own records, for recalling them without planning again."""
import re

from tronclass.plan_response import render_plan

MISSING = '此聊天室沒有先前的排程紀錄，因此無法引用。本輪未重新排程、未修改資料。'
PLAN_FIELDS = {'date', 'time_budget_minutes', 'scheduled', 'unscheduled', 'recorded_progress'}


def saved_plans(records):
    """Every task_plan result in the room's saved answers, numbered like the chat (answer 1, 2, ...)."""
    plans = []
    for number, record in enumerate(records, 1):
        metadata = ((record or {}).get('result') or {}).get('metadata') or {}
        for result in metadata.get('tool_results') or []:
            if isinstance(result, dict) and result.get('tool') == 'task_plan' and PLAN_FIELDS <= result.keys():
                plans.append({'ref': len(plans) + 1, 'answer_number': number,
                              'saved_at': (record or {}).get('timestamp'), 'plan': result})
    return plans


def plan_index(plans):
    """What the planner sees: enough to pick a plan, not the plan itself."""
    def name(plan, item):
        return (plan.get('display_names') or {}).get(item['task_id'], item['title'])
    return [{'ref': saved['ref'], 'answer_number': saved['answer_number'], 'date': saved['plan']['date'],
             'time_budget_minutes': saved['plan']['time_budget_minutes'],
             'scheduled': [name(saved['plan'], item) for item in saved['plan']['scheduled']],
             'unscheduled_count': len(saved['plan']['unscheduled'])} for saved in plans]


def validate_saved_plans(plans):
    if not isinstance(plans, list) or any(
            not isinstance(saved, dict) or type(saved.get('ref')) is not int or type(saved.get('answer_number')) is not int
            or not isinstance(saved.get('plan'), dict) or not PLAN_FIELDS <= saved['plan'].keys() for saved in plans):
        raise ValueError('已保存的排程紀錄格式無法讀取。')
    return plans


def recall_answer(ref, plans, *, show_identifiers=False):
    """(answer, recalled plan or None). The plan is shown as saved; nothing is recomputed."""
    if not plans:
        return MISSING, None
    saved = next((saved for saved in plans if saved['ref'] == ref), None)
    if saved is None:
        listed = '；'.join(f'第 {item["answer_number"]} 則回答（{item["plan"]["date"]}）' for item in plans)
        return f'找不到指定的排程紀錄。此聊天室保存的排程：{listed}。本輪未重新排程、未修改資料。', None
    return render_plan(saved['plan'], show_identifiers=show_identifiers, recalled=saved['answer_number']), saved


# The question itself decides a recall when the planner missed it: the model's own field is not the only route.
RECALL = re.compile(r'(?<!截止)(?:剛剛|剛才|之前|先前|上次|前面|原本|原來|稍早|上一份|上一個|最早|那份|'
                    r'第\s*[一二三四五六七八九十\d]+\s*(?:份|則|次|個))[^，。,!！]{0,6}?(?:排程|排了|排的|安排|計畫|計劃|規劃)')
ASKING = re.compile(r'什麼|哪些|哪幾|哪一|如何|怎麼|嗎|呢|[?？]|列出|再給我|再看|再顯示|顯示|告訴我|回顧|是')
REPLAN = re.compile(r'重新排|再排一次|重排|重新安排|再幫我排|新的(?:排程|計畫|安排)|改排|重新規劃|更新排程|再規劃')
LATEST = re.compile(r'剛剛|剛才|上一份|上一個|最近|最新|最後|上次')
EARLIEST = re.compile(r'最早|第一次')
ORDINAL = re.compile(r'第\s*([一二三四五六七八九十\d]+)\s*(份|次|個|則)')


def recall_intent(question):
    """The student asks what an earlier plan was ("你剛剛排了什麼？", "之前那份排程是什麼")."""
    return bool(RECALL.search(question) and ASKING.search(question))


def asks_about_task(question, entities):
    """One task is named and no earlier plan is asked for ("P05 有排進今天嗎？"): its record has the answer."""
    named = [entity for entity in entities if entity['type'] == 'task' and (
        entity['title'] in question or re.search(rf'(?<![A-Za-z0-9]){re.escape(entity["entity_id"])}(?![A-Za-z0-9])',
                                                 question, re.I))]
    return bool(named) and not RECALL.search(question)


def replan_intent(question):
    return bool(REPLAN.search(question))


def select_saved_plan(question, plans):
    """(saved plan or None, how). how: 'explicit' (ordinal, answer number, date or budget), 'latest', 'only',
    'missing' (no plans) or 'ambiguous' (several plans and nothing says which)."""
    from tronclass.write_request import date_statements, normalize, number_value, requested_quantities
    if not plans:
        return None, 'missing'
    chosen = []
    for match in ORDINAL.finditer(question):
        number = int(number_value(match.group(1)))
        chosen.append({saved['ref'] for saved in plans
                       if (saved['answer_number'] if match.group(2) == '則' else saved['ref']) == number})
    if EARLIEST.search(question):
        chosen.append({plans[0]['ref']})
    days = {(month, day) for (_, month, day, _), _, _ in date_statements(normalize(question))}
    if days:
        chosen.append({saved['ref'] for saved in plans if tuple(int(part) for part in saved['plan']['date'].split('-')[1:]) in days})
    budgets = requested_quantities(question)[0] & {saved['plan']['time_budget_minutes'] for saved in plans}
    if budgets:
        chosen.append({saved['ref'] for saved in plans if saved['plan']['time_budget_minutes'] in budgets})
    if chosen:
        refs = set.intersection(*chosen)
        if len(refs) == 1:
            return next(saved for saved in plans if saved['ref'] in refs), 'explicit'
        return None, 'ambiguous'
    if LATEST.search(question):
        return plans[-1], 'latest'
    if len(plans) == 1:
        return plans[0], 'only'
    return None, 'ambiguous'


def ambiguous_answer(plans):
    """Several saved plans and the question does not say which: ask, without planning again."""
    def describe(saved):
        plan = saved['plan']
        budget = f'{plan["time_budget_minutes"]} 分鐘' if plan['time_budget_minutes'] is not None else '依已登錄時段'
        names = '、'.join((plan.get('display_names') or {}).get(item['task_id'], item['title'])
                         for item in plan['scheduled']) or '無'
        return f'第 {saved["ref"]} 份：第 {saved["answer_number"]} 則回答（{plan["date"]}，預算 {budget}；已排：{names}）'
    return (f'此聊天室有 {len(plans)} 份排程，無法確定你指的是哪一份：\n\n'
            + '\n'.join(f'- {describe(saved)}' for saved in plans)
            + '\n\n請指明要看哪一份，例如「第1份排程」或「第2則回答的排程」。本輪未重新排程、未修改資料。')


def program_recall(question, model_ref, plans, recomputes=False):
    """What the program decides about a recall, or None to leave the planner's choice alone.

    The planner's recall_plan_ref is no longer the only route: when the question asks for an earlier
    plan the program recalls it itself, asks which one when several could be meant, and lets an
    explicit choice in the question ("第一份") win over a different model choice. With no saved plan
    it only steps in when the planner would recompute one (recomputes: task_plan was called), so a new
    plan is never shown as the earlier one; a reply that quotes the conversation is left alone.
    """
    if not recall_intent(question):
        return None
    saved, how = select_saved_plan(question, plans)
    if model_ref is not None:
        if how == 'explicit' and saved['ref'] != model_ref:
            return dict(ref=saved['ref'], how=how, replan=False,
                        reason=f'問題指定第 {saved["ref"]} 份排程，規劃模型選第 {model_ref} 份；採用問題指定的那份。')
        return None
    if how == 'missing':
        if not recomputes:
            return None
        return dict(ref=0, how=how, replan=replan_intent(question),
                    reason='問題要求回顧先前排程，但規劃模型沒有填 recall_plan_ref；聊天室沒有排程紀錄。')
    if how == 'ambiguous':
        return dict(ref=None, how=how, replan=False,
                    reason='問題要求回顧先前排程，但有多份排程且問題沒有指明；改為請使用者選擇。')
    return dict(ref=saved['ref'], how=how, replan=replan_intent(question),
                reason=f'問題要求回顧先前排程，規劃模型沒有填 recall_plan_ref；程式依問題選定第 {saved["ref"]} 份'
                       f'（{ {"explicit": "問題指定", "latest": "最近一份", "only": "唯一一份"}[how]}）。')
