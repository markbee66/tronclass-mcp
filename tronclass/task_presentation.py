"""Human labels are presentation only; task identifiers remain the storage keys."""
from collections import Counter
from datetime import datetime

from tronclass.i18n import tr


def task_labels(tasks, lang='zh'):
    tasks = list(tasks)
    counts = Counter(item['title'] for item in tasks)
    labels = {}
    for item in tasks:
        label = item['title']
        if counts[label] > 1:
            remaining = item.get('remaining_minutes')
            parts = [tr('剩餘 {minutes} 分鐘', lang, minutes=remaining) if remaining is not None else tr('剩餘工時待確認', lang),
                     tr('已投入 {minutes} 分鐘', lang, minutes=item.get('completed_minutes', 0))]
            if item.get('progress_note'):
                parts.append(item['progress_note'])
            if item.get('deadline'):
                parts.append(tr('截止 {time}', lang, time=datetime.fromisoformat(item['deadline']).strftime('%Y-%m-%d %H:%M')))
            label += tr('（{details}）', lang, details=tr('；', lang).join(parts))
        labels[item['task_id']] = label
    # Completely identical tasks still need distinct UI options. Ordinals are
    # display labels for this list, never interpreted as persistent identifiers.
    repeated = Counter(labels.values())
    numbered = Counter()
    unique = {}
    for key in sorted(labels):
        label = labels[key]
        if repeated[label] > 1:
            numbered[label] += 1
            label += tr('（同名第 {number} 筆）', lang, number=numbered[label])
        while label in unique.values():
            label += tr('（另一筆）', lang)
        unique[key] = label
    return unique
