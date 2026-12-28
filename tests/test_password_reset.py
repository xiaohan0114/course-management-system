"""Administrator-assisted recovery tests with isolated SQLite."""
import secrets
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from auth_utils import hash_password, verify_password
from recovery_codes import request_reset, issue_code, reset_password


class RecoveryCodeTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.addCleanup(self.db.close)
        self.db.execute("""CREATE TABLE users (
            id INTEGER PRIMARY KEY, username TEXT, password_hash TEXT,
            is_active INTEGER, session_version INTEGER, updated_at TEXT
        )""")
        self.old = secrets.token_hex(12) + "Aa9"
        self.new = secrets.token_hex(12) + "Bb8"
        with self.db:
            self.db.execute("INSERT INTO users VALUES (1, 'student', ?, 1, 1, NULL)",
                            (hash_password(self.old),))

    def issue(self):
        request_reset(self.db, "student")
        with self.db:
            return issue_code(self.db, 1)

    def test_one_time_reset(self):
        code = self.issue()
        self.assertIsNone(reset_password(self.db, "student", code, self.new, self.new))
        row = self.db.execute("SELECT password_hash, session_version FROM users").fetchone()
        self.assertTrue(verify_password(row["password_hash"], self.new))
        self.assertEqual(row["session_version"], 2)
        self.assertIsNotNone(reset_password(self.db, "student", code, self.old, self.old))

    def test_attempt_limit(self):
        code = self.issue()
        for _ in range(5):
            self.assertIsNotNone(reset_password(self.db, "student", "0" * 16, self.new, self.new))
        self.assertIsNotNone(reset_password(self.db, "student", code, self.new, self.new))

    def test_malformed_codes_count_toward_limit(self):
        code = self.issue()
        for wrong in ("123", "ZZZZ" * 4, "0" * 25, "12-34", "???"):
            self.assertIsNotNone(reset_password(self.db, "student", wrong, self.new, self.new))
        self.assertIsNotNone(reset_password(self.db, "student", code, self.new, self.new))

    def test_expiry(self):
        code = self.issue()
        with self.db:
            self.db.execute("UPDATE password_resets SET expires_at=0")
        self.assertIsNotNone(reset_password(self.db, "student", code, self.new, self.new))
