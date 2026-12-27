# 本機密碼流程展示

此功能預設關閉，僅供本機測試。校園 SSO 與正式郵件服務尚未串接。測試信箱會在本機頁面顯示連結，請勿公開此網站或使用真實帳號資料。

## Windows PowerShell

在此功能分支的專案根目錄安裝依賴後，於同一個終端機設定環境變數。下列資料庫路徑必須是尚未存在的新檔案。

    $env:PASSWORD_DEMO_ENABLED = "1"
    $env:PASSWORD_DEMO_DB_PATH = Join-Path (Get-Location) "database\password-demo-local.db"
    $env:SECRET_KEY = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_hex(32))"
    .\.venv\Scripts\python.exe -m flask --app backend/app.py password-demo-init

依提示輸入測試學號、測試信箱和密碼。密碼使用隱藏輸入。初始化只接受新資料庫，已有檔案時會停止。預設密碼需符合現有規則且至少八個字元。

    .\.venv\Scripts\python.exe -m flask --app backend/app.py run --host 127.0.0.1 --port 5053

開啟 http://127.0.0.1:5053/ 。登入後點姓名進入帳號頁，再選「變更密碼」。忘記密碼時在登入區選「忘記密碼」，輸入測試信箱後開啟本機測試信箱，點選重設連結。

重設連結有效 30 分鐘，使用後失效。成功變更或重設會使既有登入工作階段失效。系統不會寄送真實郵件。

停止伺服器後，可在同一終端機移除展示環境變數。

    Remove-Item Env:PASSWORD_DEMO_ENABLED
    Remove-Item Env:PASSWORD_DEMO_DB_PATH
    Remove-Item Env:SECRET_KEY

## 測試

    .\.venv\Scripts\python.exe -m unittest discover -s tests -p "test_password_demo.py"

測試使用暫存資料庫。展示資料庫含暫時的重設連結，請留在本機並勿提交到 Git。
