"""Local-only password workflow demonstration. No campus SSO or mail service."""
import hashlib
import ipaddress
import re
import secrets
import sqlite3
import time
from pathlib import Path
from urllib.parse import urlsplit

import click
from flask import (
    Blueprint, abort, current_app, flash, redirect, render_template, request,
    session, url_for,
)
from flask.cli import with_appcontext

from auth_utils import hash_password, validate_password, verify_password
from db import get_db
from routes.account_pages import form_token, valid_form_token
from routes.auth import get_profile

password_demo = Blueprint("password_demo", __name__, url_prefix="/password")
TOKEN_LIFETIME = 30 * 60
RATE_WINDOW = 15 * 60
RATE_LIMIT = 5


def demo_available():
    if not current_app.config.get("PASSWORD_DEMO_ENABLED"):
        return False
    try:
        remote = ipaddress.ip_address(request.remote_addr or "")
        host = urlsplit("//" + request.host).hostname
        return remote.is_loopback and host in {"localhost", "127.0.0.1", "::1"}
    except ValueError:
        return False


@password_demo.app_context_processor
def demo_context():
    return {"password_demo_available": demo_available()}


@password_demo.before_request
def protect_demo():
    if not demo_available():
        abort(404)
    if request.method == "POST" and not valid_form_token():
        abort(400)


@password_demo.after_request
def private_response(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def digest(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def password_error(password, confirmation):
    if password != confirmation:
        return "兩次輸入的新密碼不一致。"
    valid, message = validate_password(password)
    if not valid:
        return message
    if len(password) < 8:
        return "新密碼至少需要 8 個字元。"
    return None


def limited(db, keys):
    """Record attempts atomically, including requests for unknown accounts."""
    now = int(time.time())
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("DELETE FROM password_demo_attempts WHERE created_at < ?", (now - RATE_WINDOW,))
        for key in keys:
            count = db.execute(
                "SELECT COUNT(*) FROM password_demo_attempts WHERE key_hash = ?", (digest(key),)
            ).fetchone()[0]
            if count >= RATE_LIMIT:
                db.commit()
                return True
        db.executemany(
            "INSERT INTO password_demo_attempts (key_hash, created_at) VALUES (?, ?)",
            [(digest(key), now) for key in keys],
        )
        db.commit()
        return False
    except sqlite3.Error:
        db.rollback()
        raise


def page(title, fields=(), error=None, **context):
    return render_template(
        "password_demo.html", title=title, fields=fields, error=error,
        csrf_token=form_token(), **context,
    )


@password_demo.route("/forgot", methods=["GET", "POST"])
def forgot():
    if request.method == "GET":
        return page("忘記密碼", [("email", "註冊信箱", "email", "email")])
    email = request.form.get("email", "").strip().lower()
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        return page("忘記密碼", [("email", "註冊信箱", "email", "email")], "請輸入有效的信箱。"), 400
    db = get_db()
    try:
        blocked = limited(db, ["forgot-email:" + email, "forgot-ip:" + request.remote_addr])
        if not blocked:
            user = db.execute("""
                SELECT u.id FROM users u JOIN password_demo_accounts a ON a.user_id = u.id
                WHERE a.email = ? AND u.is_active = 1
            """, (email,)).fetchone()
            if user:
                token = secrets.token_urlsafe(32)
                now = int(time.time())
                with db:
                    db.execute("DELETE FROM password_demo_tokens WHERE expires_at <= ?", (now,))
                    db.execute("DELETE FROM password_demo_mail WHERE expires_at <= ?", (now,))
                    db.execute("DELETE FROM password_demo_tokens WHERE user_id = ?", (user["id"],))
                    db.execute("DELETE FROM password_demo_mail WHERE user_id = ?", (user["id"],))
                    db.execute(
                        "INSERT INTO password_demo_tokens VALUES (?, ?, ?)",
                        (digest(token), user["id"], now + TOKEN_LIFETIME),
                    )
                    db.execute(
                        "INSERT INTO password_demo_mail (user_id, email, token, expires_at) VALUES (?, ?, ?, ?)",
                        (user["id"], email, token, now + TOKEN_LIFETIME),
                    )
    except sqlite3.Error:
        db.rollback()
        return page("忘記密碼", error="暫時無法處理請求，請稍後再試。"), 503
    return page("忘記密碼", message="若信箱符合展示帳號，重設連結將出現在本機測試信箱。")


@password_demo.route("/reset", methods=["GET", "POST"])
def reset():
    fields = [
        ("new_password", "新密碼", "password", "new-password"),
        ("confirm_password", "再次確認新密碼", "password", "new-password"),
    ]
    if request.method == "GET":
        return page("重設密碼", fields, reset_form=True)
    token = request.form.get("token", "")
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        return page("重設密碼", error="連結已失效，請重新申請。", retry=True), 400
    error = password_error(request.form.get("new_password", ""), request.form.get("confirm_password", ""))
    db = get_db()
    if error:
        return page("重設密碼", fields, error, reset_form=True, token=token), 400
    try:
        new_hash = hash_password(request.form["new_password"])
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""
            SELECT t.user_id FROM password_demo_tokens t JOIN users u ON u.id = t.user_id
            WHERE t.token_hash = ? AND t.expires_at > ? AND u.is_active = 1
        """, (digest(token), int(time.time()))).fetchone()
        if not row:
            db.rollback()
            return page("重設密碼", error="連結已逾期或已使用，請重新申請。", retry=True), 400
        db.execute("""
            UPDATE users SET password_hash = ?, session_version = session_version + 1,
                updated_at = CURRENT_TIMESTAMP WHERE id = ?
        """, (new_hash, row["user_id"]))
        db.execute("DELETE FROM password_demo_tokens WHERE user_id = ?", (row["user_id"],))
        db.execute("DELETE FROM password_demo_mail WHERE user_id = ?", (row["user_id"],))
        db.commit()
    except (sqlite3.Error, ValueError):
        db.rollback()
        return page("重設密碼", error="重設失敗，請稍後重新申請。", retry=True), 503
    session.clear()
    flash("密碼已重設，請使用新密碼登入。", "status")
    return redirect(url_for("portal.search"), code=303)


@password_demo.route("/change", methods=["GET", "POST"])
def change():
    result, status = get_profile()
    if status != 200 or not re.fullmatch(r"[0-9]{1,50}", result.get_json()["data"]["username"]):
        return redirect(url_for("portal.search"), code=303)
    fields = [
        ("old_password", "舊密碼", "password", "current-password"),
        ("new_password", "新密碼", "password", "new-password"),
        ("confirm_password", "再次確認新密碼", "password", "new-password"),
    ]
    if request.method == "GET":
        return page("變更密碼", fields)
    old = request.form.get("old_password", "")
    new = request.form.get("new_password", "")
    error = password_error(new, request.form.get("confirm_password", ""))
    if error:
        return page("變更密碼", fields, error), 400
    if old == new:
        return page("變更密碼", fields, "新密碼不得與舊密碼相同。"), 400
    db = get_db()
    try:
        if limited(db, ["change-user:" + str(session["user_id"])]):
            return page("變更密碼", fields, "嘗試次數過多，請稍後再試。"), 429
        user = db.execute(
            "SELECT password_hash, session_version FROM users WHERE id = ?", (session["user_id"],)
        ).fetchone()
        if not user or not verify_password(user["password_hash"], old):
            return page("變更密碼", fields, "舊密碼錯誤。"), 400
        with db:
            updated = db.execute("""
                UPDATE users SET password_hash = ?, session_version = session_version + 1,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND password_hash = ? AND session_version = ? AND is_active = 1
            """, (hash_password(new), session["user_id"], user["password_hash"], user["session_version"]))
            if updated.rowcount != 1:
                return page("變更密碼", error="帳號狀態已變更，請重新登入。", retry=True), 409
            db.execute("DELETE FROM password_demo_tokens WHERE user_id = ?", (session["user_id"],))
            db.execute("DELETE FROM password_demo_mail WHERE user_id = ?", (session["user_id"],))
    except (sqlite3.Error, ValueError):
        db.rollback()
        return page("變更密碼", fields, "變更失敗，請稍後再試。"), 503
    session.clear()
    flash("密碼已變更，請使用新密碼登入。", "status")
    return redirect(url_for("portal.search"), code=303)


@password_demo.get("/demo-mailbox")
def mailbox():
    db = get_db()
    rows = db.execute("""
        SELECT email, token, expires_at FROM password_demo_mail
        WHERE expires_at > ? ORDER BY id DESC
    """, (int(time.time()),)).fetchall()
    return page("本機測試信箱", mail=rows)


@click.command("password-demo-init")
@with_appcontext
def password_demo_init():
    """Create a new isolated database containing one synthetic test student."""
    if not current_app.config.get("PASSWORD_DEMO_ENABLED"):
        raise click.ClickException("請先設定本機展示模式與獨立資料庫路徑。")
    path = Path(current_app.config["DB_PATH"])
    if path.exists():
        raise click.ClickException("資料庫已存在，為保護資料已停止。請指定新的路徑。")
    username = click.prompt("測試學號", default="999999999")
    email = click.prompt("測試信箱", default="student@example.invalid").strip().lower()
    password = click.prompt("測試密碼", hide_input=True, confirmation_prompt=True)
    if not re.fullmatch(r"[0-9]{1,50}", username):
        raise click.ClickException("學號必須為數字。")
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise click.ClickException("信箱格式錯誤。")
    error = password_error(password, password)
    if error:
        raise click.ClickException(error)
    password_hash = hash_password(password)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb"):
            pass
    except FileExistsError:
        raise click.ClickException("資料庫已存在，已停止。") from None
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            CREATE TABLE password_demo_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO password_demo_meta VALUES ('purpose', 'local-password-demo');
            CREATE TABLE users (
                id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL COLLATE NOCASE UNIQUE,
                password_hash TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL COLLATE NOCASE UNIQUE,
                is_active INTEGER NOT NULL DEFAULT 1, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP, last_login TIMESTAMP,
                session_version INTEGER NOT NULL DEFAULT 1 CHECK (session_version >= 1)
            );
            CREATE TABLE courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT, course_code TEXT NOT NULL, teacher_name TEXT,
                course_name TEXT NOT NULL, credits INTEGER NOT NULL, class_weeks TEXT NOT NULL,
                course_type TEXT, classroom TEXT, class_day TEXT, class_period TEXT,
                timetable_name TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE password_demo_accounts (
                user_id INTEGER PRIMARY KEY REFERENCES users(id), email TEXT NOT NULL COLLATE NOCASE UNIQUE
            );
            CREATE TABLE password_demo_tokens (
                token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(id), expires_at INTEGER NOT NULL
            );
            CREATE TABLE password_demo_mail (
                id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL REFERENCES users(id),
                email TEXT NOT NULL, token TEXT NOT NULL, expires_at INTEGER NOT NULL
            );
            CREATE TABLE password_demo_attempts (key_hash TEXT NOT NULL, created_at INTEGER NOT NULL);
            CREATE INDEX password_demo_attempts_key ON password_demo_attempts(key_hash, created_at);
        """)
        with db:
            user = db.execute(
                "INSERT INTO users (username, password_hash, name, email) VALUES (?, ?, ?, ?)",
                (username, password_hash, "展示學生", email),
            )
            db.execute("INSERT INTO password_demo_accounts VALUES (?, ?)", (user.lastrowid, email))
            db.execute("""
                INSERT INTO courses (course_code, teacher_name, course_name, credits, class_weeks,
                    course_type, classroom, class_day, class_period, timetable_name)
                VALUES ('DEMO001', '展示教師', '展示課程', 2, '全18週', '專業選修', '展示教室', '1', '1,2', '資四一A')
            """)
    finally:
        db.close()
    click.echo("本機展示資料庫與測試帳號已建立。")
