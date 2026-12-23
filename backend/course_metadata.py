import json
from functools import lru_cache

from config import DATABASE_DIR


IDENTITY_FIELDS = ("course_code", "course_name", "timetable_name", "class_day", "class_period")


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
    return detail if detail and detail["identity"] == identity else {}
