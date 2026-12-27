import json
import re
from unicodedata import normalize

from config import DATABASE_DIR


def mark_course_progress(username, courses, completed_ids):
    if not re.fullmatch(r"[0-9]{1,50}", username):
        return
    path = DATABASE_DIR / "student_progress" / f"{username}.json"
    try:
        progress = json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        progress = {}

    completed = {normalize("NFKC", name).strip() for name in progress.get("completed", [])}
    for course in courses:
        slot = [course["course_code"], course["class_day"], course["class_period"],
                course["timetable_name"]]
        if slot in progress.get("enrolled", []):
            course["progress"] = "enrolled"
        elif course["id"] in completed_ids or normalize("NFKC", course["course_name"]).strip() in completed:
            course["progress"] = "completed"
