"""One immutable row per publication. The built-in version serves existing databases."""
import json
import re

DEFAULT_WEIGHTS = {"資格": 25, "本系": 20, "分類": 25, "時段": 15, "不衝堂": 15}
CRITERIA = {
    "資格": ("修課資格符合", "符合開班的身分限制及先修條件。"),
    "本系": ("本系課程", "開課系所與學生的學籍系所相同。"),
    "分類": ("偏好分類或學程", "命中任一偏好分類或學程，只計一次。"),
    "時段": ("偏好時段", "所有已知上課時段均在偏好範圍內。"),
    "不衝堂": ("與預排不衝堂", "可判定上課時間，且與所選學期的預排課表沒有重疊。"),
}


def published_rules(db):
    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='recommendation_versions'").fetchone():
        row = db.execute("""
            SELECT v.id, v.weights, u.username, datetime(v.created_at, '+8 hours') AS published
            FROM recommendation_versions v JOIN users u ON u.id=v.actor
            ORDER BY v.id DESC LIMIT 1
        """).fetchone()
        if row:
            return dict(version=row["id"], weights=json.loads(row["weights"]),
                        actor=row["username"], published=row["published"])
    return dict(version=1, weights=DEFAULT_WEIGHTS, actor=None, published=None)


def validate_weights(values):
    weights = {}
    for key, (label, _) in CRITERIA.items():
        if not re.fullmatch(r"[0-9]{1,3}", values[key]) or int(values[key]) > 100:
            raise ValueError(f"「{label}」請輸入 0 至 100 的整數。")
        weights[key] = int(values[key])
    if sum(weights.values()) != 100:
        raise ValueError(f"目前合計 {sum(weights.values())} 分，權重合計必須為 100 分。")
    return weights


def publish(db, actor, version, values):
    weights = validate_weights(values)
    current = published_rules(db)
    if current["version"] != version:
        raise ValueError("其他管理者已發布新版本，請重新載入設定後再確認。")
    db.execute("""
        CREATE TABLE IF NOT EXISTS recommendation_versions (
            id INTEGER PRIMARY KEY, actor INTEGER NOT NULL REFERENCES users(id),
            weights TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        )
    """)
    db.execute("INSERT INTO recommendation_versions(id, actor, weights) VALUES (?, ?, ?)",
               (version + 1, actor, json.dumps(weights, ensure_ascii=False)))
