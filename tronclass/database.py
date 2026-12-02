"""Read-only, parameterized access to one student's visible SQLite data.

This module has no Streamlit or model dependencies, so a future MCP server can
reuse it. It deliberately preserves conflicting records for System 1 testing.
"""

import json
import sqlite3
from contextlib import closing
from pathlib import Path


ENROLLED_COURSES = "SELECT course_id FROM student_course_grades WHERE student_id = ?"
COURSE_RECORD_QUERIES = {
    "assignments": "SELECT * FROM assignments",
    "announcements": "SELECT * FROM announcements",
}
DATASETS = {
    "courses": "課程名稱、課表時間、教室、學分及課程簡介",
    "course_instructors": "任課教師與助教",
    "course_outline": "課程大綱、一般遲交政策與評量方式",
    "announcements": "官方公告、延期、更正、停課及繳交例外規定",
    "assignments": "作業名稱、原始截止欄位、繳交方式及說明",
    "submissions": "目前學生的作業繳交狀態與已公布的作業成績",
    "learning_materials": "教材活動的標題、說明、開放時間與完成條件",
    "materials": "學生可見的講義段落及內文",
    "attachments": "教材附件名稱、類型與所屬課程",
    "attachment_chunks": "教材附件的全文段落、頁碼、投影片或段落位置",
    "quizzes": "線上測驗的名稱、開放及截止時間",
    "quiz_attempts": "目前學生的測驗作答、繳交紀錄與已公布分數",
    "attendance_records": "目前學生的點名及出缺席紀錄",
    "grade_categories": "各課程成績類別、配分及計算規則",
    "student_grade_items": "目前學生各項評量的權重、已公布得分",
    "student_course_grades": "目前學生已公布的課程總成績",
    "discussions": "學生討論區貼文，屬於非官方資訊",
    "semester": "學期起訖與全校學期設定",
    "no_class_days": "全校停課日及原因",
}
GLOBAL_DATASETS = {"semester", "no_class_days"}


class DataError(RuntimeError):
    pass


class CourseRepository:
    def __init__(self, path: Path):
        self.path = Path(path).resolve()

    def connect(self):
        if not self.path.is_file():
            raise DataError(f"找不到資料庫：{self.path}。請確認 TRONCLASS_DB_PATH。")
        try:
            con = sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA query_only = ON")
            return con
        except sqlite3.Error as exc:
            raise DataError(f"無法開啟 SQLite 資料庫：{exc}") from exc

    def visible_courses(self, student_id: str) -> list[dict]:
        snapshot = self.snapshot(student_id, sections={"courses"})
        return [{"course_id": row["course_id"], "name": row["name"]} for row in snapshot["courses"]]

    def course_records(self, student_id: str, course_id: str | None, section: str) -> list[dict]:
        return self.snapshot(student_id, sections={section}, course_id=course_id)[section]

    def snapshot(self, student_id: str, *, sections=None, course_id=None) -> dict:
        """Return a deterministic, consistent snapshot; never include hidden grades.

        Enrollment comes from student_course_grades in this mock schema. There is
        intentionally no arbitrary SQL endpoint and no teacher-only export.
        """
        selected = set(DATASETS) if sections is None else set(sections)
        if not selected <= DATASETS.keys():
            raise DataError("無法查詢此資料類別。")
        try:
            with closing(self.connect()) as con:
                con.execute("BEGIN")
                student = con.execute(
                    "SELECT student_id, name FROM students WHERE student_id = ?", (student_id,)
                ).fetchone()
                if student is None:
                    raise DataError("資料庫中沒有此學生，請確認 TRONCLASS_STUDENT_ID。")

                def rows(section, sql, params=()):
                    if section not in selected:
                        return
                    if course_id is not None and section not in GLOBAL_DATASETS:
                        sql = f"SELECT * FROM ({sql}) WHERE course_id = ?"
                        params = (*params, course_id)
                    result[section] = [dict(row) for row in con.execute(sql, params)]

                enrolled = f"course_id IN ({ENROLLED_COURSES})"
                result = {
                    "student": dict(student),
                }
                rows("semester", "SELECT * FROM semester ORDER BY key")
                rows("no_class_days", "SELECT * FROM no_class_days ORDER BY date")
                shared = {
                    "courses": "SELECT * FROM courses",
                    "course_instructors": "SELECT * FROM course_instructors",
                    "course_outline": "SELECT * FROM course_outline",
                    **COURSE_RECORD_QUERIES,
                    "learning_materials": "SELECT * FROM learning_materials",
                    "quizzes": "SELECT * FROM quizzes",
                    "grade_categories": "SELECT * FROM grade_categories",
                    "discussions": "SELECT * FROM discussions",
                }
                for name, sql in shared.items():
                    rows(name, f"{sql} WHERE {enrolled} ORDER BY rowid", (student_id,))
                rows("materials",
                    f"SELECT chunk_id, course_id, source, section, content FROM materials "
                    f"WHERE visibility = 'student' AND {enrolled} ORDER BY chunk_id", (student_id,)
                )
                rows("attachments",
                    f"SELECT f.*, lm.course_id FROM attachments f "
                    f"JOIN learning_materials lm USING(material_id) WHERE {enrolled} "
                    "ORDER BY attachment_id", (student_id,)
                )
                rows("attachment_chunks",
                    f"SELECT ac.*, f.filename, lm.course_id FROM attachment_chunks ac "
                    f"JOIN attachments f USING(attachment_id) "
                    f"JOIN learning_materials lm USING(material_id) WHERE {enrolled} "
                    "ORDER BY ac.chunk_id", (student_id,)
                )
                rows("submissions",
                    "SELECT s.student_id, s.assignment_id, a.course_id, a.title, "
                    "s.submitted_at, s.status, s.score_published, "
                    "CASE WHEN s.score_published = 1 THEN s.score END AS score, "
                    "CASE WHEN s.score_published = 1 THEN s.score_note END AS score_note "
                    "FROM submissions s JOIN assignments a USING(assignment_id) "
                    "WHERE s.student_id = ? ORDER BY s.assignment_id", (student_id,)
                )
                rows("attendance_records",
                    "SELECT * FROM attendance_records WHERE student_id = ? ORDER BY checkin_at, attendance_id",
                    (student_id,),
                )
                rows("quiz_attempts",
                    "SELECT a.student_id, a.quiz_id, q.course_id, q.title, a.attempt_no, "
                    "a.submitted_at, a.submission_method, a.score_published, "
                    "CASE WHEN a.score_published = 1 THEN a.score END AS score "
                    "FROM quiz_attempts a JOIN quizzes q USING(quiz_id) "
                    "WHERE a.student_id = ? ORDER BY a.quiz_id, a.attempt_no", (student_id,)
                )
                rows("student_grade_items",
                    "SELECT grade_item_id, student_id, course_id, category_id, source_type, source_id, "
                    "title, item_type, weight_percent, score_published, "
                    "CASE WHEN score_published = 1 THEN score END AS score, "
                    "CASE WHEN score_published = 1 THEN actual_score END AS actual_score "
                    "FROM student_grade_items WHERE student_id = ? ORDER BY grade_item_id", (student_id,)
                )
                rows("student_course_grades",
                    "SELECT student_id, course_id, published, "
                    "CASE WHEN published = 1 THEN final_grade END AS final_grade, "
                    "CASE WHEN published = 1 THEN raw_grade END AS raw_grade "
                    "FROM student_course_grades WHERE student_id = ? ORDER BY course_id", (student_id,)
                )
                return result
        except sqlite3.Error as exc:
            raise DataError(f"資料庫結構或查詢有誤，需使用本專案的學生端 schema：{exc}") from exc


def serialize_snapshot(snapshot: dict) -> str:
    return json.dumps(snapshot, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
