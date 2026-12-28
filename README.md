# 北護課程查詢系統

國立臺北護理健康大學（NTUNHS）期末專題。學生可以查詢同一門課的不同班別、檢查衝堂，並儲存多份課表比較。課程管理者負責維護開班資料，系統管理者負責帳號權限及推薦權重。

[線上展示](https://xiaohan0114.pythonanywhere.com/) · [操作示範](#操作示範) · [常用 API](#常用-api) · [本機執行](#本機執行) · [部署與更新](#部署與更新) · [測試](#測試)

> **展示範圍**：目前以 115 學年度第 1 學期（`1151`）為例。個人化推薦使用模擬學籍與修課資料，尚未串接校方 ePortfolio。儲存課表後，學生仍需到校方系統完成正式選課。

## 操作示範

以下用「挑出一個適合的班，再排出兩版課表」示範完整流程。

1. **找課**：在首頁搜尋「R語言」，再勾選星期二。點「查看詳情」確認班別、上課時間、教室和課表備註。按「匯出 Excel」可下載所有符合條件的開班，包含其他分頁的結果。
2. **收藏與預排**：用學生帳號登入。點愛心可收藏或取消收藏，按「加入預排」才會把該班加入草稿。也可以從收藏清單挑課。
3. **帶入課程**：進入「課表預排」。若草稿中有兩門尚未儲存的課，按鈕會顯示「新增預排課表（帶入 2 門課）」。按下後就能在每週課表看到剛選的兩門課。
4. **調整時段**：點空格的「＋」查看該時段的開班，點課程右上角的「×」移除。遇到衝堂時，可取消或確認加入；確認後，課表會標示衝堂的格子。
5. **比較版本**：將第一版命名為「週五空堂版」。再修改課程，改用另一個名稱儲存，即可分別查看兩份課表。若目前草稿與已儲存的來源相同，按「新增預排課表」會開啟空白課表。
6. **查看推薦**：在「個人化推薦」選擇偏好時段，再選一份已儲存的課表比對。按「更新推薦」，展開一門課的分數明細，查看時段和衝堂如何影響排序。

## 功能與角色

| 使用者 | 主要功能 | 操作入口 |
| --- | --- | --- |
| 訪客 | 以課名、課號或教師姓名搜尋，複選條件、調整節次範圍、查看詳情及匯出 Excel | `/` |
| 學生 | 收藏、依時段挑課、檢查衝堂、儲存及還原多份課表、調整個人化推薦偏好 | `/favorites`、`/schedule`、`/recommendations` |
| 課程管理者 | 新增與編輯開班、上下架、批次匯入、設定修課規則、查閱異動紀錄 | `/manager/courses`、`/manager/import` |
| 系統管理者 | 管理帳號角色與啟用狀態、核發密碼重設驗證碼、發布推薦權重 | `/admin/accounts`、`/admin/rules` |

學生、課程管理者與系統管理者皆從首頁登入。後端會依角色檢查權限，並將管理者導向對應的管理頁面。

### 課程查詢與開班管理

- **查詢**：可依系所、學制、年級、課別、部別、課程內容分類、星期及節次篩選。例如同時勾選星期一、星期二與專業選修，就會列出這兩天之中任一天開設的專業選修課。每頁顯示 20 筆。
- **科目全碼**：在管理頁按「建立開班」時，系統會用 4 碼學期加 10 碼流水號，產生不重複的 14 碼數字，例如 `11510000000001`。編輯時保留原碼。若要使用校方提供的全碼，請透過匯入功能載入。
- **匯入比對**：以學期、完整課號、上課班組、星期與節次比對。相同科目在不同時段可各自開班。一次上第 5、6 節的連堂課仍是一筆開班。
- **批次匯入**：先下載 CSV 範本，再上傳 UTF-8 CSV、XLS 或 XLSX。每檔最多 5 MB、3,000 筆，Excel 只讀取第一張工作表。先檢查欄位、重複資料及預計新增或更新的筆數，確認後才整批寫入。預覽有效 20 分鐘，期間課庫若有異動，須重新驗證。
- **衝堂判斷**：兩門課須在同一星期幾、節次重疊，且上課週次有交集，才會判定衝堂。若週次無法辨識，系統會保守地視為可能重疊。

### 個人化推薦

系統先排除已確認不符合資格、已修且不可重修、已在預排草稿中的開班。資格已確認的課程優先顯示，待確認的課程另列，同組依未四捨五入的適配度由高至低排序。點「查看分數」可檢查推薦原因。

| 項目 | 預設配分 | 得分條件 |
| --- | ---: | --- |
| 修課資格 | 25 | 確認符合身分與先修條件 |
| 本系課程 | 20 | 開課系所與學生所屬系所相同 |
| 偏好分類或學程 | 25 | 符合任一偏好，最多計一次 |
| 偏好時段 | 15 | 已知上課時段都在偏好範圍內 |
| 預排不衝堂 | 15 | 時段可判定，且與比對課表沒有重疊 |

**適配度 = 100 × 該開班命中的權重總和 ÷ 本次查詢的共用有效權重總和。** 例如這次只採計 60 分，某門課取得 45 分，就顯示 75 分。未設定的偏好與整批都無法判斷的項目不列入分母。只有單一開班缺資料時，該項得 0 分，並顯示缺漏原因。若該開班所有項目都無法判斷，或本次有效權重合計為 0，畫面會顯示「資料不足」。

系統管理者可調整這五項權重。每項須為 0 至 100 的整數，合計為 100。發布後，學生下一次查詢就會套用新版本。

## 常用 API

| 方法與路徑 | 回傳內容 |
| --- | --- |
| `GET /api/health` | 服務狀態、資料庫連線與課程筆數 |
| `GET /api/courses?keyword=R&page=1&page_size=20` | 關鍵字查詢與分頁結果。每頁最多 100 筆 |
| `GET /api/courses/<id>` | 依開班資料列 ID 取得單筆課程，同一課號可能對應多個 ID |
| `GET /api/courses/filters` | 課庫中可用的篩選值 |
| `GET /courses/export?keyword=R` | 下載符合條件的 Excel 活頁簿 |

## 本機執行

請先安裝 Git 和 Python 3.12。以下範例使用 Windows PowerShell。若已下載專案，請進入包含 `README.md` 的根目錄，從建立虛擬環境開始。

### 1. 下載專案並安裝套件

```powershell
git clone https://github.com/xiaohan0114/course-management-system.git
cd course-management-system
py -3.12 -m venv .venv
$py = ".\.venv\Scripts\python.exe"
& $py -m pip install -r requirements.txt
```

後續指令沿用同一個 PowerShell 視窗。若重新開啟視窗，請回到專案根目錄並重新執行 `$py = ".\.venv\Scripts\python.exe"`。

### 2. 初次設定金鑰與資料庫

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    $key = & $py -c "import secrets; print(secrets.token_hex(32))"
    Set-Content -Path .env -Value "SECRET_KEY=$key" -Encoding ascii
}
& $py database\init_db.py
& $py database\init_users.py
```

初始化會從 [seed.sql](database/seed.sql) 匯入課程，再建立帳號資料表。第一次啟動不必手動匯入 Excel。已有 `database/courses.db` 時，`init_db.py` 會跳過建庫，保留現有資料。請讓執行網站的帳號能讀寫 `database/`。

若已有 `.env`，請確認 `SECRET_KEY` 至少有 32 個字元。本機與正式站應使用各自的隨機金鑰。請勿將金鑰、個人修課紀錄、真實帳密或 SQLite 資料庫提交至 GitHub。

### 3. 啟動網站

```powershell
& $py -m flask --app backend/app.py run --host 127.0.0.1 --port 5053
```

開啟 [本機首頁](http://127.0.0.1:5053/) 即可用訪客身分查課。執行期間請保持視窗開啟，按 `Ctrl+C` 可停止服務。完成初始化後，Windows 也可雙擊 `啟動課程查詢.cmd` 開啟網站。

### 4. 建立展示帳號（選用）

請在專案根目錄、網站啟動前或另一個 PowerShell 視窗執行。以下是示範帳號名稱，密碼由操作人員依提示輸入。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m flask --app backend/app.py create-student 900000001 "測試學生"
& $py -m flask --app backend/app.py create-course-manager class
& $py -m flask --app backend/app.py create-system-admin system
```

- **學生**：帳號使用數字學號。建立指令要求輸入兩次相同的六位數初始密碼。展示請使用隨機測試值。
- **管理者**：請為每個角色設定獨立密碼。首次建置建議各建立一個帳號，方便切換角色驗收。
- **忘記密碼**：使用者從首頁提出申請，系統管理者核對身分並輸入自己的密碼後，將驗證碼私下交給申請人。驗證碼限用一次、15 分鐘內有效，輸錯 5 次即失效。重設成功後須重新登入。系統管理者本人的申請由主機管理人員處理，詳見[密碼重設流程](docs/password-reset.md)。

## 課程資料與展示限制

| 檔案 | 用途與缺少時的影響 |
| --- | --- |
| `database/courses.db` | 執行時使用的 SQLite 資料庫。由初始化指令建立，各環境的開班異動與學生課表分開保存。 |
| `database/course_details_1151.json` | 需另行提供的課程明細。缺少時仍可一般搜尋，但部別、課程內容分類及部分詳情無法使用。 |
| `database/student_progress/<學號>.json` | 選用。`completed` 為已修課名清單，`enrolled` 為在修班別清單。每個在修班別依序放入課號、星期、節次和班級，皆為字串。正在修的班別標黃，已修過的課程標綠。 |
| [database/recommendation_demo.json](database/recommendation_demo.json) | 推薦功能使用的模擬學籍與已通過課號。可用 Flask 設定 `RECOMMENDATION_DEMOS` 按使用者 ID 指定其他模擬檔。 |

課程明細檔以課程資料列 ID 的字串為鍵。每筆 `identity` 依序放入課號、課名、班級、星期、節次，須與課庫一致。系統以 `department_code` 第三碼辨識部別，以 `notes` 判斷課程內容分類。更換檔案後請重新載入網站。

換學期時，請一起核對課庫、課程明細、推薦學期與模擬修課資料。個人修課標示和推薦計分各有資料來源，排課展示時要分別準備。

## 部署與更新

GitHub 保存程式碼與版本紀錄，PythonAnywhere 負責執行 Flask。合併到 `main` 後，仍須在主機同步程式並重新載入網站。

### 首次部署到 PythonAnywhere

在 PythonAnywhere 的 Bash 工作區執行以下指令。範例使用 Python 3.12 和名為 `ntunhs` 的虛擬環境，若已有環境，請改用實際名稱。

```bash
git clone https://github.com/xiaohan0114/course-management-system.git
cd course-management-system
mkvirtualenv --python=python3.12 ntunhs
python -m pip install -r requirements.txt
(umask 077 && set -C && python -c 'import secrets; print("SECRET_KEY=" + secrets.token_hex(32))' > .env)
python database/init_db.py
python database/init_users.py
```

在 **Web** 建立網站並選擇 **Manual configuration**，選取與虛擬環境相同的 Python 版本。在 **Virtualenv** 填入 `/home/你的帳號/.virtualenvs/ntunhs`。將 **WSGI configuration file** 的預設範例換成：

```python
import sys
from pathlib import Path

backend = Path.home() / "course-management-system" / "backend"
sys.path.insert(0, str(backend))
from app import app as application

application.config["SESSION_COOKIE_SECURE"] = True
```

開啟 **Force HTTPS**，按 **Reload**，再檢查首頁和 `/api/health`。若要展示登入功能，請使用前述帳號建立指令，將 `& $py` 換成 `python`。正式站由 PythonAnywhere 透過 WSGI 啟動。

### 更新已上線的版本

先備份 `database/courses.db`、`.env` 及另行匯入的 JSON 檔。在 PythonAnywhere 的 Bash 工作區執行：

```bash
cd ~/course-management-system
git status -sb
```

確認目前是 `main` 且工作目錄乾淨後，再執行：

```bash
workon ntunhs
git pull --ff-only origin main && python -m pip install -r requirements.txt && git log -1 --oneline
```

若 `git status` 列出手動改過的程式檔，先用 `git diff` 比對並備份差異。更新成功後，到 **Web → Reload** 重新載入並核對最新提交。一般程式更新不需要重建資料庫。

## 測試

在專案根目錄執行以下指令。測試使用獨立的測試資料，無須使用正式站帳號。

```powershell
$py = ".\.venv\Scripts\python.exe"
& $py -m unittest discover -s tests -v
```

| 測試範圍 | 驗證重點 |
| --- | --- |
| 課表預排 | 首次加入課程、帶入未儲存的變更、還原舊課表、保留其他學生的草稿 |
| 課程管理 | 建立開班、重複資料、上下架、編輯版本衝突、批次匯入失敗時整批取消 |
| 個人化推薦 | 計分、同分排序、衝堂、資料缺漏、偏好儲存 |
| 帳號與管理 | 驗證碼時效及使用次數、登入失效、角色異動、最後一位系統管理者保護、推薦權重發布 |

啟動後可從下列網址快速驗收：

- [服務健康檢查](http://127.0.0.1:5053/api/health) 回傳 `success: true` 及課程總數。
- [查詢課程 API](http://127.0.0.1:5053/api/courses?keyword=R&page=1&page_size=20) 回傳 JSON，包含符合條件的課程及分頁資訊。
- [匯出查詢結果](http://127.0.0.1:5053/courses/export?keyword=R) 下載 `.xlsx`，可比對匯出列數和查詢總數。

若網站無法啟動，先檢查 `.env` 的金鑰長度和 `database/courses.db` 是否存在。若正式站出現 500 錯誤，請到 PythonAnywhere 的 **Web → Error log** 依發生時間查找原因。
