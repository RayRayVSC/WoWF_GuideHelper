@setlocal
@set NAVDRIVE_REPORT_FIRST_PRIO=off
@for %%i in ("%~dp0..") do @set "OWN=%%~fi\.venv\Scripts"
@set "ALL=%PATH%"
@if exist "%OWN%\python.exe" goto own
@call python -c "" >nul 2>nul && goto look
@call "%~dp0..\setup.bat" --before-menu
@goto menu
:own
@set "PATH=%OWN%;%ALL%"
:look
@call python -B "%~dp0setup_all.py" --before-menu
:menu
@if exist "%OWN%\python.exe" set "PATH=%OWN%;%ALL%"
@python -B "%~dp0navmenu_report.py" --live %*
@if errorlevel 75 if not errorlevel 76 goto :eof
@if errorlevel 1 pause
