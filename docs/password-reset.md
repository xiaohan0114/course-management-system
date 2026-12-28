# 忘記密碼｜信箱連結與管理員協助

從首頁或登入頁點「忘記密碼？」進入 `/password/forgot`。已驗證信箱的帳號可選擇寄信。沒有可用信箱、收不到信，或網站還沒設定郵件服務時，可選擇「申請管理員協助」。已領到驗證碼可直接點「已有一次性驗證碼」。

## 程式架構

```mermaid
flowchart TD
    A["登入區 → 忘記密碼"] --> B{"選擇驗證方式"}
    B -->|已驗證信箱| C["password_reset.py 寄出一次性連結"]
    B -->|管理員協助| D["account_pages.py 受理帳號申請"]
    D --> E["system_admin.py 核對身分並核發驗證碼"]
    D --> F["主機管理員核對身分後從終端機核發"]
    E --> G["recovery_codes.py 檢查驗證碼與帳號狀態"]
    F --> G
    C --> H["password_reset.py 驗證連結"]
    G --> I["save_new_password 寫入新密碼雜湊"]
    H --> I
    I --> J["清除兩種重設憑證、使舊登入失效，回首頁重新登入"]
```

| 分工 | 從哪裡讀 | 用途 |
| --- | --- | --- |
| 程式入口 | [app.py](../backend/app.py) | 註冊 Flask 路由和主機管理指令。 |
| 畫面 | [portal.html](../backend/templates/portal.html)、[password_reset.html](../backend/templates/password_reset.html)、[account.html](../backend/templates/account.html) | 提供登入入口、寄信、申請核對與輸入驗證碼的表單。 |
| 信箱流程 | [password_reset.py](../backend/password_reset.py)、[password_reset.js](../backend/static/password_reset.js) | 處理信箱綁定和重設信件。瀏覽器從網址井字號後讀取憑證，送出表單時才交給伺服器。 |
| 人工核對 | [account_pages.py](../backend/routes/account_pages.py)、[system_admin.py](../backend/routes/system_admin.py) | 受理申請，檢查核發人的角色、登入狀態與目前密碼。 |
| 資料寫入 | [recovery_codes.py](../backend/recovery_codes.py)、[db.py](../backend/db.py) | 透過 SQLite 更新同一筆使用者資料，同時使舊登入和其他重設憑證失效。 |

## 管理員協助

1. 訪客在 `/forgot-password` 輸入學號或管理帳號，送出後於 24 小時內聯絡管理人員。系統沿用同一個提示，避免透露帳號是否存在。
2. 系統管理者到「帳號與角色」搜尋並選取已申請的帳號。請當面或透過校方可信管道核對申請人身分，再勾選確認欄位，輸入自己的管理密碼並核發驗證碼。請把驗證碼私下交給本人。
3. 系統管理者本人的申請由主機管理人員核對身分後處理。在專案根目錄啟用虛擬環境，執行下列指令，將 USERNAME 換成實際帳號。

```sh
python -m flask --app backend/app.py issue-reset-code USERNAME
```

4. 申請人在 `/reset-password` 輸入帳號、驗證碼與兩次新密碼。驗證碼自核發起 15 分鐘內有效，限用一次，輸錯五次或補發後原碼會失效。再次送出公開申請會保留尚在有效期內的驗證碼。

首次使用管理員協助或帳號清單時會建立 `password_resets`，每個使用者僅保留一筆申請。資料列記錄核發人、申請時間、驗證碼摘要、期限、錯誤次數與登入版本。兩種方式共用同一筆 `users` 資料，更新成功後舊裝置都必須重新登入。

## 已驗證信箱

學生、課程管理者與系統管理者使用相同的重設流程。帳號建立時可能使用
`*.invalid` 佔位信箱，系統不會將這些地址視為已驗證信箱。

## 流程

1. 登入自己的帳號，選擇「驗證重設信箱」，輸入可收信的地址及目前密碼。
2. 開啟驗證郵件中的連結，在同一帳號登入狀態下確認驗證。
3. 登出後在首頁選擇「忘記密碼」，輸入已驗證的地址。
4. 開啟重設郵件，輸入新密碼並確認。連結有效 30 分鐘且只能使用一次。
   重設會使原有登入工作階段失效。


此功能沒有校園 SSO，也不會自動驗證學校身分。

## 寄信設定

先備份測試資料庫，確認目前目錄與資料庫屬於測試環境。使用已有
`users` 與 `session_version` 欄位的資料庫，執行一次：

```powershell
python -m flask --app backend/app.py init-password-reset
```

此指令只新增重設功能資料表及索引，不重建使用者或課程資料。
請在測試環境設定下列環境變數，並使用自己的 SMTP 測試服務或收件工具。

- `RECOVERY_BASE_URL`：固定網站來源，例如本機 `http://127.0.0.1:5053`。
- `RECOVERY_SMTP_HOST`、`RECOVERY_SMTP_PORT`：SMTP 主機及連接埠。
- `RECOVERY_SMTP_MODE`：`starttls`（預設）或 `ssl`。
- `RECOVERY_FROM`：寄件地址。
- `RECOVERY_SMTP_USER`、`RECOVERY_SMTP_PASSWORD`：服務需要時才設定。

金鑰與 SMTP 密碼只放在受保護的環境設定中，勿提交 Git。正式環境使用 HTTPS
固定來源、有效寄件服務及安全 Cookie，先在測試環境驗證收信與帳號流程。
未設定郵件服務時無法驗證或寄送重設信。忘記密碼頁面對已知與未知信箱
均顯示相同訊息。

## 測試

```powershell
python -m unittest discover -s tests -p "test*.py"
```

測試使用暫存 SQLite 與記憶體郵件替身，不會寄出真實郵件。


[信箱與雙流程測試](../tests/test_password_reset.py)會檢查三種角色、信件失效與兩種驗證方式互相作廢。[管理後台測試](../tests/test_system_admin.py)會檢查權限、重發、錯誤次數、逾期與舊登入失效。
