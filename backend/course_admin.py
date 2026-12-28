"""Course offering administration. Existing course IDs and student lists are preserved."""
import json
import re
import sqlite3

import click
from flask.cli import with_appcontext
from werkzeug.security import generate_password_hash

from auth_utils import PASSWORD_HASH_METHOD, PASSWORD_SALT_LENGTH, validate_password
from course_times import PERIOD_TIMES, scheduled_periods
from course_metadata import get_course_metadata
from db import get_db
from routes.auth import validate_username

CURRENT_TERM = "1151"
FIELDS = ("course_code", "course_name", "timetable_name", "credits", "class_day",
          "class_period", "teacher_name", "classroom", "class_weeks", "course_type")
IDENTITY = ("semester", "course_code", "timetable_name", "full_course_code", "class_group")
COLUMNS = {
    "full_course_code": "科目代碼(新碼全碼)", "class_group": "上課班組",
    "semester": "學期", "course_code": "科目代碼", "timetable_name": "班別",
    "course_name": "課程名稱", "credits": "學分", "class_day": "上課星期",
    "class_period": "上課節次", "teacher_name": "授課教師", "classroom": "教室",
    "class_weeks": "上課週次", "course_type": "課別",
}


def setup_manager(db, username, password, *, role="course_manager"):
    names = {"course_manager": "課程管理者", "system_admin": "系統管理者"}
    if role not in names:
        raise ValueError("無效的管理者角色。")
    valid, reason = validate_username(username)
    if not valid or username.isdecimal():
        raise ValueError(reason if not valid else "管理者帳號不可使用純數字學號。")
    valid, reason = validate_password(password)
    if not valid:
        raise ValueError(reason)
    digest = generate_password_hash(password, method=PASSWORD_HASH_METHOD, salt_length=PASSWORD_SALT_LENGTH)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM users WHERE username=?", (username,)).fetchone():
            raise ValueError("帳號已存在，未更改原帳號。")
        if "role" not in {row[1] for row in db.execute("PRAGMA table_info(users)")}:
            db.execute("""ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'student'
                          CHECK(role IN ('student', 'system_admin', 'course_manager'))""")
        db.execute("""CREATE TABLE IF NOT EXISTS course_settings (
            course_id INTEGER PRIMARY KEY REFERENCES courses(id) ON DELETE CASCADE,
            semester TEXT NOT NULL, published INTEGER NOT NULL DEFAULT 1 CHECK(published IN (0,1)),
            version INTEGER NOT NULL DEFAULT 1, rules TEXT NOT NULL DEFAULT '{}'
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS course_changes (
            id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id),
            action TEXT NOT NULL, summary TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )""")
        db.execute("""CREATE TABLE IF NOT EXISTS course_previews (
            token TEXT PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id),
            file_name TEXT NOT NULL, payload TEXT NOT NULL, revision INTEGER NOT NULL, expires INTEGER NOT NULL
        )""")
        db.execute("""INSERT INTO users(username, password_hash, name, email, role)
                      VALUES (?, ?, ?, ?, ?)""",
                   (username, digest, names[role], f"{username}@manager.invalid", role))


@click.command("create-system-admin")
@click.argument("username")
@click.password_option(prompt="系統管理者密碼", confirmation_prompt="請再次輸入密碼")
@with_appcontext
def create_system_admin(username, password):
    """建立獨立系統管理帳號，密碼由主機操作員輸入。"""
    try:
        setup_manager(get_db(), username.strip(), password, role="system_admin")
    except (ValueError, sqlite3.Error) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("系統管理者已建立。")


@click.command("create-course-manager")
@click.argument("username")
@click.password_option(prompt="管理者密碼")
@with_appcontext
def create_course_manager(username, password):
    """建立獨立的課程管理帳號。"""
    try:
        setup_manager(get_db(), username.strip(), password)
    except (ValueError, sqlite3.IntegrityError) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo("課程管理者已建立。")


def period_list(value, *, allow_repeated=False):
    parts = []
    for part in re.split(r"[,、，]", value.strip()):
        match = re.fullmatch(r"([0-9]{1,2})(?:\s*[-–~～－]\s*([0-9]{1,2}))?", part.strip())
        if not match:
            raise ValueError("請輸入節次，例如 2-4 或 2,3,4。")
        start, end = int(match[1]), int(match[2] or match[1])
        if start > end:
            raise ValueError("起始節次不可晚於結束節次。")
        if not 1 <= start <= end <= len(PERIOD_TIMES):
            raise ValueError(f"節次須介於 1 至 {len(PERIOD_TIMES)}。")
        parts.extend(range(start, end + 1))
    if not allow_repeated and len(parts) != len(set(parts)):
        raise ValueError("節次重複。")
    return ",".join(map(str, sorted(set(parts))))


def normalize_code(code):
    return code.zfill(4) if code.isdigit() else code


def clean_course(data, original=None, *, auto_code=False):
    row = {key: str(data[key] if data.get(key) is not None else "").strip() for key in COLUMNS}
    row["semester"] = row["semester"].replace("-", "")
    row["course_code"] = normalize_code(row["course_code"])
    errors = {}
    for key, value in row.items():
        if not value and key not in {"teacher_name", "classroom", "course_type", "full_course_code", "class_group"}:
            errors[key] = "此欄必填。"
        elif len(value) > 100 or any(ord(c) < 32 for c in value):
            errors[key] = "請輸入 100 字以內的單行內容。"
    if not auto_code and bool(row["full_course_code"]) != bool(row["class_group"]):
        errors["class_group" if row["full_course_code"] else "full_course_code"] = "請一併填寫科目全碼與上課班組。"
    if not re.fullmatch("[0-9]{3}[12]", row["semester"]):
        errors["semester"] = "請輸入學期代碼，例如 1151 或 115-1。"
    if not re.fullmatch("[A-Za-z0-9_-]{1,24}", row["course_code"]):
        errors["course_code"] = "限 1 至 24 個英數字、底線或連字號。"
    if not re.fullmatch(r"[0-9]{1,2}(?:\.0+)?", row["credits"]) or int(row["credits"].split(".")[0]) > 30:
        errors["credits"] = "學分須為 0 至 30 的整數。"
    else:
        row["credits"] = int(row["credits"].split(".")[0])
    if row["class_day"] not in "1234567" or len(row["class_day"]) != 1:
        errors["class_day"] = "請選擇星期一至星期日。"
    try:
        row["class_period"] = period_list(row["class_period"])
    except ValueError as exc:
        # Some legacy offerings repeat a period for different weeks.
        if not original or row["class_period"] != original["class_period"]:
            errors["class_period"] = str(exc)
    return row, errors


def write_offering(db, course, course_id=None):
    if course_id is None:
        placeholders = ",".join("?" for key in FIELDS)
        cursor = db.execute(f"INSERT INTO courses ({','.join(FIELDS)}) VALUES ({placeholders})",
                            [course[key] for key in FIELDS])
        course_id = cursor.lastrowid
    else:
        editable = [key for key in FIELDS if key not in IDENTITY]
        db.execute("UPDATE courses SET " + ", ".join(f"{key}=?" for key in editable) + " WHERE id=?",
                   [course[key] for key in editable] + [course_id])
    db.execute("""
        INSERT INTO course_settings(course_id, semester) VALUES (?, ?)
        ON CONFLICT(course_id) DO UPDATE SET version=version+1
    """, (course_id, course["semester"]))
    db.execute("""
        INSERT INTO course_identifiers(course_id, full_course_code, class_group) VALUES (?, ?, ?)
        ON CONFLICT(course_id) DO UPDATE SET full_course_code=excluded.full_course_code,
                                             class_group=excluded.class_group
    """, (course_id, course["full_course_code"], course["class_group"]))
    return course_id


def save_settings(db, course, **changes):
    db.execute("""
        INSERT INTO course_settings(course_id, semester, published, rules) VALUES (?, ?, ?, ?)
        ON CONFLICT(course_id) DO UPDATE SET published=excluded.published, rules=excluded.rules,
                                             version=version+1
    """, (course["id"], course["semester"], changes.get("published", course["published"]),
          json.dumps(changes["rules"], ensure_ascii=False) if "rules" in changes else course["rules"]))


def record_change(db, user_id, action, summary):
    db.execute("INSERT INTO course_changes(actor, action, summary) VALUES (?, ?, ?)",
               (user_id, action, summary))


def offering_info(row):
    """Resolve the school's identifiers for legacy records until their first save."""
    course = dict(row)
    if course.get("full_course_code") is None and course["semester"] == CURRENT_TERM:
        detail = get_course_metadata(course)
        if detail.get("full_course_code") and detail.get("class_group"):
            course.update(full_course_code=detail["full_course_code"], class_group=detail["class_group"])
    course["full_course_code"] = str(course.get("full_course_code") or "")
    course["class_group"] = str(course.get("class_group") or "")
    return course


def course_key(row, *, legacy=False):
    # A row can include multiple periods. Normalize the whole selection, not each period separately.
    full = not legacy and bool(row["full_course_code"] and row["class_group"])
    code = row["full_course_code"] if full else row["course_code"]
    group = row["class_group"] if full else row["timetable_name"]
    slots = tuple(sorted(scheduled_periods(row)))
    return (row["semester"], str(code).strip().upper(), str(group or "").strip().upper(),
            row["class_day"], slots)


class OfferingIndex:
    """Only a unique legacy match may be updated by an older CSV template."""

    def __init__(self, rows):
        self.exact = {}
        self.legacy = {}
        self.unidentified = {}
        self.full_codes = set()
        self.groups = {}
        for row in rows:
            offering = offering_info(row)
            self.full_codes.add(offering["full_course_code"].strip())
            self.groups[row["id"]] = offering["class_group"].strip().upper()
            self.exact.setdefault(course_key(offering), []).append(row["id"])
            fallback = course_key(offering, legacy=True)
            self.legacy.setdefault(fallback, []).append(row["id"])
            if not offering["full_course_code"]:
                self.unidentified.setdefault(fallback, []).append(row["id"])

    def next_full_code(self, semester):
        """Allocate under the same BEGIN IMMEDIATE lock as the offering insert."""
        for serial in range(1, 10**10):
            code = f"{semester}{serial:010d}"
            if code not in self.full_codes:
                self.full_codes.add(code)
                return code
        raise ValueError("本學期的科目全碼已用完。")

    def manual_matches(self, row):
        # Generated IDs differ even for duplicate submissions. Compare the original fields.
        matches = self.legacy.get(course_key(row, legacy=True), [])
        group = row["class_group"].upper()
        if not group:
            return matches
        return [cid for cid in matches if not self.groups[cid] or self.groups[cid] == group]

    def matches(self, row):
        if row["full_course_code"] and row["class_group"]:
            exact = self.exact.get(course_key(row))
            if exact:
                return exact
            # A local catalog may have been installed without the school's metadata file.
            return self.unidentified.get(course_key(row, legacy=True), [])
        return self.legacy.get(course_key(row, legacy=True), [])


def course_index(db, catalog=None):
    rows = catalog.values() if catalog is not None else db.execute("SELECT * FROM managed_courses")
    return OfferingIndex(rows)
