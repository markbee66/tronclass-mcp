"""Local chat persistence; independent of model settings and course contents."""
import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from tronclass.config import ROOT
from tronclass.fingerprints import sha256


class ConversationError(RuntimeError):
    """Storage errors never expose a local path or connection details."""


class ConversationConflict(ConversationError):
    pass


def conversation_path():
    path = Path(os.getenv("TRONCLASS_CONVERSATIONS_DB_PATH", "app_data/conversations.db")).expanduser()
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def source_identity(db_path):
    return sha256(os.path.normcase(str(Path(db_path).resolve())))


def now():
    return datetime.now(timezone.utc).isoformat()


class ConversationRepository:
    def __init__(self, path, source_id, student_id):
        self.path = Path(path)
        self.scope = (source_id, student_id)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.connect() as con:
                con.executescript("""
                    CREATE TABLE IF NOT EXISTS rooms (
                        id TEXT PRIMARY KEY, source_id TEXT NOT NULL, student_id TEXT NOT NULL,
                        name TEXT NOT NULL, updated_at TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
                        focus TEXT NOT NULL DEFAULT '{}');
                    CREATE INDEX IF NOT EXISTS rooms_scope ON rooms(source_id, student_id);
                    CREATE TABLE IF NOT EXISTS failures (
                        id INTEGER PRIMARY KEY, room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
                        created_at TEXT NOT NULL, diagnostics TEXT NOT NULL);
                    CREATE INDEX IF NOT EXISTS failures_room ON failures(room_id,id);
                    CREATE TABLE IF NOT EXISTS turns (
                        room_id TEXT NOT NULL REFERENCES rooms(id) ON DELETE CASCADE,
                        sequence INTEGER NOT NULL, question TEXT NOT NULL, answer TEXT NOT NULL,
                        record TEXT NOT NULL, PRIMARY KEY(room_id, sequence));
                    CREATE TABLE IF NOT EXISTS selections (
                        source_id TEXT NOT NULL, student_id TEXT NOT NULL, room_id TEXT,
                        PRIMARY KEY(source_id, student_id));
                """)
        except OSError:
            raise ConversationError("無法開啟聊天儲存空間，請確認資料夾可寫入。") from None

    @contextmanager
    def connect(self):
        con = None
        try:
            con = sqlite3.connect(self.path, timeout=10)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA foreign_keys = ON")
            with con:
                yield con
        except sqlite3.Error:
            raise ConversationError("無法讀寫聊天紀錄，請確認儲存空間可用後重試。") from None
        finally:
            if con is not None:
                con.close()

    def _room(self, con, room_id, revision=None):
        row = con.execute("SELECT * FROM rooms WHERE id=? AND source_id=? AND student_id=?",
                          (room_id, *self.scope)).fetchone()
        if row is None:
            raise ConversationError("找不到此聊天室，可能已在另一個分頁刪除。請重新選擇聊天室。")
        if revision is not None and row["revision"] != revision:
            raise ConversationConflict("此聊天室已在另一個分頁更新。請重新載入並確認最新對話後再送出。")
        return row

    def list_rooms(self):
        with self.connect() as con:
            return [dict(row) for row in con.execute(
                "SELECT id,name,updated_at,revision FROM rooms WHERE source_id=? AND student_id=? "
                "ORDER BY updated_at DESC,id", self.scope)]

    def create(self, name="新聊天室"):
        name = self._name(name)
        room_id = str(uuid4())
        with self.connect() as con:
            con.execute("INSERT INTO rooms(id,source_id,student_id,name,updated_at) VALUES (?,?,?,?,?)",
                        (room_id, *self.scope, name, now()))
            self._select(con, room_id)
        return self.load(room_id)

    @staticmethod
    def _name(name):
        if not isinstance(name, str) or not name.strip() or len(name.strip()) > 120:
            raise ConversationError("聊天室名稱需為 1 至 120 個字。")
        return name.strip()

    def _select(self, con, room_id):
        con.execute("INSERT INTO selections VALUES (?,?,?) ON CONFLICT(source_id,student_id) "
                    "DO UPDATE SET room_id=excluded.room_id", (*self.scope, room_id))

    def select(self, room_id):
        with self.connect() as con:
            self._room(con, room_id)
            self._select(con, room_id)

    def last_room(self):
        with self.connect() as con:
            row = con.execute("SELECT room_id FROM selections WHERE source_id=? AND student_id=?", self.scope).fetchone()
            return row[0] if row else None

    def save_failure(self, room_id, revision, diagnostics):
        encoded = json.dumps(diagnostics, ensure_ascii=False, allow_nan=False)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._room(con, room_id, revision)
            con.execute("INSERT INTO failures(room_id,created_at,diagnostics) VALUES (?,?,?)",
                        (room_id,now(),encoded))
            con.execute("DELETE FROM failures WHERE room_id=? AND id NOT IN "
                        "(SELECT id FROM failures WHERE room_id=? ORDER BY id DESC LIMIT 20)", (room_id,room_id))

    def load(self, room_id):
        with self.connect() as con:
            con.execute("BEGIN")
            room = dict(self._room(con, room_id))
            turns = con.execute("SELECT * FROM turns WHERE room_id=? ORDER BY sequence", (room_id,)).fetchall()
            failures = con.execute("SELECT created_at, diagnostics FROM failures WHERE room_id=? ORDER BY id DESC",
                                   (room_id,)).fetchall()
        try:
            room['failures'] = [dict(timestamp=row['created_at'], diagnostics=json.loads(row['diagnostics']))
                                for row in failures]
            room["focus"] = json.loads(room["focus"])
            room["messages"] = [message for turn in turns for message in (
                {"role": "user", "content": turn["question"]}, {"role": "assistant", "content": turn["answer"]})]
            room["records"] = [json.loads(turn["record"]) for turn in turns]
        except (ValueError, TypeError):
            raise ConversationError("聊天紀錄格式無法讀取，原始紀錄已保留。請檢查備份或選擇其他聊天室。") from None
        return room

    def append(self, room_id, revision, question, answer, record, focus):
        encoded_record = json.dumps(record, ensure_ascii=False, allow_nan=False)
        encoded_focus = json.dumps(focus, ensure_ascii=False, allow_nan=False)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._room(con, room_id, revision)
            con.execute("INSERT INTO turns VALUES (?,?,?,?,?)", (room_id, revision + 1, question, answer, encoded_record))
            con.execute("UPDATE rooms SET revision=revision+1,focus=?,updated_at=? WHERE id=?",
                        (encoded_focus, now(), room_id))

    def rename(self, room_id, name, revision=None):
        name = self._name(name)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._room(con, room_id, revision)
            con.execute("UPDATE rooms SET name=?,updated_at=?,revision=revision+1 WHERE id=?", (name, now(), room_id))

    def set_focus(self, room_id, revision, focus):
        """A user selection changes only this room's conversational target."""
        from tronclass.dialogue import validate_focus
        encoded = json.dumps(validate_focus(focus), ensure_ascii=False, allow_nan=False)
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._room(con, room_id, revision)
            con.execute("UPDATE rooms SET focus=?,updated_at=?,revision=revision+1 WHERE id=?",
                        (encoded, now(), room_id))

    def clear(self, room_id, revision):
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._room(con, room_id, revision)
            con.execute("DELETE FROM turns WHERE room_id=?", (room_id,))
            con.execute("DELETE FROM failures WHERE room_id=?", (room_id,))
            con.execute("UPDATE rooms SET revision=revision+1,focus='{}',updated_at=? WHERE id=?", (now(), room_id))

    def delete(self, room_id, revision):
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            self._room(con, room_id, revision)
            con.execute("DELETE FROM rooms WHERE id=?", (room_id,))
            survivor = con.execute("SELECT id FROM rooms WHERE source_id=? AND student_id=? "
                                   "ORDER BY updated_at DESC,id LIMIT 1", self.scope).fetchone()
            con.execute("UPDATE selections SET room_id=? WHERE source_id=? AND student_id=? AND room_id=?",
                        (survivor[0] if survivor else None, *self.scope, room_id))
