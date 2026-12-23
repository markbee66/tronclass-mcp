"""Deterministic evidence checks around tool results; they link and count, never decide facts."""
import re
import unicodedata

SCHEDULE_WORDS = re.compile(r'截止|延期|延到|更正|改為|改成|改到|繳交|上傳|逾時|期限|時間')
# After the word, an amount, a clock time or a date is not the number of the assignment: "作業120分鐘",
# "作業三項未繳", "作業五點前", "作業十一月底". "作業三項目" and "作業三週五交" do name assignment three.
AMOUNT = (r'\s*(?:分鐘|個?半?(?:小時|鐘頭)|[%％]|點(?!名)|[:：]\d\d)|[月百千]|成(?!績)|項(?!目)|份(?!量)|個(?!人)|天(?!氣)|次|篇'
          r'|題(?![目型])|頁(?![數面])|[週周](?![一二三四五六日天末])')
# One well-formed numeral. In "作業三一共" and "作業一起交", 一 belongs to the next word.
ONE_WORD = '一[共起律樣定直般些併切旦]'
NUMERAL = rf'(?!{ONE_WORD})(?:[二三四五六七八九]?十(?!{ONE_WORD})[一二三四五六七八九]|[二三四五六七八九]?十|[一二三四五六七八九])'
MENTION = re.compile(rf'(作業|心得報告|lab)\s*({NUMERAL}(?!{AMOUNT})(?=$|{ONE_WORD}|[^一二三四五六七八九十])'
                     rf'|\d+(?!\d|\.\d|\s*[/月]\s*\d|{AMOUNT}))', re.IGNORECASE)
DESCRIPTIVE = re.compile(r'(?:期中|期末|補交|補充|加分|選做|額外)(?:(?![要不沒有嗎交繳是的和跟與及前後完週周])[\u4e00-\u9fffA-Za-z0-9]){0,12}作業')
QUOTED_NAME = re.compile(r'[「“"]([^」”"\n]{1,60}(?:作業|報告))[」”"]')


def compact(text):
    return re.sub(r'[\W_]+', '', unicodedata.normalize('NFKC', text or '').casefold())


def assignment_short_name(title):
    """'作業三：二元搜尋樹' -> '作業三'; titles without a colon are used whole."""
    return re.split(r'[：:]', title, maxsplit=1)[0].strip()


def related_announcements(assignment, announcements):
    """Same-course notices that name the assignment, oldest first. Linking only:
    which notice is in force is judged from content and posting time."""
    name = compact(assignment_short_name(assignment['title']))
    related = sorted((notice for notice in announcements
                      if notice['course_id'] == assignment['course_id'] and name
                      and name in compact(notice['title'] + notice['content'])),
                     key=lambda notice: (notice['posted_at'], notice['announcement_id']))
    return [dict(announcement_id=notice['announcement_id'], posted_at=notice['posted_at'], title=notice['title'],
                 mentions_schedule_change=bool(SCHEDULE_WORDS.search(notice['title'] + notice['content'])))
            for notice in related]


def with_related_announcements(assignment, announcements):
    related = related_announcements(assignment, announcements)
    result = dict(assignment, related_announcements=related,
                  latest_related_announcement_id=related[-1]['announcement_id'] if related else None)
    if any(notice['mentions_schedule_change'] for notice in related):
        result['evidence_note'] = '原始 due 等欄位可能已被較新的相關公告更正；有效規定需比對公告內容與發布時間。'
    return result


def grade_calculation(item):
    contribution = round(item['score'] * item['weight_percent'] / 100, 6)
    return f'{item["score"]:g} × {item["weight_percent"]:g}% = {contribution:g}'


def assignment_mentions(question):
    """Literal numbered names, descriptive assignment names, and explicitly quoted titles."""
    spans = [(match.start(), match.end(), match.group(0)) for match in MENTION.finditer(question)]
    spans += [(match.start(), match.end(), match.group(0)) for match in DESCRIPTIVE.finditer(question)]
    spans += [(match.start(1), match.end(1), match.group(1)) for match in QUOTED_NAME.finditer(question)
              if match.group(1) not in {'這份作業', '那份作業', '所有作業', '全部作業', '心得報告'}]
    return [(start, text) for start, end, text in sorted(set(spans))
            if not any(other_start <= start and end <= other_end and (other_start, other_end) != (start, end)
                       for other_start, other_end, _ in spans)]


def unmatched_mentions(question, entities):
    """Assignment-like names in the question ('資料結構作業五') that no visible assignment has."""
    courses = [(entity['title'], entity['course_id']) for entity in entities if entity['type'] == 'course']
    assignments = [entity for entity in entities if entity['type'] == 'assignment']
    named = sorted((question.find(name), name, key) for name, key in courses if name and name in question)
    missing = []
    for start, mention in assignment_mentions(question):
        before = [item for item in named if item[0] < start]
        course = before[-1] if before else named[0] if len(named) == 1 else None
        phrase = compact(mention)
        scope = [a for a in assignments if course is None or a['course_id'] == course[2]]
        if not any(phrase == compact(name) for a in scope
                   for name in [a['title'], assignment_short_name(a['title']),
                                *(name for _, name in assignment_mentions(a['title']))]):
            mention = mention.strip()
            missing.append({'mention': f'{course[1]} {mention}' if course else mention,
                            'course_id': course[2] if course else None})
    return missing


COURSE_ITEM = re.compile(r'^(?P<name>[\u4e00-\u9fff]{2,12}?)(?:這門課程?|這堂課|課程|課)?的?'
                         r'(?:作業|心得報告|期末報告|期中報告|報告|期中考|期末考|小考|考試|成績)')
LEADING_WORDS = re.compile(r'^(?:你好|您好|請問|請|麻煩|幫我|我想知道|我想問|我想查|想問|想知道|告訴我|查詢|查一下|查|列出|'
                           r'我記得|聽說|那麼|那|還有|以及|我的|我)')
NOT_A_COURSE = re.compile(r'[這那哪每各的是把嗎沒未已幾週周]|所有|全部|整個|今天|明天|昨天|本月|下個|上次|下次|最近|最新|最後|最終|'
                          r'目前|現在|小組|個人|分組|其他|其它|重要|需要|有沒有|還有|有哪|有什麼|有保存|什麼|多少|'
                          r'完成|繳交|補交|遲交|加分|選做|額外|課|必修|選修|門|老師|們|禮拜|線上|之後|版|平時|到期|截止|公布|登錄|系統|學期|期中|期末')


def unknown_course_names(question, entities):
    """Chinese course names at the start of a clause ('資料科學作業…') that nothing visible carries.

    Short forms count as known when their characters occur in order in a course name ('資結' for 資料結構).
    Names in Latin letters are skipped: a translation of a real course looks the same as an unknown one."""
    titles = [compact(entity['title']) for entity in entities]
    courses = [compact(entity['title']) for entity in entities if entity['type'] == 'course']

    def short_form(name, title):
        rest = iter(title)
        return all(char in rest for char in name)
    names = []
    for clause in re.split(r'[\s，,。；;：:！!？?、「」]+', question):
        while (shorter := LEADING_WORDS.sub('', clause)) != clause:
            clause = shorter
        match = COURSE_ITEM.match(clause)
        if not match or NOT_A_COURSE.search(match['name']):
            continue
        name = match['name']
        if not (any(name in title for title in titles) or any(course in name or short_form(name, course)
                                                             for course in courses)) and name not in names:
            names.append(name)
    return names


def result_count(data):
    if 'records' in data:
        return len(data['records'])
    if 'scheduled' in data:
        return len(data['scheduled']) + len(data['unscheduled'])
    return len(data.get('tasks', []))


def call_evidence(call, data=None, error=None):
    entry = {'tool': call['tool'], 'course_id': call.get('course_id'),
             **({'date': call['date']} if call.get('date') else {})}
    if error is not None:
        return {**entry, 'records': None, 'status': 'failed', 'error': error}
    count = result_count(data)
    return {**entry, 'records': count, 'status': 'ok' if count else 'empty'}


def evidence_notice(evidence):
    """Fixed wording appended to model answers; facts the model may not have stated plainly."""
    lines = [f'可見資料中找不到「{item["mention"]}」，回答不應據此推定其日期或內容。'
             for item in evidence['unmatched_mentions']]
    lines += [f'本輪 {call["tool"]}（{call["course_id"] or "全部範圍"}）回傳 0 筆紀錄。'
              for call in evidence['calls'] if call['status'] == 'empty']
    return ('**查核**：' + ' '.join(lines)) if lines else ''


def failure_answer(evidence):
    failed = [call for call in evidence['calls'] if call['status'] == 'failed']
    parts = [f'{call["tool"]}（{call["course_id"] or "全部範圍"}）失敗：{call["error"]}' for call in failed]
    return ('無法完成本輪查詢：' + '；'.join(parts) + '。本輪未呼叫回答模型，以免依不完整的資料下結論；'
            '成功的查詢結果保留在來源與工具紀錄。可稍後重新送出。')


def matched_mentions(question, entities):
    """How many assignment-like names in the question a visible assignment has."""
    return len(assignment_mentions(question)) - len(unmatched_mentions(question, entities))
