@echo off
cd /d "%~dp0"
if not exist ".venv-qt\Scripts\python.exe" (
    py -3.13 -m venv .venv-qt
    if errorlevel 1 goto failed
)
".venv-qt\Scripts\python.exe" -m pip install -r requirements-qt.txt
if errorlevel 1 goto failed
".venv-qt\Scripts\python.exe" qt_app.py %*
if errorlevel 1 goto failed
exit /b 0
:failed
echo Qt preview setup or launch failed. Check the messages above.
pause
exit /b 1
