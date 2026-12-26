import sqlite3
from pathlib import Path

DATABASE_PATH = Path(__file__).resolve().parent / "courses.db"
ALLOWED_ROLES = ("system_admin", "course_manager", "student")


def migrate_user_roles(database_path=DATABASE_PATH):
    """Add the single-role column without rebuilding existing user records."""
    path = Path(database_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到資料庫：{path}")
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.execute("BEGIN IMMEDIATE")
        columns = {row[1] for row in db.execute("PRAGMA table_info(users)")}
        if not columns:
            raise RuntimeError("找不到 users 使用者資料表")
        if "role" not in columns:
            db.execute("""
                ALTER TABLE users
                ADD COLUMN role TEXT NOT NULL DEFAULT 'student'
                    CHECK (role IN ('system_admin', 'course_manager', 'student'))
            """)
        invalid = db.execute(
            "SELECT COUNT(*) FROM users WHERE role NOT IN (?, ?, ?)",
            ALLOWED_ROLES,
        ).fetchone()[0]
        if invalid:
            raise RuntimeError("users 表包含不支援的角色值")
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    migrate_user_roles()
    print("角色欄位遷移完成。")
