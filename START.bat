@echo off
setlocal
title OBS 4K Optimizer - Dashboard starten
chcp 65001 >nul

set "ROOT=%~dp0"
set "PY_TOOL=%ROOT%python_tool"
set "VENV_PY=%PY_TOOL%\.venv\Scripts\python.exe"
set "APP_URL=http://127.0.0.1:8090"

echo ==========================================================
echo  OBS 4K Optimizer - Webdashboard (http://127.0.0.1:8090)
echo ==========================================================
echo.

REM 1. Draait ONZE server al? Dan direct het dashboard-venster openen (niets extra starten).
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-RestMethod -Uri '%APP_URL%/api/status' -TimeoutSec 2; if ($r.name -eq 'OBS 4K Optimizer') { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
if not errorlevel 1 (
    echo De OBS 4K Optimizer-server draait al op %APP_URL%
    echo De bestaande server wordt hergebruikt; het dashboard-venster wordt geopend...
    call :open_dashboard
    timeout /t 2 /nobreak >nul
    exit /b 0
)

REM 2. Kies de startmethode: bij voorkeur de standalone .exe (geen Python nodig),
REM    anders de virtuele omgeving uit INSTALL.bat.
if exist "%ROOT%OBS4KOptimizer.exe" goto start_exe_local
if exist "%ROOT%dist\OBS4KOptimizer.exe" goto start_exe_dist
goto start_venv

:start_exe_local
echo Starten via OBS4KOptimizer.exe in deze map...
start "OBS 4K Optimizer - Server" "%ROOT%OBS4KOptimizer.exe" --serve --port 8090 --no-browser
goto wait_ready

:start_exe_dist
echo Starten via dist\OBS4KOptimizer.exe...
start "OBS 4K Optimizer - Server" "%ROOT%dist\OBS4KOptimizer.exe" --serve --port 8090 --no-browser
goto wait_ready

:start_venv
if not exist "%VENV_PY%" (
    echo [FOUT] Er is geen OBS4KOptimizer.exe gevonden EN de Python-omgeving ontbreekt:
    echo        python_tool\.venv\Scripts\python.exe
    echo.
    echo Optie A: zet OBS4KOptimizer.exe in deze map.
    echo Optie B: voer eerst INSTALL.bat uit door er dubbel op te klikken.
    echo.
    if not defined CI pause
    exit /b 1
)

pushd "%PY_TOOL%"
if defined PYTHONPATH (
    set "PYTHONPATH=%PY_TOOL%;%PYTHONPATH%"
) else (
    set "PYTHONPATH=%PY_TOOL%"
)
echo Starten via .venv Python: -m obs_4k_optimizer --serve --port 8090 --no-browser
start "OBS 4K Optimizer - Server" cmd /k ".venv\Scripts\python.exe -m obs_4k_optimizer --serve --port 8090 --no-browser"
popd

:wait_ready
echo Wachten tot de server gereed is op %APP_URL% (maximaal 60 seconden)...
set /a TRIES=0

:poll_loop
powershell -NoProfile -ExecutionPolicy Bypass -Command "try { $r = Invoke-RestMethod -Uri '%APP_URL%/api/status' -TimeoutSec 2; if ($r.name -eq 'OBS 4K Optimizer') { exit 0 } else { exit 1 } } catch { exit 1 }" >nul 2>&1
if not errorlevel 1 goto server_ready

set /a TRIES+=1
if %TRIES% geq 60 (
    echo.
    echo [FOUT] De server reageert niet binnen 60 seconden op %APP_URL%/api/status.
    echo Bekijk het venster 'OBS 4K Optimizer - Server' voor de exacte foutmelding
    echo (bijvoorbeeld als poort 8090 al door een ander programma wordt gebruikt).
    if not defined CI pause
    exit /b 1
)
timeout /t 1 /nobreak >nul
goto poll_loop

:server_ready
echo Server is klaar! Dashboard-venster wordt nu geopend: %APP_URL%
call :open_dashboard
endlocal
exit /b 0

REM Open het dashboard in een los Windows Edge-venster (msedge --app=).
REM Val terug op de default browser als Edge niet gevonden wordt.
:open_dashboard
if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" --app=%APP_URL% --window-size=1440,960 --user-data-dir="%LOCALAPPDATA%\OBS4KOptimizer\edge-venster"
    goto :eof
)
if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" (
    start "" "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" --app=%APP_URL% --window-size=1440,960 --user-data-dir="%LOCALAPPDATA%\OBS4KOptimizer\edge-venster"
    goto :eof
)
start "" "%APP_URL%"
goto :eof
