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

### 115-1 搜尋篩選與個人修課標示

「部別」與「課程內容分類」皆可複選。同組符合任一選項即可，不同組須同時符合。分頁與 Excel 匯出會沿用篩選條件。

在部署主機的專案目錄內設定以下檔案，並重新載入 Flask。請將這些檔案放在公開靜態目錄之外，Git 會忽略這些路徑。

- `database/course_details_1151.json` 以課程資料列 ID 為鍵。每筆的 `identity` 依序包含課號、課名、班級、星期與節次，須與課庫一致。部別取自 `department_code` 第三碼，內容分類依 `notes` 的標記判斷。缺檔時仍可使用一般查詢。
- `database/student_progress/<學號>.json` 只供該學生登入後顯示。將已通過的課名放入 `completed` 陣列，將在修班次放入 `enrolled` 陣列，每筆依序為課號、星期、逗號分隔的節次和班級，皆為字串。課名相同的班次會標綠色「已修過」，在修班次優先標黃色「正在修」。換學期時請更新在修班次。

### 3. 建立學生帳號

只需查詢課程時可跳過此步驟。請將範例學號與姓名換成要建立的資料，依提示輸入六位數初始密碼。

```powershell
.\.venv\Scripts\python.exe -m flask --app backend/app.py create-student 999999999 "測試同學"
```

### 4. 啟動並開啟網站

```powershell
.\.venv\Scripts\python.exe -m flask --app backend/app.py run --port 5053
```

在執行 Flask 的電腦上開啟以下網址。

- [課程查詢首頁](http://127.0.0.1:5053/)
- [課程查詢 API](http://127.0.0.1:5053/api/courses)
- [系統健康檢查](http://127.0.0.1:5053/api/health)

## 系統管理者登入

完成資料庫初始化後，在專案根目錄啟用虛擬環境，執行下列指令並依提示輸入兩次密碼。若 `system` 已存在，指令會停止並保留既有帳號。

```sh
python -m flask --app backend/app.py create-system-admin system
```

使用系統管理者帳號登入後，可從左側選單開啟以下功能。

- **帳號與角色** 可搜尋帳號，檢查異動前後的角色與狀態後確認變更。變更角色或停用帳號會使原登入失效。系統會保留至少一位已啟用的系統管理者。
- **推薦規則設定** 可調整五項權重，每項為 0 至 100 的整數，合計須為 100。發布時記錄版本、發布人及時間，學生下次查詢推薦時套用。

## 課程管理者登入

完成課程與使用者資料表初始化後，可在專案根目錄執行以下指令建立課程管理者。系統會提示輸入兩次密碼，請在各部署環境使用獨立密碼。若帳號已存在，指令會停止並保留原有資料。

```sh
python -m flask --app backend/app.py create-course-manager class
```

使用首頁的帳號登入表單即可進入後台，學生帳號僅能使用學生功能。

- **課程管理** 可依學期、課號、課名與狀態搜尋。點選課名即可編輯，開班的學期、科目代碼和班別固定。下架須確認，之後可恢復上架。下方可查看最近異動紀錄。
- **匯入課程資料** 可下載範本，選擇 CSV、XLS 或 XLSX 檔驗證。系統依學期、科目全碼、上課班組、星期及節次比對開班。不同星期或節次各自新增，連堂節次保留在同一筆。舊範本缺少全碼和班組時，改用科目代碼與班別。調整既有時段請選原開班編輯，保留原編號。遇到多筆相同開班或欄位錯誤時，請核對錯誤明細後重新驗證。預覽有效期為 20 分鐘，按「確認匯入」才會整批寫入。
- **修課規則** 可為單筆開班設定最低年級、已修學分、先修課號、重修與人工確認條件，供個人化推薦判斷。

## UC-04 個人化課程推薦

登入學生帳號，從「個人化推薦」選擇課程分類、星期與節次，按「更新推薦」。系統以目前預排草稿為基準，可加選同學期已儲存的課表一起比對。收藏和查看詳情沿用課程查詢的功能。推薦清單按開班分別比對時段和衝堂。加入課表時只加入選定的那一筆開班。

- 目前課庫與預排草稿適用 115-1。偏好依使用者與學期儲存在 SQLite 的 `recommendation_preferences`，首次開啟會自動建表。推薦清單每次重新計算。
- 展示版使用 `database/recommendation_demo.json` 的虛構學籍與已通過課號，畫面顯示「模擬修課資料」。各帳號可用 Flask 設定 `RECOMMENDATION_DEMOS` 依使用者整數 ID 指向獨立模擬檔案。偏好、收藏與草稿只讀取目前帳號的資料。展示版未接入校方 ePortfolio。
- 課程資料採用課庫及機器上另行配置的 `database/course_details_1151.json`。學期、完整開課代碼、開課系所與修課限制用於比對。遇到未知條文會提醒學生確認。修課比對依科目代碼，重修限制須有明確依據。
- 示範規則與權重位於 `backend/recommendations.py`，可由 Flask 的 `RECOMMENDATION_RULES`、`RECOMMENDATION_WEIGHTS` 替換。規則優先查完整開課碼，再查科目代碼。規則可提供 `allowed`、`departments`、`min_grade`、`requires`、`excluded_codes`、`repeatable`、`programs`。未發布時將規則設為 `None`。
- 修課資格 25、本系 20、分類或學程 25、時段 15、預排不衝堂 15。未設定或整批無法判斷的項目不採計。單一課程缺少資料時保留共同分母，該項不給分。無法計分時顯示「資料不足」。資格已確認者優先，各組以原始分數排序，再依課號、班別及資料列 ID 排序。
- 在專案根目錄以虛擬環境的 Python 執行 `python -m unittest discover -s tests`，測試包含範例分數、衝堂、資料缺漏、偏好回復與預排操作。
