import sqlite3

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from auth_utils import hash_password
from authz import current_user
from db import get_db
from routes.account_pages import form_token, valid_form_token
from routes.auth import validate_email, validate_name, validate_username


system_admin = Blueprint("system_admin", __name__, url_prefix="/admin")
ROLES = ("student", "course_manager", "system_admin")


@system_admin.before_request
def require_system_admin():
    user = current_user()
    if user is None:
        return redirect(url_for("account_pages.sign_in"))
    if user["role"] != "system_admin":
        abort(403)
    if request.method == "POST" and not valid_form_token():
        abort(400)


@system_admin.after_request
def prevent_admin_page_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@system_admin.get("/")
def home():
    return redirect(url_for("system_admin.accounts"))


@system_admin.get("/accounts")
def accounts():
    rows = get_db().execute("""
        SELECT id, username, name, email, role, is_active, created_at
        FROM users ORDER BY username COLLATE NOCASE, id
    """).fetchall()
    return render_template(
        "admin_accounts.html", accounts=rows, roles=ROLES, csrf_token=form_token()
    )


@system_admin.post("/accounts")
def create_account():
    data = request.form
    username, name = data.get("username", "").strip(), data.get("name", "").strip()
    email, role = data.get("email", "").strip().lower(), data.get("role", "")
    password = data.get("password", "")
    for validator, value in (
        (validate_username, username), (validate_name, name), (validate_email, email)
    ):
        valid, message = validator(value)
        if not valid:
            flash(message, "error")
            return redirect(url_for("system_admin.accounts"), code=303)
    if role not in ROLES:
        abort(400)
    try:
        password_hash = hash_password(password)
        db = get_db()
        with db:
            db.execute("""
                INSERT INTO users (username, role, password_hash, name, email)
                VALUES (?, ?, ?, ?, ?)
            """, (username, role, password_hash, name, email))
    except ValueError as error:
        flash(str(error), "error")
    except sqlite3.IntegrityError:
        flash("帳號或電子郵件已存在。", "error")
    else:
        flash("帳號已建立。", "status")
    return redirect(url_for("system_admin.accounts"), code=303)


@system_admin.post("/accounts/<int:user_id>")
def update_account(user_id):
    role = request.form.get("role", "")
    active_value = request.form.get("is_active", "")
    if role not in ROLES or active_value not in {"0", "1"}:
        abort(400)
    is_active = int(active_value)
    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        target = db.execute(
            "SELECT role, is_active FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        if target is None:
            db.rollback()
            abort(404)
        removing_active_admin = (
            target["role"] == "system_admin" and target["is_active"] == 1
            and (role != "system_admin" or is_active == 0)
        )
        if removing_active_admin:
            active_admins = db.execute("""
                SELECT COUNT(*) FROM users
                WHERE role = 'system_admin' AND is_active = 1
            """).fetchone()[0]
            if active_admins <= 1:
                db.rollback()
                flash("至少須保留一位啟用中的系統管理者。", "error")
                return redirect(url_for("system_admin.accounts"), code=303)
        changed = target["role"] != role or target["is_active"] != is_active
        db.execute("""
            UPDATE users
            SET role = ?, is_active = ?,
                updated_at = CASE WHEN ? THEN CURRENT_TIMESTAMP ELSE updated_at END,
                session_version = session_version + ?
            WHERE id = ?
        """, (role, is_active, int(changed), int(changed), user_id))
        db.commit()
    except Exception:
        db.rollback()
        raise
    flash("帳號設定已更新；角色或啟用狀態變更後，舊登入狀態已失效。", "status")
    return redirect(url_for("system_admin.accounts"), code=303)
