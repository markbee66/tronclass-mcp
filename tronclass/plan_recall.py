"""Plans saved in a chat room's own records, for recalling them without planning again."""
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
