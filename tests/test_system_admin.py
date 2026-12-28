"""UC-12 and UC-13 use isolated accounts and never touch the live catalog."""
import os
import re
import secrets
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))

import db
from app import app
from recommendation_rules import DEFAULT_WEIGHTS, published_rules


class SystemAdminTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "admin-test.db"
        self.enterContext(patch.object(db, "DB_PATH", path))
        self.enterContext(patch.dict(app.config, TESTING=True))
        self.conn = sqlite3.connect(path)
        self.addCleanup(self.conn.close)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
            CREATE TABLE courses (
                id INTEGER PRIMARY KEY, course_code TEXT, teacher_name TEXT, course_name TEXT,
                credits INTEGER, class_weeks TEXT, course_type TEXT, classroom TEXT,
                class_day TEXT, class_period TEXT, timetable_name TEXT, created_at TIMESTAMP
            );
            CREATE TABLE users (
                id INTEGER PRIMARY KEY, username TEXT UNIQUE, name TEXT, email TEXT UNIQUE,
                password_hash TEXT, is_active INTEGER DEFAULT 1, session_version INTEGER DEFAULT 1,
                created_at TIMESTAMP, updated_at TIMESTAMP, last_login TIMESTAMP
            );
        """)
        self.password = secrets.token_hex(12) + "Ty8!"
        result = app.test_cli_runner().invoke(args=["create-system-admin", "admin"],
                                              input=f"{self.password}\n{self.password}\n")
        self.assertEqual(result.exit_code, 0, result.output)
        with self.conn:
            for username, role in [("000000002", "student"), ("staff", "course_manager")]:
                self.conn.execute("""
                    INSERT INTO users(username,role,password_hash,name,email)
                    SELECT ?,?,password_hash,?,? FROM users WHERE username='admin'
                """, (username, role, username, username + "@example.invalid"))
        self.client = app.test_client()
        self.assertEqual(self.login(self.client, "admin").location, "/admin/accounts")

    def field(self, page, key):
        return re.search('name="' + key + '" value="([^"]*)"', page.text)[1]

    def login(self, client, username):
        token = self.field(client.get("/"), "csrf_token")
        return client.post("/student-login", data=dict(username=username, password=self.password, csrf_token=token))

    def accounts(self, user_id, role, state="1", confirm=True):
        url = "/admin/accounts"
        data = dict(user_id=user_id, role=role, state=state, action="preview",
                    csrf_token=self.field(self.client.get(url), "csrf_token"))
        result = self.client.post(url, data=data)
        if not confirm:
            return result
        self.assertIn("確認帳號異動", result.text)
        data.update(action="confirm", confirmation=self.field(result, "confirmation"))
        return self.client.post(url, data=data)

    def publish(self, version=1, **weights):
        url = "/admin/rules"
        token = self.field(self.client.get(url), "csrf_token")
        return self.client.post(url, data=dict(DEFAULT_WEIGHTS, csrf_token=token, version=version, **weights))

    def request_code(self, username):
        visitor = app.test_client()
        form = visitor.get("/forgot-password")
        result = visitor.post("/forgot-password", data=dict(
            username=username, csrf_token=self.field(form, "csrf_token")))
        self.assertEqual(result.location, "/reset-password")
        return visitor

    def issue(self, user_id, **overrides):
        page = self.client.get(f"/admin/accounts?selected={user_id}")
        form = dict(csrf_token=self.field(page, "csrf_token"), verified="yes", admin_password=self.password)
        form.update(overrides)
        return self.client.post(f"/admin/accounts/{user_id}/reset-code", data=form)

    def redeem(self, visitor, username, code, password):
        token = self.field(visitor.get("/reset-password"), "csrf_token")
        return visitor.post("/reset-password", data=dict(
            username=username, code=code, csrf_token=token,
            new_password=password, confirm_password=password))

    def test_recover_and_invalidate_old_login(self):
        old = app.test_client()
        self.login(old, "000000002")
        visitor = self.request_code("000000002")
        self.assertIn("已申請重設密碼", self.client.get("/admin/accounts?selected=2").text)
        issued = self.issue(2)
        self.assertEqual(issued.status_code, 200)
        self.assertIn("no-store", issued.headers["Cache-Control"])
        code = re.search(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", issued.text)[0]
        self.assertNotIn(code, visitor.get("/reset-password").text)
        self.assertNotIn(code, self.client.get("/admin/accounts?selected=2").text)
        self.request_code("000000002")
        self.assertEqual(old.get("/api/auth/me").status_code, 200)
        new = secrets.token_hex(12) + "Ty8!"
        self.assertIn("至少", self.redeem(visitor, "000000002", code, "Ab").text)
        self.assertEqual(self.redeem(visitor, "000000002", code, new).status_code, 303)
        self.assertEqual(old.get("/api/auth/me").status_code, 401)
        self.assertEqual(self.redeem(visitor, "000000002", code, self.password).status_code, 200)
        self.assertEqual(self.login(old, "000000002").location, "/")
        self.assertEqual(old.get("/api/auth/me").status_code, 401)
        self.password = new
        self.login(old, "000000002")
        self.assertEqual(old.get("/api/auth/me").status_code, 200)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM password_resets").fetchone()[0], 0)

    def test_recovery_permissions_and_form_tokens(self):
        self.assertEqual(self.client.post("/forgot-password").status_code, 400)
        self.assertEqual(self.client.post("/reset-password").status_code, 400)
        self.assertEqual(self.client.post("/admin/accounts/2/reset-code").status_code, 400)
        known = self.request_code("000000002")
        unknown = self.request_code("000000003")
        for visitor in [known, unknown]:
            self.assertIn("若帳號已啟用", visitor.get("/reset-password").text)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM password_resets").fetchone()[0], 1)
        staff = app.test_client()
        self.login(staff, "staff")
        self.assertEqual(staff.post("/admin/accounts/2/reset-code").status_code, 403)
        self.assertEqual(self.issue(2, admin_password="").status_code, 303)
        self.assertEqual(self.issue(2, verified="").status_code, 303)
        self.assertIsNone(self.conn.execute("SELECT digest FROM password_resets").fetchone()[0])

    def test_admin_recovery_and_expiry(self):
        visitor = self.request_code("admin")
        self.assertEqual(self.issue(1).status_code, 303)
        command = app.test_cli_runner().invoke(args=["issue-reset-code", "admin"])
        self.assertEqual(command.exit_code, 0, command.output)
        code = re.search(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", command.output)[0]
        with self.conn:
            self.conn.execute("UPDATE password_resets SET expires_at=1")
        result = self.redeem(visitor, "admin", code, secrets.token_hex(12) + "Ax!")
        self.assertIn("失效", result.text)
        self.assertEqual(self.client.get("/admin/accounts").status_code, 200)

    def test_reissue_attempt_limit_and_disable(self):
        visitor = self.request_code("staff")
        def get_code():
            return re.search(r"[0-9A-F]{4}(?:-[0-9A-F]{4}){3}", self.issue(3).text)[0]
        previous, current = get_code(), get_code()
        new = secrets.token_hex(12) + "Ty8!"
        for _ in range(5):
            self.assertIn("失效", self.redeem(visitor, "staff", previous, new).text)
        self.assertIn("失效", self.redeem(visitor, "staff", current, new).text)
        current = get_code()
        with self.conn:
            self.conn.execute("UPDATE users SET is_active=0, session_version=session_version+1 WHERE id=3")
        self.assertIn("失效", self.redeem(visitor, "staff", current, new).text)
        self.assertEqual(self.issue(3).status_code, 303)

    def test_access_and_csrf(self):
        for username in ["staff", "000000002"]:
            client = app.test_client()
            self.login(client, username)
            for path in ["/admin/accounts", "/admin/rules"]:
                self.assertEqual(client.get(path).status_code, 403)
                self.assertEqual(client.post(path).status_code, 403)
        self.assertEqual(self.client.get("/manager/courses").status_code, 403)
        self.assertEqual(self.client.post("/admin/rules").status_code, 400)
        self.assertEqual(self.client.post("/admin/accounts").status_code, 400)
        self.assertEqual(published_rules(self.conn)["version"], 1)

    def test_preview_last_admin_and_invalid_inputs(self):
        self.assertIn("確認帳號異動", self.accounts(2, "course_manager", confirm=False).text)
        self.assertEqual(self.conn.execute("SELECT role FROM users WHERE id=2").fetchone()[0], "student")
        self.assertIn("角色無效", self.accounts(2, "other", confirm=False).text)
        self.assertIn("找不到", self.accounts(99, "student", confirm=False).text)
        self.assertIn("至少", self.accounts(1, "student").text)
        self.assertIn("至少", self.accounts(1, "system_admin", "0").text)
        self.assertEqual(self.client.get("/admin/rules").status_code, 200)

    def test_role_change_and_disable_invalidate_sessions(self):
        old = app.test_client()
        self.login(old, "000000002")
        self.assertEqual(self.accounts(2, "system_admin").status_code, 303)
        self.assertEqual(old.get("/admin/rules").status_code, 303)
        self.assertEqual(self.login(old, "000000002").location, "/admin/accounts")
        self.assertEqual(self.accounts(2, "system_admin", "0").status_code, 303)
        self.assertNotEqual(old.get("/admin/accounts").status_code, 200)
        self.assertEqual(self.accounts(2, "system_admin", "1").status_code, 303)
        self.assertEqual(self.login(old, "000000002").location, "/admin/accounts")
        self.assertEqual(self.accounts(1, "student").location, "/")
        self.assertEqual(self.client.get("/admin/accounts").status_code, 303)

    def test_atomic_publish_and_stale_version(self):
        for invalid in ["101", "-1", "25.5", "", "24"]:
            result = self.publish(資格=invalid)
            self.assertIn('role="alert"', result.text)
            self.assertEqual(published_rules(self.conn)["version"], 1)
        self.assertEqual(self.publish(資格=100, 本系=0, 分類=0, 時段=0, 不衝堂=0).status_code, 303)
        active = published_rules(self.conn)
        self.assertEqual(active["weights"]["資格"], 100)
        self.assertEqual(active["actor"], "admin")
        self.assertTrue(active["published"])
        self.assertIn("重新", self.publish().text)
        self.conn.executescript("""
            CREATE TRIGGER fail_publish BEFORE INSERT ON recommendation_versions
            BEGIN SELECT RAISE(ABORT, 'test failure'); END;
        """)
        with self.assertLogs(app.logger, level="ERROR"):
            result = self.publish(version=2, 資格=16, 本系=29)
        self.assertIn('value="16"', result.text)
        self.assertIn("儲存失敗", result.text)
        self.assertEqual(published_rules(self.conn), active)

    def test_next_student_query_uses_new_scores(self):
        from recommendations import rank_courses

        student = app.test_client()
        self.login(student, "000000002")
        with patch("recommendations.rank_courses", wraps=rank_courses) as scorer:
            self.assertEqual(student.get("/recommendations").status_code, 200)
            self.assertEqual(scorer.call_args.args[-1], DEFAULT_WEIGHTS)
            self.assertEqual(self.publish(資格=30, 本系=15).status_code, 303)
            self.assertEqual(student.get("/recommendations").status_code, 200)
            self.assertEqual(scorer.call_args.args[-1], dict(DEFAULT_WEIGHTS, 資格=30, 本系=15))

    def test_confirm_must_match_reviewed_target_and_version(self):
        url = "/admin/accounts"
        page = self.accounts(2, "course_manager", confirm=False)
        data = dict(user_id=2, role="system_admin", state="1", action="confirm",
                    csrf_token=self.field(page, "csrf_token"), confirmation=self.field(page, "confirmation"))
        self.assertIn('role="alert"', self.client.post(url, data=data).text)
        data["role"] = "course_manager"
        with self.conn:
            self.conn.execute("UPDATE users SET session_version=session_version+1 WHERE id=2")
        self.assertIn('role="alert"', self.client.post(url, data=data).text)
        self.assertEqual(self.conn.execute("SELECT role FROM users WHERE id=2").fetchone()[0], "student")
