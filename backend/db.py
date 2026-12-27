
import sqlite3
from flask import g
from config import DB_PATH


# 建立資料庫連線
def get_db():

    if "db" not in g:

        # 確認資料庫是否存在
        if not DB_PATH.is_file():
            raise FileNotFoundError("找不到課程資料庫")

        # 連接 SQLite 資料庫
        g.db = sqlite3.connect(DB_PATH)

        # 讓查詢結果可以使用欄位名稱
        g.db.row_factory = sqlite3.Row

        # 啟用外部索引鍵
        g.db.execute("PRAGMA foreign_keys = ON")

        # Older databases still serve the catalog before a manager is provisioned.
        managed = g.db.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='course_settings'"
        ).fetchone()
        if managed:
            # Separate storage keeps the original course table and student references intact.
            g.db.execute("""
                CREATE TABLE IF NOT EXISTS course_identifiers (
                    course_id INTEGER PRIMARY KEY REFERENCES courses(id) ON DELETE CASCADE,
                    full_course_code TEXT NOT NULL, class_group TEXT NOT NULL
                )
            """)
            g.db.execute("""
                CREATE TEMP VIEW managed_courses AS
                SELECT c.*, x.full_course_code, x.class_group, COALESCE(s.semester, '1151') AS semester,
                       COALESCE(s.published, 1) AS published,
                       COALESCE(s.version, 0) AS version, COALESCE(s.rules, '{}') AS rules
                FROM courses c LEFT JOIN course_settings s ON c.id=s.course_id
                LEFT JOIN course_identifiers x ON x.course_id=c.id
            """)
            g.db.execute("CREATE TEMP VIEW published_courses AS SELECT * FROM managed_courses WHERE published=1")
        else:
            g.db.execute("""
                CREATE TEMP VIEW published_courses AS
                SELECT *, NULL AS full_course_code, NULL AS class_group FROM courses
            """)

    return g.db


# 關閉資料庫連線
def close_db(error=None):

    db = g.pop("db", None)

    if db is not None:
        db.close()


# 初始化資料庫連線管理
def init_app(app):

    app.teardown_appcontext(close_db)
