@echo off
setlocal
chcp 65001 >nul

echo ==========================================================
echo  OBS 4K Optimizer - Windows Executable Build (.exe)
echo ==========================================================
echo.
echo Let op: deze build draait uitsluitend op Windows. Het bouwen
echo van een Windows .exe is niet mogelijk vanuit Linux.
echo.

set "ROOT=%~dp0"
pushd "%ROOT%"

set "PY=%ROOT%python_tool\.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"

REM 1. Zorg dat het frontend build aanwezig is (app\dist\index.html)
if not exist "app\dist\index.html" (
    echo [1/4] Frontend build ontbreekt - proberen 'npm run build' uit te voeren...
    where npm >nul 2>&1
    if errorlevel 1 (
        echo [FOUT] npm is niet gevonden en app\dist\index.html bestaat niet.
        echo Installeer Node.js (https://nodejs.org) en voer in de map 'app' uit:
        echo   npm install
        echo   npm run build
        popd
        pause
        exit /b 1
    )
    pushd "%ROOT%app"
    call npm install
    if errorlevel 1 (
        echo [FOUT] npm install mislukt.
        popd
        popd
        pause
        exit /b 1
    )
    call npm run build
    set "BUILD_ERR=%errorlevel%"
    popd
    if not "%BUILD_ERR%"=="0" (
        echo [FOUT] npm run build is mislukt.
        popd
        pause
        exit /b 1
    )
) else (
    echo [1/4] Frontend build gevonden: app\dist\index.html
)

REM 2. Controleer / installeer PyInstaller
echo [2/4] PyInstaller controleren...
"%PY%" -m PyInstaller --version >nul 2>&1
if errorlevel 1 (
    echo PyInstaller is nog niet geinstalleerd in de Python-omgeving.
    echo Bezig met installeren van requirements-dev.txt ...
    "%PY%" -m pip install -r python_tool\requirements-dev.txt
    if errorlevel 1 (
        echo [FOUT] Kon PyInstaller niet installeren. Installeer handmatig:
        echo   python_tool\.venv\Scripts\python.exe -m pip install -r python_tool\requirements-dev.txt
        popd
        pause
        exit /b 1
    )
)

REM 3. Bouw via build_entry.py (behoudt package-imports van obs_4k_optimizer!)
echo [3/4] Bouwen van OBS4KOptimizer.exe met PyInstaller...
if exist "%ROOT%build\OBS4KOptimizer" rmdir /s /q "%ROOT%build\OBS4KOptimizer"
if exist "%ROOT%dist\OBS4KOptimizer.exe" del /f /q "%ROOT%dist\OBS4KOptimizer.exe"

if exist "python_tool\assets\icon.ico" goto build_with_icon
goto build_standard

:build_with_icon
"%PY%" -m PyInstaller --noconfirm --clean --onefile --name "OBS4KOptimizer" --icon "python_tool\assets\icon.ico" --paths python_tool --add-data "app\dist;app/dist" --collect-submodules uvicorn --collect-submodules fastapi --collect-submodules starlette --hidden-import uvicorn.loops.auto --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.protocols.websockets.auto --hidden-import uvicorn.lifespan.on --hidden-import fastapi --hidden-import starlette.responses --hidden-import starlette.staticfiles --hidden-import pydantic --hidden-import psutil --hidden-import obsws_python --hidden-import wmi --hidden-import win32api --hidden-import win32com.client --distpath dist --workpath build --specpath build python_tool\build_entry.py
set "PYI_ERR=%errorlevel%"
goto after_build

:build_standard
"%PY%" -m PyInstaller --noconfirm --clean --onefile --name "OBS4KOptimizer" --paths python_tool --add-data "app\dist;app/dist" --collect-submodules uvicorn --collect-submodules fastapi --collect-submodules starlette --hidden-import uvicorn.loops.auto --hidden-import uvicorn.protocols.http.auto --hidden-import uvicorn.protocols.websockets.auto --hidden-import uvicorn.lifespan.on --hidden-import fastapi --hidden-import starlette.responses --hidden-import starlette.staticfiles --hidden-import pydantic --hidden-import psutil --hidden-import obsws_python --hidden-import wmi --hidden-import win32api --hidden-import win32com.client --distpath dist --workpath build --specpath build python_tool\build_entry.py
set "PYI_ERR=%errorlevel%"

:after_build
if not "%PYI_ERR%"=="0" (
    echo.
    echo [FOUT] PyInstaller build is mislukt (code %PYI_ERR%).
    popd
    pause
    exit /b 1
)

echo [4/4] Verificatie...
if not exist "%ROOT%dist\OBS4KOptimizer.exe" (
    echo [FOUT] dist\OBS4KOptimizer.exe niet gevonden na de build.
    popd
    pause
    exit /b 1
)

copy /y "%ROOT%README.md" "%ROOT%dist\README.md" >nul 2>&1
echo.
echo ==========================================================
echo  Build geslaagd!
echo  Bestand: %ROOT%dist\OBS4KOptimizer.exe
echo ==========================================================
echo.
echo Tips:
echo  - Start de exe zonder argumenten (dubbelklik) om direct het webdashboard te openen.
echo  - Of gebruik CLI-flags: OBS4KOptimizer.exe --scan / --serve --port 8090 / --reset
echo  - Sluit OBS Studio altijd volledig af voordat je in het dashboard op 'Configuratie toepassen' klikt!
echo.
popd
pause
endlocal
exit /b 0
