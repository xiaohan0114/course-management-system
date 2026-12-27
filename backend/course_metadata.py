import json
import re
from functools import lru_cache

from config import DATABASE_DIR


COURSE_TYPES = ("專業必修", "專業選修", "通識必修", "通識選修")
IDENTITY_FIELDS = ("course_code", "course_name", "timetable_name", "class_day", "class_period")

# 115-1 系所代碼第三碼代表部別。
DIVISIONS = {"1": "日間部", "2": "進修部日間班", "3": "進修部夜間班", "4": "專班", "8": "國際生"}
CONTENT_TYPES = {
    "跨校": re.compile(r"(?<!不開放)跨校"),
    "跨域課程": re.compile("跨域課程"),
    "全英語授課": re.compile("全英語授課"),
    "EMI全英語授課": re.compile("EMI全英語授課|EMI課程", re.I),
    "同步遠距教學": re.compile(r"(?<!非)同步遠距教學"),
    "非同步遠距教學": re.compile("非同步遠距教學"),
    "混合式遠距教學": re.compile("混合式遠距教學"),
    "遠距教學課程": re.compile("遠距教學課程"),
    "遠距輔助課程": re.compile("遠距輔助課程"),
}


@lru_cache(maxsize=1)
def _course_details():
    path = DATABASE_DIR / "course_details_1151.json"
    try:
        with path.open(encoding="utf-8") as source:
            return json.load(source)
    except FileNotFoundError:
        return {}


def get_course_metadata(course):
    detail = _course_details().get(str(course["id"]))
    identity = [str(course[field] or "").strip() for field in IDENTITY_FIELDS]
    info = detail if detail and detail["identity"] == identity else {}
    if "full_course_code" in course.keys() and course["full_course_code"]:
        return {**info, "full_course_code": course["full_course_code"], "class_group": course["class_group"]}
    return info


def matching_course_ids(courses, divisions, content_types):
    if not _course_details():
        return None
    matches = []
    for course in courses:
        detail = get_course_metadata(course)
        if not detail or (divisions and detail["department_code"][2:3] not in divisions):
            continue
        if content_types:
            notes = re.sub(r"\s+", "", detail.get("notes") or "")
            if not any(CONTENT_TYPES[label].search(notes) for label in content_types):
                continue
        matches.append(course["id"])
    return matches
