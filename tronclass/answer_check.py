"""Program checks of a written answer against this turn's tool results: deadlines, grades, items not found.

Each date is bound to an assignment named in the same sentence, or the nearest one before it in the same
paragraph, and to what the words around it say it is: a deadline, a submission time, an opening time, a
notice's date or the student's own plan. It is then compared with that record, not with every date. Scores
are bound to the graded item or the course in the same way. Anything that cannot be bound is left alone,
never guessed. Findings go back to the answering model once. A wrong fact that remains withholds the
answer, which is replaced by the program's own rendering of the evidence; a wording problem removes only
the sentences concerned (REMOVABLE).
"""
import ast
import operator
import re
from datetime import datetime

from tronclass.evidence import MENTION, assignment_short_name, compact, related_announcements
from tronclass.write_request import (CLOCK, TIME, compact_map, date_statements, describe_date, normalize,
                                     number_value)

DEADLINE_CONTEXT = re.compile(r'截止|期限|到期|延到|延期|延後|改為|改成|改到|繳交|上傳|前交|交到|逾時|due|deadline', re.I)
HISTORICAL = re.compile(r'原本|原訂|原先|原定|原來|原始|原欄位|舊|不是|更正前|先前|之前|已被|取代|而非')
# "11/13 23:59（已被更正）": said after the date. "已更正" alone could mean the corrected value.
SUPERSEDED_AFTER = re.compile(r'[\s*_]*[（(，,]?[\s*_]*(?:已被|已失效|已取代|不再適用|已作廢'
                              r'|(?:是|為)?[^，。；\d]{0,4}(?:調整|更正|修改|變更|更改|延期)之?前)')
AFFIRMED = re.compile(r'有效|為準|正確|最終|最後|現行|更正|改為|改成|改到|提前')
CLAIMED = re.compile(r'有效|為準|正確|現行|應為|應以')
RELIED_ON = re.compile(r'(?:依|依據|根據|按照?|據)\s*(?:公告|通知)?\s*[「『"“《]?\s*$')
FIELD_LABEL = re.compile(r'原始|(?:系統|作業|清單)欄位')
# "今天是 10/31" states the day; "今天是 10/31 截止" states a deadline.
TODAY_IS = re.compile(r'(?:今天|今日|現在|目前)(?:日期|時間)?[\s*|]*(?:是|為|[:：])[\s*|]*$')
DUE_AFTER = re.compile(r'[\s*]*(?:[（(][^）)]*[）)])?[\s*]*(?:之?前)?\s*(?:截止|到期|要交|繳交|前交)')
# What the words around a date say it is (date_role). Assignment and to-do names are not such words.
SAID_DEADLINE = re.compile(r'截止|期限|到期|要交|最晚|最遲|延到|延期|延後|改為|改成|改到|為準|逾時|逾期|\bdue\b|deadline', re.I)
SAID_SUBMITTED = re.compile(r'已[^，。]{0,6}?(?:繳|交|上傳|提交|送出)|(?:繳交|提交|上傳|交件)(?:紀錄|記錄|時間|日期)')
SAID_OPENED = re.compile(r'開放|開始|起開')
SAID_POSTED = re.compile(r'發布|發佈|公布|貼出|張貼|公告')
SAID_DAY_OFF = re.compile(r'停課|放假|補假|連假|校慶|不上課|不用上課|沒有?課|無課')
SAID_PLAN = re.compile(r'建議|可以|可先|不妨|最好|安排|預留|規劃|打算|預計|先')
HAND_IN = re.compile(r'前[^，。]{0,8}?(?:交|上傳|提交|送出)')
DOING = re.compile(r'完成|寫|做|交|上傳|準備|動手|開始|處理|(?:排|安排|分配)[在到於]')
AFTER_THE_FACT = re.compile(r'成績|公布|檢討|複習|詢問|聯絡|查看|確認')
BOUNDARY = re.compile(r'[，,。；;！!？?、（()）]')
# Rules about wording, not about a fact of the course: one of these never costs the student the whole answer.
REMOVABLE = {'unqueried_source', 'wrong_weekday'}
DEADLINE_CODES = {'outdated_deadline', 'unsupported_deadline', 'late_advice', 'submission_mismatch'}
TOTAL_WORDS = re.compile(r'總成績|目前成績|目前得分|目前分數|累計|實得|已得|加權後|加權總|合計|總計|學期成績')
GRADE_WORDS = re.compile(r'成績|分數|得分|配分|分項|貢獻|加權|實得|累計')
HYPOTHETICAL = re.compile(r'若|如果|假設|假如|要達到|需要|至少|才能|滿分|及格')
NOT_FOUND = re.compile(r'找不到|查無|沒有找到|未找到|不存在|並無|無此|無法確認|沒有.{0,8}(?:資料|紀錄|這項|此項)')
SCORE = re.compile(r'(?P<n>\d+(?:\.\d+)?|[零〇一二兩三四五六七八九十百]{2,})\s*分(?![鐘項數配])')
EXPRESSION = re.compile(r'((?:\d+(?:\.\d+)?\s*%?\s*[+\-×xX*÷/]\s*)+\d+(?:\.\d+)?\s*%?)\s*=\s*(\d+(?:\.\d+)?)')
TOLERANCE = 0.05
STATED_DEADLINE = re.compile(r'截止|期限|到期|\bdue\b|deadline', re.I)
COURSE_WORK = re.compile(r'作業|報告|考|\blab\b|assignment|homework', re.I)
# Time windows carry dates of their own; they are not claims about a deadline. Advice: see date_role.
NOT_A_DEADLINE = re.compile(r'本[週周]|[這下上][週周]|未來|接下來|天內|期間|範圍')


# ---------------------------------------------------------------- evidence

def stored_moment(value):
    """'2026-11-06 23:59' or an ISO time -> (year, month, day, (hour, minute))."""
    moment = datetime.fromisoformat(str(value).replace(' ', 'T', 1))
    return moment.year, moment.month, moment.day, (moment.hour, moment.minute)


def notice_deadlines(content, short_name):
    """Dates a notice gives as deadlines: clauses with deadline words (those naming the assignment when
    any do); a clock time later in the same clause counts as that date's time."""
    clauses = [clause for clause in re.split(r'[，。；;：\n]', content or '') if DEADLINE_CONTEXT.search(clause)]
    # A notice can name the assignment before a comma and put the date in
    # the next clause (A06: paper submission). Keep continuation clauses until
    # another numbered assignment starts, instead of dropping the actual date.
    named, active = [], False
    # A single notice can give each submission stage its own deadline.
    stage = re.search(r'(初稿|草稿|定稿|終稿|最終版)$', short_name or '')
    for clause in re.split(r'[，。；;：\n]', content or ''):
        stages = re.findall(r'初稿|草稿|定稿|終稿|最終版', clause) if stage else []
        if stages:
            active = stage[0] in stages
        elif short_name and compact(short_name) in compact(clause):
            active = True
        elif MENTION.search(clause):
            active = False
        if active and DEADLINE_CONTEXT.search(clause):
            named.append(clause)
    found = []
    for clause in named or clauses:
        text = normalize(clause)
        statements = date_statements(text)
        for stated, _, end in statements:
            if stated[3] is None and len(statements) == 1 and (later := CLOCK.search(text, end)):
                hour, minute = (int(part) for part in re.split(r'\s*:\s*', later.group(0)))
                stated = (*stated[:3], (hour, minute))
            found.append(stated)
    return found


def mentioned_dates(text):
    return [stated for stated, _, _ in date_statements(normalize(text or ''))]


def deadline_facts(assignment, announcements):
    """Every deadline source of one assignment. The latest related notice that changes the schedule and
    gives a date is in force; the original field and earlier notices are superseded where they differ."""
    short = assignment_short_name(assignment['title'])
    related = {item['announcement_id']: item for item in related_announcements(assignment, announcements)}
    notices = [notice for notice in announcements if notice['announcement_id'] in related]
    sources = []
    if assignment.get('due'):
        sources.append(dict(kind='field', id=assignment['assignment_id'], posted_at=None, title='原始作業欄位',
                            dates=[stored_moment(assignment['due'])]))
    for notice in sorted(notices, key=lambda item: (item['posted_at'], item['announcement_id'])):
        dates = notice_deadlines(notice['content'], short)
        if dates:
            sources.append(dict(kind='notice', id=notice['announcement_id'], posted_at=notice['posted_at'],
                                title=notice['title'], dates=dates,
                                changes=related[notice['announcement_id']]['mentions_schedule_change']))
    changing = [source for source in sources if source['kind'] == 'notice' and source['changes']]
    effective = changing[-1] if changing else next((s for s in sources if s['kind'] == 'field'), None)
    known = [stated for source in sources for stated in source['dates']]
    known += [stored_moment(value) for value in (assignment.get('start_at'),) if value]
    for notice in notices:
        known += [stored_moment(notice['posted_at'])] + mentioned_dates(notice['content'])
    return dict(assignment_id=assignment['assignment_id'], course_id=assignment['course_id'], title=assignment['title'],
                short=short, sources=sources, effective=effective, known=known,
                submission=assignment.get('submission_record'))


def same_moment(stated, source):
    """An answer's date agrees with a source date: month and day, plus the year and time when both have them."""
    return (stated[1:3] == source[1:3] and (stated[0] is None or source[0] is None or stated[0] == source[0])
            and (stated[3] is None or source[3] is None or stated[3] == source[3]))


def numbers_in(value, found=None):
    """Every number in a tool result, from numeric fields and from text."""
    found = set() if found is None else found
    if isinstance(value, bool):
        return found
    if isinstance(value, (int, float)):
        found.add(round(float(value), 4))
    elif isinstance(value, str):
        found.update(round(float(text), 4) for text in re.findall(r'\d+(?:\.\d+)?', normalize(value)))
    elif isinstance(value, dict):
        for item in value.values():
            numbers_in(item, found)
    elif isinstance(value, list):
        for item in value:
            numbers_in(item, found)
    return found


def grade_facts(tool_results, courses):
    """Per course: earned points, published weight, final grade and each published item's arithmetic."""
    names = {course['course_id']: course['name'] for course in courses}
    grades = {}
    for result in tool_results:
        if result.get('tool') == 'grade_overview':
            for record in result.get('records', []):
                grades[record['course_id']] = dict(
                    course_id=record['course_id'], name=record.get('name') or names.get(record['course_id']),
                    earned_points=record['earned_points'], published_weight_percent=record['published_weight_percent'],
                    final_grade=record.get('final_grade'),
                    items=[dict(title=item['title'], score=item['score'], weight_percent=item.get('weight_percent'),
                                calculation=item.get('calculation')) for item in record.get('items', [])],
                    unpublished=[item['title'] for item in record.get('unpublished_items', [])])
        elif result.get('tool') == 'student_grade_items':
            for course_id in {row['course_id'] for row in result.get('records', [])} - grades.keys():
                rows = [row for row in result['records'] if row['course_id'] == course_id]
                known = [row for row in rows if row.get('score_published') and row.get('score') is not None
                         and row.get('weight_percent') is not None]
                grades[course_id] = dict(
                    course_id=course_id, name=names.get(course_id),
                    earned_points=round(sum(row['score'] * row['weight_percent'] / 100 for row in known), 6),
                    published_weight_percent=round(sum(row['weight_percent'] for row in known), 6), final_grade=None,
                    items=[dict(title=row['title'], score=row['score'], weight_percent=row['weight_percent'],
                                calculation=f'{row["score"]:g} × {row["weight_percent"]:g}% = '
                                            f'{round(row["score"] * row["weight_percent"] / 100, 6):g}') for row in known],
                    unpublished=[row['title'] for row in rows if row not in known])
    return grades


def evidence_facts(tool_results, courses=(), entities=()):
    """What the answer checks compare with: deadline sources, grade totals and every number in the results."""
    assignments, announcements = {}, {}
    for result in tool_results:
        records = result.get('records', [])
        if result.get('tool') in {'assignments', 'course_work'}:
            for row in records:
                assignments[row['assignment_id']] = row
                for notice in row.get('announcements', []):
                    announcements[notice['announcement_id']] = notice
        if result.get('tool') == 'announcements':
            announcements.update((row['announcement_id'], row) for row in records)
        for notice in result.get('official_announcements', []):
            announcements[notice['announcement_id']] = notice
    # Without the assignment records, notices can still be checked for assignments the student can see.
    for entity in entities:
        if entity['type'] == 'assignment' and entity['entity_id'] not in assignments and announcements:
            assignments[entity['entity_id']] = dict(assignment_id=entity['entity_id'], course_id=entity['course_id'],
                                                    title=entity['title'])
    notices = list(announcements.values())
    deadlines = {key: deadline_facts(row, notices) for key, row in assignments.items()}
    aliases = [compact(name) for item in deadlines.values() for name in (item['short'], item['title'])]
    # A to-do that carries an assignment's name is about that assignment, so it is not told apart here.
    tasks = [dict(names=[compact(row['title']), compact(row['task_id'])], due=stored_moment(row['deadline']))
             for result in tool_results if result.get('tool') == 'personal_tasks' for row in result.get('records', [])
             if row.get('deadline') and not any(alias and alias in compact(row['title']) for alias in aliases)]
    task_titles = {row['task_id']: row['title'] for result in tool_results for row in result.get('records', [])
                   if isinstance(row, dict) and row.get('task_id') and row.get('title')}
    submissions = {row['assignment_id']: row for result in tool_results if result.get('tool') == 'submissions'
                   for row in result.get('records', [])}
    for key, item in deadlines.items():
        item['submission'] = item['submission'] or submissions.get(key)
    # Numbered names per course, to notice an assignment that the answer made up.
    visible = {}
    for title, course_id in [*((row['title'], row['course_id']) for row in assignments.values()),
                             *((entity['title'], entity['course_id']) for entity in entities if entity['type'] == 'assignment')]:
        visible.setdefault(course_id, set()).update(compact(match.group(0)) for match in MENTION.finditer(normalize(title)))
    written = compact(' '.join(str(row.get(field) or '') for result in tool_results
                               for row in [*result.get('records', []), *result.get('official_announcements', [])]
                               if isinstance(row, dict) for field in ('content', 'text', 'note', 'title')))
    return dict(visible=visible, written=written, tasks=tasks, task_titles=task_titles, announcement_query=bool(announcements) or any(
                    r.get('tool')=='announcements' or 'official_announcements' in r for r in tool_results),
                deadlines={key: facts for key, facts in deadlines.items() if facts['sources']},
                assignments=deadlines, grades=grade_facts(tool_results, courses),
                numbers=numbers_in([result for result in tool_results]),
                course_names={course['course_id']: course['name'] for course in courses})


# ---------------------------------------------------------------- answer text

TABLE_RULE = re.compile(r'^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)*\|?\s*$')


def cells(line):
    return [cell.strip() for cell in line.strip().strip('|').split('|')]


def table_row(header, line):
    """A table row as a sentence: a column's heading says what its date or number is."""
    parts = []
    for n, cell in enumerate(cells(line)):
        label = normalize(header[n]) if n < len(header) else ''
        telling = any(words.search(label) for words in (SAID_DEADLINE, SAID_SUBMITTED, SAID_OPENED, SAID_POSTED,
                                                        GRADE_WORDS, TOTAL_WORDS))
        if telling and GRADE_WORDS.search(label) and re.fullmatch(r'\d+(?:\.\d+)?', normalize(cell)):
            cell += ' 分' if not re.search(r'配分|比例|權重|占比', label) else '%'
        parts.append(('' if n == 0 else '，' if telling else '：' if n == 1 else '，')
                     + (f'{label}：' if telling else '') + cell)
    return ''.join(parts)


def statements(answer):
    """(paragraph index, sentence, the text it came from) in order; a table row or list item is its own sentence."""
    for number, paragraph in enumerate(re.split(r'\n\s*\n', answer or '')):
        header, lines = None, paragraph.split('\n')
        for n, line in enumerate(lines):
            if '|' in line and n + 1 < len(lines) and TABLE_RULE.match(lines[n + 1]) and '|' in lines[n + 1]:
                header = cells(line)
            elif '|' not in line:
                header = None
            elif header and not TABLE_RULE.match(line):
                yield number, table_row(header, line), line
                continue
            for sentence in re.split(r'(?<=[。；;！!？?])', line):
                if sentence.strip():
                    yield number, sentence, sentence


def sentences(answer):
    for number, sentence, _ in statements(answer):
        yield number, sentence


def safe_value(expression):
    operations = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}

    def value(node):
        if isinstance(node, ast.Expression):
            return value(node.body)
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return float(node.value)
        if isinstance(node, ast.BinOp) and type(node.op) in operations:
            return operations[type(node.op)](value(node.left), value(node.right))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -value(node.operand)
        raise ValueError
    try:
        return value(ast.parse(expression, mode='eval'))
    except (ValueError, SyntaxError, ZeroDivisionError):
        return None


def verified_results(text):
    """Results of arithmetic the answer writes out ("100 × 20% = 20", "20 + 7.5 = 27.5") that check out."""
    text = re.sub(r'(\d)\s*分(?=\s*[+\-×xX*÷/=])', r'\1', text)
    results = set()
    for match in EXPRESSION.finditer(text):
        expression = re.sub(r'[×xX]', '*', match.group(1)).replace('÷', '/')
        expression = re.sub(r'(\d+(?:\.\d+)?)\s*%', r'(\1/100)', expression)
        value = safe_value(expression)
        if value is not None and abs(value - float(match.group(2))) <= TOLERANCE:
            results.add(round(float(match.group(2)), 4))
    return results


def close(value, allowed):
    return any(abs(value - float(other)) <= TOLERANCE for other in allowed if other is not None)


def name_positions(sentence, names):
    """[(position, key)] where a compact name occurs in the sentence."""
    text, index = compact_map(normalize(sentence))
    found = []
    for key, name in names:
        if name:
            found += [(index[start], key) for start in _occurrences(text, name)]
    return sorted(found)


def _occurrences(text, needle):
    start = text.find(needle)
    while start >= 0:
        yield start
        start = text.find(needle, start + 1)


def known_days(*texts):
    """Every (month, day) written in this turn's data or by the student."""
    return {stated[1:3] for text in texts for stated in mentioned_dates(text)}


def unknown_claims(answer, names, facts, reported=()):
    """Dates or scores for a course the data does not have, and deadlines found in no source at all.
    The second needs facts['known_days']; sentences on `reported` items already have their own finding."""
    known, said = facts.get('known_days'), facts.get('student_days', set())
    course_names = [compact(name) for name in facts['course_names'].values()]
    findings = []
    for _, sentence in sentences(answer):
        text = normalize(sentence)
        dates = date_statements(text)
        days = [stated for stated, start, end in dates
                if stated[1:3] not in said and date_role(text, start, end, dates) != 'plan']
        if NOT_FOUND.search(text):
            continue
        if any(phrase and phrase in compact(text) for phrase in reported):
            continue
        if not any(name in compact(text) for name in course_names):
            for name in names:
                if name in compact(text) and (days or SCORE.search(TIME.sub(' ', text))):
                    findings.append(dict(code='claim_about_missing', entity=name,
                                         detail=f'回答替可見資料中找不到的「{name}」寫了日期或分數：「{sentence.strip()[:60]}」。'))
        if known is None or not (STATED_DEADLINE.search(text) and COURSE_WORK.search(text)) or NOT_A_DEADLINE.search(text):
            continue
        findings += [dict(code='unsupported_date', entity=None, stated=describe_date(stated),
                          detail=f'回答寫了期限 {describe_date(stated)}，本輪查詢資料中沒有這個日期。')
                     for stated in days if stated[1:3] not in known]
    return findings


SCHEDULED = re.compile(r'^[\s*]*(?:有|是的?|對)[\s*]*[，,。！!]|(?:已經?|有)(?:被)?(?:排入|排進|安排|排(?![程序除]))')
NOT_SCHEDULED = re.compile(r'沒|未|無|不|是否|有沒有|[嗎？?]')


def schedule_claims(answer):
    """Statements that a task is in a plan, for a turn that has no plan at all."""
    for _, sentence in sentences(answer):
        for clause in re.split(r'(?<=[，,；;])', normalize(sentence)):
            if SCHEDULED.search(clause) and not NOT_SCHEDULED.search(clause):
                return [dict(code='unsupported_schedule', entity=None, source='program', revisable=True,
                             detail='回答說這項待辦已排入計畫，但此聊天室沒有已保存的排程。截止日和狀態都不代表已排入。')]
    return []


# "11/10（二）、11/11（三）和 11/12": one list, so the words around it are about every date in it.
SAME_LIST = re.compile(r'[\s*]*(?:[（(][^）)\d]{1,3}[）)])?[\s*]*[、和與及跟][\s*]*')

WEEKDAY = re.compile(r'[\s*]*[（(](?:星期|禮拜|週|周)?[一二三四五六日天][）)][\s*]*')


def date_role(text, start, end, dates):
    """What the words around the date (or the list of dates) at text[start:end] say it is."""
    spans = sorted((begin, stop) for _, begin, stop in dates)
    for begin, stop in reversed(spans):
        if stop <= start and SAME_LIST.fullmatch(text, stop, start):
            start = begin
    for begin, stop in spans:
        if begin >= end and SAME_LIST.fullmatch(text, end, begin):
            end = stop
    weekday = WEEKDAY.match(text, end)  # "11/11（三）校慶停課": the bracket does not end the clause
    end = weekday.end() if weekday else end
    left = max([match.end() for match in BOUNDARY.finditer(text, 0, start)]
               + [stop for _, begin, stop in dates if stop <= start], default=0)
    right = min([match.start() for match in BOUNDARY.finditer(text, end)]
                + [begin for _, begin, _ in dates if begin >= end], default=len(text))
    before, after = text[left:start], text[end:right]
    clause = f'{before} {after}'
    if SAID_DEADLINE.search(clause):
        return 'deadline'
    if SAID_SUBMITTED.search(clause):
        return 'submitted'
    if SAID_OPENED.search(after) or SAID_OPENED.search(before):
        return 'opened' if not SAID_PLAN.search(before) else 'plan'
    if SAID_POSTED.search(clause):
        return 'posted'
    if SAID_PLAN.search(clause):
        return 'plan'
    if HAND_IN.match(after.strip()) or (SAID_DAY_OFF.search(after) and HAND_IN.search(after)):
        return 'deadline'
    return 'day_off' if SAID_DAY_OFF.search(clause) else 'unsaid'


def is_later(stated, limit):
    """Whether an answer's date is after a source date; a missing year means the nearest one."""
    months = stated[1] - limit[1]
    if stated[0] and limit[0]:
        months += 12 * (stated[0] - limit[0])
    elif abs(months) > 6:
        months += -12 if months > 0 else 12
    same_day = (months, stated[2]) == (0, limit[2])
    return (months, stated[2]) > (0, limit[2]) or bool(same_day and stated[3] and limit[3] and stated[3] > limit[3])


def invented_mentions(text, scope, facts):
    """Numbered assignments in the answer that the course does not have and no record mentions."""
    known = [facts['visible'][key] for key in (scope or facts['visible']) if key in facts['visible']]
    if not known or (scope and len(known) < len(scope)):
        return []
    names = set().union(*known)
    return [(match.start(), match.group(0)) for match in MENTION.finditer(text)
            if compact(match.group(0)) not in names and compact(match.group(0)) not in facts['written']]


ONLY_ANNOUNCEMENT = re.compile(r'(?:課程|相關|最新|新|官方|正式|老師|教師|助教|系統|的|公告)+')


def without_task_names(text, titles, *, keep_length=False):
    """The sentence with to-do names blanked: "閱讀課程公告" names a task and says nothing about announcements.
    A name that is itself just "課程公告" counts only in quotes or beside its ID."""
    for task_id, title in sorted(titles.items(), key=lambda item: -len(item[1])):
        name, key = re.escape(normalize(title)), re.escape(task_id)
        blank = (lambda match: '＿' * len(match[0])) if keep_length else '「待辦」'
        text = re.sub(rf'[「『"“《]\s*{name}\s*[」』"”》]|(?<![A-Za-z0-9]){key}[\s|*:：]*{name}'
                      rf'|{name}(?=[\s*]*[（(]\s*{key}\s*[）)])', blank, text)
        if not ONLY_ANNOUNCEMENT.fullmatch(compact(title)):
            text = re.sub(name, blank, text)
    return text


def check_answer(answer, facts, unmatched=(), unknown_courses=()):
    """Findings for one written answer; an empty list means nothing contradicted the evidence."""
    from tronclass.homework_facts import check_homework_counts
    findings = check_homework_counts(answer,facts.get('homework_facts'),facts['course_names'].values())
    parts = [raw for _, _, raw in statements(answer)]
    for match in re.finditer(r'(?<!\d)(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?'
                             r'[ \t*]*[（(]?[ \t]*(?:星期|禮拜|週)([一二三四五六日天])', answer):
        try:
            day = datetime(*map(int, match.groups()[:3])).date()
        except ValueError:
            continue
        actual = '一二三四五六日'[day.weekday()]
        if match[4].replace('天', '日') != actual:
            findings.append(dict(code='wrong_weekday', entity=str(day), stated=match[4],
                                 raw=[raw for raw in parts if match[0] in raw],
                                 detail=f'{day} 是星期{actual}，回答寫成星期{match[4]}。'))
    assignments = facts['assignments']
    aliases = [(key, compact(item['short'])) for key, item in assignments.items()]
    aliases += [(key, compact(item['title'])) for key, item in assignments.items()]
    course_aliases = [(key, compact(name)) for key, name in facts['course_names'].items()]
    grades = facts['grades']
    missing = []
    for item in unmatched:
        name = item['mention'].removeprefix(facts['course_names'].get(item.get('course_id'), ''))
        numbered = MENTION.search(name)
        missing.append((item['mention'], compact(numbered.group(0) if numbered else name)))
    task_aliases = [(n, name) for n, task in enumerate(facts.get('tasks', ())) for name in task['names']]
    affirmed = affirmed_deadlines(answer, facts)
    context_assignments, context_course, context_task, paragraph = [], None, None, None
    for number, sentence, raw in statements(answer):
        if number != paragraph:
            context_assignments, context_course, context_task, paragraph = [], None, None, number
        text = normalize(sentence)
        if not facts.get('announcement_query') and '公告' in text:
            plain = re.sub(r'[|*\s：:]', '', without_task_names(text, facts.get('task_titles', {})))
            if re.search(r'(?:查無|未查到|沒有|無相關|找不到)[^，。]{0,14}公告|'
                         r'公告(?:欄|紀錄|記錄|資料)?(?:沒有|無相關|查無|未查到|找不到|無$)', plain):
                findings.append(dict(code='unqueried_source',entity='announcements',
                                     raw=[raw], detail='本輪未查詢公告，不能宣稱沒有公告。請限於實際查得的資料。'))
        courses_here = [key for _, key in name_positions(sentence, course_aliases)]
        if courses_here:
            context_course = courses_here[-1]
        scope = set(courses_here) or ({context_course} if context_course else set())
        mentions = []
        for position, key in name_positions(sentence, aliases):
            if mentions and mentions[-1][0] == position:
                mentions[-1][1].add(key)
            else:
                mentions.append((position, {key}))
        mentions = [(position, {key for key in keys if assignments[key]['course_id'] in scope} or keys)
                    for position, keys in mentions]
        # A missing item is a mention too: dates after it belong to it (reported below), not to the
        # assignment named before it.
        invented = [] if not facts.get('visible') else [
            (position, name) for position, name in invented_mentions(without_task_names(text, facts['task_titles']), scope, facts)
            if not any(compact(name) in phrase for _, phrase in missing)]
        mentions = sorted(mentions + [(position, set()) for position, _ in [*name_positions(sentence, missing), *invented]],
                          key=lambda mention: mention[0])
        dates = date_statements(text)
        named_tasks = name_positions(sentence, task_aliases)
        # A date right after a to-do's name that is that to-do's own deadline says nothing about an assignment.
        others = [item for item in dates if not own_task_date(item, named_tasks, mentions, context_task, facts)]
        findings += deadline_findings(text, others, mentions, context_assignments, facts, affirmed)
        if named_tasks and (not mentions or named_tasks[-1][0] > mentions[-1][0]):
            context_task = named_tasks[-1][1]
        elif mentions:
            context_task = None
        if mentions:
            context_assignments = sorted(mentions[-1][1])
        findings += grade_findings(text, courses_here or ([context_course] if context_course else []), facts)
        for mention, phrase in [*missing, *((name, compact(name)) for _, name in invented)]:
            if phrase and phrase in compact(text) and not NOT_FOUND.search(text) and (
                    dates or SCORE.search(text)):
                findings.append(dict(code='claim_about_missing', entity=mention,
                                     detail=f'回答替可見資料中找不到的「{mention}」寫了日期或分數：「{sentence.strip()[:60]}」。'))
    dated = {finding.get('stated') for finding in findings}
    findings += [finding for finding in unknown_claims(answer, unknown_courses, facts, [phrase for _, phrase in missing])
                 if finding['code'] != 'unsupported_date' or finding['stated'] not in dated]
    seen, unique = set(), []
    for finding in findings:
        key = (finding['code'], finding.get('entity'), finding.get('stated'))
        if key not in seen:
            seen.add(key)
            unique.append(dict(finding, source='program', revisable=True))
        elif finding.get('raw'):
            next(item for item in unique if (item['code'], item.get('entity'), item.get('stated')) == key)['raw'] += finding['raw']
    return unique


def without_sentences(answer, findings):
    """The answer without the sentences of wording findings and a note of what was removed; None when a
    finding is about a fact, or when nothing would be left to show."""
    if not findings or any(finding['code'] not in REMOVABLE or not finding.get('raw') for finding in findings):
        return None
    for raw in {raw for finding in findings for raw in finding['raw']}:
        answer = answer.replace(raw, '')
    if not re.search(r'[\u4e00-\u9fffA-Za-z]{2}', answer):
        return None
    notes = '\n'.join(f'- {finding["detail"]}' for finding in findings)
    return f'{re.sub(r"\n{3,}", chr(10) * 2, answer).strip()}\n\n**查核**：已移除與本輪資料不符的句子，其餘內容通過核對。\n{notes}'


def own_task_date(date, named_tasks, mentions, inherited, facts):
    stated, start, _ = date
    before = [(position, key) for position, key in named_tasks if position < start]
    if before:
        nearest = before[-1]
        if any(nearest[0] < position < start for position, _ in mentions):
            return False
        key = nearest[1]
    elif mentions or inherited is None:
        return False
    else:
        key = inherited
    return same_moment(stated, facts['tasks'][key]['due'])


def affirmed_deadlines(answer, facts):
    """Assignments whose deadline in force the answer states as such, with its time."""
    found = set()
    for _, sentence in sentences(answer):
        text = normalize(sentence)
        if not AFFIRMED.search(text):
            continue
        for stated, _, _ in date_statements(text):
            found |= {key for key, item in facts['deadlines'].items() if item['effective'] and any(
                same_moment(stated, date) and (stated[3] is not None or date[3] is None)
                for date in item['effective']['dates'])}
    return found


def told_as_history(text, start, source):
    """The sentence names the superseded source before the date and does not rely on it."""
    before = text[:start]
    if CLAIMED.search(text):
        return False
    if source['kind'] == 'field':
        return bool(FIELD_LABEL.search(before))
    named = [match.start() for match in re.finditer(
        rf'(?<![A-Za-z0-9]){re.escape(source["id"])}(?![A-Za-z0-9])'
        rf'|[「『"“《]\s*{re.escape(normalize(source["title"]))}', before)]
    return bool(named) and not any(RELIED_ON.search(before[:position]) for position in named)


def deadline_findings(text, dates, mentions, inherited, facts, affirmed=frozenset()):
    bound = []
    ends = {start: end for _, start, end in dates}
    for stated, start, _ in dates:
        before = [keys for position, keys in mentions if position < start]
        after = [keys for position, keys in mentions if position >= start]
        candidates = sorted(before[-1] if before else after[0] if after else inherited)
        bound.append((stated, start, [facts['deadlines'][key] for key in candidates if key in facts['deadlines']]))

    def in_force(stated, item):
        return item['effective'] and any(same_moment(stated, date) for date in item['effective']['dates'])
    # A sentence that also gives the deadline in force is telling the history of the change.
    current = {item['assignment_id'] for stated, _, items in bound for item in items if in_force(stated, item)}
    findings = []
    own = without_task_names(text, facts.get('task_titles', {}), keep_length=True)
    for stated, start, items in bound:
        role = date_role(own, start, ends[start], dates) if items else None
        if role == 'submitted':
            found = [submission_finding(stated, item) for item in items]
            findings += [found[0]] if all(found) else []
            continue
        if role in {'opened', 'posted', 'day_off'}:
            continue  # the days themselves are compared with the records in unknown_claims
        if role == 'plan':
            limits = [date for item in items if item['effective'] for date in item['effective']['dates']]
            if (len(items) == 1 and limits and all(is_later(stated, limit) for limit in limits)
                    and DOING.search(own) and not AFTER_THE_FACT.search(own)):
                findings.append(dict(code='late_advice', entity=items[0]['assignment_id'], stated=describe_date(stated),
                                     detail=f'回答建議在 {describe_date(stated)} 處理「{items[0]["title"]}」，'
                                            f'已晚於有效期限 {effective_text(items[0])}。'))
            continue
        if not items or HISTORICAL.search(text[max(0, start - 8):start]) or any(in_force(stated, item) for item in items):
            continue
        if any(item['assignment_id'] in current for item in items):
            continue
        superseded = [(item, source) for item in items for source in item['sources']
                      if source is not item['effective'] and any(same_moment(stated, date) for date in source['dates'])]
        if superseded and (SUPERSEDED_AFTER.match(text, ends[start]) or all(
                item['assignment_id'] in affirmed and told_as_history(text, start, source) for item, source in superseded)):
            continue
        if superseded:
            item, source = superseded[0]
            findings.append(dict(code='outdated_deadline', entity=item['assignment_id'], stated=describe_date(stated),
                                 detail=f'「{item["title"]}」寫成 {describe_date(stated)}，這是{source_label(source)}的期限，'
                                        f'已被更正；有效期限為 {effective_text(item)}。'))
        elif TODAY_IS.search(text[:start]) and not DUE_AFTER.match(text, ends[start]):
            continue
        elif DEADLINE_CONTEXT.search(text) and not any(
                same_moment(stated, known) for item in items for known in item['known']):
            item = items[0]
            findings.append(dict(code='unsupported_deadline', entity=item['assignment_id'], stated=describe_date(stated),
                                 detail=f'「{item["title"]}」寫成 {describe_date(stated)}，本輪資料沒有這個期限；'
                                        f'有效期限為 {effective_text(item)}。'))
    return findings


def submission_finding(stated, item):
    """A stated submission time against the record; None when it agrees or there is no record."""
    record = item.get('submission')
    if not isinstance(record, dict) or (not record.get('submitted_at') and '未' not in str(record.get('status'))):
        return None
    if record.get('submitted_at') and same_moment(stated, stored_moment(record['submitted_at'])):
        return None
    actual = f'繳交時間為 {describe_date(stored_moment(record["submitted_at"]))}' if record.get('submitted_at') else '狀態為未繳'
    return dict(code='submission_mismatch', entity=item['assignment_id'], stated=describe_date(stated),
                detail=f'回答寫「{item["title"]}」在 {describe_date(stated)} 繳交，本輪紀錄的{actual}。')


def named_items(text, records):
    """[(position, item)] for graded items named in the sentence."""
    full = name_positions(text, [(n, compact(item['title'])) for n, item in enumerate(records)])
    exact = {position for position, _ in full}
    # "作業一" may be an item of several courses; the whole title says which one.
    short = [(position, n) for position, n in name_positions(
        text, [(n, compact(assignment_short_name(item['title']))) for n, item in enumerate(records)]) if position not in exact]
    return [(position, records[n]) for position, n in sorted({*full, *short})]


def item_values(item):
    contribution = [] if item.get('weight_percent') is None else [item['score'] * item['weight_percent'] / 100]
    return [item['score'], *contribution]


def grade_findings(text, courses_here, facts):
    grades = facts['grades']
    if not grades or HYPOTHETICAL.search(text) or not (
            GRADE_WORDS.search(text) or TOTAL_WORDS.search(text) or any(key in grades for key in courses_here)
            or named_items(text, [item for record in grades.values() for item in record['items']])):
        return []
    blanked = TIME.sub(lambda m: ' ' * len(m.group(0)), text)
    bound = [grades[key] for key in courses_here if key in grades] or (
        list(grades.values()) if len(grades) == 1 else [])
    totals = [value for record in (bound or grades.values())
              for value in (record['earned_points'], record['final_grade']) if value is not None]
    supported = facts['numbers'] | verified_results(blanked)
    named = named_items(text, [item for record in (bound or grades.values()) for item in record['items']
                               if item.get('score') is not None])
    findings, claimed = [], set()
    # A genuine quiz score elsewhere in the snapshot cannot substantiate an exam claim.
    for exam in re.finditer(r'(期[中末]考(?:試)?)(?:的)?(?:成績|分數|得分)?(?:為|是|考了|得了|拿到|[:：])?\s*', blanked):
        score = SCORE.match(blanked, exam.end())
        if not score:
            continue
        candidates = [item['score'] for record in (bound or grades.values()) for item in record['items']
                      if exam[1][:3] in item['title'] and item.get('score') is not None]
        if not close(number_value(score['n']), candidates):
            findings.append(dict(code='grade_mismatch',entity=None,stated=score['n'],
                                 detail=f'本輪沒有對應的{exam[1]}分數依據，不能以其他評量代替。'))
    for word in TOTAL_WORDS.finditer(blanked):
        score = SCORE.search(blanked, word.end(), word.end() + 16)
        if score is None:
            continue
        value = number_value(score.group('n'))
        claimed.add(score.start())
        # "作業一 88 分，加權後 6.6 分": the weighted score of the item just named, not a course total.
        parts = [] if '總' in word.group(0) or '合計' in word.group(0) else [
            number for position, item in named if position < word.start() for number in item_values(item)]
        if not close(value, [*totals, *parts]):
            record = bound[0] if len(bound) == 1 else None
            expected = (f'{record["name"]}依已公布分項實得 {record["earned_points"]:g} 分'
                        f'（已公布配分 {record["published_weight_percent"]:g}%）') if record else '本輪成績資料中的實得分數'
            findings.append(dict(code='grade_mismatch', entity=record['course_id'] if record else None,
                                 stated=f'{value:g}', detail=f'回答寫「{word.group(0)} {value:g} 分」，但{expected}。'))
    for score in SCORE.finditer(blanked):
        if score.start() in claimed:
            continue
        value = number_value(score.group('n'))
        before = [item for position, item in named if position < score.start()]
        others = [item for record in grades.values() for item in record['items']
                  if item.get('score') is not None and all(item is not shown for _, shown in named)]
        if (before and not close(value, item_values(before[-1])) and not re.search(r'比|高於|低於|相差|平均', blanked)
                and not close(value, [n for _, item in named for n in item_values(item)])
                and not close(value, verified_results(blanked)) and close(value, [n for item in others for n in item_values(item)])):
            findings.append(dict(code='grade_mismatch', entity=bound[0]['course_id'] if len(bound) == 1 else None,
                                 stated=f'{value:g}', detail=f'回答把其他項目的 {value:g} 分寫成「{before[-1]["title"]}」的分數，'
                                                            f'紀錄為 {before[-1]["score"]:g} 分。'))
            continue
        if not close(value, supported):
            record = bound[0] if len(bound) == 1 else None
            findings.append(dict(code='unsupported_number', entity=record['course_id'] if record else None,
                                 stated=f'{value:g}', detail=f'回答寫了 {value:g} 分，本輪成績資料與回答中的計算都沒有這個數值。'))
    return findings


def source_label(source):
    if source is None:
        return '無有效來源'
    if source['kind'] == 'field':
        return '原始作業欄位'
    return f'{source["id"]}「{source["title"]}」（{source["posted_at"]} 發布）'


def effective_text(item):
    source = item['effective']
    if source is None:
        return '無法確認'
    return '、'.join(describe_date(date) for date in source['dates']) + f'（依{source_label(source)}）'


def reply_findings(reply, entities, unknown_courses=()):
    """A direct reply without any query that still states a course deadline or a score."""
    names = [compact(entity['title']) for entity in entities if entity['type'] == 'course']
    names += [compact(assignment_short_name(entity['title'])) for entity in entities if entity['type'] == 'assignment']
    names += [compact(name) for name in unknown_courses]
    text = normalize(reply or '')
    if not any(name and name in compact(text) for name in names):
        return []
    dated = any(DEADLINE_CONTEXT.search(sentence) and date_statements(normalize(sentence))
                for _, sentence in sentences(reply))
    scored = bool(GRADE_WORDS.search(text) and SCORE.search(TIME.sub(' ', text)))
    if not (dated or scored):
        return []
    return [dict(code='unsupported_reply', source='program', revisable=True,
                 detail='直接回覆寫了課程期限或分數，但本輪沒有查詢任何課程資料；課程事實必須先用工具查詢，'
                        '請改為提出查詢（calls），reply 留空。')]


# ---------------------------------------------------------------- program answers

def blocked_answer(findings, facts):
    """The checked answer is withheld; show what failed and what this turn's records say instead."""
    lines = ['模型回答與本輪查詢資料不一致，已攔截，未顯示該回答。', '', '**不一致之處**', '']
    lines += [f'- {finding["detail"]}' for finding in findings]
    deadlines = sorted({finding['entity'] for finding in findings
                        if finding['code'] in DEADLINE_CODES and finding.get('entity')})
    grades = sorted({finding['entity'] for finding in findings
                     if finding['code'] in {'grade_mismatch', 'unsupported_number'} and finding.get('entity')})
    facts_lines = []
    if any(finding['code']=='homework_count_mismatch' for finding in findings) and facts.get('homework_facts'):
        counts=facts['homework_facts']['counts']
        facts_lines.append(f"- 本輪作業紀錄：已確認未繳：{counts['unsubmitted']} 項；已繳：{counts['submitted']} 項；狀態未知：{counts['unknown']} 項。已繳不代表已完成。")
    for key in deadlines:
        item = facts['deadlines'][key]
        course = facts['course_names'].get(item['course_id'], item['course_id'])
        replaced = [f'{source_label(source)} {"、".join(describe_date(date) for date in source["dates"])}'
                    for source in item['sources'] if source is not item['effective']]
        facts_lines.append(f'- {course}「{item["title"]}」：有效期限 {effective_text(item)}'
                           + (f'；已被取代：{"；".join(replaced)}' if replaced else '') + '。')
    for key in grades:
        record = facts['grades'][key]
        facts_lines.append(f'- {record["name"]}：已公布分項實得 {record["earned_points"]:g} 分，'
                           f'已公布配分 {record["published_weight_percent"]:g}%'
                           + (f'，總成績 {record["final_grade"]:g}' if record['final_grade'] is not None else '，總成績尚未公布') + '。')
        facts_lines += [f'  - {item["title"]}：{item["calculation"] or item["score"]}' for item in record['items']]
        if record['unpublished']:
            facts_lines.append(f'  - 未公布：{"、".join(record["unpublished"])}（不當作零分）')
    if facts_lines:
        lines += ['', '**依本輪資料**', '', *facts_lines]
    lines += ['', '其餘內容無法確認。完整查詢結果保留在來源與工具紀錄，可重新提問。']
    return '\n'.join(lines)


def insufficient_answer(unmatched, entities, evidence):
    """No answering model: the named item is not in the visible data, or every query came back empty."""
    lines = []
    for item in unmatched:
        lines.append(f'可見資料中找不到「{item["mention"]}」，因此不推定它的日期、成績或內容。')
        if item.get('course_id'):
            course = next((entity['title'] for entity in entities
                           if entity['type'] == 'course' and entity['course_id'] == item['course_id']), item['course_id'])
            titles = [entity['title'] for entity in entities
                      if entity['type'] == 'assignment' and entity['course_id'] == item['course_id']]
            if titles:
                lines.append(f'{course}目前可見的作業：{"、".join(titles)}。')
    empty = [call for call in evidence['calls'] if call['status'] == 'empty']
    if empty and not unmatched:
        lines += [f'本輪 {call["tool"]}（{call["course_id"] or "全部範圍"}）回傳 0 筆紀錄。' for call in empty]
        lines.append('可見資料中沒有相關紀錄，因此不作推定。')
    lines.append('請確認名稱或範圍後再問一次。本輪未呼叫回答模型，也未修改資料。')
    return '\n\n'.join(lines)
