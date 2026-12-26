import io
import os
import secrets
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "database"))
os.environ.setdefault("SECRET_KEY", secrets.token_hex(32))
dotenv_stub = types.ModuleType("dotenv")
dotenv_stub.load_dotenv = lambda *args, **kwargs: None
sys.modules.setdefault("dotenv", dotenv_stub)
openpyxl_stub = types.ModuleType("openpyxl")
openpyxl_styles_stub = types.ModuleType("openpyxl.styles")
openpyxl_utils_stub = types.ModuleType("openpyxl.utils")
openpyxl_stub.Workbook = type("Workbook", (), {})
openpyxl_styles_stub.Font = type("Font", (), {})
openpyxl_styles_stub.PatternFill = type("PatternFill", (), {})
openpyxl_utils_stub.get_column_letter = lambda number: str(number)
sys.modules.setdefault("openpyxl", openpyxl_stub)
sys.modules.setdefault("openpyxl.styles", openpyxl_styles_stub)
sys.modules.setdefault("openpyxl.utils", openpyxl_utils_stub)

import app as app_module
import db as db_module
from auth_utils import hash_password
from migrate_admin_features import migrate_admin_features
from migrate_user_roles import migrate_user_roles
from routes.admin_records import parse_grade


def temporary_password():
    return secrets.token_urlsafe(12) + "Aa!"


def create_legacy_database(path):
    db = sqlite3.connect(path)
    db.executescript("""
        PRAGMA foreign_keys = ON;
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL COLLATE NOCASE UNIQUE,
            password_hash TEXT NOT NULL,
            name TEXT NOT NULL,
            email TEXT NOT NULL COLLATE NOCASE UNIQUE,
            is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            last_login TIMESTAMP,
            session_version INTEGER NOT NULL DEFAULT 1 CHECK (session_version >= 1)
        );
        CREATE TABLE courses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            course_code TEXT NOT NULL,
            teacher_name TEXT,
            course_name TEXT NOT NULL,
            credits INTEGER NOT NULL,
            class_weeks TEXT NOT NULL,
            course_type TEXT,
            classroom TEXT,
            class_day TEXT,
            class_period TEXT,
            timetable_name TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE student_course_lists (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('favorites', 'schedule')),
            PRIMARY KEY (user_id, course_id, kind)
        );
        CREATE TABLE schedule_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            courses TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
    """)
    student_password = temporary_password()
    cursor = db.execute(
        "INSERT INTO users (username, password_hash, name, email) VALUES (?, ?, ?, ?)",
        ("student_001", hash_password(student_password), "測試學生", "student001@example.invalid"),
    )
    student_id = cursor.lastrowid
    course_id = db.execute("""
        INSERT INTO courses (
            course_code, course_name, credits, class_weeks,
            class_day, class_period, timetable_name
        ) VALUES ('1001', '測試課程', 2, '全18週', '1', '1', '資一A')
    """).lastrowid
    db.execute(
        "INSERT INTO student_course_lists (user_id, course_id, kind) VALUES (?, ?, 'favorites')",
        (student_id, course_id),
    )
    db.execute(
        "INSERT INTO student_course_lists (user_id, course_id, kind) VALUES (?, ?, 'schedule')",
        (student_id, course_id),
    )
    snapshot = (
        '[{"id":%d,"course_code":"1001","course_name":"測試課程",'
        '"timetable_name":"資一A","credits":2,"class_day":"1",'
        '"class_period":"1","class_weeks":"全18週"}]' % course_id
    )
    db.execute(
        "INSERT INTO schedule_records (user_id, name, courses) VALUES (?, ?, ?)",
        (student_id, "測試預排", snapshot),
    )
    db.commit()
    db.close()
    return student_id, student_password, course_id


class RolePhaseOneTests(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.database_path = Path(self.tempdir.name) / "test.db"
        student_id, student_password, course_id = create_legacy_database(self.database_path)
        migrate_user_roles(self.database_path)
        self.student_id = student_id
        self.course_id = course_id
        self.credentials = {"student": ("student_001", student_password)}
        self.user_ids = {"student": student_id}

        db = sqlite3.connect(self.database_path)
        db.row_factory = sqlite3.Row
        for role, username, name in (
            ("system_admin", "admin_test", "測試管理者"),
            ("course_manager", "manager_test", "測試課程管理者"),
        ):
            password = temporary_password()
            cursor = db.execute("""
                INSERT INTO users (username, role, password_hash, name, email)
                VALUES (?, ?, ?, ?, ?)
            """, (username, role, hash_password(password), name, username + "@example.invalid"))
            self.user_ids[role] = cursor.lastrowid
            self.credentials[role] = (username, password)
        db.commit()
        db.close()

        db_module.DB_PATH = self.database_path
        app_module.app.config.update(TESTING=True)
        self.app = app_module.app
        self.client = self.app.test_client()

    def tearDown(self):
        self.tempdir.cleanup()

    def login_api(self, role):
        client = self.app.test_client()
        username, password = self.credentials[role]
        response = client.post(
            "/api/auth/login", json={"username": username, "password": password}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["data"]["role"], role)
        return client

    def csrf_token(self, client):
        response = client.get("/admin/accounts")
        self.assertEqual(response.status_code, 200)
        with client.session_transaction() as session:
            return session["account_form_token"]

    def test_migration_preserves_student_and_existing_course_lists(self):
        db = sqlite3.connect(self.database_path)
        db.row_factory = sqlite3.Row
        user = db.execute("SELECT id, role FROM users WHERE id = ?", (self.student_id,)).fetchone()
        self.assertEqual((user["id"], user["role"]), (self.student_id, "student"))
        lists = db.execute("""
            SELECT kind, course_id FROM student_course_lists
            WHERE user_id = ? ORDER BY kind
        """, (self.student_id,)).fetchall()
        self.assertEqual([(row["kind"], row["course_id"]) for row in lists], [
            ("favorites", self.course_id), ("schedule", self.course_id)
        ])
        record = db.execute(
            "SELECT name FROM schedule_records WHERE user_id = ?", (self.student_id,)
        ).fetchone()
        self.assertEqual(record["name"], "測試預排")
        db.close()

        migrate_user_roles(self.database_path)
        self.assertEqual(self.login_api("student").get("/favorites").status_code, 200)
        self.assertEqual(self.login_api("student").get("/schedule/edit").status_code, 200)

    def test_each_role_can_login_and_is_sent_to_its_own_home(self):
        paths = {
            "student": "/",
            "system_admin": "/admin/accounts",
            "course_manager": "/manager/courses",
        }
        for role, expected_path in paths.items():
            with self.subTest(role=role):
                client = self.app.test_client()
                client.get("/login", follow_redirects=True)
                with client.session_transaction() as session:
                    csrf = session["account_form_token"]
                username, password = self.credentials[role]
                response = client.post("/login", data={
                    "csrf_token": csrf, "username": username, "password": password
                })
                self.assertEqual(response.status_code, 303)
                self.assertEqual(response.headers["Location"], expected_path)

    def test_homepage_is_shared_login_and_invalid_login_shows_error_there(self):
        client = self.app.test_client()
        homepage = client.get("/")
        self.assertEqual(homepage.status_code, 200)
        self.assertIn("帳號／學號", homepage.get_data(as_text=True))
        self.assertIn('action="/login"', homepage.get_data(as_text=True))
        with client.session_transaction() as session:
            csrf = session["account_form_token"]

        failed = client.post("/login", data={
            "csrf_token": csrf,
            "username": self.credentials["student"][0],
            "password": "wrong-test-password",
        })
        self.assertEqual(failed.status_code, 303)
        self.assertEqual(failed.headers["Location"], "/")
        result = client.get("/")
        self.assertIn('id="login-error-dialog"', result.get_data(as_text=True))
        self.assertIn("帳號或密碼錯誤", result.get_data(as_text=True))

    def test_recommendations_mark_matched_passing_course_as_completed(self):
        self.assertEqual(parse_grade("60"), (60.0, "completed"))
        self.assertEqual(parse_grade("59"), (59.0, "not_completed"))
        self.assertEqual(parse_grade("不及格"), (None, "pending"))
        migrate_admin_features(self.database_path)
        db = sqlite3.connect(self.database_path)
        db.execute("""
            INSERT INTO student_record_imports (student_id, imported_by, source_filename, row_count)
            VALUES (?, ?, 'sample.csv', 1)
        """, (self.student_id, self.user_ids["system_admin"]))
        import_id = db.execute("SELECT last_insert_rowid()").fetchone()[0]
        db.execute("""
            INSERT INTO student_course_records (
                import_id, student_id, academic_year, semester, course_code, course_name,
                grade_text, grade_numeric, course_id, mapping_status, completion_status, source_row
            ) VALUES (?, ?, '115', '1', '1001', '測試課程', '60', 60, ?, 'matched', 'completed', 2)
        """, (import_id, self.student_id, self.course_id))
        db.commit()
        db.close()

        student = self.login_api("student")
        default_list = student.get("/recommendations")
        self.assertNotIn("測試課程", default_list.get_data(as_text=True))
        visible_list = student.get("/recommendations?include_completed=1")
        self.assertIn("測試課程", visible_list.get_data(as_text=True))
        self.assertIn("已修過", visible_list.get_data(as_text=True))

    def test_import_shows_passing_grade_even_when_course_mapping_is_pending(self):
        migrate_admin_features(self.database_path)
        admin = self.login_api("system_admin")
        admin.get("/admin/student-records")
        with admin.session_transaction() as session:
            csrf = session["account_form_token"]
        csv_text = (
            "學年,學期,課程類別,課別註記,課程代碼,課程名稱,開課班級,學分,成績\n"
            "115,1,必修,,1001,測試課程,資一A,2,60\n"
            "115,1,必修,,9999,未對應課程,資一A,2,75\n"
            "115,1,必修,,9988,低分課程,資一A,2,59\n"
            "115,1,必修,,9977,文字成績課程,資一A,2,通過\n"
        )
        response = admin.post("/admin/student-records/import", data={
            "csrf_token": csrf,
            "student_id": str(self.student_id),
            "file": (io.BytesIO(csv_text.encode("utf-8")), "sample.csv"),
        }, content_type="multipart/form-data")
        self.assertEqual(response.status_code, 303)

        db = sqlite3.connect(self.database_path)
        statuses = dict(db.execute("""
            SELECT course_code, completion_status FROM student_course_records
            ORDER BY course_code
        """).fetchall())
        db.close()
        self.assertEqual(statuses, {
            "1001": "completed",
            "9977": "pending",
            "9988": "not_completed",
            "9999": "completed",
        })
        db = sqlite3.connect(self.database_path)
        db.execute("UPDATE student_course_records SET completion_status = 'pending'")
        db.commit()
        db.close()
        rechecked = admin.post("/admin/student-records/recheck", data={"csrf_token": csrf})
        self.assertEqual(rechecked.status_code, 303)
        db = sqlite3.connect(self.database_path)
        rechecked_statuses = dict(db.execute("""
            SELECT course_code, completion_status FROM student_course_records
            ORDER BY course_code
        """).fetchall())
        db.close()
        self.assertEqual(rechecked_statuses, statuses)
        admin_records_page = admin.get("/admin/student-records")
        self.assertIn("已通過", admin_records_page.get_data(as_text=True))

    def test_only_system_admin_can_open_account_management(self):
        anonymous = self.app.test_client().get("/admin/accounts")
        self.assertEqual(anonymous.status_code, 302)
        self.assertTrue(anonymous.headers["Location"].endswith("/login"))
        self.assertEqual(self.login_api("system_admin").get("/admin/accounts").status_code, 200)
        self.assertEqual(self.login_api("course_manager").get("/admin/accounts").status_code, 403)
        self.assertEqual(self.login_api("student").get("/admin/accounts").status_code, 403)
        manager_home = self.login_api("course_manager").get("/manager/")
        self.assertEqual(manager_home.status_code, 303)
        self.assertTrue(manager_home.headers["Location"].endswith("/manager/courses"))
        self.assertEqual(self.login_api("student").get("/manager/").status_code, 403)
        self.assertEqual(self.login_api("system_admin").get("/manager/").status_code, 403)

    def test_last_active_system_admin_cannot_be_demoted_or_disabled(self):
        client = self.login_api("system_admin")
        csrf = self.csrf_token(client)
        response = client.post(
            "/admin/accounts/" + str(self.user_ids["system_admin"]),
            data={"csrf_token": csrf, "role": "student", "is_active": "0"},
        )
        self.assertEqual(response.status_code, 303)
        db = sqlite3.connect(self.database_path)
        role, active = db.execute(
            "SELECT role, is_active FROM users WHERE id = ?",
            (self.user_ids["system_admin"],),
        ).fetchone()
        db.close()
        self.assertEqual((role, active), ("system_admin", 1))

    def test_role_change_invalidates_old_session(self):
        manager_client = self.login_api("course_manager")
        home = manager_client.get("/manager/")
        self.assertEqual(home.status_code, 303)
        self.assertTrue(home.headers["Location"].endswith("/manager/courses"))
        admin_client = self.login_api("system_admin")
        csrf = self.csrf_token(admin_client)
        response = admin_client.post(
            "/admin/accounts/" + str(self.user_ids["course_manager"]),
            data={"csrf_token": csrf, "role": "student", "is_active": "1"},
        )
        self.assertEqual(response.status_code, 303)
        expired = manager_client.get("/manager/")
        self.assertEqual(expired.status_code, 302)
        self.assertTrue(expired.headers["Location"].endswith("/login"))

    def test_deactivation_invalidates_session_and_blocks_new_login(self):
        manager_client = self.login_api("course_manager")
        home = manager_client.get("/manager/")
        self.assertEqual(home.status_code, 303)
        self.assertTrue(home.headers["Location"].endswith("/manager/courses"))
        admin_client = self.login_api("system_admin")
        csrf = self.csrf_token(admin_client)
        response = admin_client.post(
            "/admin/accounts/" + str(self.user_ids["course_manager"]),
            data={"csrf_token": csrf, "role": "course_manager", "is_active": "0"},
        )
        self.assertEqual(response.status_code, 303)
        self.assertEqual(manager_client.get("/manager/").status_code, 302)
        username, password = self.credentials["course_manager"]
        login = self.app.test_client().post(
            "/api/auth/login", json={"username": username, "password": password}
        )
        self.assertEqual(login.status_code, 401)

    def test_public_registration_cannot_choose_a_manager_role(self):
        username = "new_student_" + secrets.token_hex(3)
        password = temporary_password()
        response = self.app.test_client().post("/api/auth/register", json={
            "username": username,
            "name": "新測試學生",
            "email": username + "@example.invalid",
            "password": password,
            "confirm_password": password,
        })
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["data"]["role"], "student")

    def test_first_system_admin_is_created_only_by_controlled_cli(self):
        bootstrap_db = Path(self.tempdir.name) / "bootstrap.db"
        db = sqlite3.connect(bootstrap_db)
        db.execute("""
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                role TEXT NOT NULL DEFAULT 'student'
                    CHECK (role IN ('system_admin', 'course_manager', 'student')),
                password_hash TEXT NOT NULL,
                name TEXT NOT NULL,
                email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                last_login TIMESTAMP,
                session_version INTEGER NOT NULL DEFAULT 1
            )
        """)
        db.commit()
        db.close()

        original_path = db_module.DB_PATH
        db_module.DB_PATH = bootstrap_db
        username = "first_admin_test"
        password = temporary_password()
        runner = self.app.test_cli_runner()
        try:
            result = runner.invoke(
                args=["bootstrap-system-admin", username, "測試管理者"],
                input=password + "\n" + password + "\n",
            )
            self.assertEqual(result.exit_code, 0, result.output)
            self.assertNotIn(password, result.output)
            second = runner.invoke(
                args=["bootstrap-system-admin", "second_admin_test", "第二位管理者"],
                input=password + "\n" + password + "\n",
            )
            self.assertNotEqual(second.exit_code, 0)
            db = sqlite3.connect(bootstrap_db)
            rows = db.execute(
                "SELECT username, role, is_active FROM users"
            ).fetchall()
            db.close()
            self.assertEqual(rows, [(username, "system_admin", 1)])
        finally:
            db_module.DB_PATH = original_path


if __name__ == "__main__":
    unittest.main()
