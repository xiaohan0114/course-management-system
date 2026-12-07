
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

    return g.db


# 關閉資料庫連線
def close_db(error=None):

    db = g.pop("db", None)

    if db is not None:
        db.close()


# 初始化資料庫連線管理
def init_app(app):

    app.teardown_appcontext(close_db)
