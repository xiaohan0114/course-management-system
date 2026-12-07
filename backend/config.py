
from pathlib import Path

# 專案根目錄
BASE_DIR = Path(__file__).resolve().parent.parent

# 資料庫設定
DATABASE_DIR = BASE_DIR / "database"
DB_PATH = DATABASE_DIR / "courses.db"

# Flask 伺服器設定
HOST = "127.0.0.1"
PORT = 5000
DEBUG = False

# 課程查詢分頁設定
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100
