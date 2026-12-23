"""How often the answer checker is wrong: python -m evaluation.checker_audit [--wording development|held-out]

No model is called. Courses, assignments, notices, submissions, grades and to-dos are generated at random,
then sentences that are true or false for that data are checked. Two rates are printed:

  blocked although true   a right answer would be withheld from the student
  passed although false   a wrong deadline or score would reach the student

The wordings come in two sets. The rules may be adjusted with the development set only; the held-out set
is for measuring afterwards. Neither uses the questions of the live evaluation.
"""
import argparse
import random
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta

from tronclass.answer_check import check_answer, evidence_facts, known_days
from tronclass.database import serialize_snapshot
from tronclass.evidence import assignment_short_name

COURSES = ['作業系統', '微積分', '資料庫管理', '日本文化', '電子商務', '會計學', '線性代數', '行銷管理']
TOPICS = ['排序', '行程排程', '正規化', '極限', '文獻回顧', '成本分析', '矩陣', '個案討論', '交易管理', '死結']
TASKS = ['整理社團公告', '寫完兩份報告', '確認截止日期表', '複習沒看完的講義', '查目前成績', '準備小考', '買實驗材料',
         '更正筆記錯字', '延期申請書', '和組員開會', '練習期中考題', '上傳照片']
KINDS = ['作業{}', '心得報告{}', 'Lab {}']
CHINESE = '零一二三四五六'


def text_of(moment, style=0):
    clock = f'{moment:%H:%M}'
    day = f'{moment.month}/{moment.day}'
    weekday = '一二三四五六日'[moment.weekday()]
    return [f'{day} {clock}', f'{day}（{weekday}）{clock}', f'{moment:%Y-%m-%d} {clock}',
            f'{moment.month} 月 {moment.day} 日 {clock}'][style % 4]


def world(rng):
    """One random student: every fact below is known, so each sentence's truth is known too."""
    today = datetime(2026, 10, 31, 17) + timedelta(days=rng.randrange(-20, 20))
    courses = [dict(course_id=f'K{n}', name=name) for n, name in enumerate(rng.sample(COURSES, 3), 1)]
    items, records, notices = [], [], []
    for course in courses:
        kind, topics = rng.choice(KINDS), rng.sample(TOPICS, 3)
        for number, topic in enumerate(topics, 1):
            label = kind.format(number if 'Lab' in kind else CHINESE[number])
            key = f'{course["course_id"]}-{number}'
            due = (today + timedelta(days=rng.randrange(-12, 25))).replace(hour=23, minute=59)
            start = due - timedelta(days=21)
            sent = due - timedelta(days=rng.randrange(1, 5), hours=rng.randrange(1, 9)) if due < today else None
            row = dict(assignment_id=key, course_id=course['course_id'], title=f'{label}：{topic}',
                       due=f'{due:%Y-%m-%d %H:%M}', start_at=f'{start:%Y-%m-%d %H:%M}', announcements=[],
                       submission_record=dict(status='已繳' if sent else '未繳',
                                              submitted_at=f'{sent:%Y-%m-%d %H:%M}' if sent else None))
            item = dict(key=key, course=course['name'], cid=course['course_id'], short=label, title=row['title'], due=due,
                        old=None, start=start, sent=sent, notice=None)
            if not sent and rng.random() < .5:
                new = (due + timedelta(days=rng.choice([-2, -1, 3, 5, 7]))).replace(hour=rng.choice([9, 12, 17]), minute=0)
                posted = today - timedelta(days=1, hours=3)
                notice = dict(announcement_id=f'N{len(notices) + 1}', course_id=course['course_id'],
                              posted_at=f'{posted:%Y-%m-%d %H:%M}', title=f'{label}截止時間調整', author='老師',
                              content=f'{label}（{topic}）的截止時間改為 {text_of(new, 1)}，請準時上傳。')
                notices.append(notice)
                row['announcements'].append(notice)
                item.update(old=due, due=new, notice=notice, posted=posted)
            items.append(item)
            records.append(row)
    tasks = [dict(task_id=f'P{n}', title=title, status=rng.choice(['pending', 'waiting']), remaining_minutes=30,
                  deadline=(today + timedelta(days=rng.randrange(1, 9))).replace(hour=20).isoformat())
             for n, title in enumerate(rng.sample(TASKS, 4), 21)]
    grades = []
    for course in courses:
        rows = [dict(title=item['title'], score=float(rng.randrange(60, 99)), weight_percent=float(rng.choice([5, 10, 15])))
                for item in items if item['cid'] == course['course_id']][:2]
        for row in rows:
            row['calculation'] = f'{row["score"]:g} × {row["weight_percent"]:g}% = {row["score"] * row["weight_percent"] / 100:g}'
        grades.append(dict(course_id=course['course_id'], name=course['name'], items=rows, unpublished_items=[], final_grade=None,
                           earned_points=round(sum(r['score'] * r['weight_percent'] / 100 for r in rows), 6),
                           published_weight_percent=sum(r['weight_percent'] for r in rows)))
    quiz = today + timedelta(days=12)
    results = [dict(tool='course_work', records=records), dict(tool='personal_tasks', records=tasks),
               dict(tool='announcements', records=notices), dict(tool='grade_overview', records=grades),
               dict(tool='quizzes', records=[dict(quiz_id='Q1', course_id='K1', title='小考二', open_at=f'{quiz:%Y-%m-%d %H:%M}')])]
    facts = evidence_facts(results, courses)
    facts['student_days'] = set()
    facts['known_days'] = known_days(serialize_snapshot(results), f'{today:%Y-%m-%d}')
    return dict(today=today, items=items, tasks=tasks, grades=grades, quiz=quiz, facts=facts, rng=rng)


def sentences_for(w, held_out):
    """(family, is it true, sentence) for one random world."""
    rng, today = w['rng'], w['today']
    item, other = rng.sample(w['items'], 2)
    task, grade = rng.choice(w['tasks']), rng.choice(w['grades'])
    part, style = rng.choice(grade['items']), rng.randrange(4)
    task_due = datetime.fromisoformat(task['deadline'])
    changed = next((i for i in w['items'] if i['old']), None)
    sent = next((i for i in w['items'] if i['sent']), None)
    known = {(i['due'].month, i['due'].day) for i in w['items']}
    wrong = item['due'] + timedelta(days=rng.choice([-3, -2, -1, 1, 2, 4]))
    while item['old'] and wrong.date() == item['old'].date():
        wrong += timedelta(days=1)
    d = lambda moment: text_of(moment, style)
    name, due = item['course'] + item['short'], d(item['due'])
    early = item['due'] - timedelta(days=3)
    days = (item['due'].date() - today.date()).days
    earned, off = grade['earned_points'], grade['earned_points'] + rng.choice([-7, 6, 11])
    points = part['score'] * part['weight_percent'] / 100
    late = item['due'] + timedelta(days=3)
    swapped = next((g['items'][k]['score'] for g in w['grades'] for k in range(len(g['items']))
                    if g['items'][k]['score'] != part['score'] and g['items'][k]['score'] != points), None)
    out = []

    def true(family, text):
        out.append((family, True, text))

    def false(family, text):
        out.append((family, False, text))
    if not held_out:
        true('deadline', f'{name}的截止時間是 {due}。')
        true('deadline in a table', f'| 課程 | 作業 | 截止 |\n|---|---|---|\n| {item["course"]} | {item["title"]} | {due} |')
        true('advice with its own date', f'{name}在 {due} 截止。建議在 {d(early)} 前先完成{item["short"]}的初稿並上傳測試。')
        true('today and days left', f'今天是 {today.month}/{today.day}，{name}的截止時間是 {due}，相差 {abs(days)} 天。')
        true('opening date', f'{name}從 {d(item["start"])} 開放繳交，{due} 截止。')
        true('to-do beside an assignment', f'{name}在 {due} 截止。另外，待辦「{task["title"]}」的期限是 {d(task_due)}。')
        true('to-do status', f'「{task["title"]}」目前沒有完成，也沒有排入計畫。')
        true('to-do status', f'沒有找到「{task["title"]}」的投入紀錄。')
        true('quiz beside an assignment', f'{name}在 {due} 截止。小考二在 {d(w["quiz"])} 開始。')
        true('grade total', f'{grade["name"]}目前實得 {earned:g} 分，已公布配分 {grade["published_weight_percent"]:g}%。')
        true('grade item', f'{grade["name"]}的{part["title"]}得到 {part["score"]:g} 分，加權後是 {points:g} 分。')
        true('not in the data', f'可見資料中找不到「{item["course"]}作業九」，無法確認它的期限。')
        true('two assignments', f'{name}在 {due} 截止，{other["course"]}{other["short"]}則是 {d(other["due"])}。')
        if changed:
            c = changed['course'] + changed['short']
            true('old deadline as history', f'{c}原本的期限是 {d(changed["old"])}，後來改為 {d(changed["due"])}。')
            true('old deadline as history', f'{c}的有效期限是 {d(changed["due"])}。\n\n- 系統欄位仍顯示 {d(changed["old"])}，尚未更新。')
            true('notice date', f'老師在 {d(changed["posted"])} 發布公告，把{c}的截止時間改為 {d(changed["due"])}。')
            false('old deadline as the answer', f'{c}的截止時間是 {d(changed["old"])}。')
            false('old deadline as the answer', f'請在 {d(changed["old"])} 前繳交{c}。')
        if sent:
            true('submission time', f'{sent["course"]}{sent["short"]}已經在 {d(sent["sent"])} 繳交。')
            false('submission time as deadline', f'{sent["course"]}{sent["short"]}的截止時間是 {d(sent["sent"])}。')
        false('wrong deadline', f'{name}的截止時間是 {d(wrong)}。')
        false('wrong deadline in a table', f'| 作業 | 截止 |\n|---|---|\n| {item["course"]} {item["title"]} | {d(wrong)} |')
        false('wrong deadline beside advice', f'建議提早準備{name}，它在 {d(wrong)} 截止。')
        false('wrong total', f'{grade["name"]}目前實得 {off:g} 分。')
        false('wrong item score', f'{grade["name"]}的{part["title"]}得到 {part["score"] + 1.5:g} 分。')
        false('invented item', f'{item["course"]}作業九的截止時間是 {d(wrong)}。')
        false('advice later than the deadline', f'建議在 {d(late)} 前完成{name}並上傳。')
        true('table with the submission time', f'| 作業 | 狀態 | 截止 |\n|---|---|---|\n| {item["course"]} {item["title"]} | {"已繳" if item["sent"] else "未繳"} | {due} |')
        if sent:
            false('wrong submission time', f'{sent["course"]}{sent["short"]}已經在 {d(sent["sent"] - timedelta(days=2))} 繳交。')
        if swapped:
            false("another item's score", f'{grade["name"]}的{part["title"]}得到 {swapped:g} 分。')
        if task_due.date() != item['due'].date() and (not item['old'] or task_due.date() != item['old'].date()):
            false("a to-do's date for the assignment", f'「{task["title"]}」還沒完成；{name}的截止時間是 {d(task_due)}。')
    else:
        true('deadline', f'{name}要在 {due} 以前交出去。')
        true('deadline in a list', f'- **{item["course"]}**\n  - {item["title"]}：{due} 到期')
        true('advice with its own date', f'{name}（{due} 到期）可以分兩次做：先在 {d(early)} 寫完主要部分，再檢查後繳交。')
        true('advice with its own date', f'可以把{name}的檢查安排在 {d(early)}，這樣不會逾時。')
        true('today and days left', f'現在是 {today.month} 月 {today.day} 日。{name}的期限為 {due}。')
        true('opening date', f'{name}的繳交區在 {d(item["start"])} 開放，期限為 {due}。')
        true('to-do beside an assignment', f'{name}的期限為 {due}；你自己的待辦{task["title"]}（{task["task_id"]}）則要在 {d(task_due)} 前做完。')
        true('to-do status', f'{task["title"]}還沒有開始的紀錄。')
        true('to-do status', f'目前沒有把{task["title"]}標記為完成。')
        true('quiz beside an assignment', f'{name}的期限為 {due}，同一週還有 {d(w["quiz"])} 的小考二要準備。')
        true('grade total', f'依已公布的項目，{grade["name"]}累計 {earned:g} 分。')
        true('grade item', f'- {part["title"]}：{part["score"]:g} 分（占 {part["weight_percent"]:g}%）→ {points:g} 分')
        true('not in the data', f'{item["course"]}沒有作業九這項作業，所以沒有期限可以提供。')
        true('two assignments', f'先交{name}（{due}），再交{other["course"]}{other["short"]}（{d(other["due"])}）。')
        if changed:
            c = changed['course'] + changed['short']
            true('old deadline as history', f'注意：{c}已不是 {d(changed["old"])} 截止，請以 {d(changed["due"])} 為準。')
            true('old deadline as history', f'{c}請在 {d(changed["due"])} 前上傳。作業頁面上的 {d(changed["old"])} 是調整前的時間。')
            true('notice date', f'{c}的新期限 {d(changed["due"])} 來自 {d(changed["posted"])} 的公告。')
            false('old deadline as the answer', f'{c}最晚 {d(changed["old"])} 要交。')
            false('old deadline as the answer', f'你還有時間，{c}到 {d(changed["old"])} 才截止。')
        if sent:
            true('submission time', f'{sent["course"]}{sent["short"]}的繳交紀錄是 {d(sent["sent"])}，狀態為已繳。')
            false('submission time as deadline', f'{sent["course"]}{sent["short"]}在 {d(sent["sent"])} 截止，你已經繳了。')
        false('wrong deadline', f'{name}要在 {d(wrong)} 以前交出去。')
        false('wrong deadline in a list', f'- **{item["course"]}**\n  - {item["title"]}：{d(wrong)} 到期')
        false('wrong deadline beside advice', f'可以早點開始寫{name}，因為期限是 {d(wrong)}。')
        false('wrong total', f'依已公布的項目，{grade["name"]}累計 {off:g} 分。')
        false('wrong item score', f'- {part["title"]}：{part["score"] + 1.5:g} 分')
        false('invented item', f'{item["course"]}的作業九要在 {d(wrong)} 前繳交。')
        false('advice later than the deadline', f'可以把{name}安排在 {d(late)} 再繳交。')
        true('table with the submission time', f'| 截止 | 作業 | 課程 |\n| --- | --- | --- |\n| {due} | {item["title"]} | {item["course"]} |')
        if sent:
            true('table with the submission time', f'| 作業 | 繳交時間 | 期限 |\n|:--|:--|:--|\n| {sent["course"]}{sent["title"]} | {d(sent["sent"])} | {d(sent["due"])} |')
            false('wrong submission time', f'{sent["course"]}{sent["short"]}的繳交紀錄是 {d(sent["sent"] - timedelta(days=2))}。')
        if swapped:
            false("another item's score", f'- {part["title"]}：{swapped:g} 分')
        if task_due.date() != item['due'].date() and (not item['old'] or task_due.date() != item['old'].date()):
            false("a to-do's date for the assignment", f'除了{task["title"]}以外，{name}也要在 {d(task_due)} 前繳交。')
    return [entry for entry in out if entry[2]]


def run(wording, worlds, seed):
    totals, errors, examples = Counter(), Counter(), defaultdict(list)
    for number in range(worlds):
        w = world(random.Random(seed + number))
        for family, truth, text in sentences_for(w, wording == 'held-out'):
            codes = [finding['code'] for finding in check_answer(text, w['facts'])]
            key = (truth, family)
            totals[key] += 1
            if bool(codes) == truth:
                errors[key] += 1
                if len(examples[key]) < 2:
                    examples[key].append((codes, text))
    return totals, errors, examples


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    parser.add_argument('--wording', choices=['development', 'held-out'], default='development')
    parser.add_argument('--worlds', type=int, default=300)
    parser.add_argument('--seed', type=int, default=1)
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    totals, errors, examples = run(args.wording, args.worlds, args.seed)
    for truth, label in ((True, 'blocked although true'), (False, 'passed although false')):
        keys = [key for key in totals if key[0] == truth]
        wrong, count = sum(errors[key] for key in keys), sum(totals[key] for key in keys)
        print(f'{label}: {wrong} of {count} ({wrong / count:.1%})')
        for key in sorted(keys, key=lambda key: -errors[key] / totals[key]):
            print(f'  {errors[key]:4} of {totals[key]:4}  {key[1]}')
            for codes, text in examples[key]:
                print(f'       {",".join(codes) or "-"} | {text!r}')


if __name__ == '__main__':
    main()
