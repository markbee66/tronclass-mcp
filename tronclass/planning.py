"""Student-scoped learning records and scheduling; plans never mark work done."""
import hashlib
import json
import os
import re
import sqlite3
from contextlib import contextmanager
from datetime import date as calendar_date, datetime, time, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from tronclass.config import ROOT
from tronclass.task_presentation import task_labels
from tronclass.learning_profile import save_profile, task_learning_context

STATUSES = {"pending": "待辦", "in_progress": "進行中", "waiting": "等待中", "done": "已完成"}
IMPORTANCE = {1: "低", 2: "中", 3: "高"}
PLANNING_TOOLS = {
    "personal_tasks": "目前學生登錄的個人、課程與小組待辦；remaining_minutes 是已保存的目前剩餘工時估計，completed_minutes 是已記錄投入；另含期限、重要性及前置任務",
    "availability": "目前學生的可用時段，可依日期篩選",
    "learning_goals": "目前學生保存的學習目標、優先程度及關聯課程",
    "learning_profile": "目前學生明確保存的知識與技能自評、目標程度、說明及歷次紀錄；自評不等於客觀能力或測驗成績，尚未評估不等於不會",
    "task_plan": "根據剩餘工時、可用時段、截止時間、學習目標及前置任務產生預計安排，允許先做部分工作；不代表實際完成",
    "workload_overview": "依分析截止日彙整範圍內剩餘工時、連同前置任務共需工時、已登錄可用時間、時間缺口、等待中與缺工時任務，逐項列出無法如期完成或安排的原因；是截止前容量檢查，不是排程",
    "course_work": "課程作業與目前學生繳交狀態、官方公告及已登錄待辦的對應，匯入前核對最新期限與繳交方式",
    "grade_overview": "依已公布分項配分計算實得分數與已公布比例，兩者分開，不把未公布成績當零分",
}

# The same saved fields appear in task lists and plan items. Predictions use
# separate fields; the plan's top-level remaining_minutes is a budget balance.
TASK_FIELD_SEMANTICS = {
    'estimated_minutes': dict(value_kind='saved_estimate', description='已保存的原始預估總工時，單位分鐘。'),
    'completed_minutes': dict(value_kind='saved_actual', description='已保存的實際投入分鐘數；零僅表示未記錄投入。'),
    'remaining_minutes': dict(value_kind='saved_estimate', description='已保存的目前剩餘工時估計，單位分鐘；不是照排程執行後的預測，也不是未保存資料。'),
    'progress_note': dict(value_kind='saved_note', description='已保存的剩餘工作說明。'),
    'status': dict(value_kind='saved_status', description='已保存的任務狀態；pending 表示待辦、尚未標記完成，不能證明從未開始；是否標記完成以此欄位為準。'),
}
PLAN_FIELD_SEMANTICS = {
    'remaining_minutes': dict(value_kind='unused_plan_budget', description='本次排程尚未分配的可用分鐘，不是任務剩餘工時。'),
    **{f'{collection}[].{field}': semantics
       for collection in ('scheduled', 'unscheduled', 'recorded_progress')
       for field, semantics in TASK_FIELD_SEMANTICS.items()
       if collection != 'recorded_progress' or field != 'estimated_minutes'},
    'scheduled[].minutes': dict(value_kind='plan_allocation', description='本次預計投入分鐘，尚未記錄為實際投入。'),
    'scheduled[].remaining_after_plan': dict(value_kind='plan_prediction', description='假設照計畫執行後的預測剩餘分鐘；沒有改寫任務已保存的 remaining_minutes。'),
    'capacity': dict(value_kind='analysis', description='各未完成待辦的截止前容量檢查，與工作負擔分析同一規則：risk 是風險代碼，issues 是原因代碼，shortfall_minutes 是到該截止時間（含較早截止與前置工作）缺少的已登錄分鐘；不是排程結果。'),
}


SENSITIVE = re.compile(r'https?://\S+|[A-Za-z]:[\\/]\S*|(?<![\w.])/(?:[^\s/]+/)+[^\s/]*')
LOG_OUTCOMES = ('succeeded', 'failed', 'not_run')


def clean_error(message, limit=200):
    """Error text for the operation log: no URLs or local paths, bounded length."""
    return SENSITIVE.sub('[已遮蔽]', str(message))[:limit]


def describe_operation(update, result=None):
    """(tool, target IDs, changed field names) of one requested write; never the values."""
    if not isinstance(update, dict) or not isinstance(update.get('arguments'), dict):
        return 'invalid', [], []
    tool, args = str(update.get('tool'))[:64], update['arguments']
    keys = ('task_id', 'goal_id', 'slot_id', 'assignment_id', 'profile_id')
    targets = [str(args[key])[:64] for key in keys if args.get(key)]
    for key in ('task_id', 'goal_id', 'slot_id', 'profile_id'):
        if isinstance(result, dict) and result.get(key) and str(result[key]) not in targets:
            targets.append(str(result[key]))
    if tool == 'update_task_progress':
        fields = [key for key, value in args.items() if key != 'task_id' and value is not None]
    elif isinstance(args.get('changes'), dict):
        fields = list(args['changes'])
    else:
        fields = [key for key in args if key not in keys]
    return tool, targets[:20], sorted(str(field)[:64] for field in fields)[:30]


def planner_path():
    path = Path(os.getenv("TRONCLASS_PLANNER_DB_PATH", "app_data/planner.db")).expanduser()
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def moment(value):
    result = datetime.fromisoformat(value)
    if result.tzinfo is None or result.utcoffset() is None:
        raise ValueError("時間需包含時區。")
    return result


def revision(state):
    return hashlib.sha256(json.dumps(state, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def nonnegative(value, label):
    if type(value) is not int or value < 0:
        raise ValueError(f"{label}需為非負整數分鐘。")


def normalize_task(task):
    task = dict(task)
    task.setdefault('completed_minutes', 0)
    task.setdefault('remaining_minutes', 0 if task['status'] == 'done' else task['estimated_minutes'])
    task.setdefault('course_id', None)
    task.setdefault('goal_ids', [])
    task.setdefault('learning_profile_ids', [])
    return task


class PlannerRepository:
    def __init__(self, path, student_id):
        self.path, self.student_id = Path(path).resolve(), student_id
        self.path.parent.mkdir(parents=True, exist_ok=True)
        seed = json.loads((ROOT / 'sample_data' / 'planner.example.json').read_text(encoding='utf-8'))
        with self.connect() as con:
            con.executescript('''
                CREATE TABLE IF NOT EXISTS tasks (student_id TEXT NOT NULL, task_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(student_id, task_id));
                CREATE TABLE IF NOT EXISTS availability (student_id TEXT NOT NULL, slot_id TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL, PRIMARY KEY(student_id, slot_id));
                CREATE TABLE IF NOT EXISTS seeded (student_id TEXT PRIMARY KEY);
                CREATE TABLE IF NOT EXISTS goals (student_id TEXT NOT NULL, goal_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(student_id, goal_id));
                CREATE TABLE IF NOT EXISTS learning_profiles (student_id TEXT NOT NULL, profile_id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(student_id, profile_id));
                CREATE TABLE IF NOT EXISTS learning_mutations (student_id TEXT NOT NULL, mutation_id TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(student_id, mutation_id));
                CREATE TABLE IF NOT EXISTS operation_log (sequence INTEGER PRIMARY KEY AUTOINCREMENT, student_id TEXT NOT NULL,
                    created_at TEXT NOT NULL, channel TEXT NOT NULL, tool TEXT NOT NULL, targets TEXT NOT NULL,
                    fields TEXT NOT NULL, decision TEXT NOT NULL, outcome TEXT NOT NULL, error TEXT);
            ''')
            con.execute('BEGIN IMMEDIATE')
            if not con.execute('SELECT 1 FROM seeded WHERE student_id=?', (student_id,)).fetchone():
                if student_id == seed['student_id']:
                    con.executemany('INSERT INTO tasks VALUES (?,?,?)', [(student_id,t['task_id'],json.dumps(t,ensure_ascii=False)) for t in seed['tasks']])
                    con.executemany('INSERT INTO availability VALUES (?,?,?,?)', [(student_id,s['slot_id'],s['start_at'],s['end_at']) for s in seed['availability']])
                con.execute('INSERT INTO seeded VALUES (?)', (student_id,))

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def _state(self, con):
        tasks = [normalize_task(json.loads(r[0])) for r in con.execute('SELECT data FROM tasks WHERE student_id=? ORDER BY rowid',(self.student_id,))]
        slots = [dict(r) for r in con.execute('SELECT slot_id,start_at,end_at FROM availability WHERE student_id=? ORDER BY start_at,slot_id',(self.student_id,))]
        goals = [json.loads(r[0]) for r in con.execute('SELECT data FROM goals WHERE student_id=? ORDER BY rowid',(self.student_id,))]
        profiles = [json.loads(r[0]) for r in con.execute('SELECT data FROM learning_profiles WHERE student_id=? ORDER BY rowid', (self.student_id,))]
        return {'tasks':tasks, 'availability':slots, 'goals':goals, 'learning_profiles':profiles}

    def state(self):
        with self.connect() as con:
            con.execute('BEGIN')
            return self._state(con)

    def _log(self, con, channel, entries, decision, outcome, error=None):
        created = datetime.now(timezone.utc).isoformat(timespec='seconds')
        con.executemany(
            'INSERT INTO operation_log(student_id,created_at,channel,tool,targets,fields,decision,outcome,error) '
            'VALUES (?,?,?,?,?,?,?,?,?)',
            [(self.student_id, created, channel, tool, json.dumps(targets, ensure_ascii=False), json.dumps(fields),
              decision, outcome, None if error is None else clean_error(error)) for tool, targets, fields in entries])

    def log_operations(self, channel, entries, decision, outcome, error=None):
        with self.connect() as con:
            self._log(con, channel, entries, decision, outcome, error)

    def operations(self, outcome=None, limit=200):
        """This student's operation log, newest first."""
        sql = 'SELECT * FROM operation_log WHERE student_id=?' + (' AND outcome=?' if outcome else '')
        params = (self.student_id, *([outcome] if outcome else []), limit)
        with self.connect() as con:
            rows = con.execute(sql + ' ORDER BY sequence DESC LIMIT ?', params).fetchall()
        return [dict(sequence=row['sequence'], created_at=row['created_at'], channel=row['channel'], tool=row['tool'],
                     targets=json.loads(row['targets']), fields=json.loads(row['fields']), decision=row['decision'],
                     outcome=row['outcome'], error=row['error']) for row in rows]

    def apply_updates(self, updates, expected_revision=None, mutation_id=None, *, audit=None):
        """`audit=(channel, requested_updates)` logs each saved operation in the same transaction."""
        if not isinstance(updates,list) or not updates:
            raise ValueError('請提供更新內容。')
        with self.connect() as con:
            con.execute('BEGIN IMMEDIATE')
            if mutation_id:
                saved = con.execute('SELECT result FROM learning_mutations WHERE student_id=? AND mutation_id=?',(self.student_id,mutation_id)).fetchone()
                if saved:
                    return json.loads(saved[0])
            state = self._state(con)
            if expected_revision is not None and expected_revision != revision(state):
                raise ValueError('資料已被其他操作更新，請重新讀取後再修改。')
            results = []
            for update in updates:
                if not isinstance(update,dict) or set(update) != {'tool','arguments'} or not isinstance(update['arguments'],dict):
                    raise ValueError('更新格式無效。')
                results.append(self._apply(state, update['tool'], dict(update['arguments'])))
            for table in ('tasks','goals','availability','learning_profiles'):
                con.execute(f'DELETE FROM {table} WHERE student_id=?',(self.student_id,))
            con.executemany('INSERT INTO tasks VALUES (?,?,?)',[(self.student_id,t['task_id'],json.dumps(t,ensure_ascii=False)) for t in state['tasks']])
            con.executemany('INSERT INTO goals VALUES (?,?,?)',[(self.student_id,g['goal_id'],json.dumps(g,ensure_ascii=False)) for g in state['goals']])
            con.executemany('INSERT INTO learning_profiles VALUES (?,?,?)', [(self.student_id,p['profile_id'],json.dumps(p,ensure_ascii=False)) for p in state['learning_profiles']])
            con.executemany('INSERT INTO availability VALUES (?,?,?,?)',[(self.student_id,s['slot_id'],s['start_at'],s['end_at']) for s in state['availability']])
            if mutation_id:
                con.execute('INSERT INTO learning_mutations VALUES (?,?,?)',(self.student_id,mutation_id,json.dumps(results,ensure_ascii=False)))
            if audit:
                channel, requested = audit
                for entry in zip(requested, results):
                    self._log(con, channel, [describe_operation(*entry)], 'allowed', 'succeeded')
            return results

    def _apply(self, state, tool, args):
        def find(items, field, key):
            item = next((x for x in items if x[field]==key),None)
            if item is None:
                raise ValueError('找不到目前學生的紀錄。')
            return item

        if tool == 'save_learning_profile':
            return save_profile(state, args)
        if tool == 'add_personal_task':
            required = {'title','estimated_minutes','importance','deadline','source','dependencies'}
            if not required <= args.keys() or args.keys()-required-{'course_id','goal_ids','assignment_id','course_evidence','learning_profile_ids'}:
                raise ValueError('待辦欄位無效。')
            if args.get('assignment_id'):
                existing = next((t for t in state['tasks'] if t.get('assignment_id')==args['assignment_id']),None)
                if existing:
                    return dict(existing)
            item = normalize_task(dict(args, task_id=str(uuid4()), status='pending'))
            self._validate_task(item,state)
            state['tasks'].append(item)
            return dict(item)
        if tool in {'set_task_status','update_task'}:
            if set(args) != ({'task_id','status'} if tool=='set_task_status' else {'task_id','changes'}):
                raise ValueError('任務更新欄位無效。')
            item = find(state['tasks'],'task_id',args['task_id'])
            changes = {'status':args['status']} if tool=='set_task_status' else args['changes']
            allowed = {'title','estimated_minutes','importance','deadline','dependencies','status','remaining_minutes','completed_minutes','progress_note','course_id','goal_ids','learning_profile_ids'}
            if not isinstance(changes,dict) or not changes or changes.keys()-allowed:
                raise ValueError('不支援的任務修改欄位。')
            candidate = dict(item,**changes)
            if changes.get('status') == 'done':
                candidate['remaining_minutes'] = 0
            elif item['status']=='done' and changes.get('status') in {'pending','in_progress','waiting'} and 'remaining_minutes' not in changes:
                candidate['remaining_minutes'] = item['estimated_minutes']
            elif 'remaining_minutes' in changes and changes['remaining_minutes'] != 0:
                candidate['status'] = 'in_progress'
            self._validate_task(candidate,state)
            item.update(candidate)
            return dict(item)
        if tool == 'save_goal':
            if not {'title','priority','course_id'} <= args.keys() or args.keys()-{'title','priority','course_id','goal_id','active'}:
                raise ValueError('學習目標欄位無效。')
            if not isinstance(args['title'],str) or not args['title'].strip() or type(args['priority']) is not int or args['priority'] not in IMPORTANCE:
                raise ValueError('學習目標或優先程度無效。')
            if args.get('active',True) not in (True,False) or type(args.get('active',True)) is not bool:
                raise ValueError('目標啟用狀態無效。')
            item = find(state['goals'],'goal_id',args['goal_id']) if args.get('goal_id') else None
            goal = dict(args,goal_id=item['goal_id'] if item else str(uuid4()),active=args.get('active',True))
            if item:
                item.update(goal)
            else:
                state['goals'].append(goal)
            return dict(goal)
        if tool == 'add_availability':
            if set(args) != {'start_at','end_at'} or moment(args['end_at']) <= moment(args['start_at']):
                raise ValueError('結束時間需晚於開始時間。')
            slot = dict(args,slot_id=str(uuid4()))
            state['availability'].append(slot)
            return dict(slot)
        if tool == 'remove_availability':
            if set(args) != {'slot_id'}:
                raise ValueError('時段欄位無效。')
            slot = find(state['availability'],'slot_id',args['slot_id'])
            state['availability'].remove(slot)
            return {'removed':True,'slot_id':args['slot_id']}
        raise ValueError('不支援的更新工具。')

    def _validate_task(self,item,state):
        if not isinstance(item['title'],str) or not item['title'].strip():
            raise ValueError('請填寫待辦名稱。')
        if item['estimated_minutes'] is not None:
            nonnegative(item['estimated_minutes'],'預估工時')
            if item['estimated_minutes']==0:
                raise ValueError('預估工時需大於零。')
        if item['remaining_minutes'] is not None:
            nonnegative(item['remaining_minutes'],'剩餘工時')
        nonnegative(item['completed_minutes'],'已做工時')
        if not isinstance(item.get('progress_note',''),str):
            raise ValueError('進度說明需為文字。')
        if type(item['importance']) is not int or item['importance'] not in IMPORTANCE or item['source'] not in {'personal','group','course'} or item['status'] not in STATUSES:
            raise ValueError('重要性、來源或狀態無效。')
        if item['deadline']:
            moment(item['deadline'])
        ids = {t['task_id'] for t in state['tasks']}
        if not isinstance(item['dependencies'],list) or any(k not in ids or k==item['task_id'] for k in item['dependencies']):
            raise ValueError('前置任務需屬於目前學生，且不能是任務本身。')
        goal_ids = {g['goal_id'] for g in state['goals']}
        profiles = {p['profile_id']: p for p in state.get('learning_profiles', [])}
        linked = item.get('learning_profile_ids', [])
        if (not isinstance(linked, list) or any(not isinstance(key, str) or key not in profiles for key in linked)
                or len(linked) != len(set(linked))):
            raise ValueError('知識與技能關聯需屬於目前學生且不可重複。')
        if any(item.get('course_id') and profiles[key]['course_id'] and
               item['course_id'] != profiles[key]['course_id'] for key in linked):
            raise ValueError('待辦與知識或技能的課程不一致。')
        if not isinstance(item['goal_ids'],list) or any(k not in goal_ids for k in item['goal_ids']):
            raise ValueError('學習目標需屬於目前學生。')
        graph = {t['task_id']:t['dependencies'] for t in state['tasks']}
        graph[item['task_id']] = item['dependencies']
        def cycle(key,path):
            return key in path or any(cycle(child,path|{key}) for child in graph.get(key,[]))
        if cycle(item['task_id'],set()):
            raise ValueError('前置任務不能形成循環。')

    def _one(self,tool,args):
        return self.apply_updates([{'tool':tool,'arguments':args}])[0]

    def add_task(self,title,estimated_minutes,importance,deadline,source,dependencies,**extra):
        return self._one('add_personal_task',dict(title=title,estimated_minutes=estimated_minutes,importance=importance,deadline=deadline,source=source,dependencies=dependencies,**extra))

    def set_status(self,task_id,status):
        return self._one('set_task_status',dict(task_id=task_id,status=status))

    def update_task(self,task_id,changes):
        return self._one('update_task',dict(task_id=task_id,changes=changes))

    def save_goal(self,title,priority,course_id=None,goal_id=None,active=True):
        args = dict(title=title,priority=priority,course_id=course_id,active=active)
        if goal_id:
            args['goal_id'] = goal_id
        return self._one('save_goal',args)

    def add_slot(self,start_at,end_at):
        return self._one('add_availability',dict(start_at=start_at,end_at=end_at))

    def remove_slot(self,slot_id):
        return self._one('remove_availability',dict(slot_id=slot_id))


def registered_intervals(availability, begin, end):
    """Clip and merge registered time; overlapping slots cannot add capacity."""
    merged = []
    for left, right in sorted((max(moment(s['start_at']), begin),
                               min(moment(s['end_at']), end)) for s in availability):
        if right <= left:
            continue
        if merged and left <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], right)
        else:
            merged.append([left, right])
    return merged


def dependency_chain(items, key, complete, path=frozenset()):
    """Unfinished work that must run for `key`, itself included.

    None means the chain cannot run yet: a task in it is waiting, has no
    estimate, is missing, or the dependencies form a cycle. Schedules and the
    workload analysis share this definition so their reasons agree.
    """
    if key in path or key not in items:
        return None
    task = items[key]
    if key in complete:
        return set()
    if task['status'] == 'waiting' or task['remaining_minutes'] is None:
        return None
    result = {key}
    for dep in task['dependencies']:
        chain = dependency_chain(items, dep, complete, path | {key})
        if chain is None:
            return None
        result |= chain
    return result


def build_plan(tasks, availability, day, reference_time, budget_minutes=None, *, goals=(), learning_profiles=()):
    now = moment(reference_time)
    start = datetime.combine(calendar_date.fromisoformat(day),time.min,tzinfo=now.tzinfo)
    end = start+timedelta(days=1)
    if budget_minutes is not None and (type(budget_minutes) is not int or budget_minutes<1):
        raise ValueError('可用分鐘需為正整數。')
    availability = list(availability)
    merged = registered_intervals(availability, max(start, now), end)
    available = sum(int((b-a).total_seconds()//60) for a,b in merged)
    capacity = min(available,budget_minutes) if budget_minutes is not None else available
    remaining = capacity
    items = {t['task_id']:normalize_task(t) for t in tasks}
    complete = {k for k,t in items.items() if t['status']=='done'}
    active_goals = [g for g in goals if g.get('active',True)]
    learning = {key: task_learning_context(t, learning_profiles) for key, t in items.items()}
    def goal_matches(t):
        return [g for g in active_goals if g['goal_id'] in t.get('goal_ids',[]) or
                (g.get('course_id') and g['course_id']==t.get('course_id'))]
    def deadline(t):
        return moment(t['deadline']).timestamp() if t['deadline'] else float('inf')
    effective = {k:deadline(t) for k,t in items.items()}
    # Propagate deadlines only through feasible dependency chains. Cycles/missing
    # work remain blocked instead of lending urgency to unrelated work.
    for key in items:
        chain=dependency_chain(items,key,complete)
        for ancestor in chain or ():
            effective[ancestor]=min(effective[ancestor],deadline(items[key]))
    def order(t):
        priority=max((g['priority'] for g in goal_matches(t)),default=0)
        gap = max((p['gap'] or 0 for p in learning[t['task_id']]), default=0)
        return effective[t['task_id']],-priority,-t['importance'],-gap,t['task_id']
    pending=sorted((t for k,t in items.items() if k not in complete),key=order)
    scheduled,unscheduled=[],[]
    while pending:
        ready=next((t for t in pending if all(k in complete for k in t['dependencies'])),None)
        if ready is None:
            unscheduled.extend(dict(t,reason='前置任務尚未完成、缺少紀錄或形成循環。') for t in pending)
            break
        pending.remove(ready)
        needed=ready['remaining_minutes']
        reason = '任務目前等待中。' if ready['status']=='waiting' else '缺少預估工時，請補上剩餘分鐘數。' if needed is None else '剩餘工時為零，請確認是否完成或補上後續工作。' if needed==0 else '剩餘可用時間不足。' if remaining==0 else ''
        if reason:
            unscheduled.append(dict(ready,reason=reason))
            continue
        minutes=min(needed,remaining)
        duration=minutes
        segments=[]
        for interval in merged:
            amount=min(duration,int((interval[1]-interval[0]).total_seconds()//60))
            if amount:
                finish=interval[0]+timedelta(minutes=amount)
                segments.append(dict(start_at=interval[0].isoformat(),end_at=finish.isoformat(),minutes=amount))
                interval[0]=finish
                duration-=amount
            if not duration:
                break
        remaining-=minutes
        if minutes==needed:
            complete.add(ready['task_id'])
        matches=goal_matches(ready)
        reason=f'在本次可執行任務中，依截止時間、前置鏈急迫性及重要性{IMPORTANCE[ready["importance"]]}安排。'
        if ready['dependencies']:
            reason+='前置工作僅預計在本計畫中先完成，實際狀態尚未改變。'
        if matches:
            reason+='關聯學習目標：'+'、'.join(g['title'] for g in matches)+'。'
        if learning[ready['task_id']]:
            reason += '關聯學生自評：' + '、'.join(
                f'{p["title"]}（' + ('尚未評估' if p['level'] is None else f'自評{p["level"]}級／目標{p["target_level"]}級') + '）'
                for p in learning[ready['task_id']]) + '；僅於期限、目標優先程度及重要性相同時優先較大自評差距，不代表客觀能力。'
        if minutes<needed:
            reason+=f'本次先投入{minutes}分鐘，之後仍需{needed-minutes}分鐘。'
        scheduled.append(dict(ready,minutes=minutes,segments=segments,partial=minutes<needed,learning_context=learning[ready['task_id']],
                              remaining_after_plan=needed-minutes,
                              deadline_at_risk=bool(minutes<needed and ready['deadline'] and moment(ready['deadline'])<end),
                              late=bool(ready['deadline'] and moment(segments[-1]['end_at'])>moment(ready['deadline'])),reason=reason))
    for item in unscheduled:
        if item['deadline'] and moment(item['deadline']) >= end:
            # An upper bound, not a future schedule: tasks share these slots,
            # dependencies may still require work, and today's plan is not execution.
            future_start = max(end, now)
            future = registered_intervals(availability, future_start, moment(item['deadline']))
            minutes = sum(int((b-a).total_seconds()//60) for a,b in future)
            needed = item['remaining_minutes']
            item['future_capacity'] = dict(
                start_at=future_start.isoformat(), end_at=item['deadline'],
                registered_minutes=minutes, needed_minutes=needed,
                status='insufficient_registered_time' if needed is not None and minutes < needed else 'not_verified')
    recorded = [{key: item.get(key) for key in ('task_id', 'title', 'status',
                'completed_minutes', 'remaining_minutes', 'progress_note')} for item in items.values()]
    from tronclass.workload import task_capacity  # workload builds on this module
    return dict(date=day,capacity=task_capacity(tasks, availability, reference_time),reference_time=reference_time,scope='已登錄的個人、課程與小組待辦；以下為預計安排，未修改實際進度',
                time_budget_minutes=budget_minutes,available_minutes=available,total_minutes=capacity-remaining,
                remaining_minutes=remaining,scheduled=scheduled,unscheduled=unscheduled,
                recorded_progress=recorded,field_semantics=PLAN_FIELD_SEMANTICS,
                display_names=task_labels(items.values()),
                ordering_scope='在各步驟可執行的任務中排序；等待中或前置條件未滿足的任務可能截止更早，不能把排第一解釋為全部待辦中截止最早。')
