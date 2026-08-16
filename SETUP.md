# Treningsmiljø — hvor ting bor

`D:` er en ekstern USB-pinne (SanDisk 3.2Gen1, 56 GB), ikke en intern SSD.
Tregere I/O og begrenset plass gjør den dårlig egnet til Python-miljøer,
modellvekter og treningskjøringer. Derfor:

- **Kode/konfig som er versjonskontrollert** ligger her i repoet (`D:\rorinspektor\training\`):
  `mapping/`, `requirements.txt`, `gpu_smoke_test.py`, og etter hvert
  `prepare_dataset.py`, `distill_reports.py`, `configs/*.yaml`.
- **Tunge, genererte ting** ligger på den interne NVMe-SSD-en i stedet:
  `C:\rorinspektor-training\`
  - `venv\` — Python-miljø (PyTorch, transformers, LLaMA-Factory osv.)
  - `data\` — forberedt treningsdatasett (generert av `prepare_dataset.py`)
  - `output\` — checkpoints + ferdig sammenslått modell

Kjør treningsverktøy med:
```
C:\rorinspektor-training\venv\Scripts\python.exe D:\rorinspektor\training\<script>.py --out C:\rorinspektor-training\data
```

`zapit_bilder/` (kildebildene, ~700 MB) ligger fortsatt på `D:` siden den
kun leses én gang av `prepare_dataset.py` for å bygge det forberedte
datasettet på `C:` — ingen grunn til å duplisere 700 MB for en engangslesing.
