import json
import re
from io import BytesIO
from itertools import combinations, count

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter
from werkzeug.datastructures import MultiDict

from course_metadata import COURSE_TYPES, CONTENT_TYPES, DIVISIONS, get_course_metadata, matching_course_ids
from course_progress import mark_course_progress
from course_times import PERIOD_TIMES, meeting_weeks, schedule_conflicts, scheduled_periods, weeks_overlap
from recommendations import comparison_records, recommendation_page
from db import get_db
from routes.account_pages import STAFF_HOME, form_token, valid_form_token
from routes.auth import get_profile, login_account, logout
from routes.courses import find_course, query_courses


portal = Blueprint("portal", __name__)
DAYS = dict(zip("1234567", ("一", "二", "三", "四", "五", "六", "日")))
DEPARTMENTS = {
    "資訊管理系": ("資",),
    "護理系": ("護",),
    "嬰幼兒保育系": ("幼", "嬰"),
    "長期照護系": ("長",),
    "健康事業管理系": ("健",),
    "休閒產業與健康促進系": ("休",),
    "運動保健系": ("運",),
    "生死與健康心理諮商系": ("生",),
    "語言治療與聽力系": ("語", "聽"),
    "護理助產及婦女健康系": ("助",),
    "醫護教育暨數位學習系": ("醫",),
    "高齡健康照護系": ("高",),
}
PROGRAMS = {"四技": "四", "二技": "二"}
GRADES = {value: f"{value}年級" for value in "一二三四"}
FOUR_YEAR_GRADES = {"三", "四"}
GRADE_DIGITS = str.maketrans("1234", "一二三四")
SEARCH_FIELDS = ("keyword", "department", "program", "grade", "class_day", "course_type",
                 "division", "content_type", "period_from", "period_to")
MULTI_FILTERS = {"department": DEPARTMENTS, "grade": GRADES, "class_day": DAYS,
                 "course_type": COURSE_TYPES, "division": DIVISIONS, "content_type": CONTENT_TYPES}
# 課表代碼的年級可能以國字或數字表示，例如資四一A、嬰日二20。
TIMETABLE_PROGRAM = re.compile(r"^(?:[休健助嬰幼生聽語護資運醫長高智])?[日夜]?([四二])([一二三四1-4])?")
STUDENT_ENDPOINTS = {
    "portal.library", "portal.update_list", "portal.schedule_slot", "portal.clear_schedule",
    "portal.edit_schedule", "portal.new_schedule", "portal.save_schedule", "portal.view_schedule_record",
    "portal.update_schedule_record", "portal.recommendations",
}
SNAPSHOT_FIELDS = ("id", "course_code", "course_name", "timetable_name", "credits",
                   "class_day", "class_period", "class_weeks")
DUPLICATE_SCHEDULE_NAME = "已有同名的預排課表，請使用不同名稱。"


def matching_timetables(departments, program, grades):
    prefixes = tuple(prefix for department in departments for prefix in DEPARTMENTS[department])
    names = []
    rows = get_db().execute("SELECT DISTINCT timetable_name FROM published_courses WHERE timetable_name IS NOT NULL")
    for row in rows:
        name = row["timetable_name"]
        match = TIMETABLE_PROGRAM.match(name)
        if prefixes and not name.startswith(prefixes):
            continue
        if program and (not match or match[1] != PROGRAMS[program]):
            continue
        if grades:
            if not match or not match[2]:
                continue
            grade = match[2].translate(GRADE_DIGITS)
            if grade not in grades:
                continue
            if match[1] == PROGRAMS["二技"] and grade in FOUR_YEAR_GRADES:
                continue
        names.append(name)
    return names


def course_time_ranges(class_period):
    values = [value.strip() for value in (class_period or "").split(",")]
    if not all(value.isascii() and value.isdecimal() for value in values):
        return ""
    ranges = []
    for period in sorted({int(value) for value in values}):
        if not 1 <= period <= len(PERIOD_TIMES):
            return ""
        if ranges and period == ranges[-1][1] + 1:
            ranges[-1][1] = period
        else:
            ranges.append([period, period])
    return "、".join(f"{PERIOD_TIMES[first - 1][0]}–{PERIOD_TIMES[last - 1][1]}"
                    for first, last in ranges)


@portal.before_request
def load_student():
    g.list_json = (
        request.endpoint in {"portal.update_list", "portal.schedule_slot"}
        and request.accept_mimetypes.best == "application/json"
    )
    g.student = None
    if "user_id" in session:
        response, status = get_profile()
        if status == 200:
            profile = response.get_json()["data"]
            g.staff_home = STAFF_HOME.get(profile.get("role"))
            if profile.get("role", "student") == "student":
                g.student = profile
        elif status >= 500:
            abort(status)

    if request.endpoint in STUDENT_ENDPOINTS and not g.student:
        if g.list_json:
            return jsonify(message="登入已失效，請重新登入。"), 401
        flash("請先以學號登入。", "error")
        return redirect(url_for("portal.search"), code=303)
    if request.method == "POST" and not valid_form_token():
        if g.list_json:
            return jsonify(message="表單已失效，請重新開啟頁面後再操作。"), 400
        flash("表單已失效，請重新操作。", "error")
        return redirect(url_for("portal.search"), code=303)


@portal.after_request
def prevent_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


def render_portal(view, **context):
    return render_template(
        "portal.html", view=view, student=g.student, csrf_token=form_token(),
        days=DAYS, **context,
    )


def completed_course_ids(student_id):
    db = get_db()
    table = db.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'student_course_records'"
    ).fetchone()
    if not table:
        return set()
    rows = db.execute("""
        SELECT DISTINCT course_id FROM student_course_records
        WHERE student_id = ? AND mapping_status = 'matched'
          AND completion_status = 'completed' AND course_id IS NOT NULL
    """, (student_id,)).fetchall()
    return {row["course_id"] for row in rows}


def search_link_args(*, page=None):
    filters = {
        key: values for key in SEARCH_FIELDS
        if (values := [value for value in request.args.getlist(key) if value])
    }
    if page is None:
        page = request.args.get("page", 1, type=int)
    if page > 1:
        filters["page"] = page
    return filters


def export_courses(courses):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "搜尋結果"
    sheet.append(("課程代碼", "課程名稱", "課表名稱", "教師", "學分", "課別",
                  "上課星期", "上課節次", "上課時間", "上課週次", "教室"))
    for row_number, course in enumerate(courses, 2):
        day = DAYS.get(course["class_day"])
        course_type = course["course_type"]
        values = (
            str(course["course_code"]), course["course_name"], course["timetable_name"],
            course["teacher_name"], course["credits"],
            course_type.split("(", 1)[0] if course_type else None,
            f"星期{day}" if day else None, course["class_period"], course["time_ranges"],
            course["class_weeks"], course["classroom"],
        )
        sheet.append(values)
        # Write course text as text, even if it starts with "=".
        for column_number, value in enumerate(values, 1):
            if isinstance(value, str):
                sheet.cell(row_number, column_number).data_type = "s"

    heading_fill = PatternFill("solid", fgColor="236246")
    heading_font = Font(bold=True, color="FFFFFF")
    for cell in sheet[1]:
        cell.fill = heading_fill
        cell.font = heading_font
    for index, width in enumerate((14, 32, 22, 24, 9, 16, 13, 15, 25, 18, 16), 1):
        sheet.column_dimensions[get_column_letter(index)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return send_file(output, as_attachment=True, download_name="課程搜尋結果.xlsx")


@portal.get("/")
@portal.get("/courses/export", endpoint="export_search", defaults={"export": True})
def search(export=False):
    if getattr(g, "staff_home", None):
        return redirect(url_for(g.staff_home), code=303)
    query = {key: request.args.get(key, "") for key in SEARCH_FIELDS}
    for key, options in MULTI_FILTERS.items():
        query[key] = list(dict.fromkeys(value for value in request.args.getlist(key) if value in options))
    period_limit = len(PERIOD_TIMES)
    start = request.args.get("period_from", 1, type=int)
    end = request.args.get("period_to", period_limit, type=int)
    start, end = sorted((max(1, min(start, period_limit)), max(1, min(end, period_limit))))
    query["period_from"], query["period_to"] = start, end
    if query["program"] not in PROGRAMS:
        query["program"] = ""
    if query["program"] == "二技":
        query["grade"] = [value for value in query["grade"] if value not in FOUR_YEAR_GRADES]

    args = MultiDict({
        "keyword": query["keyword"], "class_day": query["class_day"],
        "page": request.args.get("page", 1, type=int),
    })
    for label in query["course_type"]:
        group = "系所" if label.startswith("專業") else "通識"
        args.add("course_type", label)
        args.add("course_type", f"{label}({group})")
    if (start, end) != (1, period_limit):
        args.setlist("class_period", [str(period) for period in range(start, end + 1)])

    departments, program, grades = (query[key] for key in ("department", "program", "grade"))
    names = matching_timetables(departments, program, grades) if departments or program or grades else None
    course_ids = None
    if query["division"] or query["content_type"]:
        rows = get_db().execute(
            "SELECT id, course_code, course_name, timetable_name, class_day, class_period FROM published_courses"
        )
        course_ids = matching_course_ids(rows, query["division"], query["content_type"])
        if course_ids is None:
            if export:
                return jsonify(message="尚未載入部別與課程內容分類資料。"), 503
            flash("尚未載入部別與課程內容分類資料，請清除這兩項條件後再查詢。", "error")
            course_ids = []
    result = query_courses(args, timetable_names=names, course_ids=course_ids, paginate=not export)
    if isinstance(result, tuple):
        response, status = result
        if export:
            return response, status
        courses = dict(data=[], total=0, page=1, total_pages=0)
        flash(response.get_json()["message"], "error")
    else:
        courses, status = result.get_json(), 200
        for course in courses["data"]:
            course["time_ranges"] = course_time_ranges(course["class_period"])
        if export:
            return export_courses(courses["data"])
    course_filters = (
        ("department", "系所", [(name, name) for name in DEPARTMENTS]),
        ("program", "學制", [(name, name) for name in PROGRAMS]),
        ("grade", "年級", GRADES.items()),
        ("course_type", "課別", [(name, name) for name in COURSE_TYPES]),
        ("division", "部別", DIVISIONS.items()),
        ("content_type", "課程內容分類", [(name, name) for name in CONTENT_TYPES]),
    )
    day_filter = ("class_day", "上課星期", [(value, f"星期{day}") for value, day in DAYS.items()])
    show_student_actions = g.student and courses["data"]
    if show_student_actions:
        mark_course_progress(g.student["username"], courses["data"], completed_course_ids(g.student["id"]))
    favorite_ids = saved_course_ids("favorites") if show_student_actions else set()
    scheduled_ids = saved_course_ids("schedule") if show_student_actions else set()
    page, total_pages = courses["page"], courses["total_pages"]
    page_numbers = []
    if total_pages > 1:
        nearby_pages = range(max(1, page - 2), min(total_pages, page + 2) + 1)
        page_numbers = sorted({1, total_pages, *nearby_pages})
    results = dict(courses=courses, query=query, detail_query=search_link_args(page=page),
                   pagination_query=search_link_args(page=1), page_numbers=page_numbers,
                   favorite_ids=favorite_ids, scheduled_ids=scheduled_ids,
                   no_results=status == 200 and not courses["total"] and bool(request.args))
    if request.headers.get("X-Course-Results") == "1":
        return render_template("search_results_section.html", view="search", days=DAYS,
                               student=g.student, csrf_token=form_token(), **results), status
    return render_portal("search", course_filters=course_filters, day_filter=day_filter,
                         period_times=PERIOD_TIMES, **results), status


@portal.route("/recommendations", methods=["GET", "POST"])
def recommendations():
    return recommendation_page(
        student=g.student, render=render_portal, categories=COURSE_TYPES,
        drafts=saved_courses("schedule"), records_db=schedule_records_db(),
        favorite_ids=saved_course_ids("favorites"), days=DAYS, time_ranges=course_time_ranges,
    )


@portal.get("/courses/<int:course_id>")
def course_detail(course_id):
    record_id = request.args.get("record_id", type=int)
    source = request.args.get("source")
    return_label = "返回搜尋結果"
    return_url = url_for("portal.search", _anchor=f"course-{course_id}", **search_link_args())
    if record_id is not None:
        if not g.student:
            abort(404)
        record = get_schedule_record(schedule_records_db(), record_id)
        course = next((item for item in json.loads(record["courses"]) if item["id"] == course_id), None)
        return_url = url_for("portal.view_schedule_record", record_id=record_id)
        return_label = "返回已儲存的課表"
    else:
        course = find_course(course_id)
        if source == "favorites":
            return_url = url_for("portal.library", kind="favorites", _anchor=f"course-{course_id}")
            return_label = "返回收藏清單"
        elif source == "recommendations":
            return_url = url_for("portal.recommendations", page=request.args.get("page", 1, type=int))
            return_label = "返回個人化推薦"
        elif source == "schedule":
            return_url = url_for("portal.edit_schedule")
            return_label = "返回預排課表"

    status = 200 if course is not None else 404
    detail = dict(course=dict(course) if course is not None else None,
                  metadata=get_course_metadata(course) if course is not None else {},
                  times=course_time_ranges(course["class_period"]) if course is not None else "")
    if course is not None and get_db().execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='course_rules'"
    ).fetchone():
        detail["course_rules"] = get_db().execute("""
            SELECT rule_text FROM course_rules
            WHERE course_id = ? AND is_active = 1 ORDER BY id
        """, (course_id,)).fetchall()
    else:
        detail["course_rules"] = []
    if request.headers.get("X-Course-Detail") == "1":
        return render_template("course_detail.html", days=DAYS, **detail), status
    return render_portal("detail", return_url=return_url, return_label=return_label, **detail), status


@portal.post("/student-login")
def sign_in():
    result, status = login_account(request.form)
    if status != 200:
        flash(result.get_json()["message"], "login-error" if status == 401 else "error")
    else:
        role = get_profile()[0].get_json().get("data", {}).get("role")
        if role in STAFF_HOME:
            return redirect(url_for(STAFF_HOME[role]), code=303)
    return redirect(url_for("portal.search"), code=303)


@portal.post("/student-logout")
def sign_out():
    logout()
    flash("已登出。", "status")
    return redirect(url_for("portal.search"), code=303)


def lists_db():
    db = get_db()
    db.execute("""
        CREATE TABLE IF NOT EXISTS student_course_lists (
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
            kind TEXT NOT NULL CHECK (kind IN ('favorites', 'schedule')),
            PRIMARY KEY (user_id, course_id, kind)
        )
    """)
    return db


def saved_courses(kind):
    return lists_db().execute("""
        SELECT courses.* FROM student_course_lists
        JOIN courses ON courses.id = student_course_lists.course_id
        WHERE user_id = ? AND kind = ?
        ORDER BY courses.course_name, courses.id
    """, (g.student["id"], kind)).fetchall()


def saved_course_ids(kind):
    rows = lists_db().execute("""
        SELECT course_id FROM student_course_lists WHERE user_id = ? AND kind = ?
    """, (g.student["id"], kind))
    return {row["course_id"] for row in rows}


def schedule_records_db():
    db = get_db()
    db.execute("""
        CREATE TABLE IF NOT EXISTS schedule_records (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
            courses TEXT NOT NULL,
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    db.execute("""
        CREATE TABLE IF NOT EXISTS schedule_draft_sources (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            record_id INTEGER NOT NULL REFERENCES schedule_records(id) ON DELETE CASCADE
        )
    """)
    if not db.execute("""
        SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = 'schedule_records_unique_name'
    """).fetchone():
        with db:
            db.execute("BEGIN IMMEDIATE")
            duplicates = db.execute("""
                SELECT record.id, record.user_id, record.name
                FROM schedule_records AS record
                WHERE EXISTS (
                    SELECT 1 FROM schedule_records AS earlier
                    WHERE earlier.user_id = record.user_id AND earlier.id < record.id
                      AND earlier.name = record.name COLLATE NOCASE
                )
                ORDER BY record.id
            """).fetchall()
            for record in duplicates:
                for number in count(2):
                    suffix = f"（{number}）"
                    new_name = record["name"][:80 - len(suffix)] + suffix
                    if not db.execute("""
                        SELECT 1 FROM schedule_records WHERE user_id = ? AND name = ? COLLATE NOCASE
                    """, (record["user_id"], new_name)).fetchone():
                        break
                db.execute("UPDATE schedule_records SET name = ? WHERE id = ?", (new_name, record["id"]))
            db.execute("""
                CREATE UNIQUE INDEX IF NOT EXISTS schedule_records_unique_name
                ON schedule_records (user_id, name COLLATE NOCASE)
            """)
    return db


def set_draft_source(db, record_id):
    # The working schedule persists across logins, so keep its reference with it.
    db.execute("""
        INSERT INTO schedule_draft_sources (user_id, record_id) VALUES (?, ?)
        ON CONFLICT(user_id) DO UPDATE SET record_id = excluded.record_id
    """, (g.student["id"], record_id))


def clear_draft_source(db):
    db.execute("DELETE FROM schedule_draft_sources WHERE user_id = ?", (g.student["id"],))


def get_schedule_record(db, record_id):
    record = db.execute("""
        SELECT * FROM schedule_records WHERE id = ? AND user_id = ?
    """, (record_id, g.student["id"])).fetchone()
    if record is None:
        abort(404)
    return record


def schedule_records():
    rows = schedule_records_db().execute("""
        SELECT id, name, courses, datetime(created_at, '+8 hours') AS saved_at FROM schedule_records
        WHERE user_id = ? ORDER BY created_at DESC, id DESC
    """, (g.student["id"],))
    records = []
    for row in rows:
        courses = json.loads(row["courses"])
        records.append({
            "id": row["id"], "name": row["name"], "saved_at": row["saved_at"],
            "course_count": len(courses), "credits": sum(course["credits"] for course in courses),
        })
    return records


def clear_working_schedule(db):
    db.execute("""
        DELETE FROM student_course_lists WHERE user_id = ? AND kind = 'schedule'
    """, (g.student["id"],))


def has_schedule_changes(rows):
    if not rows:
        return False  # Empty schedules cannot be saved.
    reference = schedule_records_db().execute("""
        SELECT r.courses FROM schedule_records r
        LEFT JOIN schedule_draft_sources s ON s.user_id = r.user_id AND s.record_id = r.id
        WHERE r.user_id = ?
        ORDER BY (s.record_id IS NOT NULL) DESC, r.created_at DESC, r.id DESC LIMIT 1
    """, (g.student["id"],)).fetchone()
    if reference is None:
        return True

    def signature(courses):
        return {tuple(course[field] for field in SNAPSHOT_FIELDS) for course in courses}

    return signature(rows) != signature(json.loads(reference["courses"]))


def schedule_context(rows, *, readonly=False):
    rows = [course for course in rows if course["class_day"] in DAYS]
    slots = {}
    for course in rows:
        day = course["class_day"]
        for period in scheduled_periods(course):
            slots.setdefault(period, {}).setdefault(day, []).append(course)
    weeks = {course["id"]: meeting_weeks(course) for course in rows}
    conflicts = {
        (period, day) for period, week in slots.items() for day, courses in week.items()
        if any(weeks_overlap(weeks[first["id"]], weeks[second["id"]])
               for first, second in combinations(courses, 2))
    }
    return {
        "saved": rows,
        "schedule_changed": not readonly and has_schedule_changes(rows),
        "slots": slots,
        "schedule_days": DAYS,
        "period_times": PERIOD_TIMES,
        "scheduled_ids": {row["id"] for row in rows},
        "credits": sum(row["credits"] for row in rows),
        "conflict_slots": conflicts,
    }


def render_schedule(rows, **context):
    return render_portal("schedule", **schedule_context(rows), **context)


@portal.get("/<any(favorites,schedule):kind>")
def library(kind):
    if kind == "favorites":
        rows = saved_courses(kind)
        return render_portal(kind, saved=rows, query={}, favorite_ids={row["id"] for row in rows},
                             scheduled_ids=saved_course_ids("schedule"))

    draft = saved_courses("schedule")
    return render_portal("schedule", schedule_overview=True, records=schedule_records(),
                         draft_count=len(draft) if has_schedule_changes(draft) else 0)


@portal.get("/schedule/edit")
def edit_schedule():
    return render_schedule(saved_courses("schedule"))


@portal.post("/schedule/new")
def new_schedule():
    db = schedule_records_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        # Search and favorites add courses directly to the working schedule.
        if not has_schedule_changes(saved_courses("schedule")):
            clear_working_schedule(db)
            clear_draft_source(db)
    return redirect(url_for("portal.edit_schedule"), code=303)


@portal.post("/schedule/clear")
def clear_schedule():
    if request.form.get("confirmed") != "yes":
        abort(400)
    db = schedule_records_db()
    lists_db()
    with db:
        clear_working_schedule(db)
        clear_draft_source(db)
    return redirect(url_for("portal.edit_schedule"), code=303)


@portal.post("/schedule/records")
def save_schedule():
    name = request.form.get("name", "").strip()
    if not 1 <= len(name) <= 80:
        flash("請輸入 1 至 80 個字的課表名稱。", "error")
        return redirect(url_for("portal.edit_schedule"), code=303)

    db = schedule_records_db()
    lists_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        rows = [row for row in saved_courses("schedule")
                if row["class_day"] in DAYS and scheduled_periods(row)]
        if not rows:
            flash("請先加入課程，再儲存預排課表。", "error")
            return redirect(url_for("portal.edit_schedule"), code=303)
        detail_fields = (*SNAPSHOT_FIELDS, "teacher_name", "course_type", "classroom")
        courses = [{field: row[field] for field in detail_fields} for row in rows]
        saved_record = db.execute("""
            INSERT INTO schedule_records (user_id, name, courses) VALUES (?, ?, ?)
            ON CONFLICT (user_id, name COLLATE NOCASE) DO NOTHING
        """, (g.student["id"], name, json.dumps(courses, ensure_ascii=False)))
        if not saved_record.rowcount:
            flash(DUPLICATE_SCHEDULE_NAME, "error")
            return redirect(url_for("portal.edit_schedule"), code=303)
        set_draft_source(db, saved_record.lastrowid)
    flash("已儲存預排課表。", "status")
    return redirect(url_for("portal.library", kind="schedule"), code=303)


@portal.get("/schedule/records/<int:record_id>")
def view_schedule_record(record_id):
    record = get_schedule_record(schedule_records_db(), record_id)
    return render_portal("schedule", viewed_record=record, schedule_readonly=True,
                         **schedule_context(json.loads(record["courses"]), readonly=True))


@portal.post("/schedule/records/<int:record_id>/<any(rename,restore,delete):action>")
def update_schedule_record(record_id, action):
    if action in {"restore", "delete"} and request.form.get("confirmed") != "yes":
        abort(400)
    db = schedule_records_db()
    lists_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        record = get_schedule_record(db, record_id)
        if action == "rename":
            name = request.form.get("name", "").strip()
            if not 1 <= len(name) <= 80:
                flash("請輸入 1 至 80 個字的課表名稱。", "error")
            else:
                renamed = db.execute("UPDATE OR IGNORE schedule_records SET name = ? WHERE id = ?",
                                     (name, record_id))
                if not renamed.rowcount:
                    flash(DUPLICATE_SCHEDULE_NAME, "error")
        elif action == "delete":
            db.execute("DELETE FROM schedule_records WHERE id = ?", (record_id,))
        else:
            courses = json.loads(record["courses"])
            course_ids = [course["id"] for course in courses]
            placeholders = ", ".join("?" for _ in course_ids)
            current = {row["id"]: row for row in db.execute(
                f"SELECT * FROM published_courses WHERE id IN ({placeholders})", course_ids
            )}
            if any(course["id"] not in current or
                   any(course[field] != current[course["id"]][field] for field in SNAPSHOT_FIELDS)
                   for course in courses):
                flash("這份紀錄的課程資料已變更，無法載入。你仍可查看原本儲存的課表。", "error")
                return redirect(url_for("portal.library", kind="schedule"), code=303)
            clear_working_schedule(db)
            db.executemany("""
                INSERT INTO student_course_lists (user_id, course_id, kind) VALUES (?, ?, 'schedule')
            """, ((g.student["id"], course_id) for course_id in course_ids))
            set_draft_source(db, record_id)
            return redirect(url_for("portal.edit_schedule"), code=303)
    return redirect(url_for("portal.library", kind="schedule"), code=303)


@portal.get("/schedule/slots/<int:day>/<int:period>")
def schedule_slot(day, period):
    class_day = str(day)
    if class_day not in DAYS or not 1 <= period <= len(PERIOD_TIMES):
        abort(404)
    args = MultiDict({"class_day": class_day, "class_period": str(period)})
    candidates = query_courses(args, paginate=False).get_json()["data"]
    return jsonify(
        courses=render_template(
            "schedule_candidates.html", candidates=candidates, days=DAYS,
            scheduled_ids=saved_course_ids("schedule"),
            csrf_token=form_token(),
        ),
    )


def list_conflicts(db, course, rows, comparison):
    baseline = {row["id"]: row for row in rows}
    sources = dict.fromkeys(baseline, "預排草稿")
    if comparison != "0":
        records = comparison_records(db, g.student["id"], record_id=comparison)
        if comparison in records:
            name, compared = records[comparison]
            for row in compared:
                baseline.setdefault(row["id"], row)
                sources.setdefault(row["id"], f"比對課表「{name}」")

    conflicts = schedule_conflicts(course, baseline.values())
    labels = []
    for saved in conflicts:
        overlap = sorted(scheduled_periods(course) & scheduled_periods(saved))
        periods = "、".join(map(str, overlap))
        labels.append(
            f'{saved["course_name"]}・{saved["timetable_name"]}'
            f'（星期{DAYS[course["class_day"]]}第 {periods} 節，{sources[saved["id"]]}）'
        )
    return labels, ",".join(str(cid) for cid in sorted(saved["id"] for saved in conflicts))


@portal.post("/<any(favorites,schedule):kind>/<int:course_id>")
def update_list(kind, course_id):
    db = lists_db()
    action = request.form.get("action")
    comparison = "0"
    if kind == "schedule" and action == "add" and request.form.get("return_to") == "recommendations":
        comparison = request.form.get("comparison_record", "0")
        if comparison != "0":
            schedule_records_db()
    with db:
        if action == "add":
            if kind == "schedule":
                db.execute("BEGIN IMMEDIATE")
            course = db.execute("SELECT * FROM published_courses WHERE id = ?", (course_id,)).fetchone()
            if course is None:
                abort(404)
            if kind == "schedule" and (course["class_day"] not in DAYS or not scheduled_periods(course)):
                message = "這門課沒有可預排的上課時段。"
                if g.list_json:
                    return jsonify(message=message), 400
                flash(message, "error")
                return redirect(url_for("portal.edit_schedule"), code=303)
            if kind == "schedule":
                rows = saved_courses("schedule")
                if not any(saved["id"] == course_id for saved in rows):
                    labels, confirmation = list_conflicts(db, course, rows, comparison)
                    if labels and request.form.get("confirm_conflict") != confirmation:
                        if g.list_json:
                            return jsonify(conflicts=labels, confirmation=confirmation), 409
                        return render_schedule(rows, pending_course=course, conflicts=labels,
                                               confirmation=confirmation, comparison_record=comparison), 409
            db.execute("""
                INSERT INTO student_course_lists (user_id, course_id, kind) VALUES (?, ?, ?)
                ON CONFLICT (user_id, course_id, kind) DO NOTHING
            """, (g.student["id"], course_id, kind))
        elif action == "remove":
            db.execute("""
                DELETE FROM student_course_lists
                WHERE user_id = ? AND course_id = ? AND kind = ?
            """, (g.student["id"], course_id, kind))
        else:
            abort(400)
    if g.list_json:
        if kind == "favorites":
            return jsonify(favorite=action == "add")
        context = schedule_context(saved_courses("schedule"))
        preview = render_template("schedule_preview.html", csrf_token=form_token(),
                                  **context)
        return jsonify(preview=preview, scheduled_ids=sorted(context["scheduled_ids"]))
    if request.form.get("return_to") == "recommendations":
        return redirect(url_for("portal.recommendations"), code=303)
    if kind == "schedule":
        return redirect(url_for("portal.edit_schedule"), code=303)
    if request.form.get("return_to") == kind:
        return redirect(url_for("portal.library", kind=kind), code=303)
    return redirect(url_for("portal.search", _anchor=f"course-{course_id}", **search_link_args()), code=303)
