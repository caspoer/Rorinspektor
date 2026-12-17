@echo off
cd /d "%~dp0"
echo Starter vurderingsappen. Apne http://127.0.0.1:8765 i nettleseren.
echo La dette vinduet sta apent mens du vurderer bilder.
"C:\rorinspektor-training\venv\Scripts\python.exe" training\review_app.py --state .codex_review\video_review_app_state.local --frames .codex_review\video_review_app_frames --inventory "C:\Users\Casperer\AppData\Local\Rorinspektor\private\zapit_review_inventory_20261124_091057.csv" --port 8765
echo.
echo Vurderingsappen er avsluttet. Eventuelle feilmeldinger star over.
pause
