
import sqlite3
from flask import current_app, g
from config import DB_PATH


# 建立資料庫連線
def get_db():

    if "db" not in g:

        # 確認資料庫是否存在
        db_path = current_app.config.get("DB_PATH", DB_PATH)
        if not db_path.is_file():
            raise FileNotFoundError("找不到課程資料庫")

        # 連接 SQLite 資料庫
        g.db = sqlite3.connect(db_path)

        # 讓查詢結果可以使用欄位名稱
        g.db.row_factory = sqlite3.Row

        # 啟用外部索引鍵
        g.db.execute("PRAGMA foreign_keys = ON")
        if current_app.config.get("PASSWORD_DEMO_ENABLED"):
            try:
                marker = g.db.execute(
                    "SELECT value FROM password_demo_meta WHERE key = 'purpose'"
                ).fetchone()
                if not marker or marker["value"] != "local-password-demo":
                    raise RuntimeError("拒絕使用非展示資料庫")
            except (sqlite3.Error, RuntimeError):
                g.db.close()
                g.pop("db", None)
                raise RuntimeError("拒絕使用非展示資料庫") from None

    return g.db


# 關閉資料庫連線
def close_db(error=None):

    db = g.pop("db", None)

    if db is not None:
        db.close()


# 初始化資料庫連線管理
def init_app(app):

    app.teardown_appcontext(close_db)
