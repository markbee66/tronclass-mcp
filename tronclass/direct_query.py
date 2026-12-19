"""Exact course metadata lookups through the existing student-scoped repository."""
import re

VERSION = 'direct-course-lookup:v1'


def direct_course_lookup(question,repository,student_id):
    text = re.sub(r'\s+', '', question).rstrip('？?。')
    text = re.sub(r'^(?:請問|請幫我查詢|幫我查詢|請查詢|請)?', '', text)
    # Course records are read in one student-scoped snapshot; no private grades,
    # model classification, arbitrary SQL, MCP invocation, or inferred facts.
    rows = repository.course_records(student_id,None,'courses')
    if text in {'我有哪些課程','我的課程清單'}:
        return {'answer':'目前課程：\n'+'\n'.join('- '+r['name'] for r in rows),
                'dataset':'courses','records':rows}
    matches=[]
    for row in rows:
        name=re.escape(re.sub(r'\s+','',row['name']))
        if re.fullmatch(name+r'(?:的)?(?:教室在哪裡|在哪裡上課|上課地點)',text):
            matches.append((row,'room'))
        elif re.fullmatch(name+r'(?:的)?(?:授課)?(?:老師|教師)是誰',text):
            matches.append((row,'teacher'))
    if len(matches)!=1:
        return None
    course,kind=matches[0]
    notices=repository.course_records(student_id,course['course_id'],'announcements')
    topic = r'教室|上課地點' if kind=='room' else r'教師|老師|授課'
    if any(re.search(topic,clause) and re.search(r'更正|更改|異動|調整|改為|改到|更換|臨時',clause)
           for notice in notices
           for clause in re.split(r'[。；;\n]',notice.get('title','')+'。'+notice.get('content',''))):
        return None  # Updated policy may supersede a field; keep evidence reconciliation.
    if kind=='teacher':
        records=repository.course_records(student_id,course['course_id'],'course_instructors')
        value='、'.join(r['instructor_name'] for r in records) or '資料未提供'
        return {'answer':course['name']+'的授課教師：'+value,'dataset':'course_instructors','records':records}
    return {'answer':course['name']+'的上課地點：'+(course.get('room') or '資料未提供'),
            'dataset':'courses','records':[course]}
