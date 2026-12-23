"""When an assignment is due, answered by code from the assignment record and the course notices.

The question must be exactly that, and must name an assignment the student has. A notice that may change
the date without settling it leaves the question to the model: an old date is never given as the answer.
The course data is in Chinese, so questions in English go to the model as well.
"""
import re
import unicodedata
from datetime import datetime

from tronclass.answer_check import deadline_facts, same_moment
from tronclass.evidence import MENTION, NUMERAL, assignment_short_name, compact
from tronclass.homework_facts import build_homework_facts, deadline_status, submission_state
from tronclass.read_request import FRAME, without_greeting
from tronclass.write_request import number_value

# ---------------------------------------------------------------- the question

WHEN = r'(?:什麼時候|何時|哪一?天|幾月幾[號日]|幾[號日]|幾點|幾時)'
ASK = re.compile(
    rf'(?P<ref>.+?)的?(?:(?:最晚|最遲|最後)?(?:是|在)?{WHEN}(?:之?前)?(?:截止|到期|(?:需?要|該|得|必須)?(?:繳交|交|繳))'
    rf'|(?:最後)?(?:截止(?:時間|日期|日)|(?:繳交|最後)?期限|死線|deadline)(?:(?:是|在)?{WHEN})?'
    rf'|截止(?:是|在)?{WHEN})', re.I)
# The answer always names its source, so asking for it adds nothing to the question.
SHOW_SOURCE = re.compile(r'[,!?。;]*(?:請|並|麻煩|順便)*(?:附上?|列出|標明|註明|顯示)(?:資料)?(?:依據|來源|出處)[!?。]*$')
KIND = r'(?P<kind>作業|功課|心得報告|心得|報告|lab|homework|hw|assignment)'
NUMBER = rf'(?P<n>\d{{1,2}}|{NUMERAL})'
NUMBERED = re.compile(rf'{KIND}{NUMBER}(?P<topic>.*)')
ORDINAL = re.compile(rf'第{NUMBER}[次份個]?的?{KIND}(?P<topic>)')
SAME_KIND = {'功課': '作業', 'homework': '作業', 'hw': '作業', 'assignment': '作業', '心得': '心得報告', '報告': '心得報告'}
STAGE = r'(?:初稿|草稿|定稿|終稿|最終版)'


def numbered(text):
    """'作業三二元搜尋樹' -> ('作業', 3, '二元搜尋樹')."""
    match = ORDINAL.fullmatch(text) or NUMBERED.fullmatch(text)
    return match and (SAME_KIND.get(match['kind'], match['kind']), int(number_value(match['n'])), match['topic'])


def split_course(text, courses):
    """(course or None, the rest). A course may be shortened to its opening characters: 統計, 網頁, 通識."""
    found = []
    for course in courses:
        for name in {compact(course['name']), *map(compact, re.split('[：:]', course['name']))}:
            size = next((i for i, (a, b) in enumerate(zip(name, text)) if a != b), min(len(name), len(text)))
            if size >= 2:
                found.append((size, course['course_id'], course))
    if not found:
        return None, text
    longest = max(size for size, _, _ in found)
    best = {cid: course for size, cid, course in found if size == longest}
    if len(best) > 1:
        return None, text
    return next(iter(best.values())), re.sub(r'^(?:[這那]?[門堂]?課程?)?的?', '', text[longest:])


def read_question(question, courses):
    """(course or None, what is asked about), or None when it is not this question."""
    text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', question))
    text = without_greeting(SHOW_SOURCE.sub('', text).strip('!?。~').replace('甚麼', '什麼'))
    if not text or not re.search('[\u4e00-\u9fff]', text):
        return None
    text = re.sub(r'[呢啊呀啦~]+$', '', FRAME.sub('', text, count=1))
    ask = ASK.fullmatch(text)
    if not ask or re.search(r'[,、。;!?/]', ask['ref']):
        return None
    course, rest = split_course(compact(re.sub(r'^我的?', '', ask['ref'])), courses)
    return (course, rest) if rest else None


def named_by(ref, row):
    """The record is named exactly: by title, by number, by its topic, or by the shared part of several titles."""
    short, _, topic = (compact(part) for part in re.split('([：:])', row['title'] + '：', maxsplit=1))
    if ref in {short, short + topic} or (topic and ref in {topic + '作業', topic + '的作業'}):
        return True
    asked, own = numbered(ref), numbered(short)
    if asked and own:
        return asked[:2] == own[:2] and asked[2] in {'', topic}
    return len(ref) >= 3 and short.startswith(ref) and bool(re.fullmatch(rf'{NUMBER}|{STAGE}', short[len(ref):]))


# ---------------------------------------------------------------- the evidence

CHANGE = re.compile(r'延期|延後|延到|延至|順延|展延|提前|提早|更正|改為|改成|改到|改至|調整|另行|暫緩|取消|免交|不用交|不必交')
ALL_WORK = re.compile(r'(?:所有|全部|其他|其它|各項|各次|每[份次個])的?(?:作業|功課|報告)|(?:作業|功課|報告)(?:一律|一併|皆|均|都|全)')
EXAM = re.compile(r'(?:小考|測驗|期中考|期末考|考試)(?!週|周|後|完|結束|之後)')


def unsettled(row, facts):
    """A notice may have changed this deadline without giving one clear new date."""
    effective = facts['effective']
    if effective and len(effective['dates']) != 1:
        return True
    dated = {source['id'] for source in facts['sources'] if source['kind'] == 'notice'}
    since = effective['posted_at'] if effective and effective['kind'] == 'notice' else ''
    short, _, topic = (compact(part) for part in re.split('([：:])', row['title'] + '：', maxsplit=1))
    own = numbered(short)
    for notice in row['announcements']:
        if notice['course_id'] != row['course_id'] or notice['announcement_id'] in dated or notice['posted_at'] < since:
            continue
        for clause in re.split(r'[。；;\n]', f"{notice['title']}。{notice['content']}"):
            text = compact(clause)
            if not CHANGE.search(clause):
                continue
            if ALL_WORK.search(clause) or short in text or (own and any(
                    (parsed := numbered(compact(m.group(0)))) and parsed[:2] == own[:2] for m in MENTION.finditer(clause))):
                return True
            if MENTION.search(clause) or EXAM.search(clause):
                continue  # The change is about another numbered item or an exam.
            stage = re.search(STAGE + '$', short)
            if (re.search(r'作業(?!區|欄位)|功課|截止|期限', clause) or (own and own[0] in text)
                    or (topic and topic in text) or (stage and stage[0] in text)):
                return True
    return False


def settle(row, course, now):
    """What the records establish about one assignment, or None when they do not settle its deadline."""
    facts = deadline_facts(row, row['announcements'])
    if unsettled(row, facts):
        return None
    source, status = facts['effective'], deadline_status(row, now, course)
    if source is None and facts['sources']:
        return None
    due = datetime.fromisoformat(status['comparison_time']) if status['comparison_time'] else None
    if due and now.tzinfo and due.tzinfo:
        due = due.astimezone(now.tzinfo)
    day_only = None
    if source and not due:
        if status['deadline_status'] == 'unknown':
            return None
        year, month, day, _ = source['dates'][0]
        day_only = f'{year}-{month:02}-{day:02}' if year else f'{month}/{day}'
    notice = next((n for n in row['announcements'] if source and source['kind'] == 'notice'
                   and n['announcement_id'] == source['id']), None)
    replaced = [s for s in facts['sources'] if source and s is not source
                and not all(same_moment(stated, source['dates'][0]) for stated in s['dates'])]
    return dict(row=row, course=course, due=due, day_only=day_only, notice=notice, replaced=replaced,
                overdue=status['deadline_status'] == 'overdue', state=submission_state(row.get('submission_record')))


# ---------------------------------------------------------------- the answer

def stated_text(stated):
    year, month, day, clock = stated
    return (f'{year}-{month:02}-{day:02}' if year else f'{month}/{day}') + (f' {clock[0]:02}:{clock[1]:02}' if clock else '')


def remaining(due, now):
    minutes = int((due - now).total_seconds() // 60)
    parts = [(minutes, '分鐘')] if minutes < 60 else [(minutes // 1440, '天'), (minutes % 1440 // 60, '小時')]
    return ' '.join(f'{n} {unit}' for n, unit in parts if n) or '0 分鐘'


def describe(item, now):
    row, notice, due = item['row'], item['notice'], item['due']
    when = (f"的截止時間是 **{due:%Y-%m-%d}（{'一二三四五六日'[due.weekday()]}）{due:%H:%M}**。" if due else
            f"的截止日期是 **{item['day_only']}**，資料沒有註明幾點。" if item['day_only'] else '沒有登錄確切的截止時間。')
    lines = [f"{item['course']['name']}「{row['title']}」{when}"]
    if item['state'] == 'submitted':
        at = (row.get('submission_record') or {}).get('submitted_at')
        state = '已繳' + (f'（{at}）' if at else '')
    else:
        state = '未繳' if item['state'] == 'unsubmitted' else '繳交狀態不明'
        if item['overdue'] or due:
            left = '已逾期' if item['overdue'] else f'還有 {remaining(due, now)}'
            state += f'，{left}（以 {now:%Y-%m-%d %H:%M} 計算）'
    lines.append('- 狀態：' + state)
    if notice:
        lines.append(f"- 依據：公告 {notice['announcement_id']}「{notice['title']}」（{notice['posted_at']}）：{notice['content']}")
    elif due or item['day_only']:
        lines.append('- 依據：作業區登錄的截止時間')
    if row.get('note'):
        lines.append('- 作業備註：' + row['note'])
    if item['replaced']:
        lines.append('- 已被取代、不再適用：' + '；'.join(
            ('作業欄位 ' if source['kind'] == 'field' else f"公告 {source['id']} ") + '、'.join(map(stated_text, source['dates']))
            for source in item['replaced']))
    return '\n'.join(lines)


async def deadline_lookup(question, courses, reader, reference_time):
    asked = read_question(question, courses)
    if not asked:
        return None
    course, ref = asked
    whole_course = course and ref in {'作業', '功課'}
    if not whole_course and not re.search(r'作業|功課|報告|心得|lab|homework|hw|assignment|' + STAGE, ref):
        return None
    now = datetime.fromisoformat(reference_time)
    names = {c['course_id']: c for c in courses}
    records = (await reader.call('course_work', {'course_id': course['course_id'] if course else None}))['records']
    rows = [row for row in records if row['course_id'] in names and (whole_course or named_by(ref, row))]
    if not rows or len({(r['course_id'], r['assignment_id']) for r in rows}) != len(rows):
        return None
    items = [settle(row, names[row['course_id']], now) for row in rows]
    if None in items:
        return None
    # Work still to hand in comes first, the nearest deadline at the top.
    items.sort(key=lambda item: (item['state'] == 'submitted', item['due'] is None, item['due'] and item['due'].isoformat() or ''))
    cited = {(n['course_id'], n['announcement_id']): n for item in items if (n := item['notice'])}
    return {'answer': '\n\n'.join(describe(item, now) for item in items),
            'dataset': 'assignments', 'records': rows, 'routing': {'intent': 'assignment_deadline'},
            'homework_facts': build_homework_facts([{'tool': 'course_work', 'records': rows}], reference_time, courses=courses),
            'extra_sources': [{'tool': 'course_work', 'section': 'announcements', 'course_id': cid, 'id': aid,
                               'title': n['title']} for (cid, aid), n in cited.items()],
            **({'course_id': rows[0]['course_id']} if len({r['course_id'] for r in rows}) == 1 else {})}
