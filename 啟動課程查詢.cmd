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
set "PYTHONPATH=backend;.venv\Lib\site-packages;.venv\app\Lib\site-packages"
set "PYTHONUTF8=1"
"%PROJECT_PYTHON%" -c "import threading, webbrowser, http.client; from app import app; from werkzeug.serving import make_server; server=make_server('127.0.0.1',5053,app,threaded=True); threading.Thread(target=server.serve_forever,daemon=True).start(); conn=http.client.HTTPConnection('127.0.0.1',5053,timeout=15); conn.request('GET','/'); response=conn.getresponse(); response.read(); print('http://127.0.0.1:5053/  HTTP',response.status,flush=True); webbrowser.open('http://127.0.0.1:5053/') if response.status==200 else None; threading.Event().wait()"
pause
