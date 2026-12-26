# NTUNHS 課程查詢系統

## 專案簡介

本專案是國立臺北護理健康大學的期末專題。訪客可以依課名、課程代碼或教師姓名搜尋課程。學生以學號登入後，可收藏課程及查看已儲存的預排課表。

本文件說明包含課程查詢介面、學生登入、收藏清單及課表預排的本機版本。

## 系統架構

| 層級 | 使用技術 | 用途 |
| --- | --- | --- |
| 網頁介面 | HTML、CSS、Jinja2 | 由 Flask 產生課程搜尋、登入、收藏與預排頁面 |
| 後端 | Python 3.12、Flask | 處理表單、JSON API、登入狀態與資料庫查詢 |
| 資料庫 | SQLite | 儲存課程、學生帳號的密碼雜湊、收藏及預排資料 |

## 功能特點

1. **課程查詢**。訪客可透過關鍵字搜尋，並依系所、學制、年級、上課星期、課別或節次範圍篩選。搜尋結果每頁顯示 20 筆，匯出 Excel 會包含所有符合條件的課程。
2. **學生登入與登出**。未登入時顯示「訪客」。以學號登入後，介面會顯示「姓氏＋同學」。登出後回到訪客狀態。
3. **收藏清單**。學生登入後可點選課程右側的愛心收藏或取消收藏。空心表示尚未收藏，實心表示已收藏。收藏清單依帳號儲存。
4. **課表預排**。週課表顯示星期一到星期日。學生可點課表格的加號查看並加入該時段的課程。點已預排課程右上角的叉叉即可移除。課表會即時更新，並標示時段重疊的課程。
5. **學生帳號建立**。管理者可透過 Flask 指令建立學號帳號。初始密碼由管理者輸入六位數字，例如身分證字號後六碼。指令只需輸入這六碼，資料庫儲存密碼雜湊。

## 部署架構

瀏覽器透過 HTTP 向 Flask 發送頁面、表單與 API 請求。Flask 讀寫同一台主機上的 `database/courses.db`。

## 如何執行

以下指令以 Windows PowerShell 為例。請在包含 `README.md` 的專案根目錄執行，並先安裝 Python 3.12。

### 1. 建立虛擬環境並安裝套件

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 2. 初次設定金鑰並初始化資料庫

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    .\.venv\Scripts\python.exe -c 'from pathlib import Path; import secrets; Path(".env").write_text("SECRET_KEY=" + secrets.token_hex(32) + "\n", encoding="utf-8")'
}
.\.venv\Scripts\python.exe database\init_db.py
.\.venv\Scripts\python.exe database\init_users.py
```

`init_db.py` 會從 `database/seed.sql` 匯入課程，`init_users.py` 會建立使用者資料表。`.env` 需要至少 32 字元的 `SECRET_KEY`，金鑰和本機資料庫均由 `.gitignore` 排除。

### 3. 建立學生帳號

只需查詢課程時可跳過此步驟。請將範例學號與姓名換成要建立的資料，依提示輸入六位數初始密碼。

```powershell
.\.venv\Scripts\python.exe -m flask --app backend/app.py create-student 999999999 "測試同學"
```

### 4. 啟動並開啟網站

```powershell
.\.venv\Scripts\python.exe -m flask --app backend/app.py run --port 5053
```

- [課程查詢首頁](http://127.0.0.1:5053/)
- [課程查詢 API](http://127.0.0.1:5053/api/courses)
- [系統健康檢查](http://127.0.0.1:5053/api/health)


## 本機／測試環境的角色初始化

角色功能上線前，先在本機或測試資料庫執行：

    .\.venv\Scripts\python.exe database\migrate_user_roles.py

此程式只新增角色欄位，既有帳號預設為學生，不重建使用者資料。

完成遷移後，可透過 Flask CLI 互動建立第一位系統管理者；初始密碼會以隱藏輸入方式詢問，不需寫在命令列或程式碼中：

    .\.venv\Scripts\python.exe -m flask --app backend/app.py bootstrap-system-admin system_admin_account "系統管理者"

此命令只會在尚無啟用中的系統管理者時建立新帳號，且不會把既有學生帳號升級。請先在本機或測試環境驗證遷移與登入權限，再另行安排部署程序。

### 修課紀錄與課程管理

角色欄位遷移及首次系統管理者建立後，在本機或測試資料庫執行一次：

    .\.venv\Scripts\python.exe database\migrate_admin_features.py

系統管理者可在「學生修課紀錄」頁選擇學生並匯入 UTF-8 CSV。CSV 是展示資料，不是學校正式 ePortfolio。課程只依唯一且完全相同的課程代碼配對；無對應或重複代碼會保留為待確認。數字成績至少 60 分且課程代碼唯一對應才會顯示「已修過」。

課程管理者可在管理工作台新增、編輯課程、匯入 CSV，並維護顯示於課程詳情的修課規則說明。課程 CSV 欄位依序為 `course_code, teacher_name, course_name, credits, class_weeks, course_type, classroom, class_day, class_period, timetable_name`。匯入只新增資料，不會覆蓋或刪除既有課程。
