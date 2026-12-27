"""Parse an uploaded catalog into a bounded, read-only preview."""
import csv
import io
import re
from zipfile import ZipFile

from openpyxl import load_workbook

from course_admin import COLUMNS, clean_course, course_key, normalize_code, period_list, write_offering

MAX_ROWS = 3000
MAX_COLS = 55
ALIASES = {
    "科目代碼(新碼全碼)": "full_course_code", "科目全碼": "full_course_code",
    "科目代碼(新碼)": "full_course_code", "課程全碼": "full_course_code",
    "科目代碼(新碼完整碼)": "full_course_code",
    "上課班組": "class_group", "上課班別": "class_group",
    "上課節數": "class_period", "上課週數": "class_weeks",
    "授課教師姓名": "teacher_name", "上課地點": "classroom", "學分數": "credits",
    "上課節次": "class_period",
    "學期": "semester", "開課學期": "semester", "課碼": "course_code", "課程代碼": "course_code",
    "核心四碼": "course_code", "科目代碼": "course_code", "班別": "timetable_name",
    "課表名稱": "timetable_name", "課表名稱(舊碼)": "timetable_name", "班級": "timetable_name",
    "科目中文名稱": "course_name", "科目名稱": "course_name",
    "學分": "credits", "上課週次": "class_weeks", "上課星期": "class_day",
    "課別名稱": "course_type", "課程名稱": "course_name",
    **{label: key for key, label in COLUMNS.items()},
    **{key: key for key in COLUMNS},
}
REQUIRED = {"course_code", "course_name", "timetable_name", "credits", "class_day", "class_period"}


def read_sheet(upload):
    extension = upload.filename.lower().rsplit(".", 1)[-1]
    if extension == "csv":
        with io.TextIOWrapper(upload.stream, encoding="utf-8-sig", newline="") as source:
            yield from csv.reader(source, strict=True)
    elif extension == "xlsx":
        with ZipFile(upload.stream) as archive:
            if sum(entry.file_size for entry in archive.infolist()) > 32 * 1024 * 1024:
                raise ValueError("解壓後的試算表過大，請拆分檔案。")
        book = load_workbook(upload.stream, read_only=True, data_only=False)
        try:
            sheet = book.worksheets[0]
            if (sheet.max_column or 0) > MAX_COLS or (sheet.max_row or 0) > MAX_ROWS + 10:
                raise ValueError("試算表過大，請拆分檔案。")
            yield from sheet.iter_rows(values_only=True, max_col=MAX_COLS, max_row=MAX_ROWS + 11)
        finally:
            book.close()
    elif extension == "xls":
        import xlrd
        book = xlrd.open_workbook(file_contents=upload.read(), on_demand=True)
        try:
            sheet = book.sheet_by_index(0)
            if sheet.ncols > MAX_COLS or sheet.nrows > MAX_ROWS + 10:
                raise ValueError("試算表過大，請拆分檔案。")
            for index in range(sheet.nrows):
                yield sheet.row_values(index)
        finally:
            book.release_resources()
    else:
        raise ValueError("請選擇 CSV、XLS 或 XLSX 檔。")


def cell(value):
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()


def preview(upload, semester, existing, catalog):
    columns = {}
    errors, changes, seen = [], [], set()
    total = 0
    matched_ids = set()
    for number, values in enumerate(read_sheet(upload), 1):
        if number > MAX_ROWS + 10 or len(values) > MAX_COLS:
            raise ValueError("單次最多匯入 3,000 筆、55 欄。")
        if not columns:
            if number > 10:
                break
            for index, value in enumerate(values):
                key = ALIASES.get(cell(value).replace("（", "(").replace("）", ")"))
                if key:
                    if key in columns:
                        raise ValueError(f"第 {number} 列重複欄位：{COLUMNS[key]}。")
                    columns[key] = index
            if REQUIRED - {"timetable_name"} <= columns.keys() and (
                    "timetable_name" in columns or {"full_course_code", "class_group"} <= columns.keys()):
                continue
            columns.clear()
            continue
        if not any(cell(value) for value in values):
            continue
        total += 1
        if total > MAX_ROWS:
            raise ValueError("單次最多匯入 3,000 筆。")
        data = {key: cell(values[i]) if i < len(values) else "" for key, i in columns.items()}
        data.setdefault("semester", semester)
        data.setdefault("timetable_name", data.get("class_group", ""))
        data["semester"] = data["semester"].replace("-", "")
        data["class_day"] = re.sub(r"^(星期|週)", "", data["class_day"]).translate(
            str.maketrans("一二三四五六日天", "12345677"))
        data.setdefault("class_weeks", "全18週")
        data["course_code"] = normalize_code(data["course_code"])
        data.setdefault("full_course_code", "")
        data.setdefault("class_group", "")
        # Excel sometimes repeats a period for several weeks. Match the selected set.
        try:
            data["class_period"] = period_list(data["class_period"], allow_repeated=True)
        except ValueError:
            pass  # The row validator reports the reason below.
        ids = existing.matches(data)
        if len(ids) == 1 and not data["full_course_code"] and not data["class_group"]:
            saved = catalog[ids[0]]
            data["full_course_code"] = saved["full_course_code"]
            data["class_group"] = saved["class_group"]
        key = course_key(data)
        original = catalog[ids[0]] if len(ids) == 1 else None
        row, issues = clean_course(data, original)
        if row["semester"] != semester:
            issues["semester"] = "與本次匯入學期不符。"
        if not issues:
            if key in seen or (original and original["id"] in matched_ids):
                issues["class_period"] = "同一批中學期、課號、班組、星期及節次重複。"
            elif len(ids) > 1:
                issues["class_period"] = "課庫中有多筆相同開班與時段，請逐筆核對。"
            seen.add(key)
            if original:
                matched_ids.add(original["id"])
        if issues:
            for field, message in issues.items():
                errors.append((number, COLUMNS[field], data.get(field, "")[:100], message))
            continue
        if original:
            # Old files can encode one period more than once for different weeks.
            # Do not rewrite that representation or erase the two school identifiers.
            row["class_period"] = original["class_period"]
            for field in COLUMNS.keys() - columns.keys() - {"semester", "full_course_code", "class_group"}:
                row[field] = original[field]
            for field in ("classroom", "teacher_name"):
                if not row[field] and original[field] is None:
                    row[field] = None
        changes.append((number, ids[0] if ids else None, row))
    if not columns:
        raise ValueError("前 10 列中找不到完整欄位，請下載範本核對表頭。")
    if not total:
        raise ValueError("檔案內沒有可匯入的課程。")
    return dict(changes=changes, errors=errors[:100], error_rows=total-len(changes), total=total,
                added=sum(cid is None for _, cid, _ in changes),
                updated=sum(cid is not None for _, cid, _ in changes))


def apply_changes(db, changes):
    """Keep existing IDs, visibility and rules."""
    for _, course_id, row in changes:
        write_offering(db, row, course_id)
