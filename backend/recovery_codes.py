"""One-time recovery codes issued after independent identity verification."""
import hashlib
import re
import secrets
import time

import click
from flask.cli import with_appcontext

from auth_utils import hash_password, validate_password, verify_password
from db import get_db

VALID_SECONDS = 15 * 60
MAX_ATTEMPTS = 5
REQUEST_SECONDS = 24 * 60 * 60
INVALID_CODE = "帳號或驗證碼有誤，或驗證碼已失效。請確認後再試，或重新申請。"


def ensure_recovery_table(db):
    db.execute("""
        CREATE TABLE IF NOT EXISTS password_resets (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            session_version INTEGER NOT NULL,
            requested_at INTEGER NOT NULL,
            issued_by INTEGER REFERENCES users(id),
            digest BLOB,
            expires_at INTEGER,
            attempts INTEGER NOT NULL DEFAULT 0
        )
    """)


def request_reset(db, username):
    ensure_recovery_table(db)
    now = int(time.time())
    # One pending request per account. Public requests cannot replace a live code.
    with db:
        db.execute("""
            INSERT INTO password_resets(user_id, session_version, requested_at)
            SELECT id, session_version, ? FROM users
            WHERE username=? COLLATE NOCASE AND is_active=1
            ON CONFLICT(user_id) DO UPDATE SET session_version=excluded.session_version,
                requested_at=excluded.requested_at, issued_by=NULL, digest=NULL,
                expires_at=NULL, attempts=0
            WHERE password_resets.session_version<>excluded.session_version OR
                  (password_resets.requested_at<=? AND
                   (password_resets.digest IS NULL OR password_resets.expires_at<=?))
        """, (now, username, now - 60, now))


def code_digest(code):
    return hashlib.sha256(code.encode("utf-8")).digest()


def issue_code(db, user_id, actor=None):
    """Caller holds a write transaction and has verified the operator."""
    now = int(time.time())
    code = secrets.token_hex(8).upper()
    result = db.execute("""
        UPDATE password_resets SET issued_by=?, digest=?, expires_at=?, attempts=0
        WHERE user_id=? AND requested_at>? AND EXISTS (
            SELECT 1 FROM users WHERE id=password_resets.user_id AND is_active=1
            AND session_version=password_resets.session_version
        )
    """, (actor, code_digest(code), now + VALID_SECONDS, user_id, now - REQUEST_SECONDS))
    if not result.rowcount:
        raise ValueError("找不到有效的重設申請，請使用者重新申請。")
    return "-".join(code[i:i+4] for i in range(0, len(code), 4))


def reset_password(db, username, code, password, confirmation):
    if len(code) > 24 or len(username) > 50:
        return INVALID_CODE
    code = code.strip().replace("-", "").replace(" ", "").upper()
    if not re.fullmatch(r"[A-F0-9]{16}", code):
        return INVALID_CODE
    if password != confirmation:
        return "兩次輸入的新密碼不一致，請重新輸入。"
    if len(password) < 8:
        return "新密碼至少需要 8 個字元。"
    valid, reason = validate_password(password)
    if not valid:
        return reason

    ensure_recovery_table(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""
            SELECT u.id, u.password_hash, r.digest FROM users u
            JOIN password_resets r ON u.id=r.user_id AND u.session_version=r.session_version
            WHERE u.username=? COLLATE NOCASE AND u.is_active=1 AND r.expires_at>?
              AND r.attempts<? AND r.digest IS NOT NULL
        """, (username, int(time.time()), MAX_ATTEMPTS)).fetchone()
        if not row:
            return INVALID_CODE
        if not secrets.compare_digest(row["digest"], code_digest(code)):
            db.execute("UPDATE password_resets SET attempts=attempts+1 WHERE user_id=?", (row["id"],))
            return INVALID_CODE
        if verify_password(row["password_hash"], password):
            return "新密碼不得與原密碼相同。"
        save_new_password(db, row["id"], hash_password(password))
    return None


def save_new_password(db, user_id, password_hash):
    """Consume both kinds of proof in the same write transaction as the new password."""
    db.execute("""
        UPDATE users SET password_hash=?, updated_at=CURRENT_TIMESTAMP,
            session_version=session_version+1 WHERE id=?
    """, (password_hash, user_id))
    # Email tables require the optional init-password-reset command. Codes are created lazily.
    tables = {r[0] for r in db.execute("""
        SELECT name FROM sqlite_master WHERE type='table' AND name IN ('password_resets','recovery_tokens')
    """)}
    if "password_resets" in tables:
        db.execute("DELETE FROM password_resets WHERE user_id=?", (user_id,))
    if "recovery_tokens" in tables:
        db.execute("DELETE FROM recovery_tokens WHERE user_id=?", (user_id,))


@click.command("issue-reset-code")
@click.argument("username")
@with_appcontext
def issue_reset_code(username):
    """核對申請人身分後，為已申請忘記密碼的帳號補發一次性驗證碼。"""
    db = get_db()
    ensure_recovery_table(db)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            user = db.execute("SELECT id, username FROM users WHERE username=? COLLATE NOCASE AND is_active=1",
                              (username.strip(),)).fetchone()
            if not user:
                raise ValueError("查無啟用的帳號。")
            code = issue_code(db, user["id"])
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"{user['username']} 的一次性驗證碼（15 分鐘有效）：{code}")
