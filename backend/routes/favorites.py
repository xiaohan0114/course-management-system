
import sqlite3
from functools import wraps
from flask import Blueprint, jsonify, request, session
from db import get_db


# ==========================================
# 1. Blueprint 設定
# ==========================================

favorites_bp = Blueprint(
    "favorites",
    __name__,
    url_prefix="/api/favorites"
)


# ==========================================
# 2. 統一回應格式
# ==========================================

def respond(success, message, status=200, **kwargs):
    response = jsonify({
        "success": success,
        "message": message,
        **kwargs
    })

    response.headers["Cache-Control"] = "no-store"

    return response, status


# ==========================================
# 3. 登入狀態驗證
# ==========================================

def login_required(func):

    @wraps(func)
    def wrapper(*args, **kwargs):

        user_id = session.get("user_id")
        session_version = session.get("session_version")

        if user_id is None:
            return respond(False, "請先登入", 401)

        if (
            type(user_id) is not int
            or not 1 <= user_id <= 9223372036854775807
            or type(session_version) is not int
            or session_version < 1
        ):
            session.clear()
            return respond(False, "登入狀態已失效", 401)

        try:
            db = get_db()

            user = db.execute("""
                SELECT id, is_active, session_version
                FROM users
                WHERE id = ?
            """, (user_id,)).fetchone()

            if user is None:
                session.clear()
                return respond(False, "使用者不存在", 401)

            if user["is_active"] != 1:
                session.clear()
                return respond(False, "此帳號已停用", 403)

            if (
                type(user["session_version"]) is not int
                or user["session_version"] != session_version
            ):
                session.clear()
                return respond(False, "請重新登入", 401)

            return func(user_id, *args, **kwargs)

        except sqlite3.Error:
            return respond(False, "資料庫操作失敗", 500)

    return wrapper


# ==========================================
# 4. 查詢個人收藏
# GET /api/favorites
# ==========================================

@favorites_bp.route("", methods=["GET"])
@login_required
def get_favorites(user_id):

    db = get_db()

    rows = db.execute("""
        SELECT
            courses.*,
            favorites.id AS favorite_id,
            favorites.created_at AS favorited_at
        FROM favorites
        INNER JOIN courses
            ON favorites.course_id = courses.id
        WHERE favorites.user_id = ?
        ORDER BY favorites.created_at DESC,
                 favorites.id DESC
    """, (user_id,)).fetchall()

    courses = [dict(row) for row in rows]

    return respond(
        True,
        "取得收藏清單成功",
        total=len(courses),
        data=courses
    )


# ==========================================
# 5. 新增課程收藏
# POST /api/favorites
# ==========================================

@favorites_bp.route("", methods=["POST"])
@login_required
def add_favorite(user_id):

    if not request.is_json:
        return respond(False, "請使用 JSON 格式", 415)

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return respond(False, "無效的 JSON 資料", 400)

    course_id = data.get("course_id")

    if (
        type(course_id) is not int
        or not 1 <= course_id <= 9223372036854775807
    ):
        return respond(False, "課程編號格式錯誤", 400)

    db = get_db()

    try:
        course = db.execute("""
            SELECT id, course_name
            FROM courses
            WHERE id = ?
        """, (course_id,)).fetchone()

        if course is None:
            return respond(False, "找不到此課程", 404)

        cursor = db.execute("""
            INSERT INTO favorites (user_id, course_id)
            VALUES (?, ?)
            ON CONFLICT(user_id, course_id) DO NOTHING
        """, (user_id, course_id))

        if cursor.rowcount == 0:
            db.rollback()
            return respond(False, "此課程已收藏", 409)

        db.commit()

        return respond(
            True,
            "收藏成功",
            201,
            data={
                "course_id": course_id,
                "course_name": course["course_name"]
            }
        )

    except sqlite3.Error:
        db.rollback()
        return respond(False, "收藏失敗", 500)


# ==========================================
# 6. 取消課程收藏
# DELETE /api/favorites/<course_id>
# ==========================================

@favorites_bp.route("/<int:course_id>", methods=["DELETE"])
@login_required
def remove_favorite(user_id, course_id):

    if not 1 <= course_id <= 9223372036854775807:
        return respond(False, "課程編號格式錯誤", 400)

    db = get_db()

    try:
        cursor = db.execute("""
            DELETE FROM favorites
            WHERE user_id = ?
              AND course_id = ?
        """, (user_id, course_id))

        if cursor.rowcount == 0:
            db.rollback()
            return respond(False, "找不到此收藏紀錄", 404)

        db.commit()

        return respond(True, "已取消收藏")

    except sqlite3.Error:
        db.rollback()
        return respond(False, "取消收藏失敗", 500)


# ==========================================
# 7. 檢查課程是否已收藏
# GET /api/favorites/check/<course_id>
# ==========================================

@favorites_bp.route("/check/<int:course_id>", methods=["GET"])
@login_required
def check_favorite(user_id, course_id):

    if not 1 <= course_id <= 9223372036854775807:
        return respond(False, "課程編號格式錯誤", 400)

    db = get_db()

    favorite = db.execute("""
        SELECT id
        FROM favorites
        WHERE user_id = ?
          AND course_id = ?
    """, (user_id, course_id)).fetchone()

    return respond(
        True,
        "查詢成功",
        course_id=course_id,
        is_favorite=favorite is not None
    )


# ==========================================
# 8. 統計收藏課程數量
# GET /api/favorites/count
# ==========================================

@favorites_bp.route("/count", methods=["GET"])
@login_required
def count_favorites(user_id):

    db = get_db()

    total = db.execute("""
        SELECT COUNT(*) AS total
        FROM favorites
        WHERE user_id = ?
    """, (user_id,)).fetchone()["total"]

    return respond(
        True,
        "取得收藏數量成功",
        total=total
    )
