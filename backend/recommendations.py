"""UC-04: recommendation inputs, common-denominator scoring and ordering."""
import json
import re
import sqlite3
from fractions import Fraction
from pathlib import Path

from flask import current_app, flash, redirect, request, url_for

from config import DATABASE_DIR
from recommendation_rules import DEFAULT_WEIGHTS, published_rules
from course_metadata import CONTENT_TYPES, get_course_metadata
from course_times import PERIOD_TIMES, meeting_weeks, scheduled_periods

TERM = "1151"  # The current courses table and working draft contain one semester.
WEIGHTS = DEFAULT_WEIGHTS
# Published demo rules only. These keys are subject codes, not student identifiers.
DEMO_RULES = {
    "0124": {"repeatable": False},
    "0075": {"repeatable": False},
    "0045": {"repeatable": False},
    "0132": {"programs": ["資訊系統學程（模擬）"], "requires": ["0124"], "min_grade": 3,
             "allowed": True, "departments": ["22"]},
}
PAGE_SIZE = 20
DEFAULTS = dict(term=TERM, record="0", categories=[], weekdays=[], start=1,
                end=len(PERIOD_TIMES), strict=False)


def read_demo(user_id):
    """The demo never reads the student's actual transcript or profile files."""
    try:
        # An optional per-user demo overrides the shared sample, never real student data.
        path = current_app.config.get("RECOMMENDATION_DEMOS", {}).get(
            user_id, DATABASE_DIR / "recommendation_demo.json"
        )
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("term") != TERM:
            raise ValueError
    except (OSError, ValueError, TypeError):
        return None, None, "模擬學籍與修課紀錄讀取失敗，無法確認資格或排除已修課程。"
    profile = data.get("profile")
    if not (isinstance(profile, dict) and isinstance(profile.get("department"), str)
            and profile["department"] and isinstance(profile.get("grade"), int)
            and 1 <= profile["grade"] <= 8 and profile.get("program") and profile.get("division")):
        profile = None
    completed = data.get("completed")
    if not isinstance(completed, list) or not all(isinstance(x, str) and x for x in completed):
        return profile, None, "修課紀錄讀取失敗，無法排除已修課程。"
    return profile, set(completed), None


def validate_preferences(form, records, categories, days):
    if form.get("term") != TERM:
        raise ValueError("請選擇已開放的學期。")
    record = form.get("record", "0")
    if record != "0" and record not in records:
        raise ValueError("找不到這份課表，請重新選擇。")
    selected = list(dict.fromkeys(form.getlist("categories")))
    weekdays = list(dict.fromkeys(form.getlist("weekdays")))
    if not set(selected) <= set(categories) or not set(weekdays) <= set(days):
        raise ValueError("請選擇清單中的分類及上課星期。")
    start, end = form.get("start", type=int), form.get("end", type=int)
    if start is None or end is None or not 1 <= start <= end <= len(PERIOD_TIMES):
        raise ValueError("起始節次須早於或等於結束節次，請重新選擇。")
    if form.getlist("strict") not in ([], ["1"]):
        raise ValueError("請重新確認資格篩選條件。")
    return dict(term=TERM, record=record, categories=selected, weekdays=weekdays,
                start=start, end=end, strict="strict" in form)


def preferences(db, user_id, records, categories, days):
    original = DEFAULTS.copy()
    try:
        db.execute("""
            CREATE TABLE IF NOT EXISTS recommendation_preferences (
                user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                term TEXT NOT NULL, settings TEXT NOT NULL, PRIMARY KEY(user_id, term)
            )
        """)
        row = db.execute(
            "SELECT settings FROM recommendation_preferences WHERE user_id=? AND term=?",
            (user_id, TERM),
        ).fetchone()
        if row:
            stored = json.loads(row["settings"])
            if (not isinstance(stored, dict) or set(stored) != set(DEFAULTS)
                    or stored["term"] != TERM or not isinstance(stored["record"], str)
                    or not isinstance(stored["strict"], bool)
                    or not all(isinstance(stored[key], list) and all(isinstance(x, str) for x in stored[key])
                               for key in ("categories", "weekdays"))
                    or not all(type(stored[key]) is int for key in ("start", "end"))
                    or not 1 <= stored["start"] <= stored["end"] <= len(PERIOD_TIMES)):
                raise ValueError
            original = stored
    except (sqlite3.Error, ValueError):
        flash("無法讀取推薦偏好，暫依可用資料排序。請稍後再試。", "error")
        return original
    if original["record"] != "0" and original["record"] not in records:
        original["record"] = "0"
        flash("原比對課表已移除，改用目前的預排草稿。", "status")
    if request.method == "POST":
        try:
            settings = validate_preferences(request.form, records, categories, days)
            with db:
                db.execute("""
                    INSERT INTO recommendation_preferences (user_id, term, settings) VALUES (?, ?, ?)
                    ON CONFLICT(user_id, term) DO UPDATE SET settings = excluded.settings
                """, (user_id, TERM, json.dumps(settings, ensure_ascii=False)))
        except ValueError as error:
            flash(str(error), "error")
        except sqlite3.Error:
            flash("無法儲存偏好，已保留原條件與結果。請稍後再試。", "error")
        else:
            return None  # Redirect to a fresh GET after commit.
    return original


def eligibility(detail, profile, completed, rule):
    """Only explicit rules and fully recognized restrictions can confirm eligibility."""
    if rule.get("allowed") is False:
        return False, "不符合開班限制"
    if completed is not None and any(code in completed for code in rule.get("excluded_codes", [])):
        return False, "已修過不可重修的科目"
    if profile and rule.get("departments") and profile["department"] not in rule["departments"]:
        return False, "不符合系所限制"
    if profile and profile["grade"] < rule.get("min_grade", 1):
        return False, "未達年級限制"
    if not profile or completed is None:
        return None, "缺少學籍或修課紀錄"
    if not detail and not rule:
        return None, "缺少修課規則"
    if rule and set(rule) - {"programs", "repeatable", "manual", "min_credits"}:
        if not set(rule.get("requires", [])) <= completed:
            return None, "缺少先修紀錄"
        if rule.get("allowed") is True:
            return True, "符合開班規則"
        return None, "開班規則待確認"

    notes = (detail.get("notes") or "").strip()
    if not notes.startswith("修課限制："):
        return None, "需核對課表備註"
    department = (detail.get("department_code") or "")[:2]
    if not department:
        return None, "缺少開課系所"
    audience = "本系" if department == profile["department"] else "外系"
    # Only a complete list can establish a hard exclusion. Unknown clauses remain pending.
    limits = notes.removeprefix("修課限制：").rstrip("。").split("、")
    group = re.compile(r"(本系|外系)(四技|二技)(一般生|進修部)(?:大?([一二三四])年?級?(以上)?)?")
    matched = False
    for limit in limits:
        if limit in ("本所（研究生下修，不計入畢業學分）", "程式設計課程"):
            continue
        match = group.fullmatch(limit.strip())
        if not match:
            return None, "需核對修課限制"
        if match.groups()[:3] != (audience, profile["program"], profile["division"]):
            continue
        if match[4]:
            grade = "一二三四".index(match[4]) + 1
            if profile["grade"] < grade or (not match[5] and profile["grade"] != grade):
                continue
        matched = True
    if matched:
        return True, "符合身分與年級限制"
    return False, "學制、系所或年級不符"


def valid_time(course, days):
    periods = scheduled_periods(course)
    if course["class_day"] not in days or not periods:
        return None
    if set(map(str.strip, course["class_period"].split(","))) != set(map(str, periods)):
        return None
    return periods


def conflict_status(course, periods, planned):
    if periods is None or planned is None:
        return None, "上課時間或預排資料不足"
    unknown = False
    weeks = meeting_weeks(course)
    for other, slots, other_weeks in planned:
        if slots and other["class_day"] != course["class_day"]:
            continue
        if slots and periods.isdisjoint(slots):
            continue
        if weeks and other_weeks and not weeks & other_weeks:
            continue
        if not slots or not weeks or not other_weeks:
            unknown = True
        else:
            return False, "與「" + other["course_name"] + "」衝堂"
    return (None, "預排週次或時段待確認") if unknown else (True, "預排不衝堂")


def score_candidates(candidates, weights):
    # None means unknown or inactive. False is a known miss and stays in the denominator.
    active = {key: weight for key, weight in weights.items()
              if weight > 0 and any(row["checks"][key][0] is not None for row in candidates)}
    denominator = sum(active.values())
    for row in candidates:
        checks = row["checks"]
        points = sum(weight for key, weight in active.items() if checks[key][0])
        score = None
        if denominator and any(checks[key][0] is not None for key in active):
            score = Fraction(100 * points, denominator)
        row.update(points=points, score=score, display=None if score is None else int(score + Fraction(1, 2)))
    candidates.sort(key=lambda row: (
        row["checks"]["資格"][0] is not True, row["score"] is None, -(row["score"] or 0),
        row["course"]["course_code"], row["course"]["timetable_name"] or "", row["course"]["id"],
    ))
    return active


def check_offering(course, days, prefs, planned):
    periods = valid_time(course, days)
    prefer_time = prefs["weekdays"] or prefs["start"] != 1 or prefs["end"] != len(PERIOD_TIMES)
    match = None
    if prefer_time and periods:
        match = ((not prefs["weekdays"] or course["class_day"] in prefs["weekdays"])
                 and min(periods) >= prefs["start"] and max(periods) <= prefs["end"])
    free, reason = conflict_status(course, periods, planned)
    return periods, match, free, reason


def rank_courses(courses, profile, completed, prefs, draft, days, rules, weights):
    planned = None if draft is None else [
        (row, valid_time(row, days), meeting_weeks(row)) for row in draft
    ]
    scheduled = {row["id"] for row in draft or []}
    candidates = []
    for course in courses:
        if course["id"] in scheduled or course.get("semester", TERM) != prefs["term"]:
            continue
        try:
            detail = get_course_metadata(course)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            detail = {}
        if not isinstance(detail, dict):
            detail = {}
        if detail.get("semester") and str(detail["semester"]) != prefs["term"]:
            continue
        code = course["course_code"]
        rule = (rules or {}).get(course.get("full_course_code") or detail.get("full_course_code")) or (rules or {}).get(code, {})
        managed = json.loads(course.get("rules") or "{}")
        if managed:
            rule = {**rule, **managed}
        if completed is not None and code in completed and rule.get("repeatable") is False:
            continue
        if rules is None:
            eligible, reason = None, "缺少已發布的修課規則"
        else:
            eligible, reason = eligibility(detail, profile, completed, rule)
            if eligible is not False and completed is not None and code in completed and "repeatable" not in rule:
                eligible, reason = None, "已修過，是否可重修待確認"
        if eligible is not False and managed.get("manual"):
            eligible, reason = None, "須經人工確認"
        if eligible is not False and managed.get("min_credits"):
            credits = profile.get("completed_credits") if profile else None
            if credits is None or completed is None:
                eligible, reason = None, "缺少已修學分紀錄"
            elif credits < managed["min_credits"]:
                continue
        if eligible is False:
            continue
        department = (detail.get("department_code") or "")[:2]
        same = department == profile["department"] if profile and department else None
        category = re.split(r"[(（]", course["course_type"] or "", 1)[0].strip()
        selected = prefs["categories"]
        hits = []
        if selected:
            notes = re.sub(r"\s+", "", detail.get("notes") or "")
            for label in selected:
                if label == category or label in rule.get("programs", []):
                    hits.append(label)
                elif label in CONTENT_TYPES and CONTENT_TYPES[label].search(notes):
                    hits.append(label)
        category_match = None
        if hits:
            category_match = True
        elif selected and all(notes if label in CONTENT_TYPES else category for label in selected):
            category_match = False
        periods, time_match, free, conflict_reason = check_offering(course, days, prefs, planned)
        category_reason = "、".join(hits) if hits else "分類不符" if category_match is False else "課程分類待確認"
        time_reason = "符合偏好時段" if time_match else "時段不符" if time_match is False else "上課時間待確認"
        if not selected:
            category_reason = "未設定分類偏好"
        if not prefs["weekdays"] and prefs["start"] == 1 and prefs["end"] == len(PERIOD_TIMES):
            time_reason = "未設定時段偏好"
        checks = {
            "資格": (eligible, reason),
            "本系": (same, "本系開課" if same else "外系開課" if same is False else "學籍或開課系所待確認"),
            "分類": (category_match, category_reason),
            "時段": (time_match, time_reason),
            "不衝堂": (free, conflict_reason),
        }
        candidates.append(dict(course=course, checks=checks, periods=periods, eligible=eligible, free=free))
    active = score_candidates(candidates, weights)
    if prefs["strict"]:
        candidates = [item for item in candidates if item["eligible"] and item["free"]]
    return candidates, active


def comparison_records(db, user_id, catalog=None, record_id=None):
    """Only compare this student's saved meetings that still match the published timetable."""
    records = {}
    sql = "SELECT id, name, courses FROM schedule_records WHERE user_id = ?"
    params = (user_id,)
    if record_id is not None:
        sql += " AND id = ?"
        params += (record_id,)
    for record in db.execute(sql, params):
        try:
            saved = json.loads(record["courses"])
            if catalog is None and saved:
                # On add, only load meetings in the selected record while holding the write lock.
                ids = [item["id"] for item in saved]
                placeholders = ",".join("?" for _ in ids)
                catalog = {row["id"]: row for row in db.execute(
                    f"SELECT * FROM published_courses WHERE id IN ({placeholders})", ids
                )}
            if not saved or any(item["id"] not in catalog or
                                any(item[key] != catalog[item["id"]][key] for key in
                                    ("course_code", "timetable_name", "class_day", "class_period", "class_weeks"))
                                for item in saved):
                continue
            records[str(record["id"])] = record["name"], [catalog[item["id"]] for item in saved]
        except (TypeError, KeyError, ValueError):
            flash("一份已儲存的課表無法讀取，請重新儲存後再比對。", "error")

    return records


def recommendation_page(*, student, render, categories, drafts, records_db, favorite_ids, days, time_ranges):
    db = records_db
    term_label = f"{TERM[:3]} 學年度第 {TERM[3]} 學期"
    demo_rules = current_app.config.get("RECOMMENDATION_RULES", DEMO_RULES)
    rules = demo_rules if isinstance(demo_rules, dict) and all(
        isinstance(rule, dict) for rule in demo_rules.values()
    ) else None
    programs = sorted({name for rule in (rules or {}).values() for name in rule.get("programs", [])})
    options = tuple(dict.fromkeys((*categories, *CONTENT_TYPES, *programs)))
    rows = [dict(row) for row in db.execute("SELECT * FROM published_courses")]
    catalog = {row["id"]: row for row in rows}
    records = comparison_records(db, student["id"], catalog)

    prefs = preferences(db, student["id"], records, options, days)
    if prefs is None:
        return redirect(url_for("portal.recommendations"), code=303)

    profile, completed, warning = read_demo(student["id"])
    if warning:
        flash(warning, "error")
    elif not profile:
        flash("缺少模擬學籍，修課資格待確認。", "status")
    weights = published_rules(db)["weights"]
    if not isinstance(weights, dict) or any(
            name not in WEIGHTS or type(value) is not int or value < 0
            for name, value in weights.items()):
        weights = None
    if rules is None or not weights or not any(weights.values()):
        flash("推薦規則尚未發布，修課資格待確認。", "status")
        rules = None
        weights = weights or {}
    baseline = {row["id"]: row for row in drafts}
    if prefs["record"] != "0":
        baseline.update({row["id"]: row for row in records[prefs["record"]][1]})
    ranked, active = rank_courses(rows, profile, completed, prefs, list(baseline.values()),
                                  days, rules, weights)
    total = len(ranked)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(pages, max(1, request.args.get("page", 1, type=int)))
    offset = (page - 1) * PAGE_SIZE
    items = ranked[offset:offset + PAGE_SIZE]
    for item in items:
        row = item["course"]
        item["can_schedule"] = bool(item["periods"])
        item["time"] = f"週{days[row['class_day']]} {time_ranges(row['class_period'])}" if item["periods"] else "時段待確認"
    return render(
        "recommendations", items=items, total=total, page=page, pages=pages,
        prefs=prefs, options=[(value, value) for value in options], period_times=PERIOD_TIMES,
        records=records, day_options=[(value, f"星期{day}") for value, day in days.items()],
        term_label=term_label, favorite_ids=favorite_ids, active=active,
        denominator=sum(active.values()), profile=profile, completed=completed, draft_count=len(drafts),
    )
