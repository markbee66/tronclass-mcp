"""Resolve dated class lists using the school calendar and enrolled course records."""
from datetime import date, timedelta
import re

WEEKDAYS = '一二三四五六日'
REQUEST = re.compile(
    r'(?:我想問你?|想請問你?|請問你?|幫我(?:看一下|查一下|查)?)?我?(?:的)?'
    r'(?:課表|上課時間|有課嗎|有沒有課|要上課嗎|有幾(?:堂|門|節)課|'
    r'(?:有|要上|上|有要上)(?:什麼|哪些|哪幾門|哪幾堂)課(?:程)?(?:要上)?|幾點上課)')


def matches(scope):
    return scope.start and not scope.cutoff and not scope.budget and REQUEST.fullmatch(scope.text)


def relevant_notices(notices, day):
    for notice in notices:
        text = notice['title'] + ' ' + notice['content']
        change = re.search(r'調課|補課|停課|改期|不上課|改為線上|換教室|更換教室', text)
        dates = re.findall(r'(?<!\d)(?:(\d{4})[-/年])?(\d{1,2})[/月-](\d{1,2})(?!\d)', text)
        on_day = any((not y or int(y) == day.year) and (int(m), int(d)) == (day.month, day.day)
                     for y, m, d in dates)
        if (change and (not dates or on_day)) or (on_day and re.search(r'考試|期中考|期末考|小考', text)):
            yield notice


async def timetable(scope, courses, reader):
    async def fetch(tool):
        return (await reader.call(tool, {'course_id': None}))['records']

    term = {row['key']: row['value'] for row in await fetch('semester')}
    closures = {row['date']: row['reason'] for row in await fetch('no_class_days')}
    notices = await fetch('announcements')
    try:
        first = date.fromisoformat(term['week1_monday'])
        stop = first + timedelta(weeks=int(term['total_weeks']))
        periods = [(c, date.fromisoformat(c['start_date']), date.fromisoformat(c['end_date']))
                   for c in courses]
    except (KeyError, TypeError, ValueError, OverflowError):
        return None
    if first.weekday() or stop <= first or any(c.get('weekday') not in tuple(WEEKDAYS) or a > b
                                              for c, a, b in periods):
        return None
    lines, selected, sources = [], {}, {}
    for offset in range((scope.end - scope.start).days + 1):
        day = scope.start + timedelta(days=offset)
        weekday = WEEKDAYS[day.weekday()]
        lines.append(f'**{day}（星期{weekday}）**')
        if not first <= day < stop:
            lines.append('超出目前學期的教學週，無法確認當天課表。')
            continue
        if str(day) in closures:
            lines.append('全校停課：' + closures[str(day)])
            sources[str(day)] = dict(tool='no_class_days', section='no_class_days', id=str(day),
                                     course_id=None, title=closures[str(day)])
            continue
        daily = [c for c, a, b in periods if a <= day <= b and c['weekday'] == weekday]
        if not daily:
            lines.append('依例行課表，當天沒有排課。')
        else:
            lines.append(f'例行課表共 {len(daily)} 堂課。')
            for c in sorted(daily, key=lambda row: row.get('time') or ''):
                selected[c['course_id']] = c
                lines.append(f"- {c.get('time') or '時間待確認'}｜{c['name']}｜{c.get('room') or '地點待確認'}")
        for n in relevant_notices(notices, day):
            lines.append(f"- 請以公告為準：**{n['title']}**　{n['content']}")
            sources[n['announcement_id']] = dict(tool='announcements', section='announcements',
                id=n['announcement_id'], course_id=n['course_id'], title=n['title'])
    return dict(answer='\n\n'.join(lines), records=list(selected.values()), dataset='courses',
                extra_sources=list(sources.values()), routing=dict(intent='timetable',
                start=str(scope.start), end=str(scope.end)))
