"""Email-based password recovery. Schema installation is an explicit CLI step."""
import hashlib
import hmac
import re
import secrets
import smtplib
import sqlite3
import ssl
import time
from email.message import EmailMessage
from urllib.parse import urlsplit

import click
from flask import (Blueprint, abort, current_app, flash, redirect, render_template,
                   request, session, url_for)
from flask.cli import with_appcontext

from auth_utils import hash_password, validate_password, verify_password
from db import get_db
from routes.account_pages import form_token, valid_form_token
from routes.auth import get_profile

password_reset = Blueprint("password_reset", __name__, url_prefix="/password")
TOKEN_SECONDS = 30 * 60
WINDOW_SECONDS = 15 * 60

SCHEMA = """
CREATE TABLE IF NOT EXISTS recovery_addresses (
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    email TEXT NOT NULL COLLATE NOCASE UNIQUE
);
CREATE TABLE IF NOT EXISTS recovery_tokens (
    token_hash TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    purpose TEXT NOT NULL CHECK(purpose IN ('reset', 'verify')),
    email TEXT NOT NULL,
    expires_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS recovery_tokens_user ON recovery_tokens(user_id, purpose);
CREATE TABLE IF NOT EXISTS recovery_attempts (
    key_hash TEXT NOT NULL, created_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS recovery_attempts_key ON recovery_attempts(key_hash, created_at);
"""


@click.command("init-password-reset")
@with_appcontext
def init_password_reset():
    """Add recovery tables to the configured database without changing users."""
    db = get_db()
    with db:
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + "\nCOMMIT;")
    click.echo("Password recovery tables are ready.")


@password_reset.before_request
def protect_forms():
    if request.method == "POST" and not valid_form_token():
        abort(400)


@password_reset.after_request
def private_response(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["Referrer-Policy"] = "no-referrer"
    return response


def form(title, fields=(), error=None, message=None, token=False, token_value=""):
    return render_template("password_reset.html", title=title, fields=fields,
                           error=error, message=message, token=token, token_value=token_value,
                           csrf_token=form_token())


def email_address(value):
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        return None
    if value.endswith((".invalid", ".localhost", ".test")):
        return None
    return value


def token_hash(token):
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def limit_attempt(db, keys, limit=5):
    now = int(time.time())
    secret = current_app.secret_key
    hashes = [hmac.new(secret.encode(), key.encode(), hashlib.sha256).hexdigest() for key in keys]
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("DELETE FROM recovery_attempts WHERE created_at <= ?", (now - WINDOW_SECONDS,))
        for key in hashes:
            count = db.execute("SELECT COUNT(*) FROM recovery_attempts WHERE key_hash = ?", (key,)).fetchone()[0]
            if count >= limit:
                db.commit()
                return True
        db.executemany("INSERT INTO recovery_attempts VALUES (?, ?)", [(key, now) for key in hashes])
        db.commit()
        return False
    except sqlite3.Error:
        db.rollback()
        raise


def mail_settings():
    origin = current_app.config.get("RECOVERY_BASE_URL", "").rstrip("/")
    parsed = urlsplit(origin)
    local = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
    if (not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment
            or parsed.path or not (parsed.scheme == "https" or local)):
        return None
    if current_app.testing and current_app.config.get("RECOVERY_TEST_SENDER"):
        return origin, None
    host = current_app.config.get("RECOVERY_SMTP_HOST")
    sender = current_app.config.get("RECOVERY_FROM")
    if not host or not sender or current_app.config.get("RECOVERY_SMTP_MODE", "starttls") not in {"starttls", "ssl"}:
        return None
    return origin, sender


def send_link(db, user_id, email, purpose):
    settings = mail_settings()
    if not settings:
        return False
    origin, sender = settings
    token = secrets.token_urlsafe(32)
    endpoint = "reset" if purpose == "reset" else "verify"
    link = origin + url_for("password_reset." + endpoint) + "#" + token
    now = int(time.time())
    with db:
        db.execute("DELETE FROM recovery_tokens WHERE expires_at <= ?", (now,))
        db.execute("DELETE FROM recovery_tokens WHERE user_id = ? AND purpose = ?", (user_id, purpose))
        db.execute("INSERT INTO recovery_tokens VALUES (?, ?, ?, ?, ?)",
                   (token_hash(token), user_id, purpose, email, now + TOKEN_SECONDS))
    try:
        if current_app.testing and current_app.config.get("RECOVERY_TEST_SENDER"):
            current_app.config["RECOVERY_TEST_SENDER"](email, link)
        else:
            message = EmailMessage()
            message["From"] = sender
            message["To"] = email
            message["Subject"] = "北護課程查詢系統" + ("密碼重設" if purpose == "reset" else "信箱驗證")
            message.set_content("請在 30 分鐘內開啟以下連結。若非本人操作，請忽略此信。\n" + link)
            config = current_app.config
            context = ssl.create_default_context()
            if config.get("RECOVERY_SMTP_MODE", "starttls") == "ssl":
                client = smtplib.SMTP_SSL(config["RECOVERY_SMTP_HOST"], config.get("RECOVERY_SMTP_PORT", 465),
                                          timeout=10, context=context)
            else:
                client = smtplib.SMTP(config["RECOVERY_SMTP_HOST"], config.get("RECOVERY_SMTP_PORT", 587), timeout=10)
            with client:
                if config.get("RECOVERY_SMTP_MODE", "starttls") == "starttls":
                    client.starttls(context=context)
                if config.get("RECOVERY_SMTP_USER"):
                    client.login(config["RECOVERY_SMTP_USER"], config["RECOVERY_SMTP_PASSWORD"])
                client.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError, KeyError):
        with db:
            db.execute("DELETE FROM recovery_tokens WHERE token_hash = ?", (token_hash(token),))
        return False
    return True


@password_reset.route("/forgot", methods=["GET", "POST"])
def forgot():
    fields = [("email", "已驗證的電子信箱", "email", "email")]
    if request.method == "GET":
        return form("忘記密碼", fields)
    email = email_address(request.form.get("email", ""))
    try:
        db = get_db()
        if email and mail_settings() and not limit_attempt(db, ["email:" + email, "ip:" + (request.remote_addr or "")]):
            row = db.execute("""SELECT a.user_id FROM recovery_addresses a JOIN users u ON u.id=a.user_id
                                WHERE a.email=? AND u.is_active=1""", (email,)).fetchone()
            if row:
                send_link(db, row["user_id"], email, "reset")
    except (sqlite3.Error, OSError):
        pass
    return form("忘記密碼", message="若此信箱已完成驗證且帳號啟用，您將收到重設信件。請檢查垃圾郵件。")


def submitted_token():
    token = request.form.get("token", "")
    return token_hash(token) if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) else None


@password_reset.route("/reset", methods=["GET", "POST"])
def reset():
    fields = [("password", "新密碼", "password", "new-password"),
              ("confirm", "再次輸入新密碼", "password", "new-password")]
    if request.method == "GET":
        return form("重設密碼", fields, token=True)
    digest = submitted_token()
    password = request.form.get("password", "")
    valid, error = validate_password(password)
    if valid and len(password) < 8:
        valid, error = False, "新密碼至少需要 8 個字元。"
    if not valid or password != request.form.get("confirm"):
        return form("重設密碼", fields, error=error if not valid else "兩次密碼不一致。",
                    token=True, token_value=request.form.get("token", "") if digest else ""), 400
    try:
        db = get_db()
        new_hash = hash_password(password)
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT t.user_id FROM recovery_tokens t JOIN users u ON u.id=t.user_id
                            WHERE token_hash=? AND purpose='reset' AND expires_at>? AND u.is_active=1""",
                         (digest, int(time.time()))).fetchone()
        if not row:
            db.rollback()
            return form("重設密碼", error="連結已失效，請重新申請。"), 400
        db.execute("""UPDATE users SET password_hash=?, session_version=session_version+1,
                      updated_at=CURRENT_TIMESTAMP WHERE id=?""", (new_hash, row["user_id"]))
        db.execute("DELETE FROM recovery_tokens WHERE user_id=?", (row["user_id"],))
        db.commit()
    except (sqlite3.Error, OSError, ValueError):
        if "db" in locals():
            db.rollback()
        return form("重設密碼", error="暫時無法重設，請稍後重新申請。"), 503
    session.clear()
    flash("密碼已重設，請重新登入。")
    return redirect(url_for("portal.search"), code=303)


@password_reset.route("/connect", methods=["GET", "POST"])
def connect():
    result, status = get_profile()
    if status != 200:
        return redirect(url_for("account_pages.sign_in"), code=303)
    fields = [("email", "電子信箱", "email", "email"),
              ("password", "目前密碼", "password", "current-password")]
    if request.method == "GET":
        return form("驗證重設信箱", fields)
    email = email_address(request.form.get("email", ""))
    if not email:
        return form("驗證重設信箱", fields, error="請輸入可收信的電子信箱。"), 400
    try:
        db = get_db()
        user_id = result.get_json()["data"]["id"]
        if limit_attempt(db, ["connect:" + str(user_id)]):
            return form("驗證重設信箱", fields, error="嘗試次數過多，請稍後再試。"), 429
        user = db.execute("SELECT password_hash FROM users WHERE id=? AND is_active=1", (user_id,)).fetchone()
        if not user or not verify_password(user["password_hash"], request.form.get("password", "")):
            return form("驗證重設信箱", fields, error="目前密碼錯誤。"), 400
        owner = db.execute("SELECT user_id FROM recovery_addresses WHERE email=?", (email,)).fetchone()
        if owner and owner["user_id"] != user_id:
            return form("驗證重設信箱", fields, error="此信箱無法使用。"), 400
        if not send_link(db, user_id, email, "verify"):
            return form("驗證重設信箱", fields, error="郵件服務尚未設定或暫時無法寄送。"), 503
    except (sqlite3.Error, OSError):
        return form("驗證重設信箱", fields, error="暫時無法處理，請稍後再試。"), 503
    return form("驗證重設信箱", message="請登入同一帳號後開啟信件連結完成驗證。")


@password_reset.route("/verify", methods=["GET", "POST"])
def verify():
    result, status = get_profile()
    if status != 200:
        return form("驗證信箱", error="請先登入申請驗證的帳號，再重新開啟信件連結。"), 401
    if request.method == "GET":
        return form("驗證信箱", token=True)
    digest = submitted_token()
    user_id = result.get_json()["data"]["id"]
    try:
        db = get_db()
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""SELECT email FROM recovery_tokens WHERE token_hash=? AND user_id=?
                            AND purpose='verify' AND expires_at>?""",
                         (digest, user_id, int(time.time()))).fetchone()
        if not row:
            db.rollback()
            return form("驗證信箱", error="連結已失效或不屬於此帳號。"), 400
        db.execute("""INSERT INTO recovery_addresses(user_id,email) VALUES (?,?)
                      ON CONFLICT(user_id) DO UPDATE SET email=excluded.email""", (user_id, row["email"]))
        db.execute("DELETE FROM recovery_tokens WHERE user_id=?", (user_id,))
        db.commit()
    except sqlite3.Error:
        db.rollback()
        return form("驗證信箱", error="無法完成驗證，請重新申請。"), 400
    return form("驗證信箱", message="重設信箱已驗證。")
