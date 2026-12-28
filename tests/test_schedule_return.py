"""Saving a schedule establishes the baseline for the planner's return link."""
from contextlib import closing
import os
import re
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import jsonify

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
os.environ.setdefault("SECRET_KEY", os.urandom(32).hex())

import db
from app import app
from recommendations import TERM
from routes import portal


class ScheduleReturnTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.enterContext(patch.object(db, "DB_PATH", Path(directory.name) / "test.db"))
        self.enterContext(patch.dict(app.config, TESTING=True))
        self.enterContext(patch.object(portal, "get_profile", self.profile))
        connection = sqlite3.connect(db.DB_PATH)
        connection.executescript("""
            CREATE TABLE users (id INTEGER PRIMARY KEY);
            INSERT INTO users VALUES (1), (2);
            CREATE TABLE courses (
                id INTEGER PRIMARY KEY, course_code TEXT, teacher_name TEXT, course_name TEXT,
                credits INTEGER, class_weeks TEXT, course_type TEXT, classroom TEXT,
                class_day TEXT, class_period TEXT, timetable_name TEXT
            );
            INSERT INTO courses VALUES
                (1, 'T001', '', '測試課程', 2, '全18週', '專業選修', '', '1', '5,6', 'A'),
                (2, 'T001', '', '測試課程', 2, '全18週', '專業選修', '', '2', '5,6', 'A'),
                (3, 'T003', '', '另一門課', 3, '全18週', '專業選修', '', '3', '1', 'B');
        """)
        connection.close()
        self.sign_in(1)

    def profile(self):
        return jsonify(data=dict(username=str(self.user_id), id=self.user_id, name="測試")), 200

    def sign_in(self, user_id):
        self.user_id = user_id
        self.client = app.test_client()
        with self.client.session_transaction() as session:
            session["user_id"] = user_id
        page = self.client.get("/schedule/edit")
        self.assertEqual(page.status_code, 200)
        self.csrf = re.search('name="csrf_token" value="([^"]+)"', page.text)[1]

    def change(self, course_id, action="add"):
        result = self.client.post(f"/schedule/{course_id}",
                                  data=dict(action=action, csrf_token=self.csrf),
                                  headers={"Accept": "application/json"})
        self.assertEqual(result.status_code, 200)
        return result.json["preview"]

    def save(self, name):
        result = self.client.post("/schedule/records", data=dict(name=name, csrf_token=self.csrf))
        self.assertEqual(result.status_code, 303)
        return result.location

    def add_recommended(self, course_id, **fields):
        return self.client.post(
            f"/schedule/{course_id}",
            data=dict(action="add", csrf_token=self.csrf, return_to="recommendations", **fields),
            headers={"Accept": "application/json"},
        )

    def test_recommendation_checks_latest_draft_before_adding(self):
        self.overlap_courses()
        # Both buttons were rendered before the first addition.
        page = self.client.get("/recommendations").text
        self.assertIn('id="course-1"', page)
        self.assertIn('id="course-3"', page)
        self.assertEqual(self.add_recommended(1).status_code, 200)
        self.assertIn("時段衝堂，加入前請確認", self.client.get("/recommendations").text)
        warning = self.add_recommended(3)
        self.assertEqual(warning.status_code, 409)
        self.assertIn("測試課程", warning.json["conflicts"][0])
        self.assertIn("星期一第 6 節", warning.json["conflicts"][0])
        # Cancelling leaves the candidate available.
        self.assertIn('id="course-3"', self.client.get("/recommendations").text)
        confirmed = self.add_recommended(3, confirm_conflict=warning.json["confirmation"])
        self.assertEqual(confirmed.status_code, 200)
        self.assertEqual(confirmed.json["scheduled_ids"], [1, 3])
        self.assertIn("衝堂", confirmed.json["preview"])

    def overlap_courses(self):
        with closing(sqlite3.connect(db.DB_PATH)) as connection, connection:
            connection.execute("UPDATE courses SET class_day='1', class_period='6,7' WHERE id=3")

    def test_recommendation_allows_separate_weeks_in_same_slot(self):
        self.overlap_courses()
        with closing(sqlite3.connect(db.DB_PATH)) as connection, connection:
            connection.execute("UPDATE courses SET class_weeks='第1~9週' WHERE id=1")
            connection.execute("UPDATE courses SET class_weeks='第10~18週' WHERE id=3")
        self.assertEqual(self.add_recommended(1).status_code, 200)
        self.assertEqual(self.add_recommended(3).status_code, 200)

    def test_recommendation_checks_selected_record_without_copying_it(self):
        self.overlap_courses()
        self.change(1)
        self.save("比對課表")
        self.change(1, "remove")
        self.client.post("/recommendations", data=dict(
            csrf_token=self.csrf, term=TERM, record="1", start=1, end=14))
        page = self.client.get("/recommendations").text
        self.assertIn('name="comparison_record" value="1"', page)
        warning = self.add_recommended(3, comparison_record="1")
        self.assertEqual(warning.status_code, 409)
        self.assertIn("比對課表", warning.json["conflicts"][0])
        confirmed = self.add_recommended(3, comparison_record="1",
                                         confirm_conflict=warning.json["confirmation"])
        self.assertEqual(confirmed.json["scheduled_ids"], [3])
        self.sign_in(2)
        self.assertEqual(self.add_recommended(3, comparison_record="1").status_code, 200)

    def test_add_remove_and_revert(self):
        self.assertNotIn("data-unsaved", self.client.get("/schedule/edit").text)
        self.assertIn("data-unsaved", self.change(1))
        self.assertEqual(self.save("原課表"), "/schedule")
        self.assertNotIn("data-unsaved", self.client.get("/schedule/edit").text)
        self.assertIn("data-unsaved", self.change(2))
        self.assertNotIn("data-unsaved", self.change(2, "remove"))
        self.assertIn("data-unsaved", self.change(3))
        self.assertIn("data-unsaved", self.client.get("/schedule/edit").text)
        self.assertEqual(self.save("原課表"), "/schedule/edit")
        self.assertIn("data-unsaved", self.client.get("/schedule/edit").text)
        self.assertNotIn("data-unsaved", self.change(3, "remove"))
        self.assertNotIn("data-unsaved", self.change(1, "remove"))

    def test_restore_older_record_and_save_as_new(self):
        self.change(1)
        self.save("第一版")
        self.change(2)
        self.save("第二版")
        restored = self.client.post("/schedule/records/1/restore",
                                    data=dict(confirmed="yes", csrf_token=self.csrf), follow_redirects=True)
        self.assertEqual(restored.status_code, 200)
        self.assertNotIn("data-unsaved", restored.text)
        self.sign_in(1)
        self.assertNotIn("data-unsaved", self.client.get("/schedule/edit").text)
        self.assertIn("data-unsaved", self.change(3))
        self.assertNotIn("data-unsaved", self.client.get("/schedule/records/1").text)
        self.assertEqual(self.save("第三版"), "/schedule")
        self.assertNotIn("data-unsaved", self.client.get("/schedule/edit").text)
        with app.app_context():
            self.assertEqual([row[0] for row in db.get_db().execute(
                "SELECT name FROM schedule_records ORDER BY id")], ["第一版", "第二版", "第三版"])

    def test_separate_student_drafts(self):
        self.change(1)
        self.save("我的課表")
        self.sign_in(2)
        self.assertIn("data-unsaved", self.change(1))
        self.save("我的課表")
        self.assertIn("data-unsaved", self.change(2))
        self.sign_in(1)
        self.assertNotIn("data-unsaved", self.client.get("/schedule/edit").text)

    def open_new_schedule(self):
        overview = self.client.get("/schedule")
        self.assertEqual(overview.status_code, 200)
        self.assertIn('action="/schedule/new"', overview.text)
        created = self.client.post("/schedule/new", data=dict(csrf_token=self.csrf))
        self.assertEqual(created.status_code, 303)
        self.assertEqual(created.location, "/schedule/edit")
        page = self.client.get(created.location)
        self.assertEqual(page.status_code, 200)
        return page.text

    def test_new_schedule_keeps_courses_added_before_first_save(self):
        self.assertIn("0 門課 · 0 學分", self.open_new_schedule())
        self.change(1)
        self.change(3)
        self.assertIn("帶入 2 門課", self.client.get("/schedule").text)
        page = self.open_new_schedule()
        self.assertIn("2 門課 · 5 學分", page)
        self.assertIn("測試課程", page)
        self.assertIn("另一門課", page)
        self.assertIn("data-unsaved", page)

    def test_new_schedule_keeps_unsaved_additions_and_saved_record(self):
        self.change(1)
        self.save("原課表")
        self.change(2)
        self.sign_in(2)
        self.change(3)
        self.sign_in(1)
        page = self.open_new_schedule()
        self.assertIn("2 門課 · 4 學分", page)
        self.assertIn("data-unsaved", page)
        self.assertIn("1 門課 · 2 學分", self.client.get("/schedule/records/1").text)
        self.assertNotIn("data-unsaved", self.change(2, "remove"))
        self.sign_in(2)
        self.assertIn("1 門課 · 3 學分", self.client.get("/schedule/edit").text)

    def test_new_schedule_starts_blank_after_saving_unchanged_courses(self):
        self.change(1)
        self.save("原課表")
        blank = self.open_new_schedule()
        self.assertIn("0 門課 · 0 學分", blank)
        self.assertNotIn("data-unsaved", blank)
        self.assertIn("1 門課 · 2 學分", self.client.get("/schedule/records/1").text)
