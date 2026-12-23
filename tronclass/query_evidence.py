"""Small, literal query rules for periods and quoted evidence; no inference of user events."""
import re
from datetime import timedelta

from tronclass.evidence import compact
from tronclass.planning import moment, STATUSES
from tronclass.write_request import DATE

QUOTES = re.compile(r'「([^」]+)」|“([^”]+)”|"([^"\n]+)"|`([^`\n]+)`')
PERIOD = re.compile(r'這[週周]|本[週周]|今天|今日|明天|明日|未來\s*[7七]\s*天|接下來\s*[7七]\s*天')
NAMES_A_TIME = re.compile(r'[今明昨週周月日號天]|星期|禮拜|截止|到期|[以之]前|\d\s*[/-]\s*\d')
COMPOUND = re.compile(r'順便|另外|以及|還有|為什麼|怎麼|如何|解釋|比較|影響|剩餘|投入|工時')


def workload_period(question, reference_time):
    """Resolve a single unquoted relative period. Explicit dates or mixed periods stay with the planner."""
    text = QUOTES.sub(' ', question)
    periods = PERIOD.findall(text)
    if DATE.search(text) or len(set(periods)) != 1 or re.search(r'不是|不要|改成|改為|而是', text):
        return None
    period = periods[0]
    today = moment(reference_time).date()
    if re.search(r'[7七]', period):
        return {'period': period, 'date': None}  # MCP's rolling seven-day default, including clock time.
    offset = 6 - today.weekday() if re.search(r'[週周]', period) else int(period in {'明天', '明日'})
    return {'period': period, 'date': (today + timedelta(days=offset)).isoformat()}


def quoted_notice(question):
    """Only a single quoted passage plus an explicit authenticity question."""
    quotes = [next(group for group in match.groups() if group) for match in QUOTES.finditer(question)]
    outside = QUOTES.sub(' ', question)
    return quotes[0] if len(quotes) == 1 and '正式公告' in outside and re.search(r'嗎|是否|是不是', outside) else None


def render_quoted_notice(question, results):
    quote = quoted_notice(question)
    if (not quote or COMPOUND.search(QUOTES.sub(' ', question)) or not results
            or any(row['tool'] != 'announcements' for row in results)):
        return None
    notices = [notice for result in results for notice in result['records']]
    matching = [notice for notice in notices if compact(quote)
                and any(compact(quote) in compact(notice[field]) for field in ('title', 'content'))]
    if matching:
        evidence = '\n'.join(f'- 「{notice["title"]}」（{notice["posted_at"]}，{notice["announcement_id"]}）'
                             for notice in matching)
        return f'本輪查到的正式公告含有這段引文，來源如下：\n\n{evidence}\n\n引文僅作資料查核，本輪未修改任何待辦。'
    return (f'本輪 announcements 查得 {len(notices)} 筆正式公告，找不到這段引文，無法確認它是課程的正式公告。'
            '這個結論只限於本輪查詢範圍，完整來源保留在工具紀錄。\n\n引文不視為你的更新要求，本輪未修改任何待辦。')


def render_task_status(question, results):
    """A narrow current-status lookup for exactly one named task, including names inside quotations."""
    if (not re.search(r'(?:目前|現在)(?:是|的)?(?:什麼狀態|狀態)[？?。\s]*$', question)
            or COMPOUND.search(QUOTES.sub(' ', question))):
        return None
    if not results or any(row['tool'] != 'personal_tasks' for row in results):
        return None
    tasks = {task['task_id']: task for result in results for task in result['records']
             if task['title'] in question or re.search(r'(?<![\w])' + re.escape(task['task_id']) + r'(?![\w])', question)}
    if len(tasks) != 1:
        return None
    task = next(iter(tasks.values()))
    quote_note = '引文只表示對方傳來的文字，不能據此推定任務完成。' if QUOTES.search(question) else ''
    return (f'「{task["title"]}」目前保存的狀態是 **{STATUSES.get(task["status"], task["status"])}（{task["status"]}）**。'
            f'\n\n來源：本輪 personal_tasks 查詢。{quote_note}本輪未修改任何待辦。')
