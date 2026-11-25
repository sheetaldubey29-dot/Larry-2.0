@echo off
rem Larry 2.0 with the REAL webcam and the xArm (falls back to the simulated arm if not found).
rem Close Jetson Infinity Labspace first - only one program can talk to the arm.
cd /d "%~dp0"
echo Starting Larry 2.0 (webcam + xArm)...
start "" /b cmd /c "timeout /t 12 /nobreak >nul && start http://127.0.0.1:8765"
".venv\Scripts\python.exe" -m larry --source webcam --arm auto
pause
