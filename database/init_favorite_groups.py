
import sqlite3
from pathlib import Path


# ==========================================
# 1. 設定資料庫位置
# ==========================================

BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "courses.db"


# ==========================================
# 2. 建立收藏分組資料表
# ==========================================

def init_favorite_groups():

    if not DB_PATH.is_file():
        raise FileNotFoundError("找不到 courses.db")

    conn = sqlite3.connect(DB_PATH)

    try:

        conn.execute("PRAGMA foreign_keys = ON")

        # 確認原有資料表存在
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            )
        }

        required_tables = {
            "users",
            "courses",
            "favorites"
        }

        if not required_tables.issubset(tables):
            raise RuntimeError("缺少必要資料表")

        conn.execute("BEGIN")

        # 記錄原有資料數量
        before = {
            table: conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            for table in required_tables
        }

        # ==================================
        # 3. 收藏分組資料表
        # ==================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS favorite_groups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                user_id INTEGER NOT NULL,

                name TEXT NOT NULL COLLATE NOCASE
                    CHECK (length(trim(name)) BETWEEN 1 AND 50),

                color TEXT NOT NULL DEFAULT '#287747'
                    CHECK (
                        length(color) = 7
                        AND substr(color, 1, 1) = '#'
                        AND substr(color, 2) NOT GLOB '*[^0-9A-Fa-f]*'
                    ),

                created_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                updated_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                FOREIGN KEY (user_id)
                    REFERENCES users(id)
                    ON DELETE CASCADE,

                UNIQUE (user_id, name),
                UNIQUE (id, user_id)
            )
        """)

        # 建立複合唯一索引，確保分組與收藏屬於同一帳號

        conn.execute("""
            CREATE UNIQUE INDEX IF NOT EXISTS
                idx_favorites_id_user
            ON favorites(id, user_id)
        """)

        # ==================================
        # 4. 分組與收藏課程關聯表
        # ==================================

        conn.execute("""
            CREATE TABLE IF NOT EXISTS favorite_group_items (
                group_id INTEGER NOT NULL,

                favorite_id INTEGER NOT NULL,

                user_id INTEGER NOT NULL,

                created_at TIMESTAMP NOT NULL
                    DEFAULT CURRENT_TIMESTAMP,

                PRIMARY KEY (group_id, favorite_id),

                FOREIGN KEY (group_id, user_id)
                    REFERENCES favorite_groups(id, user_id)
                    ON DELETE CASCADE,

                FOREIGN KEY (favorite_id, user_id)
                    REFERENCES favorites(id, user_id)
                    ON DELETE CASCADE
            )
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS
                idx_group_items_favorite
            ON favorite_group_items(favorite_id, user_id)
        """)

        # ==================================
        # 5. 檢查原有資料完整性
        # ==================================

        after = {
            table: conn.execute(
                f"SELECT COUNT(*) FROM {table}"
            ).fetchone()[0]
            for table in required_tables
        }

        if before != after:
            raise RuntimeError("原有資料數量發生異常")

        violations = conn.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        if violations:
            raise RuntimeError("資料庫外鍵檢查失敗")

        conn.commit()

        groups_count = conn.execute("""
            SELECT COUNT(*) FROM favorite_groups
        """).fetchone()[0]

        items_count = conn.execute("""
            SELECT COUNT(*) FROM favorite_group_items
        """).fetchone()[0]

        print("=" * 50)
        print("收藏分組資料表建立成功")
        print("=" * 50)

        print(f"資料庫位置：{DB_PATH}")
        print(f"收藏分組：{groups_count} 筆")
        print(f"分組課程關聯：{items_count} 筆")
        print(f"原有課程資料：{after['courses']} 筆")
        print(f"原有使用者資料：{after['users']} 筆")
        print(f"原有收藏資料：{after['favorites']} 筆")
        print("原有資料數量未改變")
        print("外鍵完整性檢查通過")

        print("=" * 50)

    except Exception as error:

        conn.rollback()
        print(f"建立失敗：{error}")
        raise

    finally:

        conn.close()


# ==========================================
# 6. 執行初始化
# ==========================================

if __name__ == "__main__":
    init_favorite_groups()
