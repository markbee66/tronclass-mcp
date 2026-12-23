"""Parse calendar, request framing and bounded work lookups for both routing and write guards."""
from dataclasses import dataclass
from calendar import monthrange
from datetime import date, timedelta
import re
import unicodedata

from tronclass.system1 import GREETINGS
from tronclass.write_request import number_value

UNPARSED = object()

# Separate request framing from the requested operation. Never remove arbitrary
# leading words: they may carry a course, negation or write instruction.
FRAME = re.compile(
    r'^(?:(?:麻煩你?|請問|請你?|能不能|可不可以|可以)[,、]?)*'
    r'(?:(?:你?(?:幫|替|給)我|我想|我要)?'
    r'(?:查詢|搜尋|搜索|列出|列一列|顯示|告訴我|知道|找找|查查|看看|[找查]出?|看一下)'
    r'(?:一下|一遍)?[,、]?)?')
OVERVIEW = re.compile(r'我?(?:現在|目前)?還?(?:應該|該|需要|要)(?:完成|做|處理)(?:什麼|哪些事|哪些事情)')
PENDING = re.compile(
    r'我?還?(?:'
    r'(?:要|需要|應該|該)(?:完成|做|交|繳交)(?:什麼|哪些|哪幾份)作業|'
    r'(?:有)?(?:什麼|哪些|哪幾份)作業(?:還|尚)?(?:沒交|沒繳|未繳交?|未完成|沒完成|(?:要|需要)(?:完成|做|交)的?)|'
    r'(?:有)?(?:什麼|哪些)(?:未繳交?|沒交|未完成)的?作業|未繳作業(?:清單)?)')


@dataclass(frozen=True)
class WorkLookup:
    category: str
    include_tasks: bool
    semantic: dict | None = None


def work_lookup(text):
    """Recognize the entire read, independently of date and provider."""
    if OVERVIEW.fullmatch(text) or re.fullmatch(r'我?還?有(?:什麼|哪些)(?:事|事情)?(?:要|需要)(?:做|完成|處理)',text):
        return WorkLookup('',True)
    kinds = re.findall(r'心得報告|報告|作業|功課', text)
    if len(kinds)!=1:
        return None
    normalized = re.sub(r'^(我?)(?:現在|目前)',r'\1',text.replace(kinds[0], '作業'))
    normalized = re.sub(r'(哪些|什麼|哪幾份)作業(?:應該|還要|該)(完成|做|處理)$',r'\1作業需要\2',normalized)
    if PENDING.fullmatch(normalized) or re.fullmatch(
        r'我?還?(?:有?(?:哪些|什麼)作業(?:要繳|到期|截止)?|'
        r'(?:需要|應該|要|該)(?:完成|做|處理|交|繳交|繳)的作業(?:有哪些)?|'
        r'(?:要|需要)(?:處理|繳)(?:哪些|什麼)作業)', normalized):
        return WorkLookup(kinds[0] if '報告' in kinds[0] else '',
                          bool(re.search(r'完成|做|處理',normalized)))
    return None

OFFSETS = {'今天': 0, '今日': 0, '明天': 1, '明日': 1, '後天': 2, '大後天': 3}
WEEK = r'(?:下個?|本|這個?)?週[一二三四五六日天]?'
CALENDAR = re.compile(r'大後天|後天|今天|今日|明天|明日|' + WEEK +
                      r'|(?:(\d{4})[-/年])?(\d{1,2})[-/月](\d{1,2})(?:日|號)?')
BUDGET = re.compile(r'(?:我)?(?:只有|最多|可以用|可用|有|用|共)?(半|[一二兩三四五六七八九十百零\d]+)(?:個)?(小時|分鐘)(半)?')
UNSUPPORTED = re.compile(r'昨天|前天|上週|下下|上午|下午|晚上|早上|中午|今晚|明晚|週末|平日|假日|凌晨|點鐘|[一二三四五六七八九十\d]點|'
                         r'新增|刪除|移除|更新|修改|調整|存檔|保存|儲存|標記|取消|登記|寫入|記錄|改成|改到|順便|另外|以及|'
                         r'不要|不是|已經|已繳|已交|做了|完成了|排了|上次|剛剛|剛才|比較|衝突|為什麼|為何|補交|'
                         r'之後|以後|以內|整天|每天|每週|[「」“”":;；+]|或是|然後')

MID_MONTH = re.compile(r'(?<![一二三四五六七八九十零\d])([一二三四五六七八九]|十[一二]?|\d{1,2})月中(?=之前|以前|前)')

COUNT = r'(?:[1-9]\d{0,2}|[一二兩三四五六七八九]?十[一二三四五六七八九]?|[一二兩三四五六七八九])'
PERIOD = re.compile(
    r'(?P<left>(?:\d{4}[-/年])?\d{1,2}[-/月]\d{1,2}[日號]?)(?:至|到|~|–)'
    r'(?P<right>(?:\d{4}[-/年])?\d{1,2}[-/月]\d{1,2}[日號]?)|'
    r'(?P<calendar>本月|這個?月|下個?月|月底前|月底)(?:內)?|'
    rf'(?P<prefix>未來|接下來|往後|這)?(?P<count>{COUNT}|半)(?:個)?(?P<unit>天|日|週|月)(?P<suffix>以?內)?')


def period_bounds(match, today):
    """Inclusive date windows. Relative durations count the reference date as day one."""
    if match['left']:
        def endpoint(value):
            parts = list(map(int, re.findall(r'\d+', value)))
            return date(*parts) if len(parts)==3 else date(today.year, *parts)
        return endpoint(match['left']), endpoint(match['right'])
    if match['calendar']:
        first = today.replace(day=1)
        if match['calendar'].startswith('下'):
            first += timedelta(days=monthrange(first.year, first.month)[1])
        return (today if '月底' in match['calendar'] else first,
                first.replace(day=monthrange(first.year, first.month)[1]))
    if not (match['prefix'] or match['suffix']):
        raise ValueError
    if match['count']=='半':
        if match['unit']!='月':
            raise ValueError
        days = 15
    else:
        n = int(number_value(match['count']))
        if match['unit']=='月':
            year, month = divmod(today.month - 1 + n, 12)
            boundary = date(today.year + year, month+1, 1)
            last = monthrange(boundary.year, boundary.month)[1]
            return today, boundary.replace(day=last) if today.day>last else boundary.replace(day=today.day)-timedelta(days=1)
        days = n * (7 if match['unit']=='週' else 1)
    return today, today + timedelta(days=days-1)


@dataclass(frozen=True)
class ReadRequest:
    text: str
    start: date | None
    end: date | None
    budget: int | None
    week: bool = False
    cutoff: str = ''
    period: str = ''
    lookup: WorkLookup | None = None


def without_greeting(text):
    """Drop one opening greeting. None when nothing follows it, or when it is only the start of a longer word."""
    for greeting in sorted(GREETINGS, key=len, reverse=True):
        if text.casefold().startswith(greeting):
            rest = text[len(greeting):]
            if not rest or greeting.isascii() and re.match('[a-zA-Z]', rest):
                return None
            return rest.lstrip(',.。!?、~')
    return text


def extract(question, today):
    text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', question)).strip('!?。~')
    text = text.replace('甚麼', '什麼').replace('星期', '週').replace('禮拜', '週').replace('周', '週')
    text = without_greeting(text)
    if not text:
        return None
    periods = [m for m in PERIOD.finditer(text)
               if m['calendar'] or m['left'] or m['prefix'] or m['suffix']]
    if len(periods) > 1:
        return None
    period = periods[0] if periods else None
    if period:
        try:
            start, end = period_bounds(period, today)
        except (ValueError, OverflowError):
            return None
        if end < start:
            return None
        text = text[:period.start()].removesuffix('在').removesuffix('從') + text[period.end():]
    if UNSUPPORTED.search(text):
        return None
    middle = MID_MONTH.search(text)
    if middle:
        month = int(number_value(middle[1]))
        text = text[:middle.start()] + f'{month}月15日' + text[middle.end():]
    matches = list(CALENDAR.finditer(text))
    if len(matches) > 1 or (period and (matches or middle)):
        return None
    if not period:
        start = end = None
    budget = None
    week = False
    cutoff = ''
    if matches:
        match = matches[0]
        token = match[0]
        if token in OFFSETS:
            start = end = today + timedelta(days=OFFSETS[token])
        elif '週' in token:
            monday = today - timedelta(days=today.weekday())
            if token.startswith('下'):
                monday += timedelta(days=7)
            if token.endswith('週'):
                if token == '週':
                    return None
                week = True
                start, end = max(today, monday), monday + timedelta(days=6)
            else:
                offset = '一二三四五六日'.index(token[-1].replace('天', '日'))
                start = end = monday + timedelta(days=offset)
                if token.startswith('週') and start < today:
                    start = end = start + timedelta(days=7)
        else:
            try:
                start = end = date(int(match[1] or today.year), int(match[2]), int(match[3]))
            except ValueError:
                return None
        if start < today:
            return None
        tail = text[match.end():]
        before = re.match(r'之前|以前|前', tail)
        if before:
            if week or start <= today:
                return None
            cutoff = middle[0] if middle else token
            start, end = today, start - timedelta(days=1)
            tail = tail[before.end():]
        prefix = text[:match.start()]
        text = (prefix.removesuffix('在') if before else prefix) + tail
    if re.search(r'之前|以前', text):
        return None
    limits = list(BUDGET.finditer(text))
    if len(limits) > 1:
        return None
    if limits:
        limit = limits[0]
        if not start or week or period or limit[1] == '半' and (limit[2] != '小時' or limit[3]):
            return None
        if limit[3] and limit[2] != '小時':
            return None
        if not re.fullmatch(r'半|[0-9]{1,4}|(?:[一二兩三四五六七八九]百零?)?(?:[一二三四五六七八九]?十)?[一二兩三四五六七八九]?', limit[1]):
            return None
        count = .5 if limit[1] == '半' else number_value(limit[1])
        budget = int(count * (60 if limit[2] == '小時' else 1)) + (30 if limit[3] else 0)
        if not 0 < budget <= 1440:
            return None
        text = text[:limit.start()] + text[limit.end():]
    if re.search(r'\d|[/年月號]|[!?。]', text):
        return None
    text = text.strip(',.、')
    frame = FRAME.match(text)
    text = text[frame.end():]
    if frame[0]:
        text = text.removesuffix('嗎')
    text = re.sub(r'[呢啊呀啦~]+$', '', text)
    if not text or re.search(r'[,、]', text):
        return None
    if week or period:
        text = re.sub(r'^(我?)在?都?(?=需要|應該|要|該|還|有|哪些|什麼)', r'\1', text)
    lookup = work_lookup(text)
    if not lookup and start and not budget and (week or period or '報告' in text):
        from tronclass.semantic import classify_scoped_work
        if match := classify_scoped_work(text):
            lookup = WorkLookup(match['category'], match['include_tasks'], match)
    return ReadRequest(text, start, end, budget, week, cutoff, period[0] if period else '',lookup)
