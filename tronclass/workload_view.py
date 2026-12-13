"""Render a workload analysis; never claims a schedule or saved progress.

`workload_view` is the single description shared by the chat answer (Markdown)
and the planner tab (Streamlit tables), like `plan_view` for schedules.
"""
from tronclass.i18n import tr
from tronclass.plan_response import cell, markdown_table, timestamp
from tronclass.planning import STATUSES

# Wording shared with the schedule's unscheduled reasons where they mean the same thing.
ISSUE_TEXT = {
    'overdue': '已超過截止時間。',
    'waiting': '任務目前等待中。',
    'needs_estimate': '缺少預估工時，請補上剩餘分鐘數。',
    'zero_remaining': '剩餘工時為零，請確認是否完成或補上後續工作。',
    'blocked_by_dependency': '前置任務尚未完成、缺少紀錄或形成循環。',
    'no_availability': '截止前沒有已登錄的可用時段。',
    'insufficient_time': '截止前已登錄時間不足。',
}


def minutes_text(value, lang):
    return tr('{minutes} 分鐘', lang, minutes=cell(value, lang))


def workload_view(analysis, *, lang='zh', names=None, show_identifiers=False):
    names = names or analysis.get('display_names') or {}

    def name(key):
        if key not in names:
            return cell(key, lang) if show_identifiers else tr('未能辨識的前置任務', lang)
        label = cell(names[key], lang)
        return f'{cell(key, lang)}：{label}' if show_identifiers else label

    def listing(keys):
        return tr('、', lang).join(name(key) for key in keys) or tr('無', lang)

    first = analysis['first_shortfall']
    view = dict(
        title=tr('工作負擔分析（至 {until}）', lang, until=timestamp(analysis['until'], lang)),
        notice=tr('依已保存的待辦與已登錄時段做截止前容量檢查，不是排程；本輪未修改任何資料。', lang),
        totals=tr('範圍內剩餘工時 {remaining} 分鐘，連同前置任務共需 {required} 分鐘；已登錄可用 {available} 分鐘；時間缺口 {gap} 分鐘。',
                  lang, remaining=analysis['remaining_minutes'], required=analysis['required_minutes'],
                  available=analysis['available_minutes'], gap=analysis['gap_minutes']),
        shortfall=(tr('最早在 {deadline} 前出現缺口：需 {required} 分鐘，已登錄 {available} 分鐘，缺 {shortfall} 分鐘。', lang,
                      deadline=timestamp(first['deadline'], lang), required=first['required_minutes'],
                      available=first['available_minutes'], shortfall=first['shortfall_minutes'])
                   if first else tr('各截止時間前的已登錄時間足以涵蓋需完成的已知工時。', lang)),
        rows=[],
        lists=[
            (tr('等待中', lang), listing(analysis['waiting_task_ids'])),
            (tr('缺剩餘工時（未計入）', lang), listing(analysis['unestimated_task_ids'])),
            (tr('無截止時間（不計入缺口）', lang), listing(analysis['no_deadline_task_ids'])),
            (tr('範圍之後才截止', lang), listing(analysis['later_task_ids'])),
        ],
        footnote=tr('時間足夠只代表已登錄時間的總量不短缺，不代表已安排時段或保證完成；實際先後請用任務排序。', lang),
    )
    for row in analysis['tasks']:
        parts = [tr(ISSUE_TEXT[issue], lang) for issue in row['issues']]
        if row['blocked_by']:
            parts.append(tr('受阻於：{tasks}。', lang, tasks=listing(row['blocked_by'])))
        if row['shortfall_minutes'] and {'insufficient_time', 'no_availability'} & set(row['issues']):
            parts.append(tr('缺 {minutes} 分鐘。', lang, minutes=row['shortfall_minutes']))
        reason = ' '.join(parts) or tr('截止前已登錄時間足夠。', lang)
        view['rows'].append(dict(task_id=row['task_id'], reason_text=reason, display={
            tr('任務', lang): name(row['task_id']),
            tr('截止', lang): timestamp(row['deadline'], lang),
            tr('狀態', lang): tr(STATUSES[row['status']], lang),
            tr('已保存剩餘工時', lang): minutes_text(row['remaining_minutes'], lang),
            tr('連同前置任務共需', lang): minutes_text(row['required_minutes'], lang),
            tr('截止前已登錄', lang): minutes_text(row['available_minutes'], lang),
            tr('無法如期完成或安排的原因', lang): reason,
        }))
    return view


def render_workload(analysis, *, lang='zh', show_identifiers=False):
    view = workload_view(analysis, lang=lang, show_identifiers=show_identifiers)
    lines = [f'**{view["title"]}**', '', view['notice'], '', view['totals'], '', view['shortfall'], '']
    rows = [row['display'] for row in view['rows']]
    lines += markdown_table(rows) if rows else [tr('範圍內沒有未完成的待辦。', lang)]
    lines.append('')
    lines += [f'- {label}：{value}' if lang != 'en' else f'- {label}: {value}' for label, value in view['lists']]
    lines += ['', view['footnote']]
    return '\n'.join(lines)
