
import sqlite3
from pathlib import Path


# ==========================================
# 1. 資料庫路徑設定
# ==========================================

DATABASE_DIR = Path(__file__).resolve().parent

DB_PATH = DATABASE_DIR / "courses.db"


# ==========================================
# 2. Session Version 資料庫遷移
# ==========================================

def migrate_session_version():

    if not DB_PATH.is_file():
        raise FileNotFoundError(
            "找不到 courses.db 資料庫"
        )

    db = sqlite3.connect(DB_PATH)

    try:

        # 啟用外部索引鍵驗證
        db.execute("PRAGMA foreign_keys = ON")

        # 開始資料庫交易
        db.execute("BEGIN IMMEDIATE")

        # ----------------------------------
        # 檢查資料庫完整性
        # ----------------------------------

        integrity_before = db.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        if integrity_before != [("ok",)]:
            raise RuntimeError(
                "資料庫完整性檢查失敗"
            )

        # ----------------------------------
        # 取得更新前的使用者資料欄位
        # ----------------------------------

        columns_before = [
            row[1]
            for row in db.execute(
                "PRAGMA table_info(users)"
            ).fetchall()
        ]

        if not columns_before:
            raise RuntimeError(
                "找不到 users 使用者資料表"
            )

        original_columns = [
            column
            for column in columns_before
            if column != "session_version"
        ]

        column_sql = ", ".join(
            '"' + column.replace('"', '""') + '"'
            for column in original_columns
        )

        # ----------------------------------
        # 保存原有資料內容
        # ----------------------------------

        users_before = db.execute(
            f"""
            SELECT {column_sql}
            FROM users
            ORDER BY id
            """
        ).fetchall()

        courses_before = db.execute(
            """
            SELECT *
            FROM courses
            ORDER BY id
            """
        ).fetchall()

        print("===== 更新前資料庫狀態 =====")

        print("使用者總數：", len(users_before))
        print("課程總數：", len(courses_before))

        # ----------------------------------
        # 檢查 Session Version 欄位
        # ----------------------------------

        if "session_version" not in columns_before:

            db.execute(
                """
                ALTER TABLE users
                ADD COLUMN session_version
                INTEGER NOT NULL DEFAULT 1
                CHECK (session_version >= 1)
                """
            )

            print()
            print("成功新增 session_version 欄位")

        else:

            print()
            print("session_version 欄位已存在")
            print("略過重複新增操作")

        # ----------------------------------
        # 取得更新後資料
        # ----------------------------------

        users_after = db.execute(
            f"""
            SELECT {column_sql}
            FROM users
            ORDER BY id
            """
        ).fetchall()

        courses_after = db.execute(
            """
            SELECT *
            FROM courses
            ORDER BY id
            """
        ).fetchall()

        versions = db.execute(
            """
            SELECT id, username, session_version
            FROM users
            ORDER BY id
            """
        ).fetchall()

        integrity_after = db.execute(
            "PRAGMA integrity_check"
        ).fetchall()

        foreign_key_errors = db.execute(
            "PRAGMA foreign_key_check"
        ).fetchall()

        # ----------------------------------
        # 驗證資料是否完整保留
        # ----------------------------------

        users_unchanged = (
            users_before == users_after
        )

        courses_unchanged = (
            courses_before == courses_after
        )

        versions_valid = all(
            isinstance(row[2], int)
            and row[2] >= 1
            for row in versions
        )

        integrity_ok = (
            integrity_after == [("ok",)]
        )

        foreign_keys_ok = (
            len(foreign_key_errors) == 0
        )

        print()
        print("===== 更新後資料庫狀態 =====")

        print("使用者總數：", len(users_after))
        print("課程總數：", len(courses_after))

        print()
        print("===== Session Version =====")

        for user_id, username, version in versions:

            print(
                f"ID：{user_id}，"
                f"帳號：{username}，"
                f"版本：{version}"
            )

        print()
        print("===== 資料完整性驗證 =====")

        print("使用者原有資料未異動：", users_unchanged)
        print("課程資料未異動：", courses_unchanged)
        print("Session Version 正常：", versions_valid)
        print("資料庫完整性正常：", integrity_ok)
        print("外部索引鍵正常：", foreign_keys_ok)

        passed = all([
            users_unchanged,
            courses_unchanged,
            versions_valid,
            integrity_ok,
            foreign_keys_ok
        ])

        if not passed:

            raise RuntimeError(
                "資料庫遷移驗證失敗"
            )

        # 所有驗證成功後才正式提交
        db.commit()

        print()
        print("Migration Result: PASS")

    except Exception as error:

        # 發生錯誤時回復尚未提交的資料庫變更
        db.rollback()

        print()
        print("Migration Result: FAIL")
        print("錯誤原因：", error)

        raise

    finally:

        db.close()


# ==========================================
# 3. 執行資料庫遷移
# ==========================================

if __name__ == "__main__":

    migrate_session_version()
