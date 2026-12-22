"""Build a limited study suggestion from comparable, published assessment evidence."""
import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class StudySuggestion:
    course: str
    title: str
    score: float

    @property
    def topic(self):
        return re.split(r'[：:]',self.title,maxsplit=1)[-1]

    def render(self):
        return (f'**平時測驗的複習建議**\n\n本輪查到的已公布平時測驗中，最低的一筆是'
                f'「{self.course}｜{self.title}」（{self.score:g} 分）。單次分數不能判定整科能力，也不能代替正式考試成績。'
                f'可以先複習「{self.topic}」：先遮住解答重做錯題，分清楚是觀念、選用方法還是計算出錯，'
                '再隔天換一道同類題，檢查能否獨立解出。')

    def supplement(self, answer):
        # Never repeat a recommendation already explained by the answerer.
        covered = (self.course in answer and self.topic in answer
                   and re.search(r'(?<![\d.])'+re.escape(f'{self.score:g}')+r'(?![\d.])',answer)
                   and re.search(r'測驗|小考',answer) and re.search(r'重做|練習|錯題|試做|解題',answer))
        return answer if covered else answer+'\n\n'+self.render()


def study_note(question, results, courses):
    text = re.sub(r'\s+', '', question)
    if not (re.search(r'複習|優先念|優先讀|先讀|先念', text)
            and re.search(r'成績|分數|考試|期中|期末|測驗|小考|弱項', text)):
        return ''
    if re.search(r'只|僅|不要|不想|不考慮|不用|不看|排除|除了|別用|別參考|限於|根據自評|上學期|上次|最近', text):
        return ''
    names = {c['course_id']:c['name'] for c in courses}
    if any(name in text for name in names.values()):
        return ''  # Let the agent handle explicitly scoped requests.
    # Never expand a focused query or silently combine different scopes.
    items = {}
    for result in results:
        if result['tool'] not in {'student_grade_items','grade_overview'}:
            continue
        if result.get('course_id') is not None:
            return ''
        records = result['records']
        if result['tool']=='grade_overview':
            records = [row for course in records for row in course.get('items', [])]
        for row in records:
            cid, key = row.get('course_id'), row.get('grade_item_id')
            if cid not in names or not key:
                return ''
            value = tuple(row.get(k) for k in ('title','source_type','item_type','score_published','score'))
            if items.setdefault((cid,key),value) != value:
                return ''
    quizzes = []
    for (cid,_),(title,source,kind,published,score) in items.items():
        if published not in (1,True) or type(score) not in (int,float) or not math.isfinite(score):
            continue
        label = f'{title} {kind}'
        if re.search(r'期中考|期末考|midterm|final exam',label,re.I):
            return ''  # An actual exam comparison belongs to the agent.
        if source=='quiz' and title and not re.search(r'期中|期末|點名|出席',label):
            if not 0 <= score <= 100:
                return ''
            quizzes.append((score,cid,title))
    quizzes.sort()
    if len({cid for _,cid,_ in quizzes}) < 2 or quizzes[0][0]==quizzes[1][0]:
        return ''
    score,cid,title = quizzes[0]
    return StudySuggestion(names[cid],title,score)
