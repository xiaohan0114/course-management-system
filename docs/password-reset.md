# Email 密碼重設

學生、課程管理者與系統管理者使用相同的重設流程。帳號建立時可能使用
`*.invalid` 佔位信箱，系統不會將這些地址視為已驗證信箱。

## 流程

1. 登入自己的帳號，選擇「驗證重設信箱」，輸入可收信的地址及目前密碼。
2. 開啟驗證郵件中的連結，在同一帳號登入狀態下確認驗證。
3. 登出後在首頁選擇「忘記密碼」，輸入已驗證的地址。
4. 開啟重設郵件，輸入新密碼並確認。連結有效 30 分鐘且只能使用一次。
   重設會使原有登入工作階段失效。

尚未驗證信箱又忘記密碼的帳號需要由授權管理者依既有身分核驗程序協助處理。
此功能沒有校園 SSO，也不會自動驗證學校身分。

## 測試環境設定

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
python -m unittest discover -s tests -p test_password_reset.py
```

測試使用暫存 SQLite 與記憶體郵件替身，不會寄出真實郵件。
