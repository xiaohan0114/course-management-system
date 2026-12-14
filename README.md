# NTUNHS 課程查詢系統

## 專案簡介

本專案是國立臺北護理健康大學的期末專題。系統提供課程查詢 API，以及供學生以學號登入、查看個人資料和登出的網頁。

## 系統架構

| 層級 | 使用技術 | 用途 |
| --- | --- | --- |
| 網頁介面 | HTML、CSS、Jinja2 | 由 Flask 產生登入與個人帳號頁面 |
| 後端 | Python 3.12、Flask | 處理表單、JSON API、登入狀態與資料庫查詢 |
| 資料庫 | SQLite | 儲存課程、學生帳號及密碼雜湊 |

## 功能特點

1. **課程查詢**。訪客可透過課程查詢 API 以關鍵字搜尋，並依課表名稱、課別、星期、節次、學分或教室篩選。查詢結果會分頁顯示。
2. **學生登入與登出**。未登入時顯示「訪客」。以學號登入後，介面會顯示「姓氏＋同學」。登出後回到訪客狀態。
3. **學生帳號建立**。管理者可透過 Flask 指令建立學號帳號。初始密碼由管理者輸入六位數字，例如身分證字號後六碼。指令只需輸入這六碼，資料庫儲存密碼雜湊。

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
.\.venv\Scripts\python.exe -m flask --app backend/app.py run --port 5000
```

- [學生登入頁](http://127.0.0.1:5000/login)
- [課程查詢 API](http://127.0.0.1:5000/api/courses)
- [系統健康檢查](http://127.0.0.1:5000/api/health)
