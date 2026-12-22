"""Extract calendar scope and an optional time budget independently of intent."""
from dataclasses import dataclass
from datetime import date, timedelta
import re
import unicodedata

from tronclass.system1 import GREETINGS
from tronclass.write_request import number_value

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


@dataclass(frozen=True)
class ReadRequest:
    text: str
    start: date | None
    end: date | None
    budget: int | None
    week: bool = False
    cutoff: str = ''


def extract(question, today):
    text = re.sub(r'\s+', '', unicodedata.normalize('NFKC', question)).strip('!?。~')
    text = text.replace('甚麼', '什麼').replace('星期', '週').replace('禮拜', '週').replace('周', '週')
    for greeting in sorted(GREETINGS, key=len, reverse=True):
        if text.casefold().startswith(greeting):
            rest = text[len(greeting):]
            if not rest or greeting.isascii() and re.match('[a-zA-Z]', rest):
                return None
            text = rest.lstrip(',.。!?、~')
            break
    if not text or UNSUPPORTED.search(text):
        return None
    middle = MID_MONTH.search(text)
    if middle:
        month = int(number_value(middle[1]))
        text = text[:middle.start()] + f'{month}月15日' + text[middle.end():]
    matches = list(CALENDAR.finditer(text))
    if len(matches) > 1:
        return None
    start = end = budget = None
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
        if not start or week or limit[1] == '半' and (limit[2] != '小時' or limit[3]):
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
    text = re.sub(r'^(?:麻煩你?|請問|請?你?幫我(?:查詢|列出|查一下|看一下|看看)|請?告訴我|請?查詢|請)[,、]?', '', text)
    text = re.sub(r'[呢啊呀啦~]+$', '', text)
    if not text or re.search(r'[,、]', text):
        return None
    return ReadRequest(text, start, end, budget, week, cutoff)
