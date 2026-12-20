@echo off
title OBS 4K Optimizer
chcp 65001 >nul
echo ==========================================
echo  OBS 4K Optimizer v1.0
echo ==========================================
echo.

REM Kill oude server op poort 8090
for /f "tokens=5" %%a in ('netstat -ano ^| findstr ":8090.*LISTENING" 2^>nul') do (
    echo Oude server stoppen...
    taskkill /F /PID %%a >nul 2>&1
    timeout /t 2 /nobreak >nul
)

pushd "%~dp0python_tool"

echo.
echo ==========================================
echo  Server: http://127.0.0.1:8090
echo ==========================================
echo.
echo Browser opent automatisch...
echo Sluit dit venster om te stoppen.
echo.

start "" http://127.0.0.1:8090

python -m obs_4k_optimizer.main --serve
if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Server gestopt met foutcode %errorlevel%
    echo Controleer of Python correct geinstalleerd is.
    echo Run eerst INSTALL.bat
)

popd
pause
