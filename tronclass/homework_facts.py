"""Conservative facts from retrieved assignment/submission records; no LLM calls."""
import re
from datetime import date, datetime
from tronclass.answer_check import deadline_facts
from tronclass.write_request import normalize, number_value

VERSION='homework-facts:v1'


def submission_state(record):
    if not isinstance(record,dict):
        return 'unknown'
    state=record.get('status')
    when=record.get('submitted_at')
    if state in {'未繳','未繳交','unsubmitted'}:
        return 'unknown' if when else 'unsubmitted'
    if state in {'已繳','已繳交','submitted'} or when:
        return 'submitted'
    return 'unknown'


def unique_course_year(course, month, day):
    try:
        start = date.fromisoformat(course['start_date'])
        end = date.fromisoformat(course['end_date'])
    except (TypeError, KeyError, ValueError):
        return None
    years = []
    for year in range(start.year, end.year+1):
        try:
            candidate = date(year,month,day)
        except ValueError:
            continue
        if start <= candidate <= end:
            years.append(year)
            if len(years)>1:
                return None
    return years[0] if years else None


def deadline_status(row,reference,course=None):
    facts=deadline_facts(row,row.get('announcements',[]))
    source=facts['effective']
    result={'deadline_source_id':source['id'] if source else None,'deadline_status':'unknown',
            'comparison_time':None,'year_basis':None}
    if not source or len(source['dates'])!=1:
        return result
    year,month,day,clock=source['dates'][0]
    if source['kind']=='field' and re.fullmatch(r'\d{4}-\d{2}-\d{2}',str(row.get('due','')).strip()):
        clock=None
    if year is not None:
        result['year_basis']='effective_source'
    elif row.get('due'):
        try:
            original=datetime.fromisoformat(row['due'])
        except (TypeError,ValueError):
            return result
        # A matching original date can supply a year, but a different date or
        # a notice without a year cannot be silently assigned the current year.
        if (original.month,original.day)==(month,day):
            year=original.year;result['year_basis']='matching_original_date'
    if year is None and course and source['kind']=='notice':
        year = unique_course_year(course,month,day)
        if year:
            result['year_basis']='course_period'
    if year is None:
        return result
    try:
        moment=datetime(year,month,day,*(clock or (0,0)),tzinfo=reference.tzinfo)
        if source['kind']=='field':
            stored=datetime.fromisoformat(row['due'])
            if stored.tzinfo is not None:
                moment=stored
    except (TypeError,ValueError):
        return result
    if clock:
        result['comparison_time']=moment.isoformat()
        result['deadline_status']='overdue' if moment < reference else 'upcoming'
    elif moment.date()<reference.date():
        result['deadline_status']='overdue'
    elif moment.date()==reference.date():
        result['deadline_status']='due_today_time_unknown'
    else:
        result['deadline_status']='upcoming'
    return result


def build_homework_facts(tool_results,reference_time,*,courses=()):
    periods={c['course_id']:c for c in courses}
    records={};conflicts=set();submissions={};notices={}
    for result in tool_results:
        candidates=list(result.get('official_announcements',[]))
        if result.get('tool')=='announcements':
            candidates+=result.get('records',[])
        for row in result.get('records',[]):
            candidates+=row.get('announcements',[])
        for notice in candidates:
            notices[(notice['course_id'],notice['announcement_id'])]=notice
        if result.get('tool')=='submissions':
            for row in result.get('records',[]):
                submissions[(row['course_id'],row['assignment_id'])]=row
    # Rich course_work records take precedence over plain assignment fields.
    for result in sorted(tool_results,key=lambda r:r.get('tool')=='course_work'):
        if result.get('tool') not in {'assignments','course_work'}:
            continue
        for row in result.get('records',[]):
            key=(row['course_id'],row['assignment_id'])
            previous=records.get(key)
            if previous and previous.get('submission_record') and row.get('submission_record') and previous['submission_record']!=row['submission_record']:
                conflicts.add(key)
            records[key]=row
    if not records:
        return None
    reference=datetime.fromisoformat(reference_time)
    counts={'total':len(records),'submitted':0,'unsubmitted':0,'unknown':0}
    items=[]
    for key,row in sorted(records.items()):
        state='unknown' if key in conflicts else submission_state(row.get('submission_record') or submissions.get(key))
        counts[state]+=1
        items.append({'course_id':key[0],'assignment_id':key[1], 'title':row['title'],
                      'submission_state':state,**deadline_status({**row,'announcements':[n for (course,_),n in notices.items() if course==key[0]]},reference,periods.get(key[0]))})
    return {'policy':VERSION,'scope':'retrieved_assignments_only','reference_time':reference_time,
            'counts':counts,'assignments':items,
            'semantics':'submitted 是已繳，不等於作業已完成；unknown 不等於未繳。只統計本輪查得的作業，公告單獨提及的要求不併入筆數。'}


def check_homework_counts(answer,facts,course_names=()):
    if not facts or facts['counts']['unknown']:
        return []
    # Only an explicit overall claim in the opening paragraph is bound. Time
    # subsets, hypotheticals and course-specific totals need their own scope.
    opening=re.sub(r'[*_`]','',normalize(answer)).split('\n\n',1)[0]
    if any(name and normalize(name) in opening for name in course_names):
        return []
    if re.search(r'如果|假如|假設|其中|今天|明天|本週|這週|近期|優先|先做|建議|不是|並非|沒有|不只|至少|至多|超過|少於|大約',opening):
        return []
    number=r'[0-9]+|[零〇一二兩三四五六七八九十百]+'
    patterns=(rf'(?:共有|總共有|總共|還有|尚有|有)\s*({number})\s*(?:項|份|個)(?:作業)?\s*(?:尚未繳交|未繳交|尚未繳|未繳)',
              rf'(?:共有|總共有|總共|還有|尚有|有)\s*({number})\s*(?:項|份|個)(?:作業)?\s*尚未完成[^。\n]{{0,20}}未繳',
              rf'(?:共有|總共有|總共|還有|尚有|有)\s*({number})\s*(?:項|份|個)未繳(?:交)?(?:的)?作業')
    for pattern in patterns:
        match=re.search(pattern,opening)
        if match and number_value(match.group(1)) != facts['counts']['unsubmitted']:
            return [{'code':'homework_count_mismatch','entity':'retrieved_assignments',
                     'stated':match.group(1),'detail':f"本輪已確認未繳作業為 {facts['counts']['unsubmitted']} 項，回答總數為 {match.group(1)}；請依 homework_facts.counts 核對，不把已繳或未知紀錄當未繳。"}]
    return []
