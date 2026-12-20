@echo off
title OBS 4K Optimizer - Setup
chcp 65001 >nul
echo ==========================================
echo  OBS 4K Optimizer - Setup
echo ==========================================
echo.
echo Python dependencies installeren...
echo.

pushd "%~dp0python_tool"
pip install -r requirements.txt --quiet
popd

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Installatie mislukt.
    echo 1. Installeer Python: https://python.org
    echo 2. Vink "Add Python to PATH" aan tijdens installatie
    pause
    exit /b 1
)

echo.
echo ==========================================
echo  Setup compleet!
echo ==========================================
echo.
echo Dubbelklik op START.bat om te starten.
pause
