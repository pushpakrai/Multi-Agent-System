"""SQLite account, session, history and rate-limit storage.

Each operation opens its own connection and commits atomically. No provider
credentials or raw JWTs are stored here.
"""
import hashlib
import json
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path


class Store:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.connect() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL,
                    expires_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES accounts(id)
                );
                CREATE TABLE IF NOT EXISTS turns (
                    id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL,
                    question TEXT NOT NULL, reply TEXT NOT NULL, created_at INTEGER NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES accounts(id)
                );
                CREATE INDEX IF NOT EXISTS turns_user ON turns(user_id, id);
                CREATE TABLE IF NOT EXISTS rate_limits (
                    key TEXT PRIMARY KEY, window INTEGER NOT NULL, count INTEGER NOT NULL
                );
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                yield db
        finally:
            db.close()

    def create_account(self, user_id, username, password_hash):
        try:
            with self.connect() as db:
                db.execute("INSERT INTO accounts VALUES (?, ?, ?)", (user_id, username, password_hash))
            return True
        except sqlite3.IntegrityError:
            return False

    def account(self, username):
        with self.connect() as db:
            return db.execute("SELECT * FROM accounts WHERE username=?", (username,)).fetchone()

    @staticmethod
    def token_hash(jti):
        return hashlib.sha256(jti.encode()).hexdigest()

    def add_session(self, user_id, jti, expires):
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
            db.execute("INSERT INTO sessions VALUES (?, ?, ?)", (self.token_hash(jti), user_id, expires))

    def session(self, user_id, jti):
        with self.connect() as db:
            return db.execute(
                """SELECT accounts.id, accounts.username FROM sessions
                   JOIN accounts ON sessions.user_id=accounts.id
                   WHERE token_hash=? AND user_id=? AND expires_at>?""",
                (self.token_hash(jti), user_id, int(time.time())),
            ).fetchone()

    def revoke(self, jti):
        with self.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (self.token_hash(jti),))

    def allow(self, key, limit, seconds):
        now = int(time.time())
        window = now // seconds
        # Keep the cleanup on a time basis even for mixed window lengths.
        # Window key retains the duration, so distinct limiters do not collide.
        key = f"{seconds}:{key}"
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM rate_limits WHERE window * CAST(substr(key, 1, instr(key, ':')-1) AS INTEGER) < ?", (now - 86400,))
            row = db.execute(
                """INSERT INTO rate_limits VALUES (?, ?, 1)
                   ON CONFLICT(key) DO UPDATE SET
                   count=CASE WHEN rate_limits.window=excluded.window THEN rate_limits.count+1 ELSE 1 END,
                   window=excluded.window RETURNING count""",
                (key, window),
            ).fetchone()
            return row[0] <= limit

    def add_turn(self, user_id, question, reply):
        with self.connect() as db:
            db.execute("INSERT INTO turns(user_id,question,reply,created_at) VALUES (?,?,?,?)",
                       (user_id, question, json.dumps(reply, ensure_ascii=False), int(time.time())))

    def history(self, user_id, limit=50):
        with self.connect() as db:
            rows = db.execute(
                "SELECT question,reply,created_at FROM turns WHERE user_id=? ORDER BY id DESC LIMIT ?",
                (user_id, limit),
            ).fetchall()
        return [{"question": r["question"], "reply": json.loads(r["reply"]), "created_at": r["created_at"]}
                for r in reversed(rows)]
