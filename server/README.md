# Rørinspektør YOLO Server

FastAPI server that runs YOLOv8 inference on pipe inspection video frames.

## Kjør lokalt

```bash
cd server
pip install -r requirements.txt
# Legg best.pt i mappen (fra Google Colab-trening), eller bruk placeholder yolov8n.pt
python main.py
# Server starter på http://localhost:8000
```

## Kjør med Docker

```bash
cd server
# Kopier best.pt hit hvis du har en trent modell
docker build -t rorinspektor-yolo .
docker run -p 8000:8000 rorinspektor-yolo
```

## Deploy på Render (gratis)

1. Gå til https://render.com og opprett en konto
2. "New → Web Service" → koble til GitHub-repo
3. Sett Root Directory: `server`
4. Build Command: `pip install -r requirements.txt`
5. Start Command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
6. Kopier URL (f.eks. `https://rorinspektor-yolo.onrender.com`) inn i appen under Innstillinger → YOLO Server URL

## Deploy på Railway

```bash
cd server
railway up
```

## API

### GET /health
```json
{ "status": "ok", "model": "best.pt" }
```

### POST /analyze
```json
{
  "frames": [
    { "base64Jpeg": "...", "timeSeconds": 0.0, "distanceMeters": 0.0 }
  ],
  "dim": "150",
  "material": "Plast"
}
```

Respons:
```json
{
  "findings": [
    {
      "kode": "CRL",
      "navn": "Sprekk (langsgående)",
      "grad": 4,
      "klokke": "6",
      "avstand": 1.5,
      "confidence": 87
    }
  ]
}
```

## Modell

Serveren leter etter `best.pt` i samme mappe. Hvis den ikke finnes brukes `yolov8n.pt` som placeholder (generell YOLO uten pipe-spesifikk trening).

For å trene en pipe-spesifikk modell: bruk `colab_yolo_training.ipynb` i rotmappen og last ned `best.pt` fra Google Drive.
