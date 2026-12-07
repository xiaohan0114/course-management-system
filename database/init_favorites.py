
import sqlite3
from pathlib import Path

# 資料庫位置
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "courses.db"


def init_favorites():

    if not DB_PATH.is_file():
        print("錯誤：找不到 courses.db")
        return

    conn = sqlite3.connect(DB_PATH)

    try:
        conn.execute("PRAGMA foreign_keys = ON")

        # 確認必要資料表存在
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

        if not {"users", "courses"}.issubset(tables):
            print("錯誤：請先建立 users 與 courses 資料表")
            return

        courses_before = conn.execute(
            "SELECT COUNT(*) FROM courses"
        ).fetchone()[0]

        conn.execute("BEGIN")

        # 建立課程收藏資料表
        conn.execute("""
            CREATE TABLE IF NOT EXISTS favorites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                user_id INTEGER NOT NULL,

                course_id INTEGER NOT NULL,

                created_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                FOREIGN KEY (course_id)
                    REFERENCES courses(id)
                    ON DELETE CASCADE,

                UNIQUE (user_id, course_id)
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_favorites_course_id
            ON favorites(course_id)
        """)

        courses_after = conn.execute(
            "SELECT COUNT(*) FROM courses"
        ).fetchone()[0]

        if courses_before != courses_after:
            raise RuntimeError("原有課程資料數量異常")

        conn.commit()

        favorites_count = conn.execute(
            "SELECT COUNT(*) FROM favorites"
        ).fetchone()[0]

        print("=" * 50)
        print("收藏資料表建立成功")
        print("=" * 50)
        print(f"資料庫位置：{DB_PATH}")
        print(f"收藏資料：{favorites_count} 筆")
        print(f"建立前課程資料：{courses_before} 筆")
        print(f"建立後課程資料：{courses_after} 筆")
        print("原有課程資料數量未改變")
        print("=" * 50)

    except Exception as error:
        conn.rollback()
        print(f"資料庫錯誤：{error}")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    init_favorites()
