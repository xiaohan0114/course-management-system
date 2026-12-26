import csv
import io
import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from authz import current_user
from db import get_db
from routes.account_pages import form_token, valid_form_token


course_management = Blueprint("course_management", __name__, url_prefix="/manager")
COURSE_FIELDS = (
    "course_code", "teacher_name", "course_name", "credits", "class_weeks",
    "course_type", "classroom", "class_day", "class_period", "timetable_name",
)
COURSE_HEADERS = (
    "course_code", "teacher_name", "course_name", "credits", "class_weeks",
    "course_type", "classroom", "class_day", "class_period", "timetable_name",
)


@course_management.before_request
def require_course_manager():
    user = current_user()
    if user is None:
        return redirect(url_for("account_pages.sign_in"))
    if user["role"] != "course_manager":
        abort(403)
    if request.method == "POST" and not valid_form_token():
        abort(400)


def validate_course(data):
    values = {field: str(data.get(field) or "").strip() for field in COURSE_FIELDS}
    if not values["course_code"] or not values["course_name"] or not values["class_weeks"]:
        raise ValueError("課程代碼、課程名稱及上課週次為必填欄位。")
    if len(values["course_code"]) > 20 or len(values["course_name"]) > 100:
        raise ValueError("課程代碼或課程名稱超過允許長度。")
    try:
        credits = int(values["credits"])
    except ValueError as error:
        raise ValueError("學分必須是非負整數。") from error
    if not 0 <= credits <= 30:
        raise ValueError("學分必須介於 0 至 30。")
    if values["class_day"] and values["class_day"] not in tuple("1234567"):
        raise ValueError("星期必須介於 1 至 7。")
    if values["class_period"]:
        periods = values["class_period"].split(",")
        if any(not p.strip().isdigit() or not 1 <= int(p.strip()) <= 14 for p in periods):
            raise ValueError("節次須為 1 至 14，可用逗號分隔。")
        values["class_period"] = ",".join(p.strip() for p in periods)
    values["credits"] = credits
    return values


def insert_course(db, values):
    placeholders = ", ".join("?" for _ in COURSE_FIELDS)
    columns = ", ".join(COURSE_FIELDS)
    return db.execute(
        f"INSERT INTO courses ({columns}) VALUES ({placeholders})",
        tuple(values[field] for field in COURSE_FIELDS),
    )


@course_management.get("/courses")
def courses():
    db = get_db()
    rows = db.execute("SELECT * FROM courses ORDER BY course_code, id LIMIT 500").fetchall()
    rules = db.execute("""
        SELECT r.id, r.course_id, r.rule_text, r.is_active, c.course_code, c.course_name
        FROM course_rules r JOIN courses c ON c.id = r.course_id
        ORDER BY c.course_code, r.id DESC
    """).fetchall() if db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='course_rules'"
    ).fetchone() else []
    return render_template(
        "manager_courses.html", courses=rows, rules=rules, csrf_token=form_token(),
        migration_needed=not bool(db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='course_rules'"
        ).fetchone()),
    )


@course_management.post("/courses")
def create_course():
    try:
        values = validate_course(request.form)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("course_management.courses"), code=303)
    db = get_db()
    insert_course(db, values)
    db.commit()
    flash("課程已新增。", "status")
    return redirect(url_for("course_management.courses"), code=303)


@course_management.post("/courses/<int:course_id>")
def update_course(course_id):
    try:
        values = validate_course(request.form)
    except ValueError as error:
        flash(str(error), "error")
        return redirect(url_for("course_management.courses"), code=303)
    db = get_db()
    old = db.execute("SELECT course_code FROM courses WHERE id = ?", (course_id,)).fetchone()
    if old is None:
        abort(404)
    if values["course_code"] != old["course_code"]:
        flash("既有課程代碼不可直接修改；請新增一筆新課程，以保留歷史課程對應。", "error")
        return redirect(url_for("course_management.courses"), code=303)
    assignments = ", ".join(f"{field} = ?" for field in COURSE_FIELDS)
    cursor = db.execute(
        f"UPDATE courses SET {assignments} WHERE id = ?",
        tuple(values[field] for field in COURSE_FIELDS) + (course_id,),
    )
    if cursor.rowcount == 0:
        abort(404)
    db.commit()
    flash("課程資料已更新。", "status")
    return redirect(url_for("course_management.courses"), code=303)


@course_management.post("/courses/import")
def import_courses():
    upload = request.files.get("file")
    if upload is None or not upload.filename.lower().endswith(".csv"):
        flash("請選擇 CSV 檔案。", "error")
        return redirect(url_for("course_management.courses"), code=303)
    raw = upload.stream.read(5 * 1024 * 1024 + 1)
    if len(raw) > 5 * 1024 * 1024:
        flash("課程 CSV 不可超過 5 MB。", "error")
        return redirect(url_for("course_management.courses"), code=303)
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
        if tuple(reader.fieldnames or ()) != COURSE_HEADERS:
            raise ValueError("CSV 欄位須依畫面列出的英文欄位名稱與順序。")
        rows = list(reader)
        if not rows or len(rows) > 2000 or any(None in row for row in rows):
            raise ValueError("CSV 必須包含 1 至 2000 筆格式正確的資料。")
        parsed = [validate_course(row) for row in rows]
    except (UnicodeDecodeError, csv.Error, ValueError) as error:
        flash(f"匯入失敗：{error}", "error")
        return redirect(url_for("course_management.courses"), code=303)
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        for values in parsed:
            insert_course(db, values)
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise
    flash(f"已新增 {len(parsed)} 筆課程資料。既有課程未刪除或覆蓋。", "status")
    return redirect(url_for("course_management.courses"), code=303)


@course_management.post("/courses/<int:course_id>/rules")
def add_course_rule(course_id):
    text = request.form.get("rule_text", "").strip()
    if not 1 <= len(text) <= 500:
        flash("修課規則說明須為 1 至 500 個字元。", "error")
        return redirect(url_for("course_management.courses"), code=303)
    db = get_db()
    if not db.execute("SELECT 1 FROM courses WHERE id = ?", (course_id,)).fetchone():
        abort(404)
    db.execute("""
        INSERT INTO course_rules (course_id, rule_text, created_by)
        VALUES (?, ?, ?)
    """, (course_id, text, current_user()["id"]))
    db.commit()
    flash("修課規則說明已新增。", "status")
    return redirect(url_for("course_management.courses"), code=303)


@course_management.post("/rules/<int:rule_id>/toggle")
def toggle_course_rule(rule_id):
    cursor = get_db().execute("""
        UPDATE course_rules SET is_active = 1 - is_active, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (rule_id,))
    if cursor.rowcount == 0:
        abort(404)
    get_db().commit()
    return redirect(url_for("course_management.courses"), code=303)


@course_management.post("/rules/<int:rule_id>")
def update_course_rule(rule_id):
    text = request.form.get("rule_text", "").strip()
    if not 1 <= len(text) <= 500:
        flash("修課規則說明須為 1 至 500 個字元。", "error")
        return redirect(url_for("course_management.courses"), code=303)
    cursor = get_db().execute("""
        UPDATE course_rules SET rule_text = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
    """, (text, rule_id))
    if cursor.rowcount == 0:
        abort(404)
    get_db().commit()
    flash("修課規則說明已更新。", "status")
    return redirect(url_for("course_management.courses"), code=303)


@course_management.post("/rules/<int:rule_id>/delete")
def delete_course_rule(rule_id):
    cursor = get_db().execute("DELETE FROM course_rules WHERE id = ?", (rule_id,))
    if cursor.rowcount == 0:
        abort(404)
    get_db().commit()
    return redirect(url_for("course_management.courses"), code=303)
