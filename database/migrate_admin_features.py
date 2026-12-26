import sqlite3
from pathlib import Path


DATABASE_PATH = Path(__file__).resolve().parent / "courses.db"


def migrate_admin_features(database_path=DATABASE_PATH):
    path = Path(database_path)
    if not path.is_file():
        raise FileNotFoundError(f"找不到資料庫：{path}")
    db = sqlite3.connect(path)
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE IF NOT EXISTS student_record_imports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                imported_by INTEGER NOT NULL REFERENCES users(id),
                source_filename TEXT NOT NULL,
                row_count INTEGER NOT NULL CHECK (row_count >= 0),
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS student_course_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                import_id INTEGER NOT NULL REFERENCES student_record_imports(id) ON DELETE CASCADE,
                student_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
                academic_year TEXT NOT NULL,
                semester TEXT NOT NULL,
                course_category TEXT,
                course_note TEXT,
                course_code TEXT NOT NULL,
                course_name TEXT NOT NULL,
                class_name TEXT,
                credits_text TEXT,
                grade_text TEXT NOT NULL,
                grade_numeric REAL,
                course_id INTEGER REFERENCES courses(id) ON DELETE SET NULL,
                mapping_status TEXT NOT NULL CHECK (mapping_status IN ('matched', 'unmatched', 'ambiguous')),
                completion_status TEXT NOT NULL CHECK (completion_status IN ('completed', 'not_completed', 'pending')),
                source_row INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS student_course_records_owner_idx
                ON student_course_records(student_id, mapping_status, completion_status);
            CREATE INDEX IF NOT EXISTS student_record_imports_owner_idx
                ON student_record_imports(student_id, created_at);
            CREATE TABLE IF NOT EXISTS course_rules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                rule_text TEXT NOT NULL CHECK (length(trim(rule_text)) BETWEEN 1 AND 500),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK (is_active IN (0, 1)),
                created_by INTEGER NOT NULL REFERENCES users(id),
                updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE INDEX IF NOT EXISTS course_rules_course_idx
                ON course_rules(course_id, is_active);
            COMMIT;
        """)
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


if __name__ == "__main__":
    migrate_admin_features()
    print("管理功能資料表遷移完成。")
