@echo off
REM ====================================================================
REM  Rørinspektør — full treningskjøring i fire steg.
REM
REM  Kjør:  D:\rorinspektor\training\kjor_trening.bat
REM
REM  Steg 1 krever miljoevariabelen RORINSPEKTOR_TESTADRESSER med
REM  testadressene kommaseparert. De er kundeopplysninger og ligger ikke
REM  i Git. Se prepare_dataset_v3.py.
REM
REM  Task B trenes SEPARAT med kjor_taskb.bat. Blandet i samme kjoering
REM  bestemmer det lengste eksempelet minnebruken: maalt 13,3 GB paa et
REM  8 GB-kort, som ga 90-193 s/steg i stedet for 5.
REM
REM  Hvert parameter er begrunnet i TRENINGSOPPSETT.md. Kort versjon:
REM    --epochs 1 --max-steps 400 : val-tapet var best paa steg 250 og
REM        daarligere paa 500. 2 epoker (1716 steg) var arvet og kostet
REM        10 timer GPU-tid uten gevinst.
REM    --save-every 50 : med 250 fikk vi bare to maalinger paa ti timer,
REM        og toppen laa paa den foerste. Vi saa aldri kurven.
REM    --maks-tokens 600 : maalt lengste Task A-sekvens er 478 tokens.
REM        Var 900, som aldri kunne slaa inn.
REM
REM  Steg 2 er en PORT: finner revisjonen lekkasje mellom splittene,
REM  stopper kjøringen. Det er med vilje. En treningskjøring på et
REM  datasett med lekkasje produserer tall du ikke kan stole på, og
REM  bruker seks timer GPU-tid på å gjøre det.
REM ====================================================================
setlocal
set LOGG=C:\rorinspektor-training\kjoring.log
echo Kjoering startet %DATE% %TIME% > "%LOGG%"
set PY=C:\rorinspektor-training\venv\Scripts\python.exe
set KODE=D:\rorinspektor\training
REM Ny outputmappe etter at byte-identiske normal- og videoframes ble
REM deduplisert før split. Beholder data_v3 urørt som feilsøkingsspor.
set DATA=C:\rorinspektor-training\data_v4
set UT=C:\rorinspektor-training\output_v4
set FUNN=C:\rorinspektor-training\reports_parsed\findings_with_video.json

echo.
echo === 1/4  Bygger datasett (gruppert 3-veis split) ===
"%PY%" "%KODE%\prepare_dataset_v3.py" ^
  --mapping "%KODE%\mapping\zapit_to_wrc_mapping.csv" ^
  --zapit-dir "D:\rorinspektor\zapit_bilder" ^
  --out "%DATA%" ^
  --reports-findings "%FUNN%" ^
  --taskb "C:\rorinspektor-training\data\report_examples.jsonl" ^
  --normal-dir "D:\rorinspektor\training_run" ^
  --videos-dir "%USERPROFILE%\Downloads\Zapit_Videoer"
if errorlevel 1 goto :feil

echo.
echo === 2/4  Revisjon (stopper ved lekkasje) ===
"%PY%" "%KODE%\audit_dataset.py" --data-dir "%DATA%" --findings "%FUNN%" --strict
if errorlevel 1 (
  echo.
  echo REVISJONEN FANT HARDE FEIL. Treningen er IKKE startet.
  echo Les listen over, rett aarsaken, og kjoer paa nytt.
  goto :feil
)

echo.
echo === 3/4  Trening (Task A - kun bilder) ===
REM --debug-mask skriver ut nøyaktig hvilke tokens tapet regnes på for de
REM to første eksemplene. Les de linjene før du lar den gå videre: står
REM det fortsatt bildetokens eller prompttekst der, er maskeringen feil.
"%PY%" -u "%KODE%\train_v3.py" ^
  --data "%DATA%\vlm_sft.jsonl" ^
  --val-data "%DATA%\vlm_val.jsonl" ^
  --data-root "%DATA%" ^
  --out "%UT%" ^
  --epochs 1 --max-steps 400 --grad-accum 8 --lr 1e-4 --save-every 50 ^
  --early-stop 3 --kun taska --maks-tokens 600 --tom-cache-hver 20 ^
  --debug-mask --log "%LOGG%"
if errorlevel 1 goto :feil

echo.
echo === 4/4  Evaluering paa testsettet (hele adresser holdt ut) ===
"%PY%" "%KODE%\eval_taskA_v3.py" ^
  --adapter "%UT%\best_lora_adapter" ^
  --test "%DATA%\vlm_test.jsonl" ^
  --data-root "%DATA%" ^
  --json-ut "C:\rorinspektor-training\eval_v3.json" ^
  --stille --log "%LOGG%"
if errorlevel 1 goto :feil

echo.
echo FERDIG. Tallene ligger i C:\rorinspektor-training\eval_v3.json
echo Full logg: %LOGG%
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
