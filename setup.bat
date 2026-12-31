@echo off
setlocal
rem Finds Python 3.10 (64 bit) and starts wowhelper\setup_all.py, which gets everything ready. setup.bat --help shows its arguments.
rem It installs no Python: without one it tells how to get it (the lines bat_python of wowhelper\data\setup.tsv).
set "PYTHON_MANAGER_AUTOMATIC_INSTALL=false"
set "RIGHT=import struct,sys;sys.exit(sys.version_info[:2]!=(3,10) or struct.calcsize('P')!=8)"
set "PY="
call :try "%~dp0.venv\Scripts\python.exe"
call :try py -3.10
call :try python
call :try "%LocalAppData%\Programs\Python\Python310\python.exe"
call :try "%ProgramFiles%\Python310\python.exe"
if not defined PY goto none
call %PY% -B "%~dp0wowhelper\setup_all.py" %*
exit /b %errorlevel%

:try
if not defined PY call %* -c "%RIGHT%" >nul 2>nul && set PY=%*
exit /b

:none
for %%a in (%*) do if "%%~a"=="--json" goto json
for /f "tokens=2 delims=:." %%c in ('chcp') do set "PAGE=%%c"
chcp 65001 >nul
for /f "usebackq tokens=1*" %%a in ("%~dp0wowhelper\data\setup.tsv") do if "%%a"=="bat_python" echo %%b
chcp %PAGE% >nul
if "%~1"=="" pause
exit /b 1

:json
echo {"ready": {"dry": false, "walk": false}, "next": [{"id": "python", "text": "winget install --id Python.Python.3.10 -e"}]}
exit /b 1
