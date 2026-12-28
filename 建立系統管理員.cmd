@echo off
setlocal
cd /d "%~dp0"
set "PROJECT_PYTHON=.venv\Scripts\python.exe"
if not exist "%PROJECT_PYTHON%" for /d %%D in (".venv\runtime\cpython-*") do if exist "%%~fD\python.exe" set "PROJECT_PYTHON=%%~fD\python.exe"
if not exist "%PROJECT_PYTHON%" (
    echo Please create .venv as described in README.md.
    pause
    exit /b 1
)
chcp 65001 >nul
set "PYTHONUTF8=1"
set "PYTHONPATH=backend;.venv\Lib\site-packages;.venv\app\Lib\site-packages"
echo 建立系統管理者 admin。請輸入兩次相同的密碼，輸入時不會顯示字元。
echo 請使用包含英文大小寫及數字的獨立密碼。
"%PROJECT_PYTHON%" -m flask --app backend/app.py create-system-admin admin
if not errorlevel 1 start "" "http://127.0.0.1:5053/admin/accounts"
pause
