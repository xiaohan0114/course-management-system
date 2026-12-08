
from flask import Flask, jsonify, send_from_directory
from pathlib import Path

import config

from config import HOST, PORT, DEBUG
from db import get_db, init_app
from routes.courses import courses_bp
from routes.auth import auth_bp
from routes.favorites import favorites_bp
from routes.favorite_groups import favorite_groups_bp

# ==========================================
# 1. 建立 Flask 應用程式
# ==========================================

app = Flask(__name__)
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

# 載入系統設定
app.config.from_object(config)

# JSON 支援中文顯示
app.json.ensure_ascii = False


# ==========================================
# 2. 初始化資料庫
# ==========================================

init_app(app)


# ==========================================
# 3. 註冊 Blueprint
# ==========================================

app.register_blueprint(courses_bp)
app.register_blueprint(auth_bp)
app.register_blueprint(favorites_bp)
app.register_blueprint(favorite_groups_bp)

# ==========================================
# 4. 系統首頁
# ==========================================

@app.route("/", methods=["GET"])
def index():

    return jsonify({
        "success": True,
        "system": "北護課程查詢系統",
        "message": "後端伺服器運作正常",
        "version": "1.0.0"
    })

# ==========================================
# 課程收藏網頁
# ==========================================

@app.route("/favorites", methods=["GET"])
def favorites_page():

    return send_from_directory(
        FRONTEND_DIR,
        "favorites.html"
    )
# ==========================================
# 5. 系統健康檢查
# ==========================================

@app.route("/api/health", methods=["GET"])
def health():

    try:

        db = get_db()

        total_courses = db.execute("""
            SELECT COUNT(*) AS total
            FROM courses
        """).fetchone()["total"]

        return jsonify({
            "success": True,
            "server": "正常運作",
            "database": "連線成功",
            "total_courses": total_courses
        })

    except Exception:

        app.logger.exception("資料庫連線失敗")

        return jsonify({
            "success": False,
            "server": "正常運作",
            "database": "連線失敗"
        }), 500


# ==========================================
# 6. 全域錯誤處理
# ==========================================

@app.errorhandler(404)
def not_found(error):

    return jsonify({
        "success": False,
        "message": "找不到指定的資源"
    }), 404


@app.errorhandler(405)
def method_not_allowed(error):

    return jsonify({
        "success": False,
        "message": "不支援此請求方法"
    }), 405


@app.errorhandler(500)
def internal_server_error(error):

    return jsonify({
        "success": False,
        "message": "伺服器內部錯誤"
    }), 500


# ==========================================
# 7. 啟動 Flask 伺服器
# ==========================================

if __name__ == "__main__":

    app.run(
        host=HOST,
        port=PORT,
        debug=DEBUG
    )
