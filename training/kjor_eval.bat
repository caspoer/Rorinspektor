@echo off
REM ====================================================================
REM  Evaluer beste adapter mot testsettet — de tre holdt-ut adressene.
REM
REM  Kjoeres naar treningen er stoppet manuelt, saa steg 4 i
REM  kjor_trening.bat aldri fikk kjoert. Bruker best_lora_adapter, som
REM  er checkpointet med lavest val-tap (steg 250, val_tap=0.0952) -
REM  IKKE det siste, som var i ferd med aa overtilpasse.
REM
REM  VIKTIG: treningen maa vaere stoppet foerst. Sjekk at ingen
REM  python.exe kjoerer i Oppgavebehandling.
REM ====================================================================
setlocal
set PY=C:\rorinspektor-training\venv\Scripts\python.exe
set KODE=D:\rorinspektor\training
set DATA=C:\rorinspektor-training\data_v3

echo.
echo === Evaluering paa testsettet (837 bilder, ~40 min) ===
"%PY%" -u "%KODE%\eval_taskA_v3.py" ^
  --adapter "C:\rorinspektor-training\output_v3\best_lora_adapter" ^
  --test "%DATA%\vlm_test.jsonl" ^
  --data-root "%DATA%" ^
  --json-ut "C:\rorinspektor-training\eval_v3.json" ^
  --stille --log "C:\rorinspektor-training\eval.log"
if errorlevel 1 goto :feil

echo.
echo FERDIG. Tallene ligger i C:\rorinspektor-training\eval_v3.json
echo Full logg: C:\rorinspektor-training\eval.log
pause
goto :slutt

:feil
echo.
echo EVALUERINGEN STOPPET MED FEIL. Se C:\rorinspektor-training\eval.log
echo.
pause
exit /b 1

:slutt
endlocal
