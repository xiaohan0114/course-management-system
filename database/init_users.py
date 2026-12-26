
import sqlite3
from pathlib import Path


# ==========================================
# 1. 設定資料庫路徑
# ==========================================

DATABASE_DIR = Path(__file__).resolve().parent
DB_PATH = DATABASE_DIR / "courses.db"


# ==========================================
# 2. 建立使用者資料表
# ==========================================

def init_users():

    # 確認原本的資料庫存在
    if not DB_PATH.is_file():
        print("錯誤：找不到 courses.db 資料庫")
        return

    conn = None

    try:

        # 連線至 SQLite 資料庫
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()

        # 啟用外鍵限制
        cursor.execute("PRAGMA foreign_keys = ON")

        # 確認原本課程資料數量
        cursor.execute("SELECT COUNT(*) FROM courses")
        courses_before = cursor.fetchone()[0]

        # 建立 users 資料表
        cursor.execute("""
           CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                username TEXT NOT NULL COLLATE NOCASE UNIQUE,

                role TEXT NOT NULL DEFAULT 'student'
                    CHECK (role IN (
                        'system_admin', 'course_manager', 'student'
                    )),

                password_hash TEXT NOT NULL,

                name TEXT NOT NULL,

                email TEXT NOT NULL COLLATE NOCASE UNIQUE,

                is_active INTEGER NOT NULL DEFAULT 1
                    CHECK (is_active IN (0, 1)),

                created_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                updated_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                last_login TIMESTAMP,

                session_version INTEGER NOT NULL DEFAULT 1
                    CHECK (session_version >= 1)
            )
        """)

        # 儲存資料庫變更
        conn.commit()

        # 查詢使用者資料數量
        cursor.execute("SELECT COUNT(*) FROM users")
        users_count = cursor.fetchone()[0]

        # 再次確認課程資料數量
        cursor.execute("SELECT COUNT(*) FROM courses")
        courses_after = cursor.fetchone()[0]

        print("=" * 50)
        print("使用者資料表建立成功")
        print("=" * 50)
        print(f"資料庫位置：{DB_PATH}")
        print(f"使用者資料：{users_count} 筆")
        print(f"建立前課程資料：{courses_before} 筆")
        print(f"建立後課程資料：{courses_after} 筆")

        if courses_before == courses_after:
            print("原有課程資料數量未改變")
        else:
            print("警告：課程資料數量發生變化")

        print("=" * 50)

    except sqlite3.Error as error:

        if conn is not None:
            conn.rollback()

        print(f"資料庫錯誤：{error}")

    finally:

        if conn is not None:
            conn.close()


# ==========================================
# 3. 執行初始化程式
# ==========================================

if __name__ == "__main__":
    init_users()
