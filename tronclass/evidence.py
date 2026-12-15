"""Deterministic evidence checks around tool results; they link and count, never decide facts."""
import re
import unicodedata

SCHEDULE_WORDS = re.compile(r'截止|延期|延到|更正|改為|改成|改到|繳交|上傳|逾時|期限|時間')
MENTION = re.compile(r'(作業|心得報告|lab)\s*([一二三四五六七八九十]+|\d+)', re.IGNORECASE)
DESCRIPTIVE = re.compile(r'(?:期中|期末|補交|補充|加分|選做|額外)[\u4e00-\u9fffA-Za-z0-9]{0,12}作業')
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
