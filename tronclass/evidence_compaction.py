"""Lossless references for repeated course-work notices; raw tool results remain intact."""
from copy import deepcopy
from tronclass.database import serialize_snapshot

VERSION='course-evidence-references:v3'


def compact_course_evidence(tool_results):
    results=deepcopy(tool_results)
    # Reference only byte-equivalent grade fields. Keep calculations and
    # conflicting snapshots inline. Raw data remains available to all checks.
    grades = {serialize_snapshot(row):f'tool_results[{i}].records[{j}]'
              for i,r in enumerate(results) if r.get('tool')=='student_grade_items'
              for j,row in enumerate(r['records']) if row.get('grade_item_id')}
    # Replace only exact duplicate lists. Keep distinct versions even for matching IDs.
    notices = {serialize_snapshot(item['records']): i for i, item in enumerate(results)
               if item.get('tool') == 'announcements' and item.get('records')}
    index,identities={},{}
    for result in results:
        if grades and result.get('tool')=='grade_overview':
            for course in result['records']:
                for item in course.get('items',[]):
                    raw = {k:v for k,v in item.items() if k!='calculation'}
                    ref = grades.get(serialize_snapshot(raw))
                    if ref and 'grade_item_ref' not in item and raw.get('course_id')==course['course_id']:
                        for key in raw:
                            del item[key]
                        item['grade_item_ref'] = ref
        if (result.get('tool') == 'assignments' and result.get('official_announcements')
                and 'official_announcements_from' not in result):
            position = notices.get(serialize_snapshot(result['official_announcements']))
            if position is not None:
                result.pop('official_announcements')
                result['official_announcements_from'] = f'tool_results[{position}].records'
        if result.get('tool')!='course_work':
            continue
        for row in result.get('records',[]):
            # Unknown/custom fields must not be overwritten.
            if 'announcement_refs' in row or not isinstance(row.get('announcements'),list):
                continue
            refs=[]
            for notice in row.pop('announcements'):
                identity=serialize_snapshot(notice)
                if identity not in identities:
                    key=f'n{len(index)+1}'
                    identities[identity]=key
                    index[key]=notice
                refs.append(identities[identity])
            row['announcement_refs']=refs
    return {'tool_results':results,'announcement_index':index,'evidence_format':VERSION}
