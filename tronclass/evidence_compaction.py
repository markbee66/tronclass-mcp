"""Lossless references for repeated course-work notices; raw tool results remain intact."""
from copy import deepcopy
from tronclass.database import serialize_snapshot

VERSION='course-evidence-references:v2'


def compact_course_evidence(tool_results):
    results=deepcopy(tool_results)
    # Replace only exact duplicate lists. Keep distinct versions even for matching IDs.
    notices = {serialize_snapshot(item['records']): i for i, item in enumerate(results)
               if item.get('tool') == 'announcements' and item.get('records')}
    index,identities={},{}
    for result in results:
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
