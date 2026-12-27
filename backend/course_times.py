import re


# 北護教務處「上課節次表」，第 1 至 14 節。
PERIOD_TIMES = (
    ("08:10", "09:00"), ("09:10", "10:00"), ("10:10", "11:00"),
    ("11:10", "12:00"), ("12:40", "13:30"), ("13:40", "14:30"),
    ("14:40", "15:30"), ("15:40", "16:30"), ("16:40", "17:30"),
    ("17:40", "18:30"), ("18:35", "19:25"), ("19:30", "20:20"),
    ("20:25", "21:15"), ("21:20", "22:10"),
)


def scheduled_periods(course):
    parts = (course["class_period"] or "").split(",")
    return {
        int(part) for value in parts if (part := value.strip()).isascii()
        and part.isdecimal() and 1 <= int(part) <= len(PERIOD_TIMES)
    }


def meeting_weeks(course):
    value = (course["class_weeks"] or "").strip()
    full = re.fullmatch(r"全([0-9]{1,2})週", value)
    if full:
        return set(range(1, int(full[1]) + 1))
    partial = re.fullmatch(r"第([0-9,~～－–\- ]+)週", value)
    if not partial:
        return None
    weeks = set()
    for part in partial[1].split(","):
        bounds = re.fullmatch(r"([0-9]{1,2})(?:[~～－–\-]([0-9]{1,2}))?", part.replace(" ", ""))
        if not bounds:
            return None
        start = int(bounds[1])
        end = int(bounds[2] or bounds[1])
        if not 1 <= start <= end:
            return None
        weeks.update(range(start, end + 1))
    return weeks


def weeks_overlap(first, second):
    return first is None or second is None or bool(first & second)


def schedule_conflicts(course, rows):
    periods = scheduled_periods(course)
    weeks = meeting_weeks(course)
    return [
        saved for saved in rows
        if saved["id"] != course["id"]
        and saved["class_day"] == course["class_day"]
        and periods & scheduled_periods(saved)
        and weeks_overlap(weeks, meeting_weeks(saved))
    ]
