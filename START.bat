@echo off
setlocal
title OBS 4K Optimizer - Dashboard starten
chcp 65001 >nul

set "ROOT=%~dp0"
set "PY_TOOL=%ROOT%python_tool"
set "VENV_PY=%PY_TOOL%\.venv\Scripts\python.exe"
set "APP_URL=http://127.0.0.1:8090"

echo ==========================================================
echo  OBS 4K Optimizer v1.0 - Webdashboard
echo ==========================================================
echo.

REM Controleer eerst of ONZE server al draait op http://127.0.0.1:8090/api/status.
REM Dit script stopt NOOIT processen via poortcontroles en sluit NOOIT OBS Studio.
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-RestMethod -Uri '%APP_URL%/api/status' -TimeoutSec 2; if ($r.name -eq 'OBS 4K Optimizer') { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
if not errorlevel 1 (
    echo De OBS 4K Optimizer-server draait al op %APP_URL%
    echo Open de browser en hergebruik de bestaande server...
    start "" "%APP_URL%"
    timeout /t 2 /nobreak >nul
    exit /b 0
)

if not exist "%VENV_PY%" (
    echo [FOUT] De virtuele Python-omgeving is nog niet aangemaakt:
    echo        python_tool\.venv\Scripts\python.exe
    echo.
    echo Voer eerst INSTALL.bat uit door er dubbel op te klikken.
    echo.
    pause
    exit /b 1
)

REM Werkmap python_tool en PYTHONPATH correct zetten zodat `python -m obs_4k_optimizer` werkt
pushd "%PY_TOOL%"
if defined PYTHONPATH (
    set "PYTHONPATH=%PY_TOOL%;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%PY_TOOL%"
)

echo Server starten: python_tool\.venv\Scripts\python.exe -m obs_4k_optimizer --serve --port 8090
echo (Draait in een apart venster. OBS Studio wordt NIET gesloten of herstart.)

start "OBS 4K Optimizer - Server" cmd /k ".venv\Scripts\python.exe -m obs_4k_optimizer --serve --port 8090"

echo Wachten tot de server gereed is (maximaal 45 seconden)...

set /a TRIES=0
:poll_loop
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-RestMethod -Uri '%APP_URL%/api/status' -TimeoutSec 2; if ($r.name -eq 'OBS 4K Optimizer') { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
if not errorlevel 1 goto server_ready

set /a TRIES+=1
if %TRIES% geq 45 (
    echo.
    echo [FOUT] De server reageert niet binnen 45 seconden op %APP_URL%/api/status.
    echo Bekijk het venster 'OBS 4K Optimizer - Server' voor de exacte foutmelding
    echo (bijvoorbeeld als poort 8090 al door een andere applicatie wordt gebruikt).
    popd
    pause
    exit /b 1
)
timeout /t 1 /nobreak >nul
goto poll_loop

:server_ready
echo Server is klaar! Browser wordt nu geopend: %APP_URL%
start "" "%APP_URL%"
popd
endlocal
exit /b 0
