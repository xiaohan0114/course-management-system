
import os
from pathlib import Path
from datetime import timedelta
from dotenv import load_dotenv


# ==========================================
# 1. 專案路徑設定
# ==========================================

BASE_DIR = Path(__file__).resolve().parent.parent

DATABASE_DIR = BASE_DIR / "database"

DB_PATH = DATABASE_DIR / "courses.db"


# ==========================================
# 2. 讀取環境變數
# ==========================================

load_dotenv(BASE_DIR / ".env")

SECRET_KEY = os.getenv("SECRET_KEY")

# 確認安全金鑰存在
if not SECRET_KEY or len(SECRET_KEY) < 32:
    raise RuntimeError("SECRET_KEY 不存在或長度不足")


# ==========================================
# 3. Flask 伺服器設定
# ==========================================

HOST = "127.0.0.1"

PORT = 5000

DEBUG = False

# Reserve room for multipart form fields around the 5 MiB course file.
MAX_CONTENT_LENGTH = 6 * 1024 * 1024


# ==========================================
# 4. 課程查詢分頁設定
# ==========================================

DEFAULT_PAGE_SIZE = 20

MAX_PAGE_SIZE = 100


# ==========================================
# 5. Session 登入安全設定
# ==========================================

# Cookie 名稱
SESSION_COOKIE_NAME = "ntunhs_session"

# 防止 JavaScript 直接讀取 Session Cookie
SESSION_COOKIE_HTTPONLY = True

# 本機 HTTP 開發環境暫時設為 False
# 正式 HTTPS 部署時必須改為 True
SESSION_COOKIE_SECURE = False

# 降低跨網站請求攻擊風險
SESSION_COOKIE_SAMESITE = "Lax"

# 登入有效期限
PERMANENT_SESSION_LIFETIME = timedelta(hours=2)

# 不因每次請求而自動延長登入期限
SESSION_REFRESH_EACH_REQUEST = False
