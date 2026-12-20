"""Lossless references for repeated course-work notices; raw tool results remain intact."""
from copy import deepcopy
from tronclass.database import serialize_snapshot

VERSION='course-evidence-references:v1'


def compact_course_evidence(tool_results):
    results=deepcopy(tool_results)
    index,identities={},{}
    for result in results:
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
