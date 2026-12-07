"""Render planning facts; do not infer actual execution or future feasibility."""
from tronclass.planning import IMPORTANCE, STATUSES, moment
from tronclass.llm import ModelError
from tronclass.task_presentation import task_labels


def cell(value):
    return str(value).replace('|', '\\|').replace('\r', ' ').replace('\n', ' ') if value is not None else '未提供'


def timestamp(value):
    return moment(value).strftime('%Y-%m-%d %H:%M %z') if value else '無'


def identity(item, names, show_identifiers):
    name = cell(names.get(item['task_id'], item['title']))
    return f'{cell(item["task_id"])}：{name}' if show_identifiers else name


def render_plan(plan, *, show_identifiers=False):
    if 'recorded_progress' not in plan:
        raise ModelError('本機排程工具尚未載入新版進度與時段證據，請重啟應用程式後重送；本輪未修改實際進度。')
    budget = f'{plan["time_budget_minutes"]} 分鐘' if plan['time_budget_minutes'] is not None else '依已登錄時段'
    names = plan.get('display_names') or task_labels(plan['recorded_progress'])
    lines = [f'**{cell(plan["date"])} 預計安排**', '',
             '以下是依已保存待辦產生的計畫。本輪未修改實際進度，也未新增行事曆事件。', '',
             f'已登錄可用時間 {plan["available_minutes"]} 分鐘；'
             f'本次預算 {budget}；'
             f'預計投入 {plan["total_minutes"]} 分鐘；本次可排餘額 {plan["remaining_minutes"]} 分鐘。', '']
    if plan['scheduled']:
        lines += ['| 任務 | 預計開始與結束 | 預計投入 | 假設執行後剩餘 | 排序依據與風險 |',
                  '| --- | --- | --- | --- | --- |']
        for item in plan['scheduled']:
            times = '；'.join(f'{timestamp(s["start_at"])} 至 {timestamp(s["end_at"])}' for s in item['segments'])
            facts = (f'截止：{timestamp(item["deadline"])}；重要性：{IMPORTANCE[item["importance"]]}；'
                     f'前置任務：{", ".join(cell(key if show_identifiers else names.get(key, "未能辨識的前置任務")) for key in item["dependencies"]) or "無"}。{cell(item["reason"])}')
            if item['late']:
                facts += ' 預計結束晚於截止時間。'
            if item['deadline_at_risk']:
                facts += ' 截止當天仍有未排完工時，存在逾期風險。'
            partial = '（部分）' if item['partial'] else ''
            lines.append(f'| {identity(item, names, show_identifiers)} | {times} | {item["minutes"]} 分鐘{partial} | '
                         f'{item["remaining_after_plan"]} 分鐘 | {facts} |')
    else:
        lines.append('本次沒有可排入的任務。')
    lines += ['', '**未安排的任務**', '']
    if plan['unscheduled']:
        lines += ['| 任務 | 已保存剩餘工時 | 截止時間 | 未安排原因 |', '| --- | --- | --- | --- |']
        for item in plan['unscheduled']:
            reason = f'{STATUSES[item["status"]]}；{cell(item["reason"])}'
            future = item.get('future_capacity')
            if future:
                reason += (f' 本次日期之後（{timestamp(future["start_at"])}）至截止前，'
                           f'已登錄可用 {future["registered_minutes"]} 分鐘；'
                           f'本任務目前需 {cell(future["needed_minutes"])} 分鐘。')
                if future['status'] == 'insufficient_registered_time':
                    reason += ' 若留待之後處理，已登錄時段不足。'
                reason += ' 尚未驗證其他任務共用時段及前置工作，不能保證截止前可完成。'
            lines.append(f'| {identity(item, names, show_identifiers)} | {cell(item["remaining_minutes"])} 分鐘 | '
                         f'{timestamp(item["deadline"])} | {reason} |')
    else:
        lines.append('沒有未安排的待辦。')
    lines += ['', '**目前已保存的實際進度**', '',
              '| 任務 | 已記錄投入 | 已保存剩餘估計 | 狀態 | 剩餘工作說明 |',
              '| --- | --- | --- | --- | --- |']
    for item in plan['recorded_progress']:
        lines.append(f'| {identity(item, names, show_identifiers)} | {item["completed_minutes"]} 分鐘 | '
                     f'{cell(item["remaining_minutes"])} 分鐘 | {STATUSES[item["status"]]} | '
                     f'{cell(item["progress_note"])} |')
    if not plan['recorded_progress']:
        lines.append('| 無已登錄任務 | — | — | — | — |')
    lines += ['', '「假設執行後剩餘」是預測，尚未保存為實際進度。'
              '投入 0 分鐘只表示未記錄投入，不能據此推論從未開始或沒有完成工作；完成狀態另列於表中。', '',
              '依據：本輪排程工具回傳的時段、任務、工時、狀態、排序原因與可用時間；完整識別碼可在來源與工具紀錄查看。']
    return '\n'.join(lines)
