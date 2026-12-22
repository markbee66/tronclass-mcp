"""Deterministic answers from read-only MCP results."""
import re
from dataclasses import replace
from datetime import datetime, timedelta
from tronclass.planning import registered_intervals
from tronclass.read_request import extract
from tronclass.workload_view import render_workload
from tronclass.semantic import classify
from tronclass import timetable

from tronclass.homework_facts import build_homework_facts
from tronclass.plan_response import render_plan
from tronclass.llm import ModelError

VERSION = 'direct-course-lookup:v9'

LIST_TOOLS = {'作業': 'assignments', '公告': 'announcements', '測驗': 'quizzes', '教材': 'learning_materials'}


def course_list(text, courses):
    matches = []
    for course in courses:
        name = re.escape(re.sub(r'\s+', '', course['name']))
        match = re.fullmatch(name + r'的?(?:有(?:哪些|什麼)(作業|公告|測驗|教材)|(作業|公告|測驗|教材)(?:有哪些|清單))', text)
        if match:
            noun = match[1] or match[2]
            matches.append((course, noun, LIST_TOOLS[noun]))
    return matches[0] if len(matches) == 1 else None


def list_answer(course, noun, records):
    if any(row.get('course_id') != course['course_id'] or not row.get('title') for row in records):
        raise ModelError('清單缺少標題或課程範圍不符。')
    return f"{course['name']}的{noun}共 {len(records)} 筆。" + ''.join(f"\n- {row['title']}" for row in records)


def previous_course(history, courses):
    previous = next((m['content'] for m in reversed(history) if m['role'] == 'user'), '')
    named = [c for c in courses if c['name'] in previous]
    return named[0] if len(named) == 1 else None


def verified_followup(request, courses, focus, calls):
    # A pending selection must never be resolved by the model alone.
    if focus.get('candidates') or len(calls) != 1:
        return None
    course = previous_course(request.history, courses)
    if not course:
        return None
    text = re.sub(r'\s+', '', request.question).rstrip('？?。')
    if not text.startswith(('那門課', '這門課')):
        return None
    text = re.sub(r'^(?:那|這)門課', course['name'], text)
    spec = course_list(text, [course])
    if spec and calls[0]['tool'] == spec[2] and calls[0]['course_id'] == course['course_id']:
        return spec
    return None

OVERVIEW = re.compile(r'我?(?:現在|目前)?還?(?:應該|該|需要|要)(?:完成|做|處理)(?:什麼|哪些事|哪些事情)')

PENDING = re.compile(
    r'我?還?(?:'
    r'(?:要|需要|應該|該)(?:完成|做|交|繳交)(?:什麼|哪些)作業|'
    r'(?:有)?(?:什麼|哪些)作業(?:還|尚)?(?:沒交|沒繳|未繳交?|未完成|沒完成|(?:要|需要)(?:完成|做|交)的?)|'
    r'(?:有)?(?:什麼|哪些)(?:未繳交?|沒交|未完成)的?作業|未繳作業(?:清單)?)')


def pending_list(courses, assignments, reference_time, scope, *, due_only=False):
    facts = build_homework_facts([{'tool': 'course_work', 'records': assignments}], reference_time)
    if not facts:
        return None
    names = {r['course_id']: r['name'] for r in courses}
    raw = {(r['course_id'], r['assignment_id']): r for r in assignments}
    notices = {(n['course_id'], n['announcement_id']): n for a in assignments for n in a['announcements'] if n['course_id'] == a['course_id']}
    if len(raw) != len(assignments) or any(cid not in names for cid, _ in raw):
        raise ModelError('作業重複或課程範圍不一致，無法確認清單。')
    now = datetime.fromisoformat(reference_time)
    counts = facts['counts']
    lines = [f"截至 {now:%Y-%m-%d %H:%M}，課程作業未繳 {counts['unsubmitted']} 筆，繳交狀態不明 {counts['unknown']} 筆。",
             '依繳交紀錄整理，未繳不一定代表沒做完。課程清單與個人待辦分開計算。']
    target = '今天到期'
    if scope.start:
        span = str(scope.start) if scope.start == scope.end else f'{scope.start} 至 {scope.end}'
        target = span + ' 到期'
    groups = {key: [] for key in (target, '已逾期', '期限待確認', '其他日期到期', '繳交狀態不明')}
    records = []
    for item in facts['assignments']:
        cid, aid = item['course_id'], item['assignment_id']
        row = raw[cid, aid]
        notice = notices.get((cid, item['deadline_source_id']))
        records.append({**item, 'course_name': names[cid], 'notice': notice, 'note': row.get('note')})
        if item['submission_state'] == 'submitted':
            continue
        stamp = item['comparison_time']
        due = datetime.fromisoformat(stamp) if stamp else None
        if due and now.tzinfo and due.tzinfo:
            due = due.astimezone(now.tzinfo)
        group = '期限待確認'
        if item['submission_state'] == 'unknown':
            group = '繳交狀態不明'
        elif due and scope.start and scope.start <= due.date() <= scope.end:
            group = target
        elif due_only and due and not (scope.cutoff and item['deadline_status'] == 'overdue'):
            continue
        elif item['deadline_status'] == 'overdue':
            group = '已逾期'
        elif not scope.start and (item['deadline_status'] == 'due_today_time_unknown' or
                                  (due and due.date() == now.date())):
            group = target
        elif due:
            group = '其他日期到期'
        label = f"{names[cid]}｜{item['title']}"
        if due:
            label += f'（{due:%Y-%m-%d %H:%M}）'
        if group == target and item['deadline_status'] == 'overdue':
            label += '（已逾期）'
        if notice:
            label += '  \n  公告原文：' + notice['content']
        elif row.get('note'):
            label += '  \n  備註：' + row['note']
        groups[group].append((due.isoformat() if due else '', label))
    if scope.start and groups[target]:
        lines.insert(0, f'{span} 到期且未繳的作業有 {len(groups[target])} 筆。')
    if scope.start and not groups[target]:
        lines.insert(0, f'目前查不到確定在 {span} 到期的未繳作業。')
    if scope.cutoff:
        boundary = scope.end + timedelta(days=1)
        lines.insert(0, f'「{scope.cutoff}」按 {boundary} 計算，查到 {scope.end} 為止，不含 {boundary} 當天。先前逾期的未繳作業另列。')
    for heading, entries in groups.items():
        if entries:
            lines.append('**' + heading + '**\n' + '\n'.join('- ' + label for _, label in sorted(entries)))
    return {'answer': '\n\n'.join(lines), 'dataset': 'assignments', 'records': records, 'homework_facts': facts}


def task_deadlines(records, end, now, names=None, *, start=None):
    scheduled, undated, included = [], [], []
    for row in records:
        if row['status'] == 'done':
            continue
        title = (names or {}).get(row['task_id'], row['title'])
        label = title + {'waiting': '（等待中）', 'in_progress': '（進行中）'}.get(row['status'], '')
        if not row.get('deadline'):
            if start:
                continue
            undated.append(label)
            included.append(row)
            continue
        due = datetime.fromisoformat(row['deadline'])
        if now.tzinfo:
            due = due.astimezone(now.tzinfo) if due.tzinfo else due.replace(tzinfo=now.tzinfo)
        else:
            due = due.replace(tzinfo=None)
        if start and due.date() < start:
            continue
        if end is None or due.date() <= end:
            included.append(row)
            scheduled.append((due, label + ('（已逾期）' if due < now else '')))
    lines = [f'- {due:%Y-%m-%d %H:%M}｜{label}' for due, label in sorted(scheduled)]
    if not lines and start:
        return '這段期間沒有已登錄期限的未完成待辦。', []
    if not lines:
        lines.append('此期限前沒有已登錄截止時間的未完成待辦。' if end else '沒有已設定期限的未完成待辦。')
    if undated:
        lines.append('未設定期限，另列供確認：' + '、'.join(undated))
    return '\n'.join(lines), included


def scoped_deadlines(courses, assignments, reference_time, scope, category):
    """Filter verified deadlines before rendering or attaching sources."""
    now = datetime.fromisoformat(reference_time)
    facts = build_homework_facts([{'tool':'course_work','records':assignments}], reference_time, courses=courses)
    names = {r['course_id']: r['name'] for r in courses}
    raw = {(r['course_id'], r['assignment_id']): r for r in assignments}
    if len(raw) != len(assignments) or any(cid not in names for cid, _ in raw):
        raise ModelError('作業重複或課程範圍不一致，無法確認清單。')
    records, entries = [], []
    uncertain = 0
    for item in facts['assignments'] if facts else []:
        if item['submission_state'] == 'submitted' or (category and category not in item['title']):
            continue
        stamp = item['comparison_time']
        if not stamp:
            uncertain += 1
            continue
        due = datetime.fromisoformat(stamp)
        if now.tzinfo and due.tzinfo:
            due = due.astimezone(now.tzinfo)
        if not scope.start <= due.date() <= scope.end:
            continue
        if item['submission_state'] != 'unsubmitted':
            uncertain += 1
            continue
        cid = item['course_id']
        row = raw[cid, item['assignment_id']]
        records.append(item)
        status = '已逾期、未繳' if item['deadline_status'] == 'overdue' else '未繳'
        label = f"- {due:%Y-%m-%d %H:%M}｜{names[cid]}｜{item['title']}（{status}）"
        notice = next((n for n in row['announcements'] if n['course_id'] == cid
                       and n['announcement_id'] == item['deadline_source_id']), None)
        if notice:
            label += f"  \n  依據：{notice['title']}（{notice['announcement_id']}）"
        entries.append(label)
    span = f'{scope.start} 至 {scope.end}' if scope.start != scope.end else str(scope.start)
    title = f'標題含「{category}」的課程作業' if category else '課程作業'
    lines = [f'**{span}**｜{title}，確認在此期間到期且未繳的有 {len(records)} 筆。', *sorted(entries)]
    if uncertain:
        lines.append(f'另有 {uncertain} 筆期限或繳交狀態待確認，未計入。')
    lines.append('未繳不一定代表未完成。')
    return {'answer':'\n\n'.join(lines), 'dataset':'assignments', 'records':records, 'homework_facts':facts}


async def direct_course_lookup(question, rows, reader, reference_time, *, history=(), focus=None):
    now = datetime.fromisoformat(reference_time)
    scope = extract(question, now.date())
    if not scope:
        return None
    text = scope.text
    if not scope.period and rows and timetable.matches(scope):
        return await timetable.timetable(scope, rows, reader)
    if not scope.start:
        if re.fullmatch(r'(?:我的?|個人)?(?:待辦(?:事項)?(?:清單|有哪些)|還?有哪些待辦(?:事項)?)', text):
            data = await reader.call('personal_tasks', {'course_id': None})
            summary, included = task_deadlines(data['records'], None, now, data.get('display_names'))
            return dict(answer=f'已保存的未完成個人待辦共 {len(included)} 筆。\n\n' + summary,
                        dataset='personal_tasks', records=included, routing={'intent': 'personal_tasks'})
        if text.startswith(('那門課', '這門課')):
            course = previous_course(history, rows)
            if not course or not focus or not focus.get('confirmed'):
                return None
            cid = course['course_id']
            if focus.get('candidates') != [{'type': 'course', 'course_id': cid, 'entity_id': cid}]:
                return None
            text = re.sub(r'\s+', '', course['name']) + text[3:]
        spec = course_list(text, rows)
        if spec:
            course, noun, tool = spec
            records = (await reader.call(tool, {'course_id': course['course_id']}))['records']
            return {'answer': list_answer(course, noun, records), 'dataset': tool, 'records': records,
                    'routing': {'intent': 'course_list'}, 'course_id': course['course_id']}
        matches = [c for c in rows if re.fullmatch(re.escape(re.sub(r'\s+', '', c['name'])) +
                   r'的?(?:還)?有哪些(?:作業|功課)(?:還)?(?:沒交|未繳|沒繳)', text)]
        if len(matches) == 1:
            work = await reader.call('course_work', {'course_id': matches[0]['course_id']})
            result = pending_list(matches, work['records'], reference_time, scope)
            if result:
                result['answer'] = matches[0]['name'] + '\n\n' + result['answer']
                result['course_id'] = matches[0]['course_id']
            return result
        detail = await course_detail(text, rows, reader)
        if detail is not None or re.search(r'教室|上課|老師|教師|地點|誰教', text):
            return detail
    if any(re.sub(r'\s+', '', r['name']) in text for r in rows if r.get('name')):
        return None
    combined = bool(scope.cutoff and OVERVIEW.fullmatch(text))
    if scope.cutoff and (scope.budget or not (combined or re.search(r'作業|功課|報告', text))):
        return None
    route = resolve_intent(scope, history)
    if not route or (scope.period and route['intent'] != 'scoped_due'):
        return None
    intent = route['intent']
    if intent == 'scoped_due':
        if scope.budget:
            return None
        if scope.week:
            scope = replace(scope, start=scope.end - timedelta(days=6))
        category = route['category']
        work = await reader.call('course_work', {'course_id': None})
        result = scoped_deadlines(rows, work['records'], reference_time, scope, category)
        if route['include_tasks']:
            tasks = (await reader.call('personal_tasks', {'course_id': None}))['records']
            matches = [t for t in tasks if category in t['title']]
            summary, included = task_deadlines(matches, scope.end, now, start=scope.start)
            result['answer'] += '\n\n**個人待辦（與課程繳交分開）**\n\n' + summary
            result['extra_sources'] = [{'tool':'personal_tasks','section':'personal_tasks',
                'course_id':t.get('course_id'),'id':t['task_id'],'title':t['title']} for t in included]
        if scope.period:
            result['answer'] = f'「{scope.period}」按首尾都計入，共 {(scope.end-scope.start).days+1} 天。\n\n' + result['answer']
        result['routing'] = {**route, 'start':str(scope.start), 'end':str(scope.end), 'budget':None}
        return result
    if scope.cutoff:
        if intent not in {'overview', 'due'}:
            return None
        intent = 'due'
        route = {'intent': 'deadline_overview' if combined else intent, 'cutoff': scope.cutoff}
    if scope.budget and intent != 'plan':
        return None
    if scope.week and intent in {'plan', 'overview'}:
        return None
    if intent == 'courses':
        result = {'answer': f'共 {len(rows)} 門課。\n\n目前課程：\n' + '\n'.join('- '+r['name'] for r in rows),
                  'dataset': 'courses', 'records': rows}
    elif intent in {'pending', 'overview', 'due'}:
        if combined:
            tasks = (await reader.call('personal_tasks', {'course_id': None}))['records']
        work = await reader.call('course_work', {'course_id': None})
        result = pending_list(rows, work['records'], reference_time, scope, due_only=intent == 'due')
        if result and combined:
            summary, included = task_deadlines(tasks, scope.end, now)
            result['answer'] += '\n\n**個人待辦**\n\n' + summary
            result['answer'] += '\n\n以上涵蓋課程作業與個人待辦。僅在公告中提及的事項未另外統計。'
            result['extra_sources'] = [{'tool': 'personal_tasks', 'section': 'personal_tasks',
                                       'course_id': task.get('course_id'), 'id': task['task_id'],
                                       'title': task['title']} for task in included]
        if result and intent == 'overview':
            day = scope.start or now.date()
            plan = await calculate('plan', day, day, reader, now)
            title = '今日個人安排' if day == now.date() else f'{day} 個人安排'
            prefix = '' if scope.start else '未指定日期，先列今天的個人安排及所有未繳作業。\n\n'
            result['answer'] = (prefix + f'**{title}**（只試排已登錄待辦）\n\n' + plan['answer']
                                + '\n\n**課程繳交紀錄**\n\n' + result['answer'])
    else:
        result = await calculate(intent, scope.start, scope.end, reader, now, scope.budget)
    if result:
        result['routing'] = {**route, 'start': str(scope.start) if scope.start else None,
                             'end': str(scope.end) if scope.end else None, 'budget': scope.budget}
    return result


def resolve_intent(scope, history):
    text = scope.text
    if scope.start and (scope.week or scope.period or '報告' in text):
        if OVERVIEW.fullmatch(text) or re.fullmatch(r'我?還?有(?:什麼|哪些)(?:事|事情)?(?:要|需要)(?:做|完成|處理)', text):
            return {'intent':'scoped_due', 'category':'', 'include_tasks':True}
        # Keep the requested category separate from the action and calendar.
        kinds = re.findall(r'心得報告|報告|作業|功課', text)
        if len(kinds) == 1:
            normalized = text.replace(kinds[0], '作業')
            if PENDING.fullmatch(normalized) or re.fullmatch(
                r'我?還?(?:有?(?:哪些|什麼)作業(?:要繳|到期|截止)?|'
                r'(?:需要|應該|要|該)(?:完成|做|處理|交|繳交|繳)的作業(?:有哪些)?|'
                r'(?:要|需要)(?:處理|繳)(?:哪些|什麼)作業)', normalized):
                return {'intent':'scoped_due','category':kinds[0] if '報告' in kinds[0] else '',
                        'include_tasks':bool(re.search(r'完成|做|處理', normalized))}
        if '報告' in text or scope.period:
            return None
    if OVERVIEW.fullmatch(text):
        if history and not scope.start:
            return None
        return {'intent': 'overview'}
    if scope.start and re.fullmatch(r'我?(?:有)?(?:哪些|什麼)(?:作業|功課)(?:到期|截止)|我?要交的(?:作業|功課)有哪些|我?要交(?:什麼|哪些)(?:作業|功課)', text):
        return {'intent': 'due'}
    if PENDING.fullmatch(text) or re.fullmatch(r'我?(?:需要|應該|要|該)(?:完成|做|處理)的(?:作業|功課)(?:有哪些)?', text):
        if not scope.start:
            return {'intent': 'pending'}
        if re.search(r'完成|要做|需要做|該做|處理', text):
            return {'intent': 'overview'}
        return None
    if not scope.start and re.fullmatch(r'我(?:目前|現在)?還?有(?:哪些|什麼)課程?|我的課程(?:清單|有哪些)', text):
        return {'intent': 'courses'}
    if scope.start:
        if re.fullmatch(r'我?有多少可用時間', text):
            return {'intent': 'availability'}
        if re.fullmatch(r'(?:幫我)?(?:安排|排|規劃)(?:一下)?(?:的)?讀書計[畫劃]', text):
            return {'intent': 'plan'}
        if re.fullmatch(r'工作量排得完嗎', text):
            return {'intent': 'workload'}
    # Normalize only the embedding input. Actual tool dates come exclusively from scope.
    anchor = ('這週' if scope.week else '今天') if scope.start else ''
    return classify(anchor + text)


async def calculate(intent, start, end, reader, now, budget=None):
    tool = {'plan': 'task_plan', 'workload': 'workload_overview', 'availability': 'availability'}[intent]
    args = {'course_id': None, 'date': end.isoformat()}
    if intent == 'availability' and start != end:
        args['date'] = None
    if budget:
        args['time_budget_minutes'] = budget
    data = await reader.call(tool, args)
    day = str(start) if start == end else f'{start} 至 {end}'
    if intent == 'plan':
        if data['date'] != day:
            raise ModelError('排程日期與本次查詢不符。')
        answer = render_plan(data)
    elif intent == 'workload':
        answer = f'從目前起算到 {end} 當天結束。\n\n' + render_workload(data)
    else:
        begin = datetime.combine(start, datetime.min.time(), now.tzinfo)
        stop = datetime.combine(end + timedelta(days=1), datetime.min.time(), now.tzinfo)
        slots = registered_intervals(data['records'], max(begin, now), stop)
        minutes = sum(int((right-left).total_seconds() // 60) for left, right in slots)
        answer = f'{day} 已登錄且尚未過去的可用時間共 {minutes} 分鐘。'
        for left, right in slots:
            fmt = '%m/%d %H:%M' if start != end else '%H:%M'
            until = '24:00' if start == end and right.date() != start else right.strftime(fmt)
            answer += f'\n- {left.strftime(fmt)}–{until}'
    return {'answer': answer, 'dataset': tool, 'records': [{'name': day, 'date': day}]}


async def course_detail(text, rows, reader):
    matches=[]
    for row in rows:
        name=re.escape(re.sub(r'\s+','',row['name']))
        if re.fullmatch(name+r'(?:的)?(?:教室在哪[裡裏邊]?|在哪[裡裏邊]?上課|在哪間教室(?:上課)?|上課地點)',text):
            matches.append((row,'room'))
        elif re.fullmatch(name+r'(?:的)?(?:(?:授課)?(?:老師|教師)是誰|是誰教的?|誰教的?)',text):
            matches.append((row,'teacher'))
    if len(matches)!=1:
        return None
    course,kind=matches[0]
    notices=(await reader.call('announcements', {'course_id': course['course_id']}))['records']
    topic = r'教室|上課地點' if kind=='room' else r'教師|老師|授課'
    if any(re.search(topic,clause) and re.search(r'更正|更改|異動|調整|改為|改到|更換|臨時',clause)
           for notice in notices
           for clause in re.split(r'[。；;\n]',notice.get('title','')+'。'+notice.get('content',''))):
        return None  # Updated policy may supersede a field; keep evidence reconciliation.
    if kind=='teacher':
        records=(await reader.call('course_instructors', {'course_id': course['course_id']}))['records']
        value='、'.join(r['instructor_name'] for r in records) or '資料未提供'
        return {'answer':course['name']+'的授課教師：'+value,'dataset':'course_instructors','records':records}
    return {'answer':course['name']+'的上課地點：'+(course.get('room') or '資料未提供'),
            'dataset':'courses','records':[course]}


class DirectReader:
    def __init__(self, reader):
        self.reader = reader
        self.results = []

    async def call(self, name, arguments):
        data = await self.reader.call(name, arguments)
        self.results.append({**data, 'tool': name})
        return data
