@setlocal
@for %%i in ("%~dp0..") do @set "OWN=%%~fi\.venv\Scripts"
@if exist "%OWN%\python.exe" set "PATH=%OWN%;%PATH%"
@python -B "%~dp0navmenu.py" %*
