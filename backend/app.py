
from flask import Flask, jsonify

# 匯入系統設定
from config import HOST, PORT, DEBUG

# 匯入資料庫管理模組
from db import get_db, init_app

# 匯入課程查詢模組
from routes.courses import courses_bp


# ========================================
# 建立 Flask 應用程式
# ========================================
app = Flask(__name__)

# 讓 JSON 正常顯示中文
app.json.ensure_ascii = False

# 初始化資料庫連線管理
init_app(app)


# ========================================
# 註冊後端 API 模組
# ========================================
app.register_blueprint(courses_bp)


# ========================================
# 1. 系統首頁
# ========================================
@app.route("/")
def index():

    return jsonify({
        "success": True,
        "system": "北護課程查詢系統",
        "message": "後端伺服器運作正常",
        "version": "1.0.0"
    })


# ========================================
# 2. 系統及資料庫狀態檢查
# ========================================
@app.route("/api/health", methods=["GET"])
def health_check():

    try:

        db = get_db()

        total = db.execute(
            "SELECT COUNT(*) FROM courses"
        ).fetchone()[0]

        return jsonify({
            "success": True,
            "server": "正常運作",
            "database": "連線成功",
            "total_courses": total
        })

    except Exception:

        app.logger.exception("資料庫連線檢查失敗")

        return jsonify({
            "success": False,
            "message": "資料庫連線失敗"
        }), 500


# ========================================
# 3. 網址不存在錯誤處理
# ========================================
@app.errorhandler(404)
def not_found(error):

    return jsonify({
        "success": False,
        "message": "找不到指定的 API"
    }), 404


# ========================================
# 4. 請求方法錯誤處理
# ========================================
@app.errorhandler(405)
def method_not_allowed(error):

    return jsonify({
        "success": False,
        "message": "不支援此請求方法"
    }), 405


# ========================================
# 5. 伺服器錯誤處理
# ========================================
@app.errorhandler(500)
def internal_server_error(error):

    return jsonify({
        "success": False,
        "message": "伺服器發生錯誤"
    }), 500


# ========================================
# 啟動 Flask 伺服器
# ========================================
if __name__ == "__main__":

    app.run(
        host=HOST,
        port=PORT,
        debug=DEBUG
    )
