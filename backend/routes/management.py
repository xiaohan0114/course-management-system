import csv
import io
import json
import re
import secrets
import sqlite3
import time

from flask import Blueprint, abort, flash, g, redirect, render_template, request, send_file, session, url_for

from course_admin import (COLUMNS, CURRENT_TERM, IDENTITY, clean_course, course_index, offering_info,
                          record_change, save_settings, write_offering)
from course_import import apply_changes, preview
from course_metadata import COURSE_TYPES
from course_times import PERIOD_TIMES, scheduled_periods
from db import get_db
from routes.account_pages import form_token, valid_form_token
from routes.auth import get_profile

management = Blueprint("management", __name__, url_prefix="/manager")
DAYS = dict(zip("1234567", "一二三四五六日"))
PAGE_SIZE = 12


@management.before_request
def manager_only():
    if "user_id" not in session:
        flash("請先登入課程管理帳號。", "error")
        return redirect(url_for("portal.search"), code=303)
    result, status = get_profile()
    if status == 401:
        flash("請先登入課程管理帳號。", "error")
        return redirect(url_for("portal.search"), code=303)
    if status != 200:
        abort(status)
    g.manager = result.get_json()["data"]
    if g.manager.get("role") != "course_manager":
        abort(403)
    if request.method == "POST":
        if not valid_form_token():
            abort(400)


@management.after_request
def no_cache(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@management.errorhandler(413)
def oversized(_):
    flash("檔案太大，請選擇 5 MB 以下的檔案。", "error")
    return redirect(url_for("management.import_page"), code=303)


def screen(tab, **context):
    return render_template("management.html", tab=tab, manager=g.manager, csrf_token=form_token(),
                           days=DAYS, columns=COLUMNS, identity=IDENTITY, **context)


def list_query():
    return dict(term=request.args.get("term", CURRENT_TERM).strip().replace("-", "")[:8],
                q=request.args.get("q", "").strip()[:80],
                state=request.args.get("state", "") if request.args.get("state") in ("0", "1") else "",
                page=max(1, request.args.get("page", 1, type=int)))


def selected_course(course_id):
    row = get_db().execute("SELECT * FROM managed_courses WHERE id=?", (course_id,)).fetchone()
    if row is None:
        abort(404)
    return offering_info(row)


def selected_result(course):
    args = list_query()
    args.update(term=course["semester"], state="", q=course["course_code"], page=1)
    return redirect(url_for("management.courses", selected=course["id"], **args), code=303)


@management.get("/")
def home():
    return redirect(url_for("management.courses"), code=303)


@management.get("/courses")
def courses():
    return course_page()


def course_page(values=None, errors=None):
    db = get_db()
    query = list_query()
    clauses, params = [], []
    if query["term"]:
        clauses.append("semester=?")
        params.append(query["term"])
    if query["q"]:
        query_text = query["q"].upper()
        legacy_ids = [row["id"] for row in db.execute(
            "SELECT * FROM managed_courses WHERE full_course_code IS NULL AND semester=?",
            (CURRENT_TERM,)
        ) if query_text in offering_info(row)["full_course_code"].upper()]
        clauses.append("""(instr(upper(course_code),?) OR instr(upper(course_name),?)
                         OR instr(upper(full_course_code),?) OR id IN (SELECT value FROM json_each(?)))""")
        params.extend([query_text, query_text, query_text, json.dumps(legacy_ids)])
    if query["state"]:
        clauses.append("published=?")
        params.append(int(query["state"]))
    source = " FROM managed_courses" + (" WHERE " + " AND ".join(clauses) if clauses else "")
    total = db.execute("SELECT count(*)" + source, params).fetchone()[0]
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = query["page"] = min(query["page"], pages)
    rows = db.execute("SELECT *" + source + " ORDER BY course_code, timetable_name, class_day, id LIMIT ? OFFSET ?",
                      params + [PAGE_SIZE, (page-1)*PAGE_SIZE]).fetchall()
    rows = [offering_info(row) for row in rows]
    mode = request.args.get("mode", "edit")
    selected = request.args.get("selected", type=int)
    if mode == "new":
        course = None
    elif selected:
        course = selected_course(selected)
    else:
        course = dict(rows[0]) if rows else None
    if not course and mode != "new":
        mode = "empty"
    if mode not in ("new", "edit", "rules", "visibility", "empty"):
        abort(404)
    if values is None:
        values = course or {"semester": query["term"] or CURRENT_TERM, "credits": 2,
                            "class_weeks": "全18週", "class_day": "1"}
    history = db.execute("""
        SELECT username, action, summary, datetime(course_changes.created_at, '+8 hours') AS stamp
        FROM course_changes JOIN users ON actor=users.id ORDER BY course_changes.id DESC LIMIT 15
    """).fetchall()
    selected_periods = sorted(scheduled_periods(values)) if values.get("class_period") else []
    return screen("rules" if mode == "rules" else "courses", query=query, rows=rows,
                  course=course, values=values, periods=PERIOD_TIMES, selected_periods=selected_periods,
                  course_types=COURSE_TYPES, errors=errors or {}, total=total, pages=pages,
                  mode=mode, rules=json.loads(course["rules"]) if course else {}, history=history,
                  page_link=lambda n: url_for("management.courses", mode="rules" if mode=="rules" else None, **{**query, "page": n}))


def parse_rules(data):
    errors, rules = {}, {}
    for key, low, high in (("min_grade", 1, 8), ("min_credits", 0, 300)):
        value = data.get(key, "").strip()
        if value:
            if not re.fullmatch("[0-9]{1,3}", value) or not low <= int(value) <= high:
                errors[key] = f"請填寫 {low} 到 {high} 的整數。"
            else:
                rules[key] = int(value)
    requires = data.get("requires", "").strip()
    if requires:
        codes = list(dict.fromkeys(x.strip() for x in re.split("[,，、]", requires)))
        if any(not re.fullmatch("[a-zA-Z0-9_-]{1,24}", x) for x in codes) or len(codes) > 20:
            errors["requires"] = "最多 20 個先修課號，以逗號分隔。"
        else:
            rules["requires"] = codes
    if data.get("repeatable") in ("yes", "no"):
        rules["repeatable"] = data["repeatable"] == "yes"
    elif data.get("repeatable"):
        errors["repeatable"] = "請選擇有效的重修設定。"
    if data.get("manual") == "1":
        rules["manual"] = True
    return rules, errors


@management.post("/courses")
def save_course():
    db = get_db()
    mode = request.args.get("mode", "edit")
    selected = request.args.get("selected", type=int)
    errors = {}
    data = request.form.to_dict()
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = selected_course(selected) if mode != "new" else None
        if current and request.form.get("version", type=int) != current["version"]:
            flash("這筆開班資料剛剛已更新，請核對新版後再操作。", "error")
            return selected_result(current)
        if mode == "visibility":
            if request.form.get("confirm") != "yes":
                abort(400)
            visible = 1 - current["published"]
            save_settings(db, current, published=visible)
            action = "恢復上架" if visible else "下架"
        elif mode == "rules":
            rules, errors = parse_rules(data)
            if errors:
                return course_page(data, errors), 422
            save_settings(db, current, rules=rules)
            action = "更新修課規則"
        elif mode in ("new", "edit"):
            if current:
                data.update({field: current[field] for field in IDENTITY})
            else:
                # Only the school import accepts externally assigned full codes.
                data["full_course_code"] = ""
            periods = request.form.getlist("class_period")
            data["class_period"] = ",".join(periods)
            if current and periods == list(map(str, sorted(scheduled_periods(current)))):
                # Keep repeated periods in legacy records when editing another field.
                data["class_period"] = current["class_period"]
            course, errors = clean_course(data, current, auto_code=current is None)
            category = course["course_type"]
            if category and category not in COURSE_TYPES and (not current or category != current["course_type"]):
                errors["course_type"] = "請選擇有效的課別。"
            if not errors:
                index = course_index(db)
                matches = index.manual_matches(course)
                if current:
                    matches = [cid for cid in matches if cid != current["id"]]
                if matches:
                    errors["class_period"] = "相同學期、課號、班組、星期及節次已有開班，請選擇其他時段。"
            if errors:
                return course_page(data, errors), 422
            if not current:
                course["full_course_code"] = index.next_full_code(course["semester"])
                course["class_group"] = course["class_group"] or course["timetable_name"]
            cid = write_offering(db, course, selected if current else None)
            previous = current
            current = selected_course(cid)
            action = "新增開班" if not previous else "編輯開班"
        else:
            abort(400)
        label = " / ".join(str(current[k]) for k in IDENTITY if current[k])
        time_label = f"週{DAYS.get(current['class_day'], '？')} 第 {current['class_period']} 節"
        label += f" · {time_label} · {current['course_name']}"
        record_change(db, g.manager["id"], action, label)
    flash(f"已{action}：{label}", "status")
    return selected_result(current)


@management.get("/import/template")
def template():
    data = io.StringIO()
    csv.writer(data).writerow(COLUMNS.values())
    return send_file(io.BytesIO(data.getvalue().encode("utf-8-sig")), mimetype="text/csv",
                     as_attachment=True, download_name="課程匯入範本.csv")


def revision(db):
    return db.execute("SELECT coalesce(max(id),0) FROM course_changes").fetchone()[0]


@management.get("/import")
def import_page():
    return screen("import", semester=CURRENT_TERM, report=None)


@management.post("/import")
def check_upload():
    upload = request.files.get("file")
    semester = request.form.get("semester", "").strip().replace("-", "")
    db = get_db()
    if not upload or not re.fullmatch("[0-9]{3}[12]", semester):
        flash("請選擇檔案並確認學期，例如 1151。", "error")
        return screen("import", semester=semester, report=None), 422
    name = upload.filename.replace("\\", "/").split("/")[-1][:120]
    try:
        if len(upload.read(5 * 1024 * 1024 + 1)) > 5 * 1024 * 1024:
            raise ValueError("檔案超過 5 MB。")
        upload.seek(0)
        current_revision = revision(db)
        catalog = {row["id"]: offering_info(row) for row in db.execute("SELECT * FROM managed_courses")}
        report = preview(upload, semester, course_index(db, catalog), catalog)
    except (ValueError, UnicodeError) as exc:
        flash("請確認 CSV 使用 UTF-8 編碼。" if isinstance(exc, UnicodeError) else str(exc)[:160], "error")
        return screen("import", semester=semester, report=None), 422
    except sqlite3.Error:
        flash("暫時無法比對課庫，請稍後再試。", "error")
        return screen("import", semester=semester, report=None), 503
    except Exception:
        flash("無法讀取檔案。請確認檔案完整、格式正確且未加密。", "error")
        return screen("import", semester=semester, report=None), 422
    token = None
    actor = g.manager["id"]
    with db:
        db.execute("DELETE FROM course_previews WHERE expires<=? OR actor=?", (int(time.time()), actor))
        if not report["errors"]:
            token = secrets.token_urlsafe(24)
            db.execute("INSERT INTO course_previews VALUES (?, ?, ?, ?, ?, ?)",
                       (token, actor, name, json.dumps(report["changes"], ensure_ascii=False),
                        current_revision, int(time.time()) + 1200))
    return screen("import", semester=semester, report=report, preview_token=token, filename=name)


@management.post("/import/confirm")
def confirm_upload():
    db = get_db()
    with db:
        db.execute("BEGIN IMMEDIATE")
        token = request.form.get("token", "")
        actor = g.manager["id"]
        row = db.execute("SELECT * FROM course_previews WHERE token=? AND actor=?", (token, actor)).fetchone()
        if not row:
            flash("預覽已失效，請重新選檔驗證。", "error")
        else:
            db.execute("DELETE FROM course_previews WHERE token=?", (token,))
            if request.form.get("action") == "cancel":
                flash("已取消匯入。", "status")
            elif row["expires"] <= time.time() or revision(db) != row["revision"]:
                flash("資料已變動或預覽已逾時，請重新選檔驗證。", "error")
            elif request.form.get("action") == "confirm":
                changes = json.loads(row["payload"])
                if not all("full_course_code" in data and "class_group" in data for _, _, data in changes):
                    flash("開班比對方式已更新，請重新驗證檔案。", "error")
                    return redirect(url_for("management.import_page"), code=303)
                apply_changes(db, changes)
                summary = f"{row['file_name']} · 新增 {sum(c[1] is None for c in changes)} 門、更新 {sum(c[1] is not None for c in changes)} 門"
                record_change(db, actor, "匯入", summary)
                flash("匯入完成：" + summary, "status")
            else:
                abort(400)
    return redirect(url_for("management.import_page"), code=303)
