
from flask import Flask
import sqlite3
from pathlib import Path

# 建立 Flask 應用程式
app = Flask(__name__)

# 設定資料庫路徑
BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "database" / "courses.db"

# 首頁
@app.route("/")
def index():
    with sqlite3.connect(DB_PATH) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM courses"
        ).fetchone()[0]

    return f"""
    <html lang="zh-Hant">
    <head>
        <meta charset="UTF-8">
        <title>北護課程查詢系統</title>
    </head>
    <body>
        <h1>北護課程查詢系統</h1>
        <p>歡迎使用課程查詢系統！</p>
        <p>目前共有 {count} 筆課程資料。</p>
        <p>資料庫連線成功！</p>
    </body>
    </html>
    """

# 啟動網站
if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
