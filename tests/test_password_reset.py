"""Recovery tests use a temporary database and a fake sender, never SMTP."""
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))

import db
from app import app
from auth_utils import hash_password, verify_password


class PasswordResetTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "test.db"
        patcher = patch.object(db, "DB_PATH", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.outbox = []
        settings = patch.dict(app.config, TESTING=True, RECOVERY_BASE_URL="http://127.0.0.1",
                              RECOVERY_TEST_SENDER=lambda email, link: self.outbox.append((email, link)))
        settings.start()
        self.addCleanup(settings.stop)
        self.password = "ExamplePassword9"
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.executescript("""
                CREATE TABLE courses (id INTEGER PRIMARY KEY);
                CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT, name TEXT,
                    email TEXT, password_hash TEXT, role TEXT, is_active INTEGER DEFAULT 1,
                    session_version INTEGER DEFAULT 1, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, last_login TIMESTAMP);
            """)
            for index, role in enumerate(("student", "course_manager", "system_admin"), 1):
                conn.execute("""INSERT INTO users(id,username,name,email,password_hash,role)
                                VALUES(?,?,?,?,?,?)""",
                             (index, str(index), role, f"{index}@example.invalid", hash_password(self.password), role))
        result = app.test_cli_runner().invoke(args=["init-password-reset"])
        self.assertEqual(result.exit_code, 0, result.output)
        self.client = app.test_client()

    def csrf(self, client, path):
        page = client.get(path)
        return re.search(r'name="csrf_token" value="([^"]+)"', page.text)[1]

    def post(self, client, path, **data):
        return client.post(path, data=dict(data, csrf_token=self.csrf(client, path)))

    def login(self, client, username):
        return self.post(client, "/login", username=username, password=self.password)

    def token(self):
        return self.outbox[-1][1].split("#")[1]

    def test_all_roles_can_verify_and_reset(self):
        for index in range(1, 4):
            with self.subTest(role=index):
                client = app.test_client()
                self.login(client, str(index))
                email = f"person{index}@example.org"
                self.assertEqual(self.post(client, "/password/connect", email=email, password=self.password).status_code, 200)
                token = self.token()
                self.assertEqual(self.post(client, "/password/verify", token=token).status_code, 200)
                self.assertEqual(self.post(client, "/password/verify", token=token).status_code, 400)
                guest = app.test_client()
                self.post(guest, "/password/forgot", email=email)
                reset_token = self.token()
                result = self.post(guest, "/password/reset", token=reset_token,
                                   password="NewPassword123", confirm="NewPassword123")
                self.assertEqual(result.status_code, 303)
                self.assertEqual(self.post(guest, "/password/reset", token=reset_token,
                                           password="NewPassword123", confirm="NewPassword123").status_code, 400)
                with client.session_transaction() as sess:
                    self.assertIn("user_id", sess)
                self.assertEqual(client.get("/api/auth/me").status_code, 401)
                with closing(sqlite3.connect(self.path)) as conn:
                    digest, version = conn.execute("SELECT password_hash,session_version FROM users WHERE id=?", (index,)).fetchone()
                self.assertTrue(verify_password(digest, "NewPassword123"))
                self.assertEqual(version, 2)

    def test_unknown_email_csrf_and_expiry(self):
        self.assertEqual(self.client.post("/password/forgot").status_code, 400)
        self.assertEqual(self.client.get("/password/connect").status_code, 303)
        response = self.post(self.client, "/password/forgot", email="1@example.invalid")
        self.assertEqual(self.outbox, [])
        self.assertIn("若此信箱", response.text)
        self.login(self.client, "1")
        self.post(self.client, "/password/connect", email="person@example.org", password=self.password)
        token = self.token()
        with closing(sqlite3.connect(self.path)) as conn, conn:
            conn.execute("UPDATE recovery_tokens SET expires_at=0")
        self.assertEqual(self.post(self.client, "/password/verify", token=token).status_code, 400)

    def test_no_delivery_without_configuration(self):
        app.config["RECOVERY_BASE_URL"] = "http://untrusted.example.org"
        self.login(self.client, "1")
        response = self.post(self.client, "/password/connect", email="person@example.org", password=self.password)
        self.assertEqual(response.status_code, 503)
        self.assertEqual(self.outbox, [])
