@echo off
setlocal
cd /d "%~dp0.."

if exist "yolo_trainer\.venv\Scripts\python.exe" (
    set "PY=yolo_trainer\.venv\Scripts\python.exe"
) else (
    set "PY=python"
)

"%PY%" -m yolo_trainer.cli serve %*
endlocal
