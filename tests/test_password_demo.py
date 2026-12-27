import os
import re
import secrets
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))

from app import app


class PasswordDemoTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db_path = Path(self.temp.name) / "demo.db"
        self.old = "Aa" + secrets.token_urlsafe(12)
        self.new = "Bb" + secrets.token_urlsafe(12)
        app.config.update(TESTING=True, PASSWORD_DEMO_ENABLED=True, DB_PATH=self.db_path)
        self.addCleanup(lambda: app.config.update(PASSWORD_DEMO_ENABLED=False))
        result = app.test_cli_runner().invoke(
            args=["password-demo-init"],
            input=f"999999999\nstudent@example.invalid\n{self.old}\n{self.old}\n",
        )
        self.assertEqual(result.exit_code, 0, result.output)
        self.client = app.test_client()

    def csrf(self, path):
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        return re.search(rb'name="csrf_token" value="([^"]+)"', response.data).group(1).decode()

    def request_reset(self):
        return self.client.post("/password/forgot", data={
            "csrf_token": self.csrf("/password/forgot"), "email": "student@example.invalid",
        })

    def token(self):
        with closing(sqlite3.connect(self.db_path)) as db:
            return db.execute("SELECT token FROM password_demo_mail").fetchone()[0]

    def login(self, password, client=None):
        client = client or self.client
        client.get("/")
        with client.session_transaction() as session:
            csrf = session["account_form_token"]
        return client.post("/student-login", data={
            "csrf_token": csrf, "username": "999999999", "password": password,
        })

    def test_reset_is_single_use_and_invalidates_sessions(self):
        other = app.test_client()
        self.assertEqual(self.login(self.old, other).status_code, 303)
        self.assertEqual(self.request_reset().status_code, 200)
        token = self.token()
        csrf = self.csrf("/password/reset")
        data = dict(csrf_token=csrf, token=token, new_password=self.new, confirm_password=self.new)
        self.assertEqual(self.client.post("/password/reset", data=data).status_code, 303)
        self.assertEqual(other.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.client.post("/password/reset", data=data).status_code, 400)
        self.assertEqual(self.login(self.new).status_code, 303)

    def test_expired_token_and_mismatched_password(self):
        self.request_reset()
        token = self.token()
        csrf = self.csrf("/password/reset")
        data = dict(csrf_token=csrf, token=token, new_password=self.new, confirm_password=self.old)
        self.assertEqual(self.client.post("/password/reset", data=data).status_code, 400)
        with closing(sqlite3.connect(self.db_path)) as db:
            db.execute("UPDATE password_demo_tokens SET expires_at = ?", (int(time.time()) - 1,))
            db.commit()
        data["confirm_password"] = self.new
        self.assertEqual(self.client.post("/password/reset", data=data).status_code, 400)
        self.login(self.old)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_change_requires_login_and_old_password(self):
        self.assertEqual(self.client.get("/password/change").status_code, 303)
        self.login(self.old)
        csrf = self.csrf("/password/change")
        data = dict(csrf_token=csrf, old_password="wrong", new_password=self.new, confirm_password=self.new)
        self.assertEqual(self.client.post("/password/change", data=data).status_code, 400)
        data["old_password"] = self.old
        self.assertEqual(self.client.post("/password/change", data=data).status_code, 303)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)
        self.login(self.new)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_unknown_email_csrf_and_remote_access(self):
        csrf = self.csrf("/password/forgot")
        self.assertEqual(self.client.post("/password/forgot", data={"email": "student@example.invalid"}).status_code, 400)
        response = self.client.post("/password/forgot", data={"csrf_token": csrf, "email": "unknown@example.invalid"})
        self.assertEqual(response.status_code, 200)
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM password_demo_mail").fetchone()[0], 0)
        self.assertEqual(self.client.get("/password/demo-mailbox", environ_overrides={"REMOTE_ADDR": "192.0.2.1"}).status_code, 404)
        app.config["PASSWORD_DEMO_ENABLED"] = False
        self.assertEqual(self.client.get("/password/forgot").status_code, 404)

    def test_rate_limit_and_no_overwrite(self):
        for _ in range(7):
            self.request_reset()
        with closing(sqlite3.connect(self.db_path)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM password_demo_mail").fetchone()[0], 1)
            self.assertEqual(db.execute("SELECT COUNT(*) FROM password_demo_attempts").fetchone()[0], 10)
        result = app.test_cli_runner().invoke(args=["password-demo-init"])
        self.assertNotEqual(result.exit_code, 0)

    def test_existing_search_favorites_and_schedule(self):
        self.login(self.old)
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("展示課程".encode(), response.data)
        with self.client.session_transaction() as session:
            csrf = session["account_form_token"]
        for kind in ("favorites", "schedule"):
            response = self.client.post(f"/{kind}/1", data={"csrf_token": csrf, "action": "add"})
            self.assertEqual(response.status_code, 303)
            self.assertEqual(self.client.get(f"/{kind}").status_code, 200)


if __name__ == "__main__":
    unittest.main()
