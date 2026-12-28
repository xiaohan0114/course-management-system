"""Integration checks for manager permissions, publishing and staged imports."""
import csv
import io
import os
import re
import secrets
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))

import db
from app import app
from course_admin import COLUMNS, setup_manager


class ManagementTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        path = Path(temp.name) / "catalog.db"
        path.touch()
        self.enterContext(patch.object(db, "DB_PATH", path))
        self.enterContext(patch.dict(app.config, TESTING=True))
        self.password = secrets.token_hex(16) + "Ta9!"
        with app.app_context():
            conn = db.get_db()
            conn.executescript("""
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
            setup_manager(conn, "system", self.password)
            conn.execute("""INSERT INTO users (username, name, email, password_hash)
                            SELECT '000000001', 'Student', 'student@example.invalid', password_hash
                            FROM users WHERE username='system'""")
            conn.commit()
        self.client = app.test_client()
        self.row = dict(semester="115-1", course_code="T101", timetable_name="A", course_name="Test",
                        class_day="1", class_period="2-4", credits="3", class_weeks="18")

    def field(self, page, key):
        return re.search('name="' + key + '" value="([^"]*)"', page.text)[1]

    def login(self, username):
        csrf = self.field(self.client.get("/"), "csrf_token")
        return self.client.post("/student-login", data=dict(
            username=username, password=self.password, csrf_token=csrf))

    def manager(self):
        self.assertEqual(self.login("system").location, "/manager/courses")
        self.csrf = self.field(self.client.get("/manager/courses"), "csrf_token")

    def post(self, path, **fields):
        return self.client.post("/manager/" + path, data=dict(csrf_token=self.csrf, **fields))

    def upload(self, *rows):
        data = io.StringIO()
        writer = csv.writer(data)
        writer.writerow(COLUMNS.values())
        for row in rows:
            writer.writerow([row.get(key, "") for key in COLUMNS])
        return self.post("import", semester="1151", file=(io.BytesIO(data.getvalue().encode()), "sample.csv"))

    def test_manager_access(self):
        self.assertEqual(self.client.get("/manager/courses").status_code, 303)
        self.assertEqual(self.login("000000001").location, "/")
        self.assertEqual(self.client.get("/manager/courses").status_code, 403)
        self.assertEqual(self.client.post("/manager/import").status_code, 403)
        self.client = app.test_client()
        self.manager()
        self.assertEqual(self.client.post("/manager/courses?mode=new").status_code, 400)
        self.client.post("/student-logout", data=dict(csrf_token=self.csrf))
        self.assertEqual(self.client.get("/manager/import").status_code, 303)

    def test_create_with_read_only_request_limit(self):
        # Older Flask releases expose this property without a setter.
        class ReadOnlyRequest(app.request_class):
            @property
            def max_content_length(self):
                return app.config["MAX_CONTENT_LENGTH"]

        self.manager()
        with patch.object(app, "request_class", ReadOnlyRequest):
            response = self.post("courses?mode=new", **self.row)
            self.assertEqual(response.status_code, 303)
            self.assertIn("已新增開班", self.client.get(response.location).text)
            self.assertEqual(self.post("courses?mode=new", **self.row).status_code, 422)

    def test_import_rejects_oversized_request(self):
        self.manager()
        upload = (io.BytesIO(b"x" * (6 * 1024 * 1024)), "large.csv")
        response = self.client.post("/manager/import", data=dict(file=upload, csrf_token=self.csrf),
                                    follow_redirects=True)
        self.assertIn("檔案太大", response.text)

    def test_offering_dropdowns(self):
        self.manager()
        form = self.client.get("/manager/courses?mode=new").text
        self.assertEqual(form.count('name="class_period"'), 14)
        self.assertIn('<select name="course_type">', form)
        fields = dict(self.row, class_period=["5", "6"], course_type="專業選修")
        self.assertEqual(self.post("courses?mode=new", **fields).status_code, 303)
        edit = self.client.get("/manager/courses?selected=1").text
        self.assertIn("第 5、6 節", edit)
        self.assertIn('value="專業選修" selected', edit)
        path = "courses?selected=1&mode=edit"
        invalid = self.post(path, version=1, **dict(fields, class_period=[]))
        self.assertEqual(invalid.status_code, 422)
        changed = dict(fields, class_period=["1", "3"], course_type="通識必修")
        self.assertEqual(self.post(path, version=1, **changed).status_code, 303)
        saved = self.client.get("/api/courses/1").json["data"]
        self.assertEqual(saved["class_period"], "1,3")
        self.assertEqual(saved["course_type"], "通識必修")

    def test_visibility_and_stale_form(self):
        self.manager()
        self.assertEqual(self.post("courses?mode=new", **self.row).status_code, 303)
        self.assertEqual(self.post("courses?mode=new", **self.row).status_code, 422)
        path = "courses?mode=visibility&selected=1"
        self.assertEqual(self.client.get("/api/courses/1").status_code, 200)
        self.post(path, version=1, confirm="yes")
        self.assertEqual(self.client.get("/api/courses/1").status_code, 404)
        self.post(path, version=1, confirm="yes")
        self.assertEqual(self.client.get("/api/courses/1").status_code, 404)
        self.post(path, version=2, confirm="yes")
        self.assertEqual(self.client.get("/api/courses/1").status_code, 200)

    def test_automatic_full_code_on_create_only(self):
        self.manager()
        form = self.client.get("/manager/courses?mode=new").text
        self.assertIn("儲存時自動產生", form)
        self.assertNotIn('name="full_course_code"', form)
        row = dict(self.row, course_code="6767", class_period=["5", "6"])
        self.assertEqual(self.post("courses?mode=new", **row).status_code, 303)
        first = self.client.get("/api/courses/1").json["data"]["full_course_code"]
        self.assertRegex(first, r"^1151[0-9]{10}$")
        other = dict(row, class_day="3", class_group="A0", full_course_code=first)
        self.assertEqual(self.post("courses?mode=new", **other).status_code, 303)
        second = self.client.get("/api/courses/2").json["data"]["full_course_code"]
        self.assertRegex(second, r"^1151[0-9]{10}$")
        self.assertNotEqual(first, second)
        self.assertEqual(self.post("courses?mode=new", **dict(row, class_period=["6", "5"])).status_code, 422)
        edit = dict(row, version=1, course_name="改名", full_course_code=second)
        self.assertEqual(self.post("courses?mode=edit&selected=1", **edit).status_code, 303)
        self.assertEqual(self.client.get("/api/courses/1").json["data"]["full_course_code"], first)
        self.assertIn(first, self.client.get("/manager/courses?q=" + first).text)

    def test_generated_code_skips_unpublished_school_code(self):
        self.manager()
        school = dict(self.row, full_course_code="11510000000001", class_group="A0")
        token = self.field(self.upload(school), "token")
        self.post("import/confirm", action="confirm", token=token)
        self.post("courses?mode=visibility&selected=1", version=1, confirm="yes")
        other = dict(self.row, course_code="T102", class_group="B0")
        self.assertEqual(self.post("courses?mode=new", **other).status_code, 303)
        self.assertEqual(self.client.get("/api/courses/2").json["data"]["full_course_code"], "11510000000002")

    def test_independent_offerings_and_reschedule(self):
        self.manager()
        first = dict(self.row, full_course_code="TEST101", class_group="A0", class_period="5-6")
        second = dict(first, class_day="2")
        third = dict(first, class_period="7,8")
        for fields in (first, second, third):
            self.assertEqual(self.post("courses?mode=new", **fields).status_code, 303)
        self.assertEqual(self.post("courses?mode=new", **dict(first, class_period="6,5")).status_code, 422)
        path = "courses?mode=edit&selected=1"
        self.assertEqual(self.post(path, version=1, **second).status_code, 422)
        self.assertEqual(self.post(path, version=1, **dict(first, class_day="4")).status_code, 303)
        self.assertEqual(self.client.get("/api/courses/1").json["data"]["class_day"], "4")
        self.assertEqual(self.client.get("/api/courses/2").json["data"]["class_day"], "2")
        self.post("courses?mode=visibility&selected=1", version=2, confirm="yes")
        self.assertEqual(self.client.get("/api/courses/1").status_code, 404)
        self.assertEqual(self.client.get("/api/courses/2").status_code, 200)
        self.assertEqual(self.client.get("/api/courses/3").status_code, 200)

    def test_import_matches_full_code_group_day_and_normalized_periods(self):
        self.manager()
        first = dict(self.row, full_course_code="FULL101", class_group="A0", class_period="5-6")
        rows = [first, dict(first, class_day="3"), dict(first, class_period="7,8"),
                dict(first, full_course_code="FULL102"), dict(first, class_group="B0")]
        self.assertIn("disabled", self.upload(first, dict(first, class_period="6,5")).text)
        self.assertIn("disabled", self.upload(dict(first, class_group="")).text)
        token = self.field(self.upload(*rows), "token")
        self.post("import/confirm", action="confirm", token=token)
        self.assertEqual(self.client.get("/api/courses").json["total"], 5)
        changed = dict(first, class_period="5,6", course_name="Updated")
        token = self.field(self.upload(changed, *rows[1:]), "token")
        self.post("import/confirm", action="confirm", token=token)
        self.assertEqual(self.client.get("/api/courses").json["total"], 5)
        self.assertEqual(self.client.get("/api/courses/1").json["data"]["course_name"], "Updated")
        self.assertEqual(self.client.get("/api/courses/2").json["data"]["course_name"], first["course_name"])

    def test_original_school_headers_and_split_schedule(self):
        self.manager()
        columns = ["學期", "科目代碼(新碼全碼)", "核心四碼", "上課班組", "課表名稱(舊碼)",
                   "科目中文名稱", "學分數", "上課星期", "上課節次"]

        def batch():
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow(columns)
            for weekday in range(1, 5):
                writer.writerow(["1151", "331401082014A0", "1082", "A0", "生四四Ａ",
                                 "獨立時段", 3, weekday, "5,6" if weekday < 4 else "1,1,2,2"])
            file = io.BytesIO(stream.getvalue().encode())
            token = self.field(self.post("import", semester="1151", file=(file, "school.csv")), "token")
            self.post("import/confirm", action="confirm", token=token)

        batch()
        batch()
        self.assertEqual(self.client.get("/api/courses").json["total"], 4)
        self.assertEqual(self.client.get("/api/courses/4").json["data"]["class_period"], "1,2")
        self.assertEqual(self.client.get("/api/courses/1").json["data"]["full_course_code"], "331401082014A0")
        self.assertEqual(self.client.get("/api/courses/1").json["data"]["class_group"], "A0")

    def test_legacy_template_keeps_school_identifiers(self):
        self.manager()
        school = dict(self.row, full_course_code="FULL101", class_group="A0", class_period="5,6")
        token = self.field(self.upload(school), "token")
        self.assertEqual(self.post("import/confirm", action="confirm", token=token).status_code, 303)
        legacy = dict(self.row, class_period="5-6", course_name="Edited")
        self.assertEqual(self.post("courses?mode=new", **legacy).status_code, 422)
        token = self.field(self.upload(legacy), "token")
        self.post("import/confirm", action="confirm", token=token)
        self.assertEqual(self.client.get("/api/courses").json["total"], 1)
        self.assertIn("FULL101", self.client.get("/manager/courses?selected=1").text)
        self.assertEqual(self.client.get("/api/courses/1").json["data"]["course_name"], "Edited")
        self.assertEqual(self.post("courses?mode=new", **dict(school, class_group="B0")).status_code, 303)
        self.assertIn("disabled", self.upload(legacy).text)

    def test_import_is_all_or_nothing(self):
        self.manager()
        other = dict(self.row, course_code="T102")
        self.assertIn("disabled", self.upload(self.row, dict(other, class_period="8-7")).text)
        self.assertIn("disabled", self.upload(self.row, self.row).text)
        token = self.field(self.upload(self.row, other), "token")
        self.assertEqual(self.client.get("/api/courses").json["total"], 0)
        self.post("import/confirm", action="cancel", token=token)
        self.post("import/confirm", action="confirm", token=token)
        self.assertEqual(self.client.get("/api/courses").json["total"], 0)
        token = self.field(self.upload(self.row, other), "token")
        self.post("courses?mode=new", **self.row)
        self.post("import/confirm", action="confirm", token=token)
        self.assertEqual(self.client.get("/api/courses").json["total"], 1)
        token = self.field(self.upload(self.row, other), "token")
        self.post("import/confirm", action="confirm", token=token)
        self.post("import/confirm", action="confirm", token=token)
        self.assertEqual(self.client.get("/api/courses").json["total"], 2)
