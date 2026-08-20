@echo off
echo === Rorinspektor YOLO Server ===
echo.

:: Finn Python 3.12
set PY=
for %%p in (
    "%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
    "C:\Python312\python.exe"
    "C:\Program Files\Python312\python.exe"
) do (
    if exist %%p set PY=%%p
)

if "%PY%"=="" (
    echo FEIL: Python 3.12 ikke funnet. Last ned fra python.org
    pause
    exit /b 1
)

echo Bruker Python: %PY%
echo.

:: Sett sti til denne mappen (USB)
set SERVER_DIR=%~dp0

:: Lag venv hvis den ikke finnes
if not exist "%SERVER_DIR%venv\Scripts\python.exe" (
    echo Setter opp virtuelt miljo...
    %PY% -m venv "%SERVER_DIR%venv"
)

:: Et eksisterende venv kan være fra en eldre versjon som mangler OpenCV eller
:: python-multipart. Kontroller de faktiske importene før serveren startes.
"%SERVER_DIR%venv\Scripts\python.exe" -c "import fastapi, uvicorn, PIL, ultralytics, cv2, multipart" 2>nul
if errorlevel 1 (
    echo Installerer eller oppdaterer serverpakker ^(tar noen minutter^)...
    "%SERVER_DIR%venv\Scripts\pip.exe" install -r "%SERVER_DIR%requirements.txt" --quiet
    if errorlevel 1 (
        echo FEIL: Klarte ikke installere serverpakkene.
        pause
        exit /b 1
    )
    echo.
)

echo Starter server pa http://localhost:8000
echo Trykk Ctrl+C for a stoppe.
echo.
"%SERVER_DIR%venv\Scripts\python.exe" "%SERVER_DIR%main.py"
pause
