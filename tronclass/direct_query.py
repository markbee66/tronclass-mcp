"""Exact course metadata lookups through the existing student-scoped repository."""
import re
from datetime import datetime

from tronclass.homework_facts import build_homework_facts

VERSION = 'direct-course-lookup:v2'

PENDING = re.compile(
    r'(?:我今天|今天我|今天|我)?還?(?:'
    r'(?:要|需要|應該|該)(?:完成|做|交|繳交)(?:什麼|哪些)作業|'
    r'(?:有)?(?:什麼|哪些)作業(?:還|尚)?(?:沒交|沒繳|未繳交?|未完成|沒完成|(?:要|需要)(?:完成|做|交)的?)|'
    r'(?:有)?(?:什麼|哪些)(?:未繳交?|沒交|未完成)的?作業|未繳作業(?:清單)?)')


def pending_list(repository, student_id, reference_time, today):
    sections = ('courses', 'assignments', 'submissions', 'announcements')
    data = repository.snapshot(student_id, sections=sections)
    facts = build_homework_facts([{'tool': k, 'records': data[k]} for k in sections], reference_time)
    if not facts:
        return None
    names = {r['course_id']: r['name'] for r in data['courses']}
    raw = {(r['course_id'], r['assignment_id']): r for r in data['assignments']}
    notices = {(n['course_id'], n['announcement_id']): n for n in data['announcements']}
    now = datetime.fromisoformat(reference_time)
    counts = facts['counts']
    lines = [f"截至 {now:%Y-%m-%d %H:%M}，課程作業未繳 {counts['unsubmitted']} 筆，繳交狀態不明 {counts['unknown']} 筆。",
             '依繳交紀錄整理，未繳不一定代表沒做完。這份清單不含個人排程。']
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


def direct_course_lookup(question,repository,student_id,reference_time=None):
    text = re.sub(r'\s+', '', question).rstrip('？?。')
    text = re.sub(r'^(?:請問|請?幫我(?:查詢|列出|查一下)|請?告訴我|請?查詢|請)?', '', text)
    text = text.replace('甚麼', '什麼')
    if reference_time and PENDING.fullmatch(text):
        return pending_list(repository, student_id, reference_time, '今天' in text)
    # Course records are read in one student-scoped snapshot; no private grades,
    # model classification, arbitrary SQL, MCP invocation, or inferred facts.
    rows = repository.course_records(student_id,None,'courses')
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
    notices=repository.course_records(student_id,course['course_id'],'announcements')
    topic = r'教室|上課地點' if kind=='room' else r'教師|老師|授課'
    if any(re.search(topic,clause) and re.search(r'更正|更改|異動|調整|改為|改到|更換|臨時',clause)
           for notice in notices
           for clause in re.split(r'[。；;\n]',notice.get('title','')+'。'+notice.get('content',''))):
        return None  # Updated policy may supersede a field; keep evidence reconciliation.
    if kind=='teacher':
        records=repository.course_records(student_id,course['course_id'],'course_instructors')
        value='、'.join(r['instructor_name'] for r in records) or '資料未提供'
        return {'answer':course['name']+'的授課教師：'+value,'dataset':'course_instructors','records':records}
    return {'answer':course['name']+'的上課地點：'+(course.get('room') or '資料未提供'),
            'dataset':'courses','records':[course]}
