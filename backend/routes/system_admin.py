"""UC-12 account access and UC-13 recommendation publishing."""
import sqlite3
import time
from contextlib import contextmanager

from flask import (Blueprint, abort, current_app, flash, g, redirect, render_template,
                   request, session, url_for)
from itsdangerous import BadData, URLSafeTimedSerializer

from auth_utils import verify_password
from db import get_db
from recovery_codes import REQUEST_SECONDS, ensure_recovery_table, issue_code
from recommendation_rules import CRITERIA, publish, published_rules
from routes.account_pages import form_token, valid_form_token
from routes.auth import get_profile

admin = Blueprint("admin", __name__, url_prefix="/admin")
ROLES = {"student": "學生", "course_manager": "課程管理者", "system_admin": "系統管理者"}


@admin.before_request
def authorize():
    result, status = get_profile()
    if status == 401:
        flash("請先登入系統管理者帳號。", "error")
        return redirect(url_for("portal.search"), code=303)
    if status != 200:
        abort(status)
    g.admin = result.get_json()["data"]
    if g.admin.get("role") != "system_admin":
        abort(403)
    if request.method == "POST" and not valid_form_token():
        abort(400)


@admin.after_request
def private_page(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@admin.errorhandler(403)
def forbidden(_):
    return "權限不足，僅限已啟用的系統管理者使用。", 403


@admin.errorhandler(400)
def expired(_):
    return "表單已失效，請重新開啟管理頁面。", 400


@contextmanager
def admin_transaction(db):
    # Serialize writes before checking both the actor and the last administrator.
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("""
            SELECT 1 FROM users WHERE id=? AND role='system_admin'
                AND is_active=1 AND session_version=?
        """, (g.admin["id"], session["session_version"])).fetchone():
            abort(403)
        yield


def screen(tab, **context):
    return render_template("system_admin.html", tab=tab, admin=g.admin,
                           csrf_token=form_token(), roles=ROLES, **context)


def target_user(db, user_id):
    user = db.execute("""
        SELECT id, username, role, is_active, session_version FROM users WHERE id=?
    """, (user_id,)).fetchone()
    if not user:
        raise ValueError("找不到目標帳號，請重新選取。")
    return user


def proposed(user):
    role = request.form.get("role")
    state = request.form.get("state")
    if role not in ROLES:
        raise ValueError("角色無效，請從清單選擇。")
    if state not in ("0", "1"):
        raise ValueError("帳號狀態無效。")
    if role == user["role"] and int(state) == user["is_active"]:
        raise ValueError("角色與狀態均未變更。")
    return dict(id=user["id"], username=user["username"], version=user["session_version"],
                old_role=user["role"], old_state=user["is_active"], role=role, state=int(state))


def apply_change(db, user, change):
    if user["role"] == "system_admin" and user["is_active"] and (
            change["role"] != "system_admin" or not change["state"]):
        if not db.execute("""
            SELECT 1 FROM users WHERE role='system_admin' AND is_active=1 AND id<>?
        """, (user["id"],)).fetchone():
            raise ValueError("至少須保留一位啟用的系統管理者，無法停用或降權最後一位。")
    db.execute("""
        UPDATE users SET role=?, is_active=?, updated_at=CURRENT_TIMESTAMP,
            session_version=session_version+1 WHERE id=?
    """, (change["role"], change["state"], user["id"]))


@admin.get("/")
def index():
    return redirect(url_for("admin.accounts"))


@admin.route("/accounts", methods=["GET", "POST"])
def accounts():
    db = get_db()
    filters = {key: request.args.get(key, "").strip()[:50] for key in ("q", "group", "status")}
    selected = request.args.get("selected", type=int)
    preview = None
    change = None
    error = None
    if request.method == "POST":
        selected = request.form.get("user_id", type=int)
        signer = URLSafeTimedSerializer(current_app.secret_key, salt="admin-account-change")
        try:
            if request.form.get("action") == "preview":
                user = target_user(db, selected)
                change = proposed(user)
                preview = signer.dumps([g.admin["id"], change])
            elif request.form.get("action") == "confirm":
                with admin_transaction(db):
                    user = target_user(db, selected)
                    change = proposed(user)
                    signed = signer.loads(request.form.get("confirmation", ""), max_age=600)
                    if signed != [g.admin["id"], change]:
                        raise ValueError("帳號設定已變更，請重新確認。")
                    apply_change(db, user, change)
                state = "啟用" if change["state"] else "停用"
                message = f"{user['username']} 已更新為{ROLES[change['role']]}，狀態為{state}。"
                if selected == g.admin["id"]:
                    session.clear()
                    flash(message + "請重新登入。", "status")
                    return redirect(url_for("portal.search"), code=303)
                flash(message, "status")
                return redirect(url_for("admin.accounts", selected=selected, **filters), code=303)
            else:
                raise ValueError("請先選擇異動內容。")
        except BadData:
            error = "確認已失效，請重新檢查帳號設定。"
        except ValueError as exc:
            error = str(exc)
        except sqlite3.Error:
            current_app.logger.exception("Account update failed")
            error = "帳號異動儲存失敗，請稍後重試。"

    ensure_recovery_table(db)
    users = db.execute("""
        SELECT id, username, role, is_active, EXISTS (
            SELECT 1 FROM password_resets r WHERE r.user_id=users.id
            AND r.session_version=users.session_version AND r.requested_at>?
        ) AS requested FROM users
        WHERE instr(lower(username),lower(?))>0 AND (?='' OR role=?)
          AND (?='' OR CAST(is_active AS TEXT)=?) ORDER BY username
    """, (int(time.time()) - REQUEST_SECONDS, filters["q"], filters["group"], filters["group"],
          filters["status"], filters["status"])).fetchall()
    target = next((row for row in users if row["id"] == selected), None)
    if "selected" in request.args and not target and not error:
        error = "清單中找不到此帳號，請重新查詢。"
    if selected is None and users and "selected" not in request.args and request.method == "GET":
        target = users[0]
    return screen("accounts", users=users, filters=filters, target=target,
                  error=error, preview=preview, change=change if preview else None)


@admin.post("/accounts/<int:user_id>/reset-code")
def reset_code(user_id):
    db = get_db()
    ensure_recovery_table(db)
    try:
        if request.form.get("verified") != "yes":
            raise ValueError("請先核對申請人的身分。")
        actor = db.execute("SELECT password_hash FROM users WHERE id=?", (g.admin["id"],)).fetchone()
        if not actor or not verify_password(actor["password_hash"], request.form.get("admin_password", "")):
            raise ValueError("系統管理者密碼錯誤，請重新輸入。")
        with admin_transaction(db):
            user = target_user(db, user_id)
            if not user["is_active"] or user["role"] == "system_admin":
                raise ValueError("僅可為啟用中的學生或課程管理者核發驗證碼。")
            code = issue_code(db, user_id, g.admin["id"])
    except (ValueError, sqlite3.Error) as exc:
        flash(str(exc) if isinstance(exc, ValueError) else "核發失敗，請稍後再試。", "error")
        return redirect(url_for("admin.accounts", selected=user_id), code=303)
    return screen("accounts", issued_code=code, recipient=user["username"])


@admin.route("/rules", methods=["GET", "POST"])
def rules():
    db = get_db()
    current = published_rules(db)
    values = current["weights"]
    error = None
    if request.method == "POST":
        values = {key: request.form.get(key, "") for key in CRITERIA}
        try:
            with admin_transaction(db):
                publish(db, g.admin["id"], request.form.get("version", type=int), values)
            flash("推薦權重已發布，學生下一次查詢即套用新設定。", "status")
            return redirect(url_for("admin.rules"), code=303)
        except ValueError as exc:
            error = str(exc)
        except sqlite3.Error:
            current_app.logger.exception("Recommendation publication failed")
            error = "儲存失敗，仍沿用原版本。請稍後重試。"
        current = published_rules(db)
    return screen("rules", current=current, values=values, criteria=CRITERIA, error=error)
