
import re
import sqlite3

from flask import Blueprint, request
from db import get_db

# 沿用原本的收藏功能登入驗證
from routes.favorites import login_required, respond


# ==========================================
# 1. Blueprint 設定
# ==========================================

favorite_groups_bp = Blueprint(
    "favorite_groups",
    __name__,
    url_prefix="/api/favorite-groups"
)


# ==========================================
# 2. 共用驗證功能
# ==========================================

def valid_id(value):
    return (
        type(value) is int
        and 1 <= value <= 9223372036854775807
    )


def validate_group(data):

    if not isinstance(data, dict):
        return None, None, "無效的 JSON 資料"

    name = data.get("name")
    color = data.get("color", "#287747")

    if not isinstance(name, str):
        return None, None, "分組名稱格式錯誤"

    name = name.strip()

    if not 1 <= len(name) <= 50:
        return None, None, "分組名稱須為 1 至 50 個字元"

    if (
        not isinstance(color, str)
        or not re.fullmatch(r"#[0-9A-Fa-f]{6}", color)
    ):
        return None, None, "分組顏色格式錯誤"

    return name, color.upper(), None


def get_owned_group(db, user_id, group_id):

    if not valid_id(group_id):
        return None

    return db.execute("""
        SELECT *
        FROM favorite_groups
        WHERE id = ?
          AND user_id = ?
    """, (group_id, user_id)).fetchone()


# ==========================================
# 3. 查看所有收藏分組
# GET /api/favorite-groups
# ==========================================

@favorite_groups_bp.route("", methods=["GET"])
@login_required
def get_groups(user_id):

    db = get_db()

    rows = db.execute("""
        SELECT
            g.id,
            g.name,
            g.color,
            g.created_at,
            g.updated_at,
            COUNT(i.favorite_id) AS course_count
        FROM favorite_groups AS g

        LEFT JOIN favorite_group_items AS i
            ON g.id = i.group_id
            AND g.user_id = i.user_id

        WHERE g.user_id = ?

        GROUP BY g.id

        ORDER BY g.created_at ASC, g.id ASC
    """, (user_id,)).fetchall()

    groups = [dict(row) for row in rows]

    return respond(
        True,
        "取得分組成功",
        total=len(groups),
        data=groups
    )


# ==========================================
# 4. 新增收藏分組
# POST /api/favorite-groups
# ==========================================

@favorite_groups_bp.route("", methods=["POST"])
@login_required
def create_group(user_id):

    if not request.is_json:
        return respond(False, "請使用 JSON 格式", 415)

    data = request.get_json(silent=True)

    name, color, error = validate_group(data)

    if error:
        return respond(False, error, 400)

    db = get_db()

    try:

        cursor = db.execute("""
            INSERT INTO favorite_groups (
                user_id, name, color
            )
            VALUES (?, ?, ?)
        """, (user_id, name, color))

        group_id = cursor.lastrowid

        db.commit()

        return respond(
            True,
            "分組建立成功",
            201,
            data={
                "id": group_id,
                "name": name,
                "color": color,
                "course_count": 0
            }
        )

    except sqlite3.IntegrityError:

        db.rollback()

        return respond(False, "分組名稱重複或資料不符規定", 409)

    except sqlite3.Error:

        db.rollback()

        return respond(False, "建立分組失敗", 500)


# ==========================================
# 5. 修改分組名稱及顏色
# PUT /api/favorite-groups/<group_id>
# ==========================================

@favorite_groups_bp.route(
    "/<int:group_id>",
    methods=["PUT"]
)
@login_required
def update_group(user_id, group_id):

    if not request.is_json:
        return respond(False, "請使用 JSON 格式", 415)

    data = request.get_json(silent=True)

    name, color, error = validate_group(data)

    if error:
        return respond(False, error, 400)

    db = get_db()

    if not get_owned_group(db, user_id, group_id):
        return respond(False, "找不到此分組", 404)

    try:

        cursor = db.execute("""
            UPDATE favorite_groups
            SET name = ?,
                color = ?,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
              AND user_id = ?
        """, (name, color, group_id, user_id))

        if cursor.rowcount == 0:
            db.rollback()
            return respond(False, "找不到此分組", 404)

        db.commit()

        return respond(
            True,
            "分組修改成功",
            data={
                "id": group_id,
                "name": name,
                "color": color
            }
        )

    except sqlite3.IntegrityError:

        db.rollback()

        return respond(False, "分組名稱重複或資料不符規定", 409)

    except sqlite3.Error:

        db.rollback()

        return respond(False, "修改分組失敗", 500)


# ==========================================
# 6. 刪除收藏分組
# DELETE /api/favorite-groups/<group_id>
# ==========================================

@favorite_groups_bp.route(
    "/<int:group_id>",
    methods=["DELETE"]
)
@login_required
def delete_group(user_id, group_id):

    if not valid_id(group_id):
        return respond(False, "分組編號錯誤", 400)

    db = get_db()

    try:

        cursor = db.execute("""
            DELETE FROM favorite_groups
            WHERE id = ?
              AND user_id = ?
        """, (group_id, user_id))

        if cursor.rowcount == 0:
            db.rollback()
            return respond(False, "找不到此分組", 404)

        db.commit()

        return respond(
            True,
            "分組已刪除，原有收藏課程仍保留"
        )

    except sqlite3.Error:

        db.rollback()

        return respond(False, "刪除分組失敗", 500)


# ==========================================
# 7. 查詢指定分組內的課程
# GET /api/favorite-groups/<group_id>/courses
# ==========================================

@favorite_groups_bp.route(
    "/<int:group_id>/courses",
    methods=["GET"]
)
@login_required
def get_group_courses(user_id, group_id):

    db = get_db()

    group = get_owned_group(
        db, user_id, group_id
    )

    if group is None:
        return respond(False, "找不到此分組", 404)

    rows = db.execute("""
        SELECT
            c.*,
            f.id AS favorite_id,
            i.created_at AS added_at

        FROM favorite_group_items AS i

        INNER JOIN favorites AS f
            ON i.favorite_id = f.id
            AND i.user_id = f.user_id

        INNER JOIN courses AS c
            ON f.course_id = c.id

        WHERE i.group_id = ?
          AND i.user_id = ?

        ORDER BY i.created_at DESC, f.id DESC

    """, (group_id, user_id)).fetchall()

    courses = [dict(row) for row in rows]

    return respond(
        True,
        "取得分組課程成功",
        group=dict(group),
        total=len(courses),
        data=courses
    )


# ==========================================
# 8. 將收藏課程加入分組
# POST /api/favorite-groups/<group_id>/courses
# ==========================================

@favorite_groups_bp.route(
    "/<int:group_id>/courses",
    methods=["POST"]
)
@login_required
def add_group_courses(user_id, group_id):

    if not request.is_json:
        return respond(False, "請使用 JSON 格式", 415)

    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return respond(False, "無效的 JSON 資料", 400)

    course_ids = data.get("course_ids")

    # 支援一次加入多門收藏課程
    if (
        not isinstance(course_ids, list)
        or not 1 <= len(course_ids) <= 100
        or not all(valid_id(i) for i in course_ids)
    ):
        return respond(False, "課程編號清單格式錯誤", 400)

    # 移除重複編號
    course_ids = list(dict.fromkeys(course_ids))

    db = get_db()

    try:

        db.execute("BEGIN IMMEDIATE")

        if not get_owned_group(db, user_id, group_id):
            db.rollback()
            return respond(False, "找不到此分組", 404)

        added = 0
        skipped = 0

        for course_id in course_ids:

            favorite = db.execute("""
                SELECT id
                FROM favorites
                WHERE user_id = ?
                  AND course_id = ?
            """, (user_id, course_id)).fetchone()

            # 必須先收藏才能加入分組
            if favorite is None:

                db.rollback()

                return respond(
                    False,
                    f"課程 {course_id} 尚未收藏",
                    400
                )

            cursor = db.execute("""
                INSERT INTO favorite_group_items (
                    group_id,
                    favorite_id,
                    user_id
                )
                VALUES (?, ?, ?)

                ON CONFLICT(group_id, favorite_id)
                DO NOTHING

            """, (
                group_id,
                favorite["id"],
                user_id
            ))

            if cursor.rowcount == 1:
                added += 1
            else:
                skipped += 1

        db.commit()

        return respond(
            True,
            "課程分組設定完成",
            201 if added else 200,
            added=added,
            skipped=skipped
        )

    except sqlite3.Error:

        db.rollback()

        return respond(False, "加入分組失敗", 500)


# ==========================================
# 9. 將課程移出分組
# DELETE /api/favorite-groups/<group_id>/courses/<course_id>
# ==========================================

@favorite_groups_bp.route(
    "/<int:group_id>/courses/<int:course_id>",
    methods=["DELETE"]
)
@login_required
def remove_group_course(
    user_id, group_id, course_id
):

    if not valid_id(group_id) or not valid_id(course_id):
        return respond(False, "編號格式錯誤", 400)

    db = get_db()

    try:

        cursor = db.execute("""
            DELETE FROM favorite_group_items

            WHERE group_id = ?
              AND user_id = ?

              AND favorite_id IN (
                  SELECT id
                  FROM favorites
                  WHERE user_id = ?
                    AND course_id = ?
              )

        """, (
            group_id,
            user_id,
            user_id,
            course_id
        ))

        if cursor.rowcount == 0:

            db.rollback()

            return respond(
                False,
                "找不到此分組課程",
                404
            )

        db.commit()

        return respond(
            True,
            "課程已移出分組，原有收藏仍保留"
        )

    except sqlite3.Error:

        db.rollback()

        return respond(False, "移除分組課程失敗", 500)
