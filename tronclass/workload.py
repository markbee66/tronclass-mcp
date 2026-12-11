"""Workload overview from saved tasks and registered time; a capacity check, not a schedule."""
from datetime import timedelta

from tronclass.planning import moment, normalize_task, registered_intervals

HORIZON_DAYS = 7


def minutes_between(availability, begin, end):
    return sum(int((b - a).total_seconds() // 60) for a, b in registered_intervals(availability, begin, end))


def task_risks(tasks, availability, reference_time):
    """Classify each open task by comparing saved remaining work with registered time.

    For a task due at D, every open task due no later than D competes for the
    registered time between now and D. Dependencies and actual execution are not
    considered, so "ok" means only that registered time is not already short.
    """
    now = moment(reference_time)
    open_tasks = [normalize_task(t) for t in tasks if t['status'] != 'done']
    risks = {}
    for task in open_tasks:
        if task['remaining_minutes'] is None:
            risks[task['task_id']] = 'needs_estimate'
            continue
        if not task['deadline']:
            risks[task['task_id']] = 'no_deadline'
            continue
        due = moment(task['deadline'])
        if due <= now:
            risks[task['task_id']] = 'overdue'
            continue
        demand = sum(other['remaining_minutes'] or 0 for other in open_tasks
                     if other['deadline'] and now < moment(other['deadline']) <= due)
        capacity = minutes_between(availability, now, due)
        risks[task['task_id']] = 'at_risk' if demand > capacity else 'ok'
    return risks


def workload_summary(tasks, availability, reference_time, horizon_days=HORIZON_DAYS):
    now = moment(reference_time)
    horizon = now + timedelta(days=horizon_days)
    open_tasks = [normalize_task(t) for t in tasks if t['status'] != 'done']
    risks = task_risks(tasks, availability, reference_time)
    due_soon = [t for t in open_tasks if t['deadline'] and now < moment(t['deadline']) <= horizon]
    return dict(
        reference_time=reference_time, horizon_days=horizon_days,
        open_tasks=len(open_tasks),
        remaining_minutes=sum(t['remaining_minutes'] for t in open_tasks if t['remaining_minutes'] is not None),
        unestimated_tasks=sum(t['remaining_minutes'] is None for t in open_tasks),
        due_soon_minutes=sum(t['remaining_minutes'] or 0 for t in due_soon),
        available_minutes=minutes_between(availability, now, horizon),
        overdue=[key for key, value in risks.items() if value == 'overdue'],
        at_risk=[key for key, value in risks.items() if value == 'at_risk'],
        risks=risks,
    )
