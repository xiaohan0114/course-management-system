# ==========================================
# 北護課程查詢系統
# 使用者帳號與身分驗證 API
# STEP 10-13：修改密碼 API
# ==========================================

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
# 1. Blueprint 設定
# ==========================================

auth_bp = Blueprint(
    "auth",
    __name__,
    url_prefix="/api/auth"
)


# ==========================================
# 2. 使用者資料格式限制
# ==========================================

MAX_USERNAME_LENGTH = 50
MAX_NAME_LENGTH = 50
MAX_EMAIL_LENGTH = 254
MAX_LOGIN_PASSWORD_LENGTH = 128


# ==========================================
# 3. Dummy Password Hash
# 降低帳號存在與否造成的驗證時間差異
# ==========================================

DUMMY_PASSWORD_HASH = generate_password_hash(
    "DummyLoginPassword!",
    method="scrypt:32768:8:3",
    salt_length=16
)


# ==========================================
# 4. 帳號格式驗證
# ==========================================

def validate_username(username):

    if not isinstance(username, str):
        return False, "帳號格式錯誤"

    if not username.strip():
        return False, "帳號不得為空白"

    if len(username) > MAX_USERNAME_LENGTH:
        return False, "帳號不得超過 50 個字元"

    if not re.fullmatch(
        r"[A-Za-z0-9_]+",
        username
    ):
        return False, "帳號僅允許英文字母、數字及底線"

    return True, "帳號格式正確"


# ==========================================
# 5. 姓名格式驗證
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
# 6. 電子郵件格式驗證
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
# 7. 使用者註冊 API
# POST /api/auth/register
# ==========================================

@auth_bp.route("/register", methods=["POST"])
def register():

    # 7-1. 確認 JSON 格式

    if not request.is_json:

        return jsonify({
            "success": False,
            "message": "請使用 JSON 格式傳送資料"
        }), 415

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        return jsonify({
            "success": False,
            "message": "無效的 JSON 資料"
        }), 400

    return register_account(data)


def register_account(data):
    # 7-2. 取得註冊資料

    username = data.get("username")
    name = data.get("name")
    email = data.get("email")
    password = data.get("password")
    confirm_password = data.get("confirm_password")

    required_fields = {
        "username": username,
        "name": name,
        "email": email,
        "password": password,
        "confirm_password": confirm_password
    }

    # 7-3. 驗證必要欄位及型態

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

    # 7-4. 整理輸入資料

    username = username.strip()
    name = name.strip()
    email = email.strip().lower()

    if username.isascii() and username.isdecimal():
        return jsonify({
            "success": False,
            "message": "學號帳號由系統管理者建立"
        }), 403

    # 7-5. 驗證資料格式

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

    # 7-6. 確認兩次密碼一致

    if password != confirm_password:

        return jsonify({
            "success": False,
            "message": "兩次輸入的密碼不一致"
        }), 400

    # 7-7. 連線至資料庫

    db = get_db()

    try:

        # 7-8. 檢查帳號是否重複

        existing_username = db.execute(
            "SELECT id FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if existing_username:

            return jsonify({
                "success": False,
                "message": "此帳號已被使用"
            }), 409

        # 7-9. 檢查電子郵件是否重複

        existing_email = db.execute(
            "SELECT id FROM users WHERE email = ?",
            (email,)
        ).fetchone()

        if existing_email:

            return jsonify({
                "success": False,
                "message": "此電子郵件已被註冊"
            }), 409

        # 7-10. 產生密碼雜湊

        password_hash = hash_password(password)

        # 7-11. 新增使用者

        cursor = db.execute(
            """
            INSERT INTO users (
                username,
                role,
                password_hash,
                name,
                email,
                is_active
            )
            VALUES (?, 'student', ?, ?, ?, ?)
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

        db.commit()

        # 7-12. 回傳註冊成功

        return jsonify({
            "success": True,
            "message": "註冊成功",
            "data": {
                "id": user_id,
                "username": username,
                "name": name,
                "email": email,
                "role": "student",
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
# 8. 使用者登入 API
# POST /api/auth/login
# ==========================================

@auth_bp.route("/login", methods=["POST"])
def login():

    # 8-1. 確認 JSON 格式

    if not request.is_json:

        return jsonify({
            "success": False,
            "message": "請使用 JSON 格式傳送資料"
        }), 415

    data = request.get_json(silent=True)

    if not isinstance(data, dict):

        return jsonify({
            "success": False,
            "message": "無效的 JSON 資料"
        }), 400

    return login_account(data)


def login_account(data):
    # 8-2. 取得登入資料

    username = data.get("username")
    password = data.get("password")

    required_fields = {
        "username": username,
        "password": password
    }

    # 8-3. 驗證必要欄位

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

    # 8-4. 驗證帳號格式

    username = username.strip()

    is_valid, message = validate_username(username)

    if not is_valid:

        return jsonify({
            "success": False,
            "message": message
        }), 400

    # 8-5. 驗證密碼基本格式

    if not password.strip():

        return jsonify({
            "success": False,
            "message": "密碼不得為空白"
        }), 400

    if len(password) > MAX_LOGIN_PASSWORD_LENGTH:

        return jsonify({
            "success": False,
            "message": "密碼不得超過 128 個字元"
        }), 400

    db = None

    try:

        # 8-6. 連線至資料庫

        db = get_db()

        # 8-7. 查詢使用者資料

        user = db.execute(
            """
            SELECT
                id,
                username,
                role,
                password_hash,
                name,
                email,
                is_active,
                session_version
            FROM users
            WHERE username = ?
            """,
            (username,)
        ).fetchone()

        # 8-8. 驗證密碼雜湊

        password_hash = (
            user["password_hash"]
            if user is not None
            else DUMMY_PASSWORD_HASH
        )

        password_correct = verify_password(
            password_hash,
            password
        )

        # 8-9. 確認帳號及密碼

        if (
            user is None
            or not password_correct
            or user["is_active"] != 1
        ):

            return jsonify({
                "success": False,
                "message": "帳號或密碼錯誤"
            }), 401

        # 8-10. 驗證 Session Version

        session_version = user["session_version"]

        if (
            type(session_version) is not int
            or session_version < 1
        ):

            return jsonify({
                "success": False,
                "message": "登入失敗，帳號狀態異常"
            }), 500

        # 8-11. 更新最後登入時間

        cursor = db.execute(
            """
            UPDATE users
            SET last_login = CURRENT_TIMESTAMP
            WHERE id = ?
              AND password_hash = ?
              AND session_version = ?
              AND is_active = 1
            """,
            (
                user["id"],
                user["password_hash"],
                session_version
            )
        )

        # 8-12. 確認帳號狀態未改變

        if cursor.rowcount != 1:

            db.rollback()

            return jsonify({
                "success": False,
                "message": "帳號或密碼錯誤"
            }), 401

        db.commit()

        # 8-13. 清除原有 Session

        session.clear()

        # 8-14. 建立新的 Session

        session["user_id"] = user["id"]
        session["session_version"] = session_version
        session.permanent = True

        # 8-15. 回傳登入成功

        response = jsonify({
            "success": True,
            "message": "登入成功",
            "data": {
                "id": user["id"],
                "username": user["username"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
                "is_active": bool(user["is_active"])
            }
        })

        response.headers["Cache-Control"] = "no-store"

        return response, 200

    except sqlite3.Error:

        if db is not None:
            db.rollback()

        return jsonify({
            "success": False,
            "message": "登入失敗，資料庫發生錯誤"
        }), 500


# ==========================================
# 9. 使用者登出 API
# POST /api/auth/logout
# ==========================================

@auth_bp.route("/logout", methods=["POST"])
def logout():

    session.clear()

    return jsonify({
        "success": True,
        "message": "登出成功"
    }), 200


# ==========================================
# 10. 取得個人資料 API
# GET /api/auth/me
# ==========================================

@auth_bp.route("/me", methods=["GET"])
def get_profile():

    # 10-1. 取得 Session 資料

    user_id = session.get("user_id")
    session_version = session.get("session_version")

    # 10-2. 確認使用者是否登入

    if user_id is None:
        # Keep non-auth session state such as login flashes and form tokens.
        session.pop("session_version", None)

        return jsonify({
            "success": False,
            "message": "請先登入"
        }), 401

    # 10-3. 驗證 Session 格式

    if (
        type(user_id) is not int
        or user_id < 1
        or user_id > 9223372036854775807
        or type(session_version) is not int
        or session_version < 1
    ):

        session.clear()

        return jsonify({
            "success": False,
            "message": "登入狀態已失效，請重新登入"
        }), 401

    try:

        # 10-4. 連線至資料庫

        db = get_db()

        # 10-5. 查詢個人資料

        user = db.execute(
            """
            SELECT
                id,
                username,
                role,
                name,
                email,
                is_active,
                created_at,
                updated_at,
                last_login,
                session_version
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

        # 10-6. 確認使用者存在

        if user is None:

            session.clear()

            return jsonify({
                "success": False,
                "message": "登入狀態已失效，請重新登入"
            }), 401

        # 10-7. 確認帳號已啟用

        if user["is_active"] != 1:

            session.clear()

            return jsonify({
                "success": False,
                "message": "此帳號已停用"
            }), 403

        # 10-8. 取得資料庫 Session Version

        database_version = user["session_version"]

        # 10-9. 比對 Session Version

        if (
            type(database_version) is not int
            or database_version < 1
            or session_version != database_version
        ):

            session.clear()

            return jsonify({
                "success": False,
                "message": "登入狀態已失效，請重新登入"
            }), 401

        # 10-10. 回傳個人資料

        response = jsonify({
            "success": True,
            "message": "取得個人資料成功",
            "data": {
                "id": user["id"],
                "username": user["username"],
                "name": user["name"],
                "email": user["email"],
                "role": user["role"],
                "is_active": bool(user["is_active"]),
                "created_at": user["created_at"],
                "updated_at": user["updated_at"],
                "last_login": user["last_login"]
            }
        })

        # 10-11. 禁止快取個人資料

        response.headers["Cache-Control"] = "no-store"

        return response, 200

    except sqlite3.Error:

        return jsonify({
            "success": False,
            "message": "取得個人資料失敗，資料庫發生錯誤"
        }), 500


# ==========================================
# 11. 修改密碼 API
# PUT /api/auth/password
# STEP 10-13：新增功能
# ==========================================

@auth_bp.route("/password", methods=["PUT"])
def change_password():

    # 11-1. 統一建立修改密碼回應
    # 所有此函式的回應均禁止快取

    def password_response(success, message, status):

        response = jsonify({
            "success": success,
            "message": message
        })

        response.headers["Cache-Control"] = "no-store"

        return response, status

    # 11-2. 取得登入 Session

    user_id = session.get("user_id")
    session_version = session.get("session_version")

    # 11-3. 確認使用者已登入

    if user_id is None:

        session.clear()

        return password_response(
            False,
            "請先登入",
            401
        )

    # 11-4. 驗證 Session 格式

    if (
        type(user_id) is not int
        or user_id < 1
        or user_id > 9223372036854775807
        or type(session_version) is not int
        or session_version < 1
    ):

        session.clear()

        return password_response(
            False,
            "登入狀態已失效，請重新登入",
            401
        )

    db = None

    try:

        # 11-5. 連線至資料庫

        db = get_db()

        # 11-6. 查詢使用者資料

        user = db.execute(
            """
            SELECT
                id,
                password_hash,
                is_active,
                session_version
            FROM users
            WHERE id = ?
            """,
            (user_id,)
        ).fetchone()

        # 11-7. 確認使用者存在

        if user is None:

            session.clear()

            return password_response(
                False,
                "登入狀態已失效，請重新登入",
                401
            )

        # 11-8. 確認帳號已啟用

        if user["is_active"] != 1:

            session.clear()

            return password_response(
                False,
                "此帳號已停用",
                403
            )

        # 11-9. 驗證 Session Version

        database_version = user["session_version"]

        if (
            type(database_version) is not int
            or database_version < 1
            or session_version != database_version
        ):

            session.clear()

            return password_response(
                False,
                "登入狀態已失效，請重新登入",
                401
            )

        # 11-10. 確認 JSON 格式

        if not request.is_json:

            return password_response(
                False,
                "請使用 JSON 格式傳送資料",
                415
            )

        data = request.get_json(silent=True)

        if not isinstance(data, dict):

            return password_response(
                False,
                "無效的 JSON 資料",
                400
            )

        # 11-11. 取得密碼欄位

        old_password = data.get("old_password")
        new_password = data.get("new_password")
        confirm_password = data.get("confirm_password")

        required_fields = {
            "old_password": old_password,
            "new_password": new_password,
            "confirm_password": confirm_password
        }

        # 11-12. 驗證必要欄位及型態

        for field, value in required_fields.items():

            if value is None:

                return password_response(
                    False,
                    f"缺少必要欄位：{field}",
                    400
                )

            if not isinstance(value, str):

                return password_response(
                    False,
                    f"{field} 格式錯誤",
                    400
                )

        # 11-13. 驗證原密碼基本格式

        if not old_password.strip():

            return password_response(
                False,
                "原密碼不得為空白",
                400
            )

        if len(old_password) > MAX_LOGIN_PASSWORD_LENGTH:

            return password_response(
                False,
                "原密碼不得超過 128 個字元",
                400
            )

        # 11-14. 驗證原密碼

        password_correct = verify_password(
            user["password_hash"],
            old_password
        )

        if not password_correct:

            # 原密碼錯誤不清除有效 Session
            # 獨立頻率限制於 STEP 13 實作

            return password_response(
                False,
                "原密碼錯誤",
                401
            )

        # 11-15. 驗證新密碼格式

        is_valid, message = validate_password(
            new_password
        )

        if not is_valid:

            return password_response(
                False,
                message,
                400
            )

        # 11-16. 驗證確認密碼

        if new_password != confirm_password:

            return password_response(
                False,
                "兩次輸入的新密碼不一致",
                400
            )

        # 11-17. 禁止新舊密碼相同

        if new_password == old_password:

            return password_response(
                False,
                "新密碼不得與原密碼相同",
                400
            )

        # 11-18. 避免 SQLite 整數版本溢位

        if database_version >= 9223372036854775807:

            return password_response(
                False,
                "帳號版本異常，請聯絡系統管理員",
                500
            )

        # 11-19. 產生新的密碼雜湊

        new_password_hash = hash_password(
            new_password
        )

        # 11-20. 原子性更新密碼及 Session Version
        # 同時確認帳號狀態及原密碼雜湊
        # 未被其他請求修改

        cursor = db.execute(
            """
            UPDATE users
            SET
                password_hash = ?,
                updated_at = CURRENT_TIMESTAMP,
                session_version = session_version + 1
            WHERE id = ?
              AND password_hash = ?
              AND session_version = ?
              AND is_active = 1
            """,
            (
                new_password_hash,
                user_id,
                user["password_hash"],
                database_version
            )
        )

        # 11-21. 確認資料更新成功

        if cursor.rowcount != 1:

            db.rollback()

            session.clear()

            return password_response(
                False,
                "帳號狀態已變更，請重新登入",
                401
            )

        # 11-22. 儲存資料庫變更

        db.commit()

        # 11-23. 清除目前裝置的 Session
        # 其他裝置的舊版本將在下次驗證時失效

        session.clear()

        # 11-24. 回傳修改成功

        return password_response(
            True,
            "修改密碼成功，請重新登入",
            200
        )

    # 11-25. 資料庫錯誤處理

    except sqlite3.Error:

        if db is not None:
            db.rollback()

        return password_response(
            False,
            "修改密碼失敗，資料庫發生錯誤",
            500
        )
