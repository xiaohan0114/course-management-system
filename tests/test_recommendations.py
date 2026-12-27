"""Run from project root with python -m unittest discover -s tests."""
import os
import re
import sqlite3
import tempfile
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from flask import Flask, jsonify, get_flashed_messages
from werkzeug.datastructures import MultiDict

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("SECRET_KEY", os.urandom(32).hex())
import recommendations as rec

DAYS = dict(zip("1234567", "一二三四五六日"))
STUDENT = {"grade": 3, "department": "22", "program": "四技", "division": "一般生"}


def course(number, day="1", periods="3,4", weeks="全18週"):
    return dict(id=number, course_code=f"{number:04}", course_name=f"課程{number}",
                course_type="專業選修", timetable_name="A", class_period=periods,
                class_day=day, class_weeks=weeks)


def item(code, values):
    return dict(course=course(code), checks={k: (v, "") for k, v in zip(rec.WEIGHTS, values)})


class RecommendationTests(unittest.TestCase):
    def test_example_and_group_priority(self):
        candidates = [item(3, [None, False, True, True, True]),
                      item(2, [True, True, True, False, False]),
                      item(1, [True] * 5), item(4, [True, False, False, False, False])]
        self.assertEqual(sum(rec.score_candidates(candidates, rec.WEIGHTS).values()), 100)
        self.assertEqual([x["display"] for x in candidates], [100, 70, 25, 55])

    def test_common_denominator_and_missing_rows(self):
        rows = [item(1, [True, True, None, None, True]),
                item(2, [None, True, None, None, True]), item(3, [None]*5)]
        active = rec.score_candidates(rows, rec.WEIGHTS)
        self.assertEqual(sum(active.values()), 60)
        self.assertEqual([r["display"] for r in rows], [100, 58, None])
        rec.score_candidates(rows, {})
        self.assertTrue(all(r["display"] is None for r in rows))

    def test_exact_sort_then_code(self):
        rows = [item(2, [True, True, False, False, False]), item(1, [True, False, False, False, False]),
                item(3, [True, True, False, False, False])]
        rec.score_candidates(rows, {"資格": 1000, "本系": 1})
        self.assertEqual([x["display"] for x in rows], [100, 100, 100])
        self.assertEqual([x["course"]["id"] for x in rows], [2, 3, 1])

    @patch("recommendations.get_course_metadata", return_value={"department_code": "22140"})
    def test_exclusions_match_once_and_time(self, _):
        prefs = dict(rec.DEFAULTS, weekdays=["1"], start=2, end=4, categories=["專業選修", "資訊學程"])
        rules = {"0001": {"allowed": False}, "0002": {"repeatable": False}, "0004": {"allowed": True, "programs": ["資訊學程"]},
                 "0005": {"allowed": True}, "0006": {"requires": ["0001"]}}
        courses = [course(1), course(2), course(3), course(4, periods="2,3,5"),
                   course(5, weeks="第1~8週"), course(6, day="2")]
        ranked, _ = rec.rank_courses(courses, STUDENT, {"0002"}, prefs,
                                     [course(3, weeks="第9~18週")], DAYS, rules, rec.WEIGHTS)
        self.assertEqual([x["course"]["id"] for x in ranked], [5, 4, 6])
        self.assertEqual([x["display"] for x in ranked], [100, 70, 60])
        self.assertFalse(ranked[1]["free"])
        self.assertIsNone(ranked[-1]["eligible"])
        prefs["strict"] = True
        strict, _ = rec.rank_courses(courses, STUDENT, {"0002"}, prefs,
                                     [course(3, weeks="第9~18週")], DAYS, rules, rec.WEIGHTS)
        self.assertEqual([x["course"]["id"] for x in strict], [5])

    @patch("recommendations.get_course_metadata", return_value={})
    def test_failed_transcript_is_not_empty(self, _):
        rules = {"0001": {"allowed": True}}
        rows, _ = rec.rank_courses([course(1)], STUDENT, None, rec.DEFAULTS, [], DAYS, rules, rec.WEIGHTS)
        self.assertIsNone(rows[0]["eligible"])
        rows, _ = rec.rank_courses([course(1)], STUDENT, set(), rec.DEFAULTS, [], DAYS, rules, rec.WEIGHTS)
        self.assertTrue(rows[0]["eligible"])

    def test_same_code_meetings_are_independent(self):
        prefs = dict(rec.DEFAULTS, weekdays=["1"], start=1, end=6)
        section = [course(1), dict(course(2, day="2"), course_code="0001")]
        planned = [course(3, day="2")]
        metadata = dict(full_course_code="section-1", department_code="22140", semester=rec.TERM)
        with patch("recommendations.get_course_metadata", return_value=metadata):
            ranked, _ = rec.rank_courses(section, STUDENT, set(), prefs, planned, DAYS,
                                         {"0001": {"allowed": True}}, rec.WEIGHTS)
            by_id = {item["course"]["id"]: item for item in ranked}
            self.assertEqual(set(by_id), {1, 2})
            self.assertTrue(by_id[1]["free"])
            self.assertFalse(by_id[2]["free"])
            self.assertIs(by_id[1]["checks"]["時段"][0], True)
            self.assertIs(by_id[2]["checks"]["時段"][0], False)
            ranked, _ = rec.rank_courses(section, STUDENT, set(), prefs, [course(2, day="2")],
                                         DAYS, {}, rec.WEIGHTS)
            self.assertEqual([item["course"]["id"] for item in ranked], [1])

    def test_no_weights_or_rules(self):
        with patch("recommendations.get_course_metadata", return_value={}):
            ranked, active = rec.rank_courses([course(1)], STUDENT, set(), rec.DEFAULTS,
                                               [], DAYS, None, {})
            self.assertIsNone(ranked[0]["eligible"])
            self.assertIsNone(ranked[0]["display"])
            self.assertFalse(active)

    def test_unknown_repeatability_and_eligibility(self):
        fixture = {"0001": {"allowed": True}, "0002": {"repeatable": True, "allowed": True}}
        with patch("recommendations.get_course_metadata", return_value={}):
            ranked, _ = rec.rank_courses([course(1), course(2)], STUDENT, {"0001", "0002"},
                                         rec.DEFAULTS, [], DAYS, fixture, rec.WEIGHTS)
            self.assertEqual([x["eligible"] for x in ranked], [True, None])

    def test_missing_profile_and_invalid_demo(self):
        app = Flask(__name__)
        with app.app_context(), patch("recommendations.Path.read_text") as read:
            read.side_effect = OSError("unavailable")
            profile, completed, warning = rec.read_demo(8)
            self.assertIsNone(profile)
            self.assertIsNone(completed)
            self.assertTrue(warning)
            read.side_effect = None
            read.return_value = '{"term":"1151","completed":["0001"]}'
            profile, completed, _ = rec.read_demo(8)
            self.assertIsNone(profile)
            self.assertEqual(completed, {"0001"})
            with patch("recommendations.get_course_metadata", return_value={}):
                rows, _ = rec.rank_courses([course(1), course(2)], profile, completed, rec.DEFAULTS,
                                           [], DAYS, {"0001": {"repeatable": False}}, rec.WEIGHTS)
                self.assertEqual(len(rows), 1)
                self.assertIsNone(rows[0]["eligible"])

    @patch("recommendations.get_course_metadata", return_value={})
    def test_planned_course_and_other_semester(self, metadata):
        prefs = dict(rec.DEFAULTS, strict=True)
        metadata.side_effect = [{"semester": "1142"}, {"semester": rec.TERM}]
        rows, _ = rec.rank_courses([course(1), course(2)], STUDENT, set(), prefs,
                                   [course(2)], DAYS, {}, rec.WEIGHTS)
        self.assertEqual(rows, [])

    def test_bad_form_and_failed_save_keep_original(self):
        app = Flask(__name__)
        app.secret_key = os.urandom(32)
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row

        def submit(start, end):
            form = MultiDict(dict(term=rec.TERM, start=start, end=end))
            with app.test_request_context("/", method="POST", data=form):
                result = rec.preferences(db, 1, {}, [], DAYS)
                return result, get_flashed_messages()

        self.assertIsNone(submit(3, 6)[0])
        old, messages = submit(7, 1)
        self.assertTrue(messages)
        self.assertEqual((old["start"], old["end"]), (3, 6))
        db.execute("""CREATE TRIGGER deny_write BEFORE UPDATE ON recommendation_preferences
                      BEGIN SELECT RAISE(ABORT, 'write failed'); END""")
        retained, messages = submit(5, 8)
        self.assertTrue(messages)
        self.assertEqual(retained, old)
        with app.test_request_context("/"):
            self.assertEqual(rec.preferences(db, 1, {}, [], DAYS), old)
            self.assertEqual(rec.preferences(db, 2, {}, [], DAYS), rec.DEFAULTS)

class PortalRecommendationTests(unittest.TestCase):
    def test_login_preference_roundtrip_and_draft(self):
        import db
        from app import app
        from routes import portal

        def profile():
            return jsonify(data=dict(username="999999999", id=1, name="測試")), 200

        with tempfile.TemporaryDirectory() as folder, patch.object(
                db, "DB_PATH", Path(folder) / "test.db"), patch.object(
                portal, "get_profile", profile), patch(
                "recommendations.get_course_metadata", return_value={"full_course_code": "same-offering"}):
            conn = sqlite3.connect(db.DB_PATH)
            with conn:
                conn.executescript("""
                    CREATE TABLE users (id INTEGER PRIMARY KEY);
                    INSERT INTO users VALUES (1);
                    CREATE TABLE courses (
                        id INTEGER PRIMARY KEY, course_code TEXT, teacher_name TEXT, course_name TEXT,
                        credits INTEGER, class_weeks TEXT, course_type TEXT, classroom TEXT,
                        class_day TEXT, class_period TEXT, timetable_name TEXT
                    );
                    INSERT INTO courses VALUES
                        (1, '9991', '', '測試選修', 2, '全18週', '專業選修', '', '1', '2,3', 'A'),
                        (2, '9991', '', '測試選修', 2, '全18週', '專業選修', '', '2', '2,3', 'A');
                """)
            conn.close()
            with app.test_client() as client:
                self.assertEqual(client.get("/recommendations").status_code, 303)
                with client.session_transaction() as session:
                    session["user_id"] = 1
                result = client.get("/recommendations")
                self.assertEqual(result.status_code, 200)
                self.assertIn("模擬修課資料", result.text)
                token = re.search('name="csrf_token" value="([^"]+)"', result.text)[1]
                fields = dict(csrf_token=token, term=rec.TERM, start=2, end=4,
                              categories=["專業選修"], weekdays=["1"])
                updated = client.post("/recommendations", data=fields, follow_redirects=True)
                for name, value in (("start", 2), ("end", 4)):
                    self.assertRegex(updated.text, f'<input type="range" name="{name}"[^>]*value="{value}"')
                self.assertIn("第 2 節 · 09:10", updated.text)
                self.assertIn("第 4 節 · 12:00", updated.text)
                self.assertIn('id="course-1"', updated.text)
                result = client.post("/schedule/1", data=dict(csrf_token=token, action="add",
                                     return_to="recommendations"), headers={"Accept": "application/json"})
                self.assertEqual(result.status_code, 200)
                self.assertNotIn('id="course-1"', client.get("/recommendations").text)
                self.assertIn('id="course-2"', client.get("/recommendations").text)
                self.assertEqual(client.get("/schedule").status_code, 200)
