@echo off
chcp 65001 >nul
REM Build script voor OBS 4K Optimizer
REM Maakt een enkele .exe met PyInstaller

echo ==========================================
echo  OBS 4K Optimizer - Build Script
echo ==========================================
echo.

REM Controleer of PyInstaller geinstalleerd is
pyinstaller --version >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] PyInstaller is niet geinstalleerd.
    echo Installeer met: pip install pyinstaller
    exit /b 1
)

REM Maak output directory
if not exist "dist" mkdir dist
if not exist "build" mkdir build

echo [1/4] Opruimen oude builds...
if exist "build\OBS4KOptimizer" rmdir /s /q "build\OBS4KOptimizer"
if exist "dist\OBS4KOptimizer.exe" del /f /q "dist\OBS4KOptimizer.exe"

pushd "%~dp0python_tool"

echo [2/4] Builden van executable...
pyinstaller ^
    --onefile ^
    --noconfirm ^
    --clean ^
    --name "OBS4KOptimizer" ^
    --icon "assets\icon.ico" ^
    --add-data "obs_4k_optimizer;obs_4k_optimizer" ^
    --hidden-import psutil ^
    --hidden-import GPUtil ^
    --hidden-import wmi ^
    --hidden-import win32com.client ^
    --hidden-import win32api ^
    --hidden-import configparser ^
    --hidden-import json ^
    --hidden-import pathlib ^
    --hidden-import argparse ^
    --hidden-import logging ^
    --hidden-import logging.handlers ^
    --hidden-import obsws_python ^
    --distpath "dist" ^
    --workpath "build" ^
    --specpath "build" ^
    obs_4k_optimizer\main.py

if %errorlevel% neq 0 (
    echo.
    echo [ERROR] Build mislukt!
    exit /b 1
)

echo [3/4] Kopiëren van extra bestanden...
if exist "README.md" copy /y "README.md" "dist\" >nul
if exist "requirements.txt" copy /y "requirements.txt" "dist\" >nul

echo [4/4] Verificatie...
if exist "dist\OBS4KOptimizer.exe" (
    echo.
    echo ==========================================
    echo  Build SUCCESVOL!
    echo ==========================================
    echo.
    echo Output: dist\OBS4KOptimizer.exe
    echo.
    echo Gebruik:
    echo   dist\OBS4KOptimizer.exe --help
    echo   dist\OBS4KOptimizer.exe --auto --yes
    echo.
) else (
    echo [ERROR] Executable niet gevonden in dist/
    popd
    exit /b 1
)

popd
pause
