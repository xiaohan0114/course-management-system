import re

from flask import Blueprint, abort, flash, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.datastructures import MultiDict

from db import get_db
from routes.account_pages import form_token, valid_form_token
from routes.auth import get_profile, login_account, logout
from routes.courses import query_courses


portal = Blueprint("portal", __name__)
DAYS = dict(zip("1234567", ("一", "二", "三", "四", "五", "六", "日")))
SCHEDULE_DAYS = {day: DAYS[day] for day in "12345"}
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
COURSE_TYPES = ("專業必修", "專業選修", "通識必修", "通識選修")
# 北護教務處「上課節次表」，第 1 至 14 節。
PERIOD_TIMES = (
    ("08:10", "09:00"), ("09:10", "10:00"), ("10:10", "11:00"),
    ("11:10", "12:00"), ("12:40", "13:30"), ("13:40", "14:30"),
    ("14:40", "15:30"), ("15:40", "16:30"), ("16:40", "17:30"),
    ("17:40", "18:30"), ("18:35", "19:25"), ("19:30", "20:20"),
    ("20:25", "21:15"), ("21:20", "22:10"),
)
SEARCH_FIELDS = ("keyword", "department", "program", "grade", "class_day", "course_type",
                 "period_from", "period_to")
# 課表代碼的年級可能以國字或數字表示，例如資四一A、嬰日二20。
TIMETABLE_PROGRAM = re.compile(r"^(?:[休健助嬰幼生聽語護資運醫長高智])?[日夜]?([四二])([一二三四1-4])?")


def matching_timetables(department, program, grade):
    prefixes = DEPARTMENTS.get(department)
    names = []
    rows = get_db().execute("SELECT DISTINCT timetable_name FROM courses WHERE timetable_name IS NOT NULL")
    for row in rows:
        name = row["timetable_name"]
        match = TIMETABLE_PROGRAM.match(name)
        if prefixes and not name.startswith(prefixes):
            continue
        if program and (not match or match[1] != PROGRAMS[program]):
            continue
        if grade:
            if not match or not match[2] or match[2].translate(GRADE_DIGITS) != grade:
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
            if re.fullmatch(r"[0-9]{1,50}", profile["username"]):
                g.student = profile
        elif status >= 500:
            abort(status)

    if request.endpoint in {"portal.library", "portal.update_list", "portal.schedule_slot"} and not g.student:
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


@portal.get("/")
def search():
    query = {key: request.args.get(key, "") for key in SEARCH_FIELDS}
    period_limit = len(PERIOD_TIMES)
    start = request.args.get("period_from", 1, type=int)
    end = request.args.get("period_to", period_limit, type=int)
    start, end = sorted((max(1, min(start, period_limit)), max(1, min(end, period_limit))))
    query["period_from"], query["period_to"] = start, end
    for key, options in (("department", DEPARTMENTS), ("program", PROGRAMS), ("grade", GRADES),
                         ("class_day", DAYS), ("course_type", COURSE_TYPES)):
        if query[key] not in options:
            query[key] = ""
    if query["program"] == "二技" and query["grade"] in FOUR_YEAR_GRADES:
        query["grade"] = ""

    args = MultiDict({key: query[key] for key in ("keyword", "class_day")})
    if query["course_type"]:
        label = query["course_type"]
        group = "系所" if label.startswith("專業") else "通識"
        args.setlist("course_type", [label, f"{label}({group})"])
    if (start, end) != (1, period_limit):
        args.setlist("class_period", [str(period) for period in range(start, end + 1)])

    department, program, grade = (query[key] for key in ("department", "program", "grade"))
    names = matching_timetables(department, program, grade) if department or program or grade else None
    result = query_courses(args, timetable_names=names, paginate=False)
    if isinstance(result, tuple):
        response, status = result
        courses = dict(data=[], total=0)
        flash(response.get_json()["message"], "error")
    else:
        courses, status = result.get_json(), 200
        for course in courses["data"]:
            course["time_ranges"] = course_time_ranges(course["class_period"])
    filters = (
        ("department", "系所", [(name, name) for name in DEPARTMENTS]),
        ("program", "學制", [(name, name) for name in PROGRAMS]),
        ("grade", "年級", GRADES.items()),
        ("class_day", "上課星期", [(value, f"星期{day}") for value, day in DAYS.items()]),
        ("course_type", "課別", [(name, name) for name in COURSE_TYPES]),
    )
    favorite_ids = set()
    if g.student and courses["data"]:
        rows = lists_db().execute("""
            SELECT course_id FROM student_course_lists WHERE user_id = ? AND kind = 'favorites'
        """, (g.student["id"],))
        favorite_ids = {row["course_id"] for row in rows}
    return render_portal("search", courses=courses, filters=filters, query=query,
                         period_times=PERIOD_TIMES, favorite_ids=favorite_ids,
                         no_results=status == 200 and not courses["total"] and bool(request.args)), status


@portal.post("/student-login")
def sign_in():
    student_number = request.form.get("username", "").strip()
    if re.fullmatch(r"[0-9]{1,50}", student_number):
        result, status = login_account(request.form)
        if status != 200:
            flash(result.get_json()["message"], "error")
    else:
        flash("請輸入數字學號。", "error")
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


def schedule_context(rows):
    rows = [course for course in rows if course["class_day"] in SCHEDULE_DAYS]
    slots = {}
    for course in rows:
        day = course["class_day"]
        periods = {part.strip() for part in (course["class_period"] or "").split(",")}
        for period in periods:
            if period.isascii() and period.isdecimal() and 1 <= int(period) <= len(PERIOD_TIMES):
                slots.setdefault(int(period), {}).setdefault(day, []).append(course)
    return {
        "saved": rows,
        "slots": slots,
        "schedule_days": SCHEDULE_DAYS,
        "period_times": PERIOD_TIMES,
        "scheduled_ids": {row["id"] for row in rows},
        "credits": sum(row["credits"] for row in rows),
        "has_overlap": any(len(courses) > 1 for week in slots.values() for courses in week.values()),
    }


@portal.get("/<any(favorites,schedule):kind>")
def library(kind):
    rows = saved_courses(kind)
    if kind == "favorites":
        return render_portal(kind, saved=rows, query={}, favorite_ids={row["id"] for row in rows})

    candidates = [course for course in saved_courses("favorites") if course["class_day"] in SCHEDULE_DAYS]
    return render_portal(kind, candidates=candidates, **schedule_context(rows))


@portal.get("/schedule/slots/<int:day>/<int:period>")
def schedule_slot(day, period):
    weekday = str(day)
    if weekday not in SCHEDULE_DAYS or not 1 <= period <= len(PERIOD_TIMES):
        abort(404)
    args = MultiDict({"class_day": weekday, "class_period": str(period)})
    candidates = query_courses(args, paginate=False).get_json()["data"]
    return jsonify(
        courses=render_template(
            "schedule_candidates.html", candidates=candidates, days=SCHEDULE_DAYS,
            scheduled_ids={row["id"] for row in saved_courses("schedule")},
            csrf_token=form_token(),
        ),
    )


@portal.post("/<any(favorites,schedule):kind>/<int:course_id>")
def update_list(kind, course_id):
    db = lists_db()
    action = request.form.get("action")
    with db:
        if action == "add":
            course = db.execute("SELECT class_day FROM courses WHERE id = ?", (course_id,)).fetchone()
            if course is None:
                abort(404)
            if kind == "schedule" and course["class_day"] not in SCHEDULE_DAYS:
                message = "課表預排開放星期一至星期五。"
                if g.list_json:
                    return jsonify(message=message), 400
                flash(message, "error")
                return redirect(url_for("portal.library", kind="schedule"), code=303)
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
    if kind == "schedule":
        return redirect(url_for("portal.library", kind=kind), code=303)
    if request.form.get("return_to") == kind:
        return redirect(url_for("portal.library", kind=kind), code=303)
    query = {key: request.args[key] for key in SEARCH_FIELDS if request.args.get(key)}
    return redirect(url_for("portal.search", _anchor=f"course-{course_id}", **query), code=303)
