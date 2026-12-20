@echo off
setlocal
title OBS 4K Optimizer - Installatie
chcp 65001 >nul

echo ==========================================================
echo  OBS 4K Optimizer - Installatie (Windows)
echo ==========================================================
echo.
echo Deze installatie doet alleen Python-packages in een eigen virtuele
echo omgeving (python_tool\.venv). Deze script doet niets met OBS zelf.
echo.

REM 1. Controleer of Python op PATH staat
where python >nul 2>&1
if errorlevel 1 (
    echo [FOUT] Python is niet gevonden in PATH.
    echo.
    echo Installeer Python 3.10 of hoger vanaf https://www.python.org/downloads/
    echo BELANGRIJK: vink tijdens het installeren "Add python.exe to PATH" aan!
    echo Start daarna deze computer opnieuw of open een nieuw cmd-venster en voer INSTALL.bat opnieuw uit.
    echo.
    pause
    exit /b 1
)

pushd "%~dp0python_tool"
if errorlevel 1 (
    echo [FOUT] Kan de map python_tool niet vinden!
    pause
    exit /b 1
)

REM 2. Maak (of hergebruik) de virtuele omgeving python_tool\.venv
if not exist ".venv\Scripts\python.exe" (
    echo [1/3] Virtuele omgeving aanmaken in python_tool\.venv ...
    python -m venv .venv
    if errorlevel 1 (
        echo [FOUT] Kon python -m venv .venv niet maken.
        echo Controleer je Python-installatie (zorg dat de optie 'pip' en 'venv' geinstalleerd zijn).
        popd
        pause
        exit /b 1
    )
) else (
    echo [1/3] Bestaande virtuele omgeving gevonden in python_tool\.venv
)

set "VENV_PY=.venv\Scripts\python.exe"

echo [2/3] Pip bijwerken in de virtuele omgeving...
"%VENV_PY%" -m pip install --upgrade pip
if errorlevel 1 (
    echo [WAARSCHUWING] Pip kon niet worden bijgewerkt (geen internet?). Ga door met de pakketten...
)

echo [3/3] Benodigde pakketten installeren (fastapi, uvicorn, psutil, obsws-python, wmi/pywin32 op Windows)...
"%VENV_PY%" -m pip install -r requirements.txt
if errorlevel 1 (
    echo.
    echo [FOUT] Installatie van de pakketten is mislukt.
    echo Controleer je internetverbinding en voer INSTALL.bat opnieuw uit.
    popd
    pause
    exit /b 1
)

echo.
echo [Controle] Startmodules controleren...
"%VENV_PY%" -m obs_4k_optimizer --version
if errorlevel 1 (
    echo [FOUT] De module obs_4k_optimizer kan niet worden gestart vanuit python_tool.
    popd
    pause
    exit /b 1
)

popd
echo.
echo ==========================================================
echo  Installatie geslaagd!
echo ==========================================================
echo.
echo Volgende stappen:
echo  1. Zorg dat OBS Studio minstens EEN keer is gestart (zodat OBS zijn config-map aanmaakt).
echo  2. Sluit OBS Studio volledig af voordat je de 4K Optimizer-configuratie toepast.
echo  3. Dubbelklik op START.bat om het webdashboard te openen op http://127.0.0.1:8090
echo.
pause
endlocal
exit /b 0
