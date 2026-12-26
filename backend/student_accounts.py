import re
import sqlite3

import click
from flask.cli import with_appcontext
from werkzeug.security import generate_password_hash

from auth_utils import PASSWORD_HASH_METHOD, PASSWORD_SALT_LENGTH
from db import get_db


@click.command("create-student")
@click.argument("student_number")
@click.argument("name")
@with_appcontext
def create_student(student_number, name):
    """建立學生帳號，並以隱藏輸入設定六碼初始密碼。"""
    name = name.strip()
    if not re.fullmatch(r"[0-9]{1,50}", student_number) or not 1 <= len(name) <= 50:
        raise click.ClickException("請輸入數字學號和學生姓名。")

    password = click.prompt("初始密碼", hide_input=True, confirmation_prompt=True)
    if not re.fullmatch(r"[0-9]{6}", password):
        raise click.ClickException("初始密碼必須為六位數字。")

    password_hash = generate_password_hash(
        password, method=PASSWORD_HASH_METHOD, salt_length=PASSWORD_SALT_LENGTH,
    )
    db = get_db()
    try:
        with db:
            db.execute(
                "INSERT INTO users (username, role, name, email, password_hash) VALUES (?, 'student', ?, ?, ?)",
                (student_number, name, f"{student_number}@student.invalid", password_hash),
            )
    except sqlite3.IntegrityError as error:
        raise click.ClickException("此學號已存在，請使用既有帳號。") from error
    click.echo(f"已建立學生帳號 {student_number}。")
