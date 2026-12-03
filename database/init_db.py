
import sqlite3
from pathlib import Path

# 設定資料庫檔案位置
BASE_DIR = Path(__file__).resolve().parent
DB_PATH = BASE_DIR / "courses.db"
SEED_PATH = BASE_DIR / "seed.sql"

# 避免重複匯入或覆蓋既有資料庫
if DB_PATH.exists():
    print("資料庫已存在，停止重複建立。")
    raise SystemExit(0)

# 建立 SQLite 資料表
schema = """
CREATE TABLE courses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course_code TEXT NOT NULL,
    teacher_name TEXT,
    course_name TEXT NOT NULL,
    credits INTEGER NOT NULL,
    class_weeks TEXT NOT NULL,
    course_type TEXT,
    classroom TEXT,
    class_day TEXT,
    class_period TEXT,
    timetable_name TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);
"""

# 讀取原始課程資料
seed_sql = SEED_PATH.read_text(encoding="utf-8-sig")

# 連接 SQLite 資料庫
conn = sqlite3.connect(DB_PATH)

try:
    print("正在建立課程資料表...")

    # 建立資料表及匯入課程
    conn.executescript(
        "BEGIN;\n" + schema + "\n" + seed_sql
    )

    # 計算課程資料筆數
    count = conn.execute(
        "SELECT COUNT(*) FROM courses"
    ).fetchone()[0]

    conn.commit()

    print("==============================")
    print("資料庫建立成功！")
    print(f"共匯入 {count} 筆課程資料")
    print(f"資料庫位置：{DB_PATH}")
    print("==============================")

except Exception as e:
    conn.rollback()
    print(f"資料庫建立失敗：{e}")
    conn.close()
    DB_PATH.unlink(missing_ok=True)
    raise SystemExit(1)

finally:
    conn.close()
