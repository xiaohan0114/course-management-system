import json

from flask import Blueprint, jsonify, request
from db import get_db
from config import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE


# 建立課程查詢 Blueprint
courses_bp = Blueprint(
    "courses",
    __name__,
    url_prefix="/api/courses"
)


# 支援的篩選欄位
FILTER_COLUMNS = [
    "course_type",
    "class_day",
    "class_period",
    "timetable_name",
    "credits",
    "classroom"
]


# 包含多個值的欄位
MULTI_VALUE_COLUMNS = [
    "class_period",
    "classroom"
]


# 支援的排序欄位
SORT_COLUMNS = [
    "id",
    "course_code",
    "course_name",
    "teacher_name",
    "credits"
]


# ==========================================
# 1. 課程列表、搜尋、篩選、排序及分頁
# ==========================================

@courses_bp.route("", methods=["GET"])
def get_courses():
    return query_courses(request.args)


def query_courses(args, *, timetable_names=None, course_ids=None, paginate=True):
    db = get_db()

    # 取得搜尋關鍵字
    keyword = args.get("keyword", "").strip()

    # 取得分頁參數
    page = args.get("page", 1, type=int)

    page_size = args.get(
        "page_size",
        DEFAULT_PAGE_SIZE,
        type=int
    )

    page = max(1, page)
    page_size = max(1, min(page_size, MAX_PAGE_SIZE))

    # 取得排序參數
    sort_by = args.get("sort_by", "id")

    sort_order = args.get(
        "sort_order", "asc"
    ).lower()

    # 驗證排序欄位
    if sort_by not in SORT_COLUMNS:
        return jsonify({
            "success": False,
            "message": "不支援的排序欄位"
        }), 400

    # 驗證排序方向
    if sort_order not in ["asc", "desc"]:
        return jsonify({
            "success": False,
            "message": "排序方向必須為 asc 或 desc"
        }), 400

    conditions = []
    params = []
    if course_ids is not None:
        conditions.append("id IN (SELECT value FROM json_each(?))")
        params.append(json.dumps(course_ids))

    # --------------------------------------
    # 關鍵字模糊搜尋
    # --------------------------------------

    if keyword:

        search_value = f"%{keyword}%"

        conditions.append("""
            (
                course_name LIKE ?
                OR teacher_name LIKE ?
                OR course_code LIKE ?
            )
        """)

        params.extend([
            search_value,
            search_value,
            search_value
        ])

    # --------------------------------------
    # 單選及複選篩選
    # --------------------------------------

    for column in FILTER_COLUMNS:

        use_timetable_names = column == "timetable_name" and timetable_names is not None
        values = timetable_names if use_timetable_names else args.getlist(column)
        if use_timetable_names and not values:
            conditions.append("0")
            continue

        # 移除空白及重複值
        values = list(dict.fromkeys(
            value.strip()
            for value in values
            if value.strip()
        ))

        if not values:
            continue

        # 限制單一欄位的篩選數量
        if not use_timetable_names and len(values) > 100:
            return jsonify({
                "success": False,
                "message": f"{column} 篩選條件過多"
            }), 400

        # 學分必須為非負整數
        if column == "credits":

            try:
                values = [int(value) for value in values]

                if any(value < 0 for value in values):
                    raise ValueError

            except ValueError:
                return jsonify({
                    "success": False,
                    "message": "學分必須為非負整數"
                }), 400

        # 驗證星期
        if column == "class_day":

            if any(value not in [
                "1", "2", "3", "4", "5", "6", "7"
            ] for value in values):

                return jsonify({
                    "success": False,
                    "message": "星期必須介於 1 至 7"
                }), 400

        # 驗證節次
        if column == "class_period":

            if any(
                value not in [
                    str(n) for n in range(1, 15)
                ]
                for value in values
            ):
                return jsonify({
                    "success": False,
                    "message": "節次必須介於 1 至 14"
                }), 400

        # ----------------------------------
        # 節次及教室：個別值包含查詢
        # ----------------------------------

        if column in MULTI_VALUE_COLUMNS:

            sub_conditions = []

            for value in values:

                sub_conditions.append(
                    f"""
                    INSTR(
                        ',' || REPLACE({column}, ' ', '') || ',',
                        ?
                    ) > 0
                    """
                )

                params.append(
                    f",{value.replace(' ', '')},"
                )

            conditions.append(
                "(" + " OR ".join(sub_conditions) + ")"
            )

        # ----------------------------------
        # 其他欄位：完整值比對
        # ----------------------------------

        else:

            placeholders = ",".join(
                ["?"] * len(values)
            )

            conditions.append(
                f"{column} IN ({placeholders})"
            )

            params.extend(values)

    # 組合 WHERE 條件
    where_clause = ""

    if conditions:
        where_clause = (
            " WHERE " + " AND ".join(conditions)
        )

    query_sql = f"""
        SELECT id, course_code, teacher_name, course_name, credits, class_weeks, course_type,
               classroom, class_day, class_period, timetable_name, created_at
        FROM published_courses
        {where_clause}
        ORDER BY {sort_by} {sort_order}, id ASC
    """

    if not paginate:
        courses = [dict(row) for row in db.execute(query_sql, params)]
        return jsonify({"success": True, "total": len(courses), "data": courses})

    # 查詢符合條件的總筆數
    count_sql = f"""
        SELECT COUNT(*) AS total
        FROM published_courses
        {where_clause}
    """

    total = db.execute(
        count_sql,
        params
    ).fetchone()["total"]

    # 計算總頁數
    total_pages = (
        total + page_size - 1
    ) // page_size

    # 避免超出頁數範圍
    page = min(page, max(1, total_pages))

    # 計算資料起始位置
    offset = (page - 1) * page_size

    # 查詢課程資料
    rows = db.execute(
        query_sql + " LIMIT ? OFFSET ?",
        params + [page_size, offset]
    ).fetchall()

    courses = [dict(row) for row in rows]

    return jsonify({
        "success": True,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
        "data": courses
    })


# ==========================================
# 2. 查詢單筆課程詳細資料
# ==========================================

def find_course(course_id):
    return get_db().execute("""
        SELECT id, course_code, teacher_name, course_name, credits, class_weeks, course_type,
               classroom, class_day, class_period, timetable_name, created_at, full_course_code, class_group
        FROM published_courses
        WHERE id = ?
    """, (course_id,)).fetchone()


@courses_bp.route("/<int:course_id>", methods=["GET"])
def get_course_detail(course_id):
    course = find_course(course_id)

    if course is None:

        return jsonify({
            "success": False,
            "message": "找不到此課程"
        }), 404

    return jsonify({
        "success": True,
        "data": dict(course)
    })


# ==========================================
# 3. 自動取得篩選選項
# ==========================================

@courses_bp.route("/filters", methods=["GET"])
def get_filters():

    db = get_db()

    filters = {}

    for column in FILTER_COLUMNS:

        rows = db.execute(f"""
            SELECT DISTINCT {column}
            FROM published_courses
            WHERE {column} IS NOT NULL
            AND {column} != ''
            ORDER BY {column}
        """).fetchall()

        values = [row[column] for row in rows]

        # ----------------------------------
        # 拆分節次及教室
        # ----------------------------------

        if column in MULTI_VALUE_COLUMNS:

            unique_values = set()

            for value in values:

                for item in str(value).split(","):

                    item = item.strip()

                    if item:
                        unique_values.add(item)

            # 節次依照數字排序
            if column == "class_period":

                values = sorted(
                    unique_values,
                    key=lambda value: (
                        not value.isdigit(),
                        int(value) if value.isdigit()
                        else value
                    )
                )

            # 教室依照名稱排序
            else:

                values = sorted(unique_values)

        filters[column] = values

    return jsonify({
        "success": True,
        "data": filters
    })


# ==========================================
# 4. 查詢課程總數
# ==========================================

@courses_bp.route("/count", methods=["GET"])
def get_course_count():

    db = get_db()

    total = db.execute("""
        SELECT COUNT(*) AS total
        FROM published_courses
    """).fetchone()["total"]

    return jsonify({
        "success": True,
        "total": total
    })
