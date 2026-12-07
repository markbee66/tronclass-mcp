"""Human labels are presentation only; task identifiers remain the storage keys."""
from collections import Counter
from datetime import datetime


def task_labels(tasks):
    tasks = list(tasks)
    counts = Counter(item['title'] for item in tasks)
    labels = {}
    for item in tasks:
        label = item['title']
        if counts[label] > 1:
            remaining = item.get('remaining_minutes')
            parts = [f'剩餘 {remaining} 分鐘' if remaining is not None else '剩餘工時待確認',
                     f'已投入 {item.get("completed_minutes", 0)} 分鐘']
            if item.get('progress_note'):
                parts.append(item['progress_note'])
            if item.get('deadline'):
                parts.append('截止 ' + datetime.fromisoformat(item['deadline']).strftime('%Y-%m-%d %H:%M'))
            label += '（' + '；'.join(parts) + '）'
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
            label += f'（同名第 {numbered[label]} 筆）'
        while label in unique.values():
            label += '（另一筆）'
        unique[key] = label
    return unique
