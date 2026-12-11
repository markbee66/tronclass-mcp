"""Workload analysis from saved tasks and registered time.

A capacity check with reasons, not a schedule: it never changes saved progress
and "no issue" only means registered time is not already short.
"""
from datetime import date as calendar_date, datetime, time, timedelta

from tronclass.planning import dependency_chain, moment, normalize_task, registered_intervals
from tronclass.task_presentation import task_labels

HORIZON_DAYS = 7
# Order used for the issue list of each task and for its single risk code.
ISSUES = ('overdue', 'waiting', 'needs_estimate', 'zero_remaining', 'blocked_by_dependency',
          'no_availability', 'insufficient_time')
WORKLOAD_FIELD_SEMANTICS = {
    'remaining_minutes': dict(value_kind='saved_estimate', description='範圍內待辦已保存的剩餘工時合計，缺工時的任務未計入。'),
    'required_minutes': dict(value_kind='capacity_demand', description='範圍內待辦連同未完成前置任務共需的已知工時。'),
    'available_minutes': dict(value_kind='registered_time', description='情境時間至範圍結束已登錄的可用分鐘，重疊時段只算一次。'),
    'gap_minutes': dict(value_kind='capacity_gap', description='共需工時超過已登錄時間的分鐘；零代表時間總量不短缺，不代表一定能完成。'),
    'checkpoints[].shortfall_minutes': dict(value_kind='capacity_gap', description='到該截止時間前，需完成的工作超過已登錄時間的分鐘。'),
    'tasks[].issues': dict(value_kind='analysis', description='無法如期完成或目前無法安排的原因代碼；空陣列只代表時間總量足夠。'),
}


def minutes_between(availability, begin, end):
    return sum(int((b - a).total_seconds() // 60) for a, b in registered_intervals(availability, begin, end))


def analysis_end(reference_time, until=None, horizon_days=HORIZON_DAYS):
    """A YYYY-MM-DD range ends after that whole day; None means the default horizon."""
    now = moment(reference_time)
    if until is None:
        return now + timedelta(days=horizon_days)
    if len(until) == 10:
        day = calendar_date.fromisoformat(until)
        return datetime.combine(day, time.min, tzinfo=now.tzinfo) + timedelta(days=1)
    return moment(until)


def required_work(items, key, complete):
    """Unfinished tasks whose work must happen before `key` can finish, itself included."""
    seen, stack = set(), [key]
    while stack:
        current = stack.pop()
        if current in seen or current in complete or current not in items:
            continue
        seen.add(current)
        stack.extend(items[current]['dependencies'])
    return seen


def workload_analysis(tasks, availability, reference_time, until=None):
    now = moment(reference_time)
    end = analysis_end(reference_time, until)
    if end <= now:
        raise ValueError('分析範圍的結束時間需晚於情境時間。')
    items = {t['task_id']: normalize_task(t) for t in tasks}
    complete = {k for k, t in items.items() if t['status'] == 'done'}
    due = {k: moment(t['deadline']) for k, t in items.items() if t['deadline']}
    open_ids = [k for k in items if k not in complete]
    in_scope = sorted((k for k in open_ids if k in due and due[k] <= end), key=lambda k: (due[k], k))
    overdue = [k for k in in_scope if due[k] <= now]
    upcoming = [k for k in in_scope if due[k] > now]

    def demand(keys):
        work = set().union(*(required_work(items, k, complete) for k in keys))
        known = sum(items[k]['remaining_minutes'] for k in work if items[k]['remaining_minutes'] is not None)
        return work, known

    # Overdue work still has to be done, so it uses capacity before every later deadline.
    checkpoints, by_deadline = [], {}
    for deadline in sorted({due[k] for k in upcoming}):
        work, required = demand(overdue + [k for k in upcoming if due[k] <= deadline])
        capacity = minutes_between(availability, now, deadline)
        by_deadline[deadline] = dict(
            deadline=deadline.isoformat(), task_ids=[k for k in upcoming if due[k] == deadline],
            required_minutes=required, available_minutes=capacity,
            shortfall_minutes=max(0, required - capacity),
            unestimated_task_ids=sorted(k for k in work if items[k]['remaining_minutes'] is None))
        checkpoints.append(by_deadline[deadline])

    rows = []
    for key in in_scope:
        task = items[key]
        issues = set()
        if key in overdue:
            issues.add('overdue')
        if task['status'] == 'waiting':
            issues.add('waiting')
        if task['remaining_minutes'] is None:
            issues.add('needs_estimate')
        elif task['remaining_minutes'] == 0:
            issues.add('zero_remaining')
        blocked_by = [dep for dep in task['dependencies'] if dep not in complete
                      and (dep not in items or dependency_chain(items, dep, complete) is None)]
        if blocked_by:
            issues.add('blocked_by_dependency')
        point = by_deadline.get(due[key])
        if point and point['shortfall_minutes']:
            issues.add('no_availability' if point['available_minutes'] == 0 else 'insufficient_time')
        _, own = demand([key])
        rows.append(dict(
            task_id=key, title=task['title'], deadline=task['deadline'], status=task['status'],
            remaining_minutes=task['remaining_minutes'], required_minutes=own,
            available_minutes=point['available_minutes'] if point else None,
            shortfall_minutes=point['shortfall_minutes'] if point else 0,
            issues=[name for name in ISSUES if name in issues], blocked_by=blocked_by))

    work, required = demand(in_scope)
    available = minutes_between(availability, now, end)
    return dict(
        reference_time=reference_time, until=end.isoformat(),
        scope='截止時間在分析範圍內（含已逾期）的未完成待辦；無截止時間的待辦另列，不計入時間缺口。',
        open_tasks=len(in_scope),
        remaining_minutes=sum(items[k]['remaining_minutes'] for k in in_scope if items[k]['remaining_minutes'] is not None),
        required_minutes=required, available_minutes=available,
        gap_minutes=max(0, required - available), spare_minutes=max(0, available - required),
        checkpoints=checkpoints,
        first_shortfall=next((c for c in checkpoints if c['shortfall_minutes']), None),
        tasks=rows,
        waiting_task_ids=sorted(k for k in work if items[k]['status'] == 'waiting'),
        unestimated_task_ids=sorted(k for k in work if items[k]['remaining_minutes'] is None),
        no_deadline_task_ids=[k for k in open_ids if k not in due],
        later_task_ids=[k for k in open_ids if k in due and due[k] > end],
        display_names=task_labels(items.values()),
        field_semantics=WORKLOAD_FIELD_SEMANTICS,
        note='這是截止前的容量檢查，不是排程；不代表已安排時段，也不保證可如期完成。',
    )


def risk_code(row):
    issues = row['issues']
    for code in ('overdue', 'needs_estimate'):
        if code in issues:
            return code
    if 'insufficient_time' in issues or 'no_availability' in issues:
        return 'at_risk'
    if 'blocked_by_dependency' in issues:
        return 'blocked'
    if 'waiting' in issues:
        return 'waiting'
    return 'ok'


def task_capacity(tasks, availability, reference_time):
    """Per open task, over every deadline: risk code, issue codes and the shortfall at its deadline."""
    now = moment(reference_time)
    open_tasks = [normalize_task(t) for t in tasks if t['status'] != 'done']
    deadlines = [moment(t['deadline']) for t in open_tasks if t['deadline']]
    until = max([*deadlines, now + timedelta(minutes=1)]).isoformat()
    rows = {row['task_id']: dict(risk=risk_code(row), issues=row['issues'], shortfall_minutes=row['shortfall_minutes'],
                                 blocked_by=row['blocked_by'])
            for row in workload_analysis(tasks, availability, reference_time, until)['tasks']}
    no_deadline = dict(risk='no_deadline', issues=[], shortfall_minutes=0, blocked_by=[])
    return {task['task_id']: rows.get(task['task_id'], no_deadline) for task in open_tasks}


def task_risks(tasks, availability, reference_time):
    """One risk code per open task, over every deadline; same rules as the analysis."""
    return {key: row['risk'] for key, row in task_capacity(tasks, availability, reference_time).items()}


def workload_summary(tasks, availability, reference_time, horizon_days=HORIZON_DAYS):
    now = moment(reference_time)
    horizon = now + timedelta(days=horizon_days)
    open_tasks = [normalize_task(t) for t in tasks if t['status'] != 'done']
    risks = task_risks(tasks, availability, reference_time)
    analysis = workload_analysis(tasks, availability, reference_time, horizon.isoformat())
    due_soon = [t for t in open_tasks if t['deadline'] and now < moment(t['deadline']) <= horizon]
    return dict(
        reference_time=reference_time, horizon_days=horizon_days,
        open_tasks=len(open_tasks),
        remaining_minutes=sum(t['remaining_minutes'] for t in open_tasks if t['remaining_minutes'] is not None),
        unestimated_tasks=sum(t['remaining_minutes'] is None for t in open_tasks),
        waiting_tasks=sum(t['status'] == 'waiting' for t in open_tasks),
        due_soon_minutes=sum(t['remaining_minutes'] or 0 for t in due_soon),
        available_minutes=analysis['available_minutes'],
        gap_minutes=analysis['gap_minutes'],
        overdue=[key for key, value in risks.items() if value == 'overdue'],
        at_risk=[key for key, value in risks.items() if value == 'at_risk'],
        risks=risks,
    )
