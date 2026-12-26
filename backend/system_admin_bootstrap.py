import sqlite3

import click
from flask.cli import with_appcontext

from auth_utils import hash_password, validate_password
from db import get_db
from routes.auth import validate_name, validate_username


@click.command("bootstrap-system-admin")
@click.argument("username")
@click.argument("name")
@with_appcontext
def bootstrap_system_admin(username, name):
    """Create the first system administrator from a private CLI only."""
    username, name = username.strip(), name.strip()
    for validator, value in ((validate_username, username), (validate_name, name)):
        valid, message = validator(value)
        if not valid:
            raise click.ClickException(message)
    password = click.prompt("初始密碼", hide_input=True, confirmation_prompt=True)
    valid, message = validate_password(password)
    if not valid:
        raise click.ClickException(message)

    db = get_db()
    try:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM users WHERE role = 'system_admin' AND is_active = 1"
        ).fetchone():
            db.rollback()
            raise click.ClickException("已有啟用中的系統管理者，初始化已拒絕。")
        if db.execute("SELECT 1 FROM users WHERE username = ?", (username,)).fetchone():
            db.rollback()
            raise click.ClickException("帳號已存在；初始化程序不會升級既有帳號。")
        db.execute("""
            INSERT INTO users (username, role, password_hash, name, email)
            VALUES (?, 'system_admin', ?, ?, ?)
        """, (username, hash_password(password), name, f"{username}@admin.invalid"))
        db.commit()
    except sqlite3.IntegrityError as error:
        db.rollback()
        raise click.ClickException("無法建立系統管理者帳號。") from error
    click.echo("第一位系統管理者已建立。")
