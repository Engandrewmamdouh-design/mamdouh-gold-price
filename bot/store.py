"""تخزين المحادثات في SQLite."""
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS chats(
  id INTEGER PRIMARY KEY, channel TEXT NOT NULL, user_id TEXT NOT NULL, name TEXT DEFAULT '',
  paused_until REAL DEFAULT 0, attempts INTEGER DEFAULT 0, next_try REAL DEFAULT 0,
  UNIQUE(channel, user_id));
CREATE TABLE IF NOT EXISTS messages(
  id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, ext_id TEXT UNIQUE,
  role TEXT NOT NULL, text TEXT NOT NULL, at REAL NOT NULL, pending INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS turns(
  id INTEGER PRIMARY KEY, chat_id INTEGER NOT NULL, at REAL NOT NULL, category TEXT,
  question TEXT, needs_human INTEGER, reason TEXT, missing_info TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
"""


class Store:
    def __init__(self, path):
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def q(self, sql, *args):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def chat(self, channel, user_id, name=""):
        with self.lock:
            self.q("INSERT OR IGNORE INTO chats(channel,user_id) VALUES(?,?)", channel, user_id)
            if name:
                self.q("UPDATE chats SET name=? WHERE channel=? AND user_id=?", name, channel, user_id)
            return self.q("SELECT * FROM chats WHERE channel=? AND user_id=?", channel, user_id)[0]

    def get_chat(self, chat_id):
        rows = self.q("SELECT * FROM chats WHERE id=?", chat_id)
        return rows[0] if rows else None

    def add_message(self, chat_id, role, text, ext_id=None, at=None, pending=False):
        """بترجع False لو الرسالة اتسجلت قبل كده (Meta بتعيد الإرسال أحيانًا)."""
        with self.lock:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO messages(chat_id,ext_id,role,text,at,pending) VALUES(?,?,?,?,?,?)",
                (chat_id, ext_id, role, text, at or time.time(), int(pending)))
            return cur.rowcount == 1

    def human_took_over(self, chat_id, until):
        with self.lock:
            self.q("UPDATE chats SET paused_until=MAX(paused_until,?) WHERE id=?", until, chat_id)
            self.clear_pending(chat_id)

    def clear_pending(self, chat_id, up_to=None):
        self.q("UPDATE messages SET pending=0 WHERE chat_id=? AND id<=?", chat_id, up_to or 2**62)

    def due_chats(self, now, settle):
        return self.q(
            "SELECT c.*, MAX(m.id) last_id, MAX(m.at) last_at FROM chats c JOIN messages m "
            "ON m.chat_id=c.id AND m.pending=1 WHERE c.next_try<=? GROUP BY c.id "
            "HAVING MAX(m.at)<=? ORDER BY MIN(m.at)", now, now - settle)

    def history(self, chat_id, limit=20):
        rows = self.q("SELECT * FROM messages WHERE chat_id=? ORDER BY id DESC LIMIT ?", chat_id, limit)[::-1]
        while rows and rows[0]["role"] != "user":
            rows = rows[1:]
        return rows

    def failed(self, chat_id, now):
        with self.lock:
            self.q("UPDATE chats SET attempts=attempts+1, next_try=?+60*(attempts+1) WHERE id=?", now, chat_id)
            return self.get_chat(chat_id)["attempts"]

    def reset_attempts(self, chat_id):
        self.q("UPDATE chats SET attempts=0,next_try=0 WHERE id=?", chat_id)

    def add_turn(self, chat_id, r):
        self.q("INSERT INTO turns(chat_id,at,category,question,needs_human,reason,missing_info) VALUES(?,?,?,?,?,?,?)",
               chat_id, time.time(), r["category"], r["question_summary"], int(r["needs_human"]),
               r["handoff_reason"], r["missing_info"])

    def turns_between(self, start, end):
        return self.q("SELECT t.*, c.channel, c.user_id, c.name FROM turns t JOIN chats c ON c.id=t.chat_id "
                      "WHERE t.at>? AND t.at<=? ORDER BY t.id", start, end)

    def replies_since(self, chat_id, since):
        return self.q("SELECT COUNT(*) n FROM turns WHERE chat_id=? AND at>?", chat_id, since)[0]["n"]

    def get(self, k, default=""):
        rows = self.q("SELECT v FROM kv WHERE k=?", k)
        return rows[0]["v"] if rows else default

    def set(self, k, v):
        self.q("INSERT OR REPLACE INTO kv VALUES(?,?)", k, str(v))
