@echo off
rem Double-click to start the Larry 2.0 control station.
rem Close this window (or press Ctrl+C) to stop it.
cd /d "%~dp0"
echo Starting Larry 2.0 control station...
start "" /b cmd /c "timeout /t 12 /nobreak >nul && start http://127.0.0.1:8765"
".venv\Scripts\python.exe" -m larry
pause
