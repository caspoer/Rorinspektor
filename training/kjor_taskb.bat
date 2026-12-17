@echo off
REM ====================================================================
REM  Rørinspektør — trening KUN på rapportskriving (Task B).
REM
REM  Ingen bilder, ingen vision-tower, korte sekvenser. Dette er den
REM  delen som faktisk hører hjemme i en språkmodell: gjøre en ferdig
REM  funnliste om til norsk rapporttekst med tilstandsvurdering og
REM  anbefalt tiltak. Deteksjonen hører hjemme i CV-modellen.
REM
REM  59 treningseksempler / 16 val / 12 test, gruppert på adresse — en
REM  testadresse kan ikke lekke inn via rapportteksten sin.
REM
REM  VIKTIG: pass paa at ingen annen trening kjoerer paa GPU-en foerst.
REM ====================================================================
setlocal
set LOGG=C:\rorinspektor-training\kjoring_taskb.log
echo Task B-kjoering startet %DATE% %TIME% > "%LOGG%"
set PY=C:\rorinspektor-training\venv\Scripts\python.exe
set KODE=D:\rorinspektor\training
set DATA=C:\rorinspektor-training\data_v3
set UT=C:\rorinspektor-training\output_taskb_v3

echo.
echo === Trener rapportskriving ===
REM Flere epoker enn Task A fordi settet er lite (59 eksempler), men
REM --early-stop 3 stopper naar val-tapet slutter aa forbedre seg, saa
REM den overtilpasser ikke i det stille.
"%PY%" -u "%KODE%\train_v3.py" ^
  --data "%DATA%\taskb_train.jsonl" ^
  --val-data "%DATA%\taskb_val.jsonl" ^
  --data-root "%DATA%" ^
  --out "%UT%" ^
  --epochs 8 --grad-accum 4 --lr 1e-4 ^
  --save-every 20 --val-examples 16 --early-stop 3 ^
  --debug-mask --log "%LOGG%"
if errorlevel 1 goto :feil

echo.
echo FERDIG. Beste adapter: %UT%\best_lora_adapter
echo Logg: %LOGG%
echo.
echo Test den paa de 12 holdt-ut rapportene med:
echo   "%PY%" "%KODE%\test_taskb_only.py" "ADRESSE 1" "ADRESSE 2" ...
pause
goto :slutt

:feil
echo.
echo KJOERINGEN STOPPET MED FEIL. Se %LOGG%
echo.
pause
exit /b 1

:slutt
endlocal
