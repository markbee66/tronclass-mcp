"""Student-reported knowledge and skills. Work performed never implies mastery."""
from datetime import datetime, timezone
from uuid import uuid4
import re
import unicodedata

from tronclass.write_request import number_value

LEVELS = {None: '尚未評估', 0: '尚未接觸', 1: '初步接觸', 2: '練習中', 3: '可獨立運用', 4: '可解釋與應用'}
KINDS = {'knowledge': '知識', 'skill': '技能'}
FIELDS = ('title', 'kind', 'level', 'target_level', 'note', 'course_id', 'active')
FIELD_SEMANTICS = {
    'level': dict(value_kind='self_report', description='學生明確提供的0–4級自評；null為尚未評估，不是0級，也不是客觀測驗分數。'),
    'history': dict(value_kind='saved_history', description='每次明確保存的自評與目標快照；不從排程、任務完成或成績推測。'),
}

_QUOTED = re.compile(r'「([^」]*)」|“([^”]*)”|"([^"\n]*)"|`([^`\n]*)`')
_TARGET = r'(?<![A-Za-z0-9_])target[_\s]+level(?![A-Za-z0-9_])|目標(?:程度|級別|自評)?'
_CURRENT = r'(?<![A-Za-z0-9_])level(?![A-Za-z0-9_])|目前(?:程度|自評|級別)|熟練度|自評'
_LABELS = '|'.join(re.escape(label) for label in LEVELS.values())
_VALUE = rf'(?:{_LABELS}|-?\d+(?:\.\d+)?|[零一二三四五六七八九十百]+)'
_STATED = re.compile(rf'(?P<target>{_TARGET})|(?P<current>{_CURRENT})', re.I)
_AFTER = re.compile(rf'\s*(?:(?:改成|改為|調整為|設定為|設為|設成|更新為|維持|是|為|到|[:：=])\s*)*[「“"`]?\s*(?P<value>{_VALUE})(?:\s*級)?', re.I)


def profile_update_only(question, task_names=()):
    """An explicit update of a self-assessment must not become creation of a new record."""
    text = question
    for name in sorted({name for name in task_names if name}, key=len, reverse=True):
        text = text.replace(name, ' ' * len(name))
    text = _QUOTED.sub(' ', text)
    text = re.split(r'備註|\bnote\s*=|自評說明', text, maxsplit=1, flags=re.I)[0]
    if not re.search(r'自評|learning_profile', text, re.I):
        return False
    # Bind to an affirmative command, not a verb embedded in a topic such as 「資料庫更新」.
    return bool(re.search(r'(?:^|[，,。；;\n]|請|幫我|替我|我要|我想)\s*(?:更新|修改|調整)', text))


def profile_request_values(question, title=''):
    """Canonical expectations from the student's words, never a replacement for model actions.

    Field names bind values, so target_level cannot accidentally satisfy level. Notes and quoted
    commands are not level evidence. Labels map only to the scale displayed in the interface.
    """
    text = unicodedata.normalize('NFKC', question)
    if title:
        text = text.replace(title, ' ' * len(title))
    allowed = {*LEVELS.values(), *KINDS.values(), '知識自評', '技能自評'}
    def quoted(match):
        value = next((g for g in match.groups() if g is not None), '')
        return match.group(0) if value in allowed or re.fullmatch(r'[0-9零一二三四五六七八九十百]+', value) else ' ' * len(match.group(0))
    text = _QUOTED.sub(quoted, text)
    text = re.sub(r'(?:\bnote\s*=|備註(?:是|為|[:：])?|自評說明(?:是|為|[:：])?)[^;；\n]*', ' ', text, flags=re.I)
    result = {'level': set(), 'target_level': set(), 'kind': set()}
    labels = {label: level for level, label in LEVELS.items()}
    for field in _STATED.finditer(text):
        value = _AFTER.match(text, field.end())
        if value is None:
            continue
        word = value['value']
        result['target_level' if field['target'] else 'level'].add(labels[word] if word in labels else number_value(word) if not word.startswith('-') else float(word))
    for match in re.finditer(r'(?<![\w])kind\s*=\s*["\x27]?(knowledge|skill)\b|知識|技能', text, re.I):
        if re.search(r'不是\s*$|並非\s*$|非\s*$', text[max(0, match.start() - 5):match.start()]):
            continue
        result['kind'].add(match.group(1).lower() if match.group(1) else 'knowledge' if match.group(0) == '知識' else 'skill')
    return result


def contextual_kind(title, course_id, history, courses):
    """Only the most recent matching user statement may identify the kind; never copy level values."""
    names = {c['course_id']: c['name'] for c in courses}
    for message in reversed(history):
        text = message.get('content', '')
        if message.get('role') != 'user' or not title or title not in text:
            continue
        mentioned = {key for key, name in names.items() if key in text or name in text}
        if mentioned and mentioned != {course_id}:
            continue
        kinds = profile_request_values(text, title)['kind']
        if kinds:
            return kinds
    return set()


def save_profile(state, args):
    if not (set(FIELDS) - {'course_id', 'active'}) <= args.keys() or args.keys() - {*FIELDS, 'profile_id'}:
        raise ValueError('知識與技能自評欄位無效。')
    profiles = state['learning_profiles']
    key = args.get('profile_id')
    current = next((p for p in profiles if p['profile_id'] == key), None) if key else None
    if key and current is None:
        raise ValueError('找不到目前學生的知識與技能自評。')
    # Optional MCP metadata may be omitted in batch actions. Omission preserves an existing value;
    # explicit null/false is still an explicit change. Required assessment fields are never filled in.
    args = {'course_id': current['course_id'] if current else None,
            'active': current['active'] if current else True, **args}
    if (not isinstance(args['title'], str) or not args['title'].strip() or len(args['title']) > 200
            or args['kind'] not in KINDS or not isinstance(args['note'], str) or len(args['note']) > 4000
            or type(args['active']) is not bool
            or (args['course_id'] is not None and not isinstance(args['course_id'], str))):
        raise ValueError('知識與技能自評內容無效。')
    if ((args['level'] is not None and (type(args['level']) is not int or args['level'] not in range(5)))
            or type(args['target_level']) is not int or args['target_level'] not in range(1, 5)):
        raise ValueError('自評需為0至4級或尚未評估；目標需為1至4級。')
    data = {field: args[field] for field in FIELDS}
    data['title'] = data['title'].strip()
    if key and data['course_id'] and any(
            key in task.get('learning_profile_ids', []) and task.get('course_id')
            and task['course_id'] != data['course_id'] for task in state['tasks']):
        raise ValueError('自評課程與已關聯待辦不一致，請先調整待辦關聯。')
    if any(p['profile_id'] != key and (p['title'], p['kind'], p['course_id']) ==
           (data['title'], data['kind'], data['course_id']) for p in profiles):
        raise ValueError('同課程已有同名自評，請選取既有項目更新。')
    if current and all(current.get(field) == data[field] for field in FIELDS):
        return dict(current)
    timestamp = datetime.now(timezone.utc).isoformat()
    snapshot = dict(data, source='student_self_report', recorded_at=timestamp)
    saved = dict(snapshot, profile_id=key or str(uuid4()), history=[*(current['history'] if current else []), snapshot])
    if current:
        current.update(saved)
    else:
        profiles.append(saved)
    return dict(saved)


def task_learning_context(task, profiles):
    linked = set(task.get('learning_profile_ids', []))
    return [dict(profile_id=p['profile_id'], title=p['title'], kind=p['kind'], level=p['level'],
                 target_level=p['target_level'], source=p['source'],
                 gap=max(0, p['target_level'] - p['level']) if p['level'] is not None else None)
            for p in profiles if p['profile_id'] in linked and p['active']]


def profile_findings(actions, question, state, courses=(), history=()):
    """Check proposed values against this message; never fill in the model's missing fields."""
    problems = []
    profiles = {p['profile_id']: p for p in state.get('learning_profiles', [])}
    names = {c['course_id']: c['name'] for c in courses}
    update_only = profile_update_only(question, [t['title'] for t in state['tasks']])
    for action in actions:
        args = action['arguments']
        if update_only and action['tool'] != 'save_learning_profile':
            problems.append('本輪要求更新既有自評，不能改成其他新增或修改操作。')
            continue
        if action['tool'] == 'save_learning_profile':
            before = profiles.get(args.get('profile_id'), {})
            if (update_only or args.get('profile_id')) and not before:
                problems.append('更新既有自評必須指定目前學生已存在的profile_id，不能新增替代項目。')
            title = args.get('title', '')
            expected = profile_request_values(question, title)
            if not title or title not in question or (before and before['title'] != title):
                problems.append('自評對象需在本則訊息中以名稱明確指出；更名請使用表單。')
            same_name = [p for p in profiles.values() if p['title'] == title]
            course = args.get('course_id', before.get('course_id'))
            named_courses = {key for key, name in names.items() if key in question or name in question}
            if named_courses and (len(named_courses) > 1 or course not in named_courses):
                problems.append('自評課程與本則訊息提到的課程不一致，或有多個課程需要確認。')
            if before and course is None and before.get('course_id') is not None and not re.search('取消課程關聯|移除課程關聯|不限課程', question):
                problems.append('沒有明確要求取消自評的課程關聯。')
            if course is not None and courses and course not in question and names.get(course, '\0') not in question:
                if not before or len(same_name) > 1 or before.get('course_id') != course:
                    problems.append('請明確指出自評所屬課程，不能由模型猜測。')
            kinds = expected['kind'] or contextual_kind(title, course, history, courses)
            if (kinds and (len(kinds) != 1 or args.get('kind') not in kinds)) or (
                    not kinds and args.get('kind') != before.get('kind')):
                problems.append('請明確指出是知識或技能自評。')
            for field in ('level', 'target_level'):
                value = args.get(field)
                stated = expected[field]
                # Multiple targets/levels need clarification instead of swapping values between topics.
                if len(stated) > 1 or (stated and value not in stated):
                    problems.append('自評或目標級別與本則訊息不一致，或同時有多個級別；請逐項確認。')
                elif not stated and value != before.get(field, object()):
                    problems.append('自評及目標程度需由本則訊息明確提供，可使用介面程度名稱或level／target_level數值；不從工時或成績推定。')
            note = args.get('note', '')
            if note != before.get('note', '') and note and note not in question:
                problems.append('自評說明必須來自學生原話，不能補造測驗結果或學習證據。')
            if before.get('note') and not note and not re.search('清除說明|移除說明|說明清空|說明留空', question):
                problems.append('沒有明確要求清除既有自評說明。')
            if args.get('active', before.get('active', True)) != before.get('active', True) and ('啟用' if args.get('active') else '停用') not in question:
                problems.append('沒有明確要求變更自評啟用狀態。')
        if action['tool'] in {'update_personal_task', 'add_personal_task'}:
            changes = args.get('changes', args)
            if 'learning_profile_ids' in changes:
                ids = changes['learning_profile_ids']
                task = next((t for t in state['tasks'] if t['task_id'] == args.get('task_id')), {})
                if ids == task.get('learning_profile_ids', []) or (ids is None and action['tool'] == 'add_personal_task'):
                    continue
                if ids == [] and not re.search('取消關聯|移除關聯|清除關聯', question):
                    # An unchanged empty list is harmless (some clients include default fields).
                    if task.get('learning_profile_ids'):
                        problems.append('沒有明確要求清除待辦的知識與技能關聯。')
                if not isinstance(ids, list) or any(key not in profiles or
                        (profiles[key]['title'] not in question and key not in question) for key in ids):
                    problems.append('關聯的知識或技能需屬於目前學生，並在本則訊息明確指定。')
                if not re.search('關聯|連結|取消關聯|移除關聯', question):
                    problems.append('沒有明確要求變更待辦的知識或技能關聯。')
    return problems
