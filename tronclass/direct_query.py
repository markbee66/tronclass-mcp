"""Deterministic answers from read-only MCP results."""
import re
from datetime import datetime

from tronclass.homework_facts import build_homework_facts
from tronclass.plan_response import render_plan
from tronclass.llm import ModelError

VERSION = 'direct-course-lookup:v3'

PENDING = re.compile(
    r'(?:我今天|今天我|今天|我)?還?(?:'
    r'(?:要|需要|應該|該)(?:完成|做|交|繳交)(?:什麼|哪些)作業|'
    r'(?:有)?(?:什麼|哪些)作業(?:還|尚)?(?:沒交|沒繳|未繳交?|未完成|沒完成|(?:要|需要)(?:完成|做|交)的?)|'
    r'(?:有)?(?:什麼|哪些)(?:未繳交?|沒交|未完成)的?作業|未繳作業(?:清單)?)')


def pending_list(courses, assignments, reference_time, today):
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
    groups = {key: [] for key in ('今天到期', '已逾期', '期限待確認', '接下來到期', '繳交狀態不明')}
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
        elif item['deadline_status'] == 'overdue':
            group = '已逾期'
        elif item['deadline_status'] == 'due_today_time_unknown' or (due and due.date() == now.date()):
            group = '今天到期'
        elif due:
            group = '接下來到期'
        label = f"{names[cid]}｜{item['title']}"
        if due:
            label += f'（{due:%Y-%m-%d %H:%M}）'
        if notice:
            label += '  \n  公告原文：' + notice['content']
        elif row.get('note'):
            label += '  \n  備註：' + row['note']
        groups[group].append((due.isoformat() if due else '', label))
    if today and not groups['今天到期']:
        lines.append('在期限明確的未繳作業中，今天沒有接下來要截止的項目。')
    for heading, entries in groups.items():
        if entries:
            lines.append('**' + heading + '**\n' + '\n'.join('- ' + label for _, label in sorted(entries)))
    return {'answer': '\n\n'.join(lines), 'dataset': 'assignments', 'records': records, 'homework_facts': facts}


async def direct_course_lookup(question, rows, reader, reference_time):
    text = re.sub(r'\s+', '', question).rstrip('？?。')
    text = re.sub(r'^(?:請問|請?幫我(?:查詢|列出|查一下)|請?告訴我|請?查詢|請)?', '', text)
    text = text.replace('甚麼', '什麼')
    due_today = re.fullmatch(r'(?:我)?今天有哪些作業(?:到期|截止)', text)
    today_work = re.fullmatch(r'(?:我今天|今天我?)(?:應該|該|需要|要)(?:完成|做)什麼', text)
    if PENDING.fullmatch(text) or due_today or today_work:
        work = await reader.call('course_work', {'course_id': None})
        result = pending_list(rows, work['records'], reference_time, '今天' in text)
        if result and '今天' in text and re.search(r'完成|要做|需要做|該做', text):
            day = datetime.fromisoformat(reference_time).date().isoformat()
            plan = await reader.call('task_plan', {'course_id': None, 'date': day})
            if plan['date'] != day:
                raise ModelError('排程日期與本次查詢不符。')
            heading = '**今日個人安排**（依已登錄待辦、進度及可用時間試算，未登錄的作業不會自動排入。）'
            summary = render_plan(plan) if plan['scheduled'] or plan['unscheduled'] else '沒有可排入的已登錄待辦。'
            result['answer'] = heading + '\n\n' + summary + '\n\n**課程繳交紀錄**\n\n' + result['answer']
        return result
    if re.fullmatch(r'我(?:目前|現在)?還?有(?:哪些|什麼)課程?|我的課程(?:清單|有哪些)', text):
        return {'answer':'目前課程：\n'+'\n'.join('- '+r['name'] for r in rows),
                'dataset':'courses','records':rows}
    matches=[]
    for row in rows:
        name=re.escape(re.sub(r'\s+','',row['name']))
        if re.fullmatch(name+r'(?:的)?(?:教室在哪裡|在哪裡上課|上課地點)',text):
            matches.append((row,'room'))
        elif re.fullmatch(name+r'(?:的)?(?:授課)?(?:老師|教師)是誰',text):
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
