"""Render planning facts; do not infer actual execution or future feasibility.

`plan_view` is the single description of a plan shared by the chat answer
(Markdown) and the planner tab (Streamlit tables), so both keep the same
separation between predicted allocation and saved progress.
"""
import re

from tronclass.i18n import tr
from tronclass.planning import IMPORTANCE, STATUSES, moment
from tronclass.llm import ModelError
from tronclass.task_presentation import task_labels

GOAL_REASON = re.compile(r'關聯學習目標：(.+?)。')
UNSCHEDULED_REASONS = (
    '前置任務尚未完成、缺少紀錄或形成循環。', '任務目前等待中。', '缺少預估工時，請補上剩餘分鐘數。',
    '剩餘工時為零，請確認是否完成或補上後續工作。', '剩餘可用時間不足。',
)


def cell(value, lang='zh'):
    if value is None:
        return tr('未提供', lang)
    return str(value).replace('|', '\\|').replace('\r', ' ').replace('\n', ' ')


def timestamp(value, lang='zh'):
    return moment(value).strftime('%Y-%m-%d %H:%M') if value else tr('無', lang)


def clock(value):
    return moment(value).strftime('%H:%M')


def minutes(value, lang):
    return tr('{minutes} 分鐘', lang, minutes=cell(value, lang))


def identity(item, names, show_identifiers, lang='zh'):
    name = cell(names.get(item['task_id'], item['title']), lang)
    return f'{cell(item["task_id"], lang)}：{name}' if show_identifiers else name


def scheduled_reason(item, lang):
    """Planning writes Chinese reasons; English is rebuilt from the same plan fields."""
    if lang != 'en':
        return item['reason']
    parts = ['Ordered among tasks that can run now, by deadline, dependency urgency and importance.']
    if item['dependencies']:
        parts.append('Prerequisites are only expected to finish earlier in this plan; their saved status is unchanged.')
    if goals := GOAL_REASON.search(item['reason']):
        parts.append(f'Linked learning goal: {goals.group(1)}.')
    if item['partial']:
        parts.append(f'{item["minutes"]} min now; {item["remaining_after_plan"]} min still needed afterwards.')
    return ' '.join(parts)


def plan_view(plan, *, lang='zh', show_identifiers=False, names=None, recalled=None):
    """`recalled` is the answer number when an earlier, saved plan is shown again."""
    if 'recorded_progress' not in plan:
        raise ModelError('本機排程工具尚未載入新版進度與時段證據，請重啟應用程式後重送；本輪未修改實際進度。')
    # The plan's own display names are Chinese; the interface passes labels in its language.
    names = names or plan.get('display_names') or task_labels(plan['recorded_progress'], lang=lang)
    budget = minutes(plan['time_budget_minutes'], lang) if plan['time_budget_minutes'] is not None else tr('依已登錄時段', lang)
    view = dict(
        title=tr('{date} 預計安排', lang, date=cell(plan['date'], lang)),
        notice=tr('以下是依已保存待辦產生的計畫。本輪未修改實際進度，也未新增行事曆事件。', lang),
        totals=tr('已登錄可用時間 {available} 分鐘；本次預算 {budget}；預計投入 {planned} 分鐘；本次可排餘額 {left} 分鐘。', lang,
                  available=plan['available_minutes'], budget=budget, planned=plan['total_minutes'],
                  left=plan['remaining_minutes']),
        scheduled=[], unscheduled=[], progress=[], warnings=[],
        footnote=tr('「假設執行後剩餘」是預測，尚未保存為實際進度。投入 0 分鐘只表示未記錄投入，'
                    '不能據此推論從未開始或沒有完成工作；完成狀態另列於表中。', lang),
        basis=tr('依據：本輪排程工具回傳的時段、任務、工時、狀態、排序原因與可用時間；完整識別碼可在來源與工具紀錄查看。', lang),
        progress_title=tr('目前已保存的實際進度', lang),
    )
    if recalled is not None:
        view.update(
            notice=tr('引用第 {number} 則回答的原排程，未重新排程、未修改資料。表中工時與進度是當時保存的值，之後可能已更新。',
                      lang, number=recalled),
            basis=tr('依據：第 {number} 則回答保存的排程工具紀錄；完整內容可在該則回答的來源與工具紀錄查看。',
                     lang, number=recalled),
            progress_title=tr('當時保存的實際進度', lang))
    for item in plan['scheduled']:
        task = identity(item, names, show_identifiers, lang)
        risk = ' '.join([*([tr('預計結束晚於截止時間。', lang)] if item['late'] else []),
                         *([tr('截止當天仍有未排完工時，存在逾期風險。', lang)] if item['deadline_at_risk'] else [])])
        if risk:
            view['warnings'].append(tr('{task}：{risk}', lang, task=task, risk=risk))
        dependencies = ', '.join(cell(key if show_identifiers else names.get(key, tr('未能辨識的前置任務', lang)), lang)
                                 for key in item['dependencies']) or tr('無', lang)
        view['scheduled'].append({
            tr('任務', lang): task,
            tr('預計時段', lang): '; '.join(f'{clock(s["start_at"])}–{clock(s["end_at"])}' for s in item['segments']),
            tr('預計投入', lang): minutes(item['minutes'], lang) + (tr('（部分）', lang) if item['partial'] else ''),
            tr('假設執行後剩餘', lang): minutes(item['remaining_after_plan'], lang),
            tr('截止', lang): timestamp(item['deadline'], lang),
            tr('風險', lang): risk or tr('無', lang),
            tr('排序依據', lang): tr('重要性：{importance}；前置任務：{dependencies}。{reason}', lang,
                                    importance=tr(IMPORTANCE[item['importance']], lang), dependencies=dependencies,
                                    reason=cell(scheduled_reason(item, lang), lang)),
        })
    for item in plan['unscheduled']:
        reason = item['reason']
        reason = tr('{status}；{reason}', lang, status=tr(STATUSES[item['status']], lang),
                    reason=cell(tr(reason, lang) if reason in UNSCHEDULED_REASONS else reason, lang))
        if future := item.get('future_capacity'):
            reason += ' ' + tr('本次日期之後（{start}）至截止前，已登錄可用 {registered} 分鐘；本任務目前需 {needed} 分鐘。', lang,
                               start=timestamp(future['start_at'], lang), registered=future['registered_minutes'],
                               needed=cell(future['needed_minutes'], lang))
            if future['status'] == 'insufficient_registered_time':
                reason += ' ' + tr('若留待之後處理，已登錄時段不足。', lang)
            reason += ' ' + tr('尚未驗證其他任務共用時段及前置工作，不能保證截止前可完成。', lang)
        view['unscheduled'].append({
            tr('任務', lang): identity(item, names, show_identifiers, lang),
            tr('已保存剩餘工時', lang): minutes(item['remaining_minutes'], lang),
            tr('截止', lang): timestamp(item['deadline'], lang),
            tr('未安排原因', lang): reason,
        })
    for item in plan['recorded_progress']:
        view['progress'].append({
            tr('任務', lang): identity(item, names, show_identifiers, lang),
            tr('已記錄投入', lang): minutes(item['completed_minutes'], lang),
            tr('已保存剩餘估計', lang): minutes(item['remaining_minutes'], lang),
            tr('狀態', lang): tr(STATUSES[item['status']], lang),
            tr('剩餘工作說明', lang): cell(item['progress_note'], lang),
        })
    return view


def markdown_table(rows):
    header = list(rows[0])
    return ['| ' + ' | '.join(header) + ' |', '| ' + ' | '.join('---' for _ in header) + ' |',
            *('| ' + ' | '.join(str(row[key]) for key in header) + ' |' for row in rows)]


def render_plan(plan, *, show_identifiers=False, lang='zh', recalled=None):
    view = plan_view(plan, lang=lang, show_identifiers=show_identifiers, recalled=recalled)
    lines = [f'**{view["title"]}**', '', view['notice'], '', view['totals'], '']
    lines += markdown_table(view['scheduled']) if view['scheduled'] else [tr('本次沒有可排入的任務。', lang)]
    lines += ['', f'**{tr("未安排的任務", lang)}**', '']
    lines += markdown_table(view['unscheduled']) if view['unscheduled'] else [tr('沒有未安排的待辦。', lang)]
    lines += ['', f'**{view["progress_title"]}**', '']
    lines += markdown_table(view['progress'] or [{
        tr('任務', lang): tr('無已登錄任務', lang), tr('已記錄投入', lang): '—', tr('已保存剩餘估計', lang): '—',
        tr('狀態', lang): '—', tr('剩餘工作說明', lang): '—'}])
    lines += ['', view['footnote'], '', view['basis']]
    return '\n'.join(lines)
