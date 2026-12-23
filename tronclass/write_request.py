"""What the student's own message asks to change, bound to the task named before each value.

Task names and IDs are masked first, so words inside a name ("完成資料結構練習")
or its numbers ("作業三") are never read as a command or a value. Each value
belongs to the most recently named task; with one named task, values before the
name belong to it too. Values that cannot be bound stay unbound (task None).
This only reads the message: it never fills in a value the model did not propose.
"""
import re
import unicodedata
from dataclasses import dataclass, field

TASK_MARK, TEXT_MARK = '', ''
MIN_NAME_FRAGMENT = 3

# Spoken quantities: Arabic or Chinese numerals, minutes or hours ("一個半小時" is 90).
NUMBER = r'\d+(?:\.\d+)?|[零〇一二兩三四五六七八九十百]+'
CHINESE_DIGITS = {'零': 0, '〇': 0, '一': 1, '二': 2, '兩': 2, '三': 3, '四': 4, '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
FIELD_WORDS = {
    'remaining_minutes': '預估剩餘|預估剩下|預估還要|還剩下|還剩|剩下|剩餘|剩|還需要|還需|還要|還差',
    'completed_minutes': '已經投入|已投入|投入了|投入|已經做了|已經做|已做了|已做|做了|花了|用了|寫了|讀了|練習了',
    'estimated_minutes': '原本預估|原估|預估總共|預估|估計要|估計|總共|共需|預計要',
}
MINUTE_FIELDS = tuple(FIELD_WORDS)
QUANTITY = re.compile(
    r'(?P<boundary>[,，。;；!！?？、\n])'
    + ''.join(f'|(?P<{name}>{words})' for name, words in FIELD_WORDS.items())
    + r'|(?P<half_hour>半\s*個?\s*(?:小時|鐘頭))'
    + rf'|(?P<hours>(?P<h>{NUMBER})\s*個?\s*(?P<half>半)?\s*(?:小時|鐘頭|hours?|hrs?)'
    + rf'(?:\s*[又零]?\s*(?P<hm>{NUMBER})\s*(?:分鐘|分|minutes?|mins?))?)'
    + rf'|(?P<minutes>(?P<m>{NUMBER})\s*(?:分鐘|分|minutes?|mins?))'
    + rf'|(?P<bare>{NUMBER})', re.IGNORECASE)

DATE = re.compile(r'(?:(?P<y>\d{4})\s*[-/.年]\s*(?P<ym>\d{1,2})\s*[-/.月]\s*(?P<yd>\d{1,2})\s*[日號]?'
                  r'|(?P<m>\d{1,2})\s*/\s*(?P<d>\d{1,2})(?![\d/])'
                  r'|(?P<cm>\d{1,2})\s*月\s*(?P<cd>\d{1,2})\s*[日號]?)')
CHINESE_HOUR = r'[零〇一二兩三四五六七八九十]+'
TIME = re.compile(r'(?P<period>上午|早上|中午|下午|傍晚|晚上|凌晨)?\s*'
                  r'(?:(?P<h>\d{1,2})\s*[:：]\s*(?P<min>\d{2})'
                  rf'|(?P<ph>\d{{1,2}}|{CHINESE_HOUR})\s*[點点時](?:\s*(?P<pm>\d{{1,2}}|半)\s*分?)?)')
DEADLINE_WORDS = re.compile(r'截止|期限|到期|due|deadline', re.IGNORECASE)
IMPORTANCE_VALUE = {'1': 1, '一': 1, '低': 1, '2': 2, '二': 2, '中': 2, '3': 3, '三': 3, '高': 3}
IMPORTANCE = re.compile(r'重要性\s*(?:改為|改成|設為|設成|調為|調成|調到|為|是|:|：)?\s*(?P<a>[1-3一二三高中低])'
                        r'|(?P<b>[高中低])\s*重要性')
STATUS_WORDS = {
    'done': r'標記(?:為)?(?:已)?完成|設為(?:已)?完成|改為已完成|改成已完成|已經完成|已完成|完成了|做完|寫完|讀完|結束了|弄好了|弄完了|搞定了',
    'in_progress': r'進行中|開始做|已開始',
    'waiting': r'等待中|改為等待|標記為等待',
    'pending': r'改回待辦|改為待辦|改成待辦|還沒開始|未開始',
}
STATUS_MARKING = re.compile(r'標記|設為|改為|改成|狀態')
ZERO_WORDS = re.compile(r'不剩|沒有剩|已經好了')


def number_value(text):
    if text[0].isdigit():
        return float(text)
    total = current = 0
    for char in text:
        if char in CHINESE_DIGITS:
            current = CHINESE_DIGITS[char]
        elif char == '十':
            total, current = total + (current or 1) * 10, 0
        elif char == '百':
            total, current = total + (current or 1) * 100, 0
    return float(total + current)


def normalize(text):
    return unicodedata.normalize('NFKC', text or '')


def compact(text):
    return re.sub(r'[\W_]+', '', normalize(text).casefold())


def compact_map(text):
    """`compact(text)` plus, for each kept character, its index in `text` (already NFKC)."""
    chars, index = [], []
    for position, char in enumerate(text):
        if re.match(r'[\W_]', char):
            continue
        for folded in char.casefold():
            chars.append(folded)
            index.append(position)
    return ''.join(chars), index


def occurrences(haystack, needle):
    start = haystack.find(needle)
    while start >= 0:
        yield start
        start = haystack.find(needle, start + 1)


def task_mentions(question, tasks):
    """[(start, end, task IDs)] in NFKC(question): whole titles, a 3+ character fragment no other
    title shares, or a full task ID. Same-titled tasks share one mention."""
    text = normalize(question)
    message, index = compact_map(text)
    titles = {task['task_id']: compact(task['title']) for task in tasks}
    found = {}
    for key, title in titles.items():
        if not title:
            continue
        others = {other for other in titles.values() if other != title}
        best = title if title in message else max(
            (title[i:j] for i in range(len(title)) for j in range(i + MIN_NAME_FRAGMENT, len(title) + 1)
             if title[i:j] in message and not any(title[i:j] in other for other in others)),
            key=len, default=None)
        for start in occurrences(message, best) if best else ():
            span = (index[start], index[start + len(best) - 1] + 1)
            found.setdefault(span, set()).add(key)
    for task in tasks:
        for match in re.finditer(r'(?<![A-Za-z0-9_-])' + re.escape(task['task_id']) + r'(?![A-Za-z0-9_-])', text):
            found.setdefault(match.span(), set()).add(task['task_id'])
    spans = []
    for (start, end), keys in sorted(found.items(), key=lambda item: (item[0][0], -item[0][1])):
        if spans and start < spans[-1][1]:
            continue  # overlapping: the earlier, longer name wins
        spans.append((start, end, frozenset(keys)))
    return spans


@dataclass
class TaskRequest:
    """What one message asks for one task (or for an unnamed target when the key is None)."""
    fields: dict = field(default_factory=lambda: {name: set() for name in MINUTE_FIELDS})
    explicit: dict = field(default_factory=lambda: {name: set() for name in MINUTE_FIELDS})  # completeness
    values: set = field(default_factory=set)  # minute numbers without a field word
    deadlines: list = field(default_factory=list)  # [(year or None, month, day, (hour, minute) or None)]
    deadline_requested: bool = False
    importance: set = field(default_factory=set)
    statuses: set = field(default_factory=set)
    status_requested: bool = False
    finished: bool = False
    explicit_zero: bool = False



@dataclass
class Request:
    tasks: dict
    mentions: list
    masked: str
    strong: frozenset = frozenset()  # tasks named by their whole title or full ID, not only a fragment

    def for_task(self, task_id):
        return self.tasks.get(task_id) or TaskRequest()

    def unbound(self):
        return self.tasks.get(None) or TaskRequest()

    def other_tasks(self, task_id):
        return [request for key, request in self.tasks.items() if key not in (None, task_id)]


QUOTED = re.compile(r'「[^」]*」|『[^』]*』|“[^”]*”|"[^"]*"')


def mask(question, tasks):
    """Task names become one TASK_MARK each; quoted text (new names, notes) becomes TEXT_MARK."""
    text = normalize(question)
    mentions = task_mentions(text, tasks)
    pieces, cursor = [], 0
    for start, end, _ in mentions:
        pieces += [QUOTED.sub(TEXT_MARK, text[cursor:start]), TASK_MARK]
        cursor = end
    pieces.append(QUOTED.sub(TEXT_MARK, text[cursor:]))
    return ''.join(pieces), mentions


def clock(match):
    if match.group('h') is not None:
        hour, minute = int(match.group('h')), int(match.group('min'))
    else:
        hour = int(number_value(match.group('ph')))
        minute = 30 if match.group('pm') == '半' else int(match.group('pm') or 0)
    period = match.group('period')
    if period in {'下午', '傍晚', '晚上'} and hour < 12:
        hour += 12
    if period == '凌晨' and hour == 12:
        hour = 0
    return (hour, minute) if hour < 24 and minute < 60 else None


WEEKDAY_GAP = re.compile(r'\s*(?:[（(][^）)\d]{1,3}[）)])?\s*')
CLOCK = re.compile(r'\d{1,2}\s*[:：]\s*\d{2}')


def date_statements(text):
    """[(stated, start, end)]: each date with the clock time right after it (a weekday in brackets may sit
    between). stated is (year or None, month, day, (hour, minute) or None)."""
    found = []
    for match in DATE.finditer(text):
        groups = match.groupdict()
        year = int(groups['y']) if groups['y'] else None
        keys = ('ym', 'yd') if year else ('m', 'd') if groups['m'] else ('cm', 'cd')
        month, day = (int(groups[key]) for key in keys)
        if not (1 <= month <= 12 and 1 <= day <= 31):
            continue
        after = TIME.match(text, WEEKDAY_GAP.match(text, match.end()).end())
        moment = clock(after) if after else None
        found.append(((year, month, day, moment), match.start(), after.end() if moment else match.end()))
    return found


def read_dates(text):
    """[(year, month, day, (hour, minute) or None)] and the text with dates and clock times blanked."""
    found = date_statements(text)
    blanked = list(text)
    for _, start, end in found:
        blanked[start:end] = ' ' * (end - start)
    blanked = CLOCK.sub(lambda m: ' ' * len(m.group(0)), ''.join(blanked))
    return [item for item, _, _ in found], blanked


def parse_request(question, tasks):
    """Per-task requested fields of one message, after masking task names and quoted text."""
    masked, mentions = mask(question, tasks)
    requests = {}
    marks = [i for i, char in enumerate(masked) if char == TASK_MARK]
    bound = [keys for _, _, keys in mentions]
    single = bound[0] if bound and len(set(bound)) == 1 else None

    def owner(position):
        before = [n for n, mark in enumerate(marks) if mark < position]
        return bound[before[-1]] if before else single

    def entries(keys):
        return [requests.setdefault(key, TaskRequest()) for key in (keys or (None,))]

    # Clauses split at sentence punctuation; dates, importance and status are read per clause.
    for clause in re.finditer(r'[^,，。;；!！?？\n]+', masked):
        text, offset = clause.group(0), clause.start()
        dates, _ = read_dates(text)
        if dates:
            for item in entries(owner(offset + DATE.search(text).start())):
                item.deadlines += dates
                item.deadline_requested |= bool(DEADLINE_WORDS.search(text))
        for match in IMPORTANCE.finditer(text):
            for item in entries(owner(offset + match.start())):
                item.importance.add(IMPORTANCE_VALUE[match.group('a') or match.group('b')])
        for status, words in STATUS_WORDS.items():
            for match in re.finditer(words, text):
                for item in entries(owner(offset + match.start())):
                    item.statuses.add(status)
                    item.status_requested |= bool(STATUS_MARKING.search(text[max(0, match.start() - 4):match.end()]))
                    item.finished |= status == 'done'
        # "我完成〔任務〕了": the completion word belongs to the task named right after it.
        for match in re.finditer(r'完成\s*(?=' + TASK_MARK + ')', text):
            for item in entries(bound[marks.index(offset + match.end())]):
                item.statuses.add('done')
                item.finished = True
        for match in ZERO_WORDS.finditer(text):
            for item in entries(owner(offset + match.start())):
                item.explicit_zero = True

    # Minutes: dates, times and importance are blanked first so "11/10" or "重要性3" are not minutes.
    _, blanked = read_dates(masked)
    blanked = IMPORTANCE.sub(lambda m: ' ' * len(m.group(0)), blanked)
    current_field, field_end = None, 0
    for match in QUANTITY.finditer(blanked):
        kind = match.lastgroup  # the outer group closes last, so this is never an inner number group
        if kind == 'boundary':
            current_field = None
            continue
        if kind in FIELD_WORDS:
            current_field, field_end = kind, match.end()
            continue
        if kind == 'half_hour':
            amount = 30.0
        elif kind == 'hours':
            amount = number_value(match.group('h')) * 60 + (30 if match.group('half') else 0)
            amount += number_value(match.group('hm')) if match.group('hm') else 0
        else:
            amount = number_value(match.group('m') if kind == 'minutes' else match.group('bare'))
        if amount != int(amount):
            continue
        # A unit, or a bare number right after the field word ("剩90"), is an explicit request.
        explicit = kind != 'bare' or bool(re.fullmatch(r'[\s了約大概共]*', blanked[field_end:match.start()]))
        for item in entries(owner(match.start())):
            if current_field:
                item.fields[current_field].add(int(amount))
                if explicit:
                    item.explicit[current_field].add(int(amount))
                if current_field == 'remaining_minutes' and amount == 0:
                    item.explicit_zero = True
            else:
                item.values.add(int(amount))
    message = compact(question)
    strong = {task['task_id'] for task in tasks if compact(task['title']) and compact(task['title']) in message}
    strong |= {key for start, end, keys in mentions for key in keys if normalize(question)[start:end] == key}
    return Request(requests, mentions, masked, frozenset(strong))


def requested_quantities(question):
    """Minute values the message states, overall and by the field word before them (names not masked)."""
    values, by_field, current_field = set(), {key: set() for key in FIELD_WORDS}, None
    for match in QUANTITY.finditer(normalize(question)):
        kind = match.lastgroup
        if kind == 'boundary':
            current_field = None
            continue
        if kind in FIELD_WORDS:
            current_field = kind
            continue
        if kind == 'half_hour':
            amount = 30.0
        elif kind == 'hours':
            amount = number_value(match.group('h')) * 60 + (30 if match.group('half') else 0)
            amount += number_value(match.group('hm')) if match.group('hm') else 0
        else:
            amount = number_value(match.group('m') if kind == 'minutes' else match.group('bare'))
        if amount != int(amount):
            continue
        values.add(int(amount))
        if current_field:
            by_field[current_field].add(int(amount))
    return values, by_field


def deadline_parts(value):
    """(year, month, day, (hour, minute)) of a stored ISO deadline in its own offset."""
    from datetime import datetime
    moment = datetime.fromisoformat(value)
    return moment.year, moment.month, moment.day, (moment.hour, moment.minute)


def deadline_matches(value, stated):
    """An ISO deadline matches a stated date when the date (and the year and time, if stated) agree."""
    year, month, day, moment = deadline_parts(value)
    s_year, s_month, s_day, s_moment = stated
    return (s_month, s_day) == (month, day) and s_year in (None, year) and s_moment in (None, moment)


def describe_date(stated):
    year, month, day, moment = stated
    text = f'{year}/{month}/{day}' if year else f'{month}/{day}'
    return text + (f' {moment[0]:02d}:{moment[1]:02d}' if moment else '')
