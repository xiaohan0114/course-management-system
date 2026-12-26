import csv
import io
import sqlite3
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from authz import current_user
from db import get_db
from routes.account_pages import form_token, valid_form_token


admin_records = Blueprint("admin_records", __name__, url_prefix="/admin/student-records")
MAX_UPLOAD_BYTES = 1024 * 1024
MAX_RECORD_ROWS = 1000
EXPECTED_COLUMNS = (
    "學年", "學期", "課程類別", "課別註記", "課程代碼", "課程名稱",
    "開課班級", "學分", "成績",
)


@admin_records.before_request
def require_system_admin():
    user = current_user()
    if user is None:
        return redirect(url_for("account_pages.sign_in"))
    if user["role"] != "system_admin":
        abort(403)
    if request.method == "POST" and not valid_form_token():
        abort(400)


@admin_records.after_request
def prevent_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def records_tables_ready(db):
    names = {row[0] for row in db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table'"
    )}
    return {"student_course_records", "student_record_imports"} <= names


def parse_grade(raw):
    try:
        value = Decimal(raw.strip())
    except (InvalidOperation, AttributeError):
        return None, "pending"
    if not value.is_finite():
        return None, "pending"
    number = float(value)
    return number, "completed" if number >= 60 else "not_completed"


def parse_csv(upload):
    raw = upload.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValueError("CSV 檔案不可超過 1 MB。")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise ValueError("CSV 必須使用 UTF-8 編碼。") from error
    reader = csv.DictReader(io.StringIO(text, newline=""))
    if tuple(reader.fieldnames or ()) != EXPECTED_COLUMNS:
        raise ValueError("CSV 欄位格式不符，請使用提供的修課紀錄 CSV。")
    rows = list(reader)
    if not rows or len(rows) > MAX_RECORD_ROWS:
        raise ValueError("CSV 必須包含 1 至 1000 筆修課紀錄。")
    if any(None in row or any(value is None for value in row.values()) for row in rows):
        raise ValueError("CSV 有欄位數量不一致的資料列。")
    return rows


@admin_records.get("")
def index():
    db = get_db()
    students = db.execute(
        "SELECT id, username, name FROM users WHERE role = 'student' ORDER BY username"
    ).fetchall()
    if not records_tables_ready(db):
        return render_template(
            "admin_records.html", students=students, batches=[], records=[],
            csrf_token=form_token(), migration_needed=True,
        )
    batches = db.execute("""
        SELECT i.id, i.source_filename, i.row_count, i.created_at,
               u.username, u.name
        FROM student_record_imports AS i
        JOIN users AS u ON u.id = i.student_id
        ORDER BY i.id DESC
    """).fetchall()
    records = db.execute("""
        SELECT r.*, u.username, u.name
        FROM student_course_records AS r
        JOIN users AS u ON u.id = r.student_id
        ORDER BY r.id DESC LIMIT 500
    """).fetchall()
    return render_template(
        "admin_records.html", students=students, batches=batches, records=records,
        csrf_token=form_token(), migration_needed=False,
    )


@admin_records.post("/import")
def import_csv():
    db = get_db()
    if not records_tables_ready(db):
        abort(503, description="請先在本機／測試資料庫執行管理功能遷移。")
    student_id = request.form.get("student_id", type=int)
    student = db.execute(
        "SELECT id FROM users WHERE id = ? AND role = 'student'", (student_id,)
    ).fetchone()
    upload = request.files.get("file")
    if student is None or upload is None or not upload.filename.lower().endswith(".csv"):
        flash("請選擇學生帳號及 CSV 檔案。", "error")
        return redirect(url_for("admin_records.index"), code=303)
    try:
        rows = parse_csv(upload.stream)
    except (ValueError, csv.Error) as error:
        flash(str(error), "error")
        return redirect(url_for("admin_records.index"), code=303)

    try:
        db.execute("BEGIN IMMEDIATE")
        batch = db.execute("""
            INSERT INTO student_record_imports
                (student_id, imported_by, source_filename, row_count)
            VALUES (?, ?, ?, ?)
        """, (student_id, current_user()["id"], upload.filename[:255], len(rows)))
        import_id = batch.lastrowid
        for source_row, row in enumerate(rows, 2):
            course_code = row["課程代碼"].strip()
            if not course_code or not row["課程名稱"].strip():
                raise ValueError(f"第 {source_row} 列缺少課程代碼或課程名稱。")
            matches = db.execute(
                "SELECT id FROM courses WHERE course_code = ?", (course_code,)
            ).fetchall()
            mapping_status = "matched" if len(matches) == 1 else (
                "unmatched" if not matches else "ambiguous"
            )
            course_id = matches[0]["id"] if len(matches) == 1 else None
            grade_numeric, completion_status = parse_grade(row["成績"])
            if mapping_status != "matched":
                completion_status = "pending"
            db.execute("""
                INSERT INTO student_course_records (
                    import_id, student_id, academic_year, semester, course_category,
                    course_note, course_code, course_name, class_name, credits_text,
                    grade_text, grade_numeric, course_id, mapping_status,
                    completion_status, source_row
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                import_id, student_id, row["學年"].strip(), row["學期"].strip(),
                row["課程類別"].strip(), row["課別註記"].strip(), course_code,
                row["課程名稱"].strip(), row["開課班級"].strip(), row["學分"].strip(),
                row["成績"].strip(), grade_numeric, course_id, mapping_status,
                completion_status, source_row,
            ))
        db.commit()
    except ValueError as error:
        db.rollback()
        flash(str(error), "error")
        return redirect(url_for("admin_records.index"), code=303)
    except sqlite3.Error:
        db.rollback()
        raise
    flash(f"已匯入 {len(rows)} 筆修課紀錄；無法精確對應的課程保留為待確認。", "status")
    return redirect(url_for("admin_records.index"), code=303)


@admin_records.post("/<int:batch_id>/delete")
def delete_import(batch_id):
    db = get_db()
    if not records_tables_ready(db):
        abort(503)
    cursor = db.execute("DELETE FROM student_record_imports WHERE id = ?", (batch_id,))
    if cursor.rowcount == 0:
        abort(404)
    return redirect(url_for("admin_records.index"), code=303)


@admin_records.post("/recheck")
def recheck_mappings():
    db = get_db()
    if not records_tables_ready(db):
        abort(503)
    rows = db.execute(
        "SELECT id, course_code, grade_numeric FROM student_course_records"
    ).fetchall()
    db.execute("BEGIN IMMEDIATE")
    for record in rows:
        matches = db.execute(
            "SELECT id FROM courses WHERE course_code = ?", (record["course_code"],)
        ).fetchall()
        mapping_status = "matched" if len(matches) == 1 else (
            "unmatched" if not matches else "ambiguous"
        )
        completion_status = "pending"
        course_id = None
        if len(matches) == 1:
            course_id = matches[0]["id"]
            grade = record["grade_numeric"]
            completion_status = "pending" if grade is None else (
                "completed" if grade >= 60 else "not_completed"
            )
        db.execute("""
            UPDATE student_course_records
            SET course_id = ?, mapping_status = ?, completion_status = ?
            WHERE id = ?
        """, (course_id, mapping_status, completion_status, record["id"]))
    db.commit()
    flash(f"已依目前課程資料重新精確比對 {len(rows)} 筆修課紀錄。", "status")
    return redirect(url_for("admin_records.index"), code=303)
