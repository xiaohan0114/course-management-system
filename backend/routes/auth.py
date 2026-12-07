
import re
import sqlite3

from flask import Blueprint, jsonify, request, session
from werkzeug.security import generate_password_hash

from db import get_db

from auth_utils import (
    validate_password,
    hash_password,
    verify_password
)


# ==========================================
# 1. 建立 Auth Blueprint
# ==========================================

auth_bp = Blueprint(
    "auth",
    __name__,
    url_prefix="/api/auth"
)


# ==========================================
# 2. 常數設定
# ==========================================

MAX_USERNAME_LENGTH = 50

MAX_NAME_LENGTH = 50

MAX_EMAIL_LENGTH = 254

MAX_LOGIN_PASSWORD_LENGTH = 128


# 模擬密碼雜湊
# 降低帳號存在與否的回應時間差異

DUMMY_PASSWORD_HASH = generate_password_hash(
    "DummyLoginPassword!",
    method="scrypt:32768:8:3",
    salt_length=16
)


# ==========================================
# 3. 帳號格式驗證
# ==========================================

def validate_username(username):

    if not isinstance(username, str):
        return False, "帳號格式錯誤"

    if not username.strip():
        return False, "帳號不得為空白"

    if len(username) > MAX_USERNAME_LENGTH:
        return False, "帳號不得超過 50 個字元"

    if not re.fullmatch(r"[A-Za-z0-9_]+", username):
        return False, "帳號僅允許英文字母、數字及底線"

    return True, "帳號格式正確"


# ==========================================
# 4. 姓名格式驗證
# ==========================================

def validate_name(name):

    if not isinstance(name, str):
        return False, "姓名格式錯誤"

    if not name.strip():
        return False, "姓名不得為空白"

    if len(name) > MAX_NAME_LENGTH:
        return False, "姓名不得超過 50 個字元"

    return True, "姓名格式正確"


# ==========================================
# 5. 電子郵件格式驗證
# ==========================================

def validate_email(email):

    if not isinstance(email, str):
        return False, "電子郵件格式錯誤"

    if not email.strip():
        return False, "電子郵件不得為空白"

    if len(email) > MAX_EMAIL_LENGTH:
        return False, "電子郵件不得超過 254 個字元"

    if not re.fullmatch(
        r"[^@\s]+@[^@\s]+\.[^@\s]+",
        email
    ):
        return False, "電子郵件格式錯誤"

    return True, "電子郵件格式正確"


# ==========================================
# 6. 註冊 API
# POST /api/auth/register
# ==========================================

@auth_bp.route("/register", methods=["POST"])
def register():

    # 1. 確認請求格式為 JSON

    if not request.is_json:
        return jsonify({
            "success": False,
            "message": "請使用 JSON 格式傳送資料"
        }), 415

    # 2. 取得 JSON 資料

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "無效的 JSON 資料"
        }), 400

    # 3. 取得註冊資料

    username = data.get("username")
    name = data.get("name")
    email = data.get("email")
    password = data.get("password")
    confirm_password = data.get("confirm_password")

    # 4. 檢查必要欄位

    required_fields = {
        "username": username,
        "name": name,
        "email": email,
        "password": password,
        "confirm_password": confirm_password
    }

    for field, value in required_fields.items():

        if value is None:
            return jsonify({
                "success": False,
                "message": f"缺少必要欄位：{field}"
            }), 400

        if not isinstance(value, str):
            return jsonify({
                "success": False,
                "message": f"{field} 格式錯誤"
            }), 400

    # 5. 整理輸入資料

    username = username.strip()

    name = name.strip()

    email = email.strip().lower()

    # 密碼不得自動移除前後空白

    # 6. 驗證各欄位格式

    validators = [
        (validate_username, username),
        (validate_name, name),
        (validate_email, email),
        (validate_password, password)
    ]

    for validator, value in validators:

        is_valid, message = validator(value)

        if not is_valid:
            return jsonify({
                "success": False,
                "message": message
            }), 400

    # 7. 確認兩次密碼是否一致

    if password != confirm_password:
        return jsonify({
            "success": False,
            "message": "兩次輸入的密碼不一致"
        }), 400

    # 8. 取得資料庫連線

    db = get_db()

    try:

        # 9. 檢查帳號是否已存在

        existing_username = db.execute(
            """
            SELECT id
            FROM users
            WHERE username = ?
            """,
            (username,)
        ).fetchone()

        if existing_username:
            return jsonify({
                "success": False,
                "message": "此帳號已被使用"
            }), 409

        # 10. 檢查電子郵件是否已存在

        existing_email = db.execute(
            """
            SELECT id
            FROM users
            WHERE email = ?
            """,
            (email,)
        ).fetchone()

        if existing_email:
            return jsonify({
                "success": False,
                "message": "此電子郵件已被註冊"
            }), 409

        # 11. 產生密碼雜湊

        password_hash = hash_password(password)

        # 12. 新增使用者資料

        cursor = db.execute(
            """
            INSERT INTO users (
                username,
                password_hash,
                name,
                email,
                is_active
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                username,
                password_hash,
                name,
                email,
                1
            )
        )

        user_id = cursor.lastrowid

        # 13. 提交資料庫交易

        db.commit()

        # 14. 回傳註冊成功結果

        return jsonify({
            "success": True,
            "message": "註冊成功",
            "data": {
                "id": user_id,
                "username": username,
                "name": name,
                "email": email,
                "is_active": True
            }
        }), 201

    except sqlite3.IntegrityError:

        db.rollback()

        return jsonify({
            "success": False,
            "message": "帳號或電子郵件已被使用，或資料不符合限制"
        }), 409

    except sqlite3.Error:

        db.rollback()

        return jsonify({
            "success": False,
            "message": "註冊失敗，資料庫發生錯誤"
        }), 500


# ==========================================
# 7. 登入 API
# POST /api/auth/login
# ==========================================

@auth_bp.route("/login", methods=["POST"])
def login():

    # 1. 確認請求格式為 JSON

    if not request.is_json:
        return jsonify({
            "success": False,
            "message": "請使用 JSON 格式傳送資料"
        }), 415

    # 2. 取得 JSON 資料

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({
            "success": False,
            "message": "無效的 JSON 資料"
        }), 400

    # 3. 取得登入資料

    username = data.get("username")
    password = data.get("password")

    # 4. 檢查必要欄位

    required_fields = {
        "username": username,
        "password": password
    }

    for field, value in required_fields.items():

        if value is None:
            return jsonify({
                "success": False,
                "message": f"缺少必要欄位：{field}"
            }), 400

        if not isinstance(value, str):
            return jsonify({
                "success": False,
                "message": f"{field} 格式錯誤"
            }), 400

    # 5. 移除帳號前後空白

    username = username.strip()

    # 密碼不可使用 strip() 修改原始內容

    # 6. 驗證帳號格式

    is_valid, message = validate_username(username)

    if not is_valid:
        return jsonify({
            "success": False,
            "message": message
        }), 400

    # 7. 檢查密碼是否為空白

    if not password.strip():
        return jsonify({
            "success": False,
            "message": "密碼不得為空白"
        }), 400

    # 8. 檢查密碼長度

    if len(password) > MAX_LOGIN_PASSWORD_LENGTH:
        return jsonify({
            "success": False,
            "message": "密碼不得超過 128 個字元"
        }), 400

    # 9. 取得資料庫連線

    db = get_db()

    try:

        # 10. 查詢使用者資料

        user = db.execute(
            """
            SELECT
                id,
                username,
                password_hash,
                name,
                email,
                is_active
            FROM users
            WHERE username = ?
            """,
            (username,)
        ).fetchone()

        # 11. 選擇需要驗證的密碼雜湊

        password_hash = (
            user["password_hash"]
            if user is not None
            else DUMMY_PASSWORD_HASH
        )

        # 12. 驗證密碼

        password_correct = verify_password(
            password_hash,
            password
        )

        # 13. 統一處理登入失敗

        if (
            user is None
            or not password_correct
            or user["is_active"] != 1
        ):
            return jsonify({
                "success": False,
                "message": "帳號或密碼錯誤"
            }), 401

        # 14. 更新最後登入時間

        db.execute(
            """
            UPDATE users
            SET last_login = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (user["id"],)
        )

        db.commit()

        # 15. 清除原有 Session 資料

        session.clear()

        # 16. 建立新的登入狀態

        session["user_id"] = user["id"]

        # 套用 config.py 設定的 2 小時有效期限

        session.permanent = True

        # 17. 回傳登入成功結果

        return jsonify({
            "success": True,
            "message": "登入成功",
            "data": {
                "id": user["id"],
                "username": user["username"],
                "name": user["name"],
                "email": user["email"],
                "is_active": bool(user["is_active"])
            }
        }), 200

    except sqlite3.Error:

        db.rollback()

        return jsonify({
            "success": False,
            "message": "登入失敗，資料庫發生錯誤"
        }), 500

# ==========================================
# 8. 登出 API
# POST /api/auth/logout
# ==========================================

@auth_bp.route("/logout", methods=["POST"])
def logout():

    # 1. 清除所有 Session 登入資料

    session.clear()

    # 2. 回傳登出成功結果

    return jsonify({
        "success": True,
        "message": "登出成功"
    }), 200


# ==========================================
# 9. 個人資料 API
# GET /api/auth/me
# ==========================================

@auth_bp.route("/me", methods=["GET"])
def get_profile():

    # 1. 從 Session 取得使用者 ID

    user_id = session.get("user_id")

    # 2. 確認使用者是否已登入

    if user_id is None:

        return jsonify({
            "success": False,
            "message": "請先登入"
        }), 401

    # 3. 查詢使用者資料

    try:

        db = get_db()

        user = db.execute(
            """
            SELECT
                id,
                username,
                name,
                email,
                is_active,
                created_at,
                updated_at,
                last_login
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

        # 4. 確認使用者帳號是否存在

        if user is None:

            session.clear()

            return jsonify({
                "success": False,
                "message": "登入狀態已失效，請重新登入"
            }), 401

        # 5. 確認帳號是否啟用

        if user["is_active"] != 1:

            session.clear()

            return jsonify({
                "success": False,
                "message": "此帳號已停用"
            }), 403

        # 6. 回傳使用者個人資料

        response = jsonify({
            "success": True,
            "message": "取得個人資料成功",
            "data": {
                "id": user["id"],
                "username": user["username"],
                "name": user["name"],
                "email": user["email"],
                "is_active": bool(user["is_active"]),
                "created_at": user["created_at"],
                "updated_at": user["updated_at"],
                "last_login": user["last_login"]
            }
        })

        # 7. 避免瀏覽器快取個人資料

        response.headers["Cache-Control"] = "no-store"

        return response, 200

    # 8. 處理資料庫錯誤

    except sqlite3.Error:

        return jsonify({
            "success": False,
            "message": "取得個人資料失敗，資料庫發生錯誤"
        }), 500
