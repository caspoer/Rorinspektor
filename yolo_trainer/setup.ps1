$ErrorActionPreference = "Stop"

$package = $PSScriptRoot
$venv = Join-Path $package ".venv"
$python = Join-Path $venv "Scripts\python.exe"

if (-not (Test-Path -LiteralPath $python)) {
    Write-Host "Oppretter virtuelt miljø i $venv"
    python -m venv $venv
}

Write-Host "Oppgraderer pip"
& $python -m pip install --upgrade pip

Write-Host "Installerer PyTorch cu128 (RTX 50-serien)"
& $python -m pip install torch torchvision --index-url https://download.pytorch.org/whl/cu128

Write-Host "Installerer øvrige avhengigheter"
& $python -m pip install -r (Join-Path $package "requirements.txt")

Write-Host "Verifiserer miljøet"
& $python -c "import torch, ultralytics, cv2; print('torch', torch.__version__, 'cuda', torch.cuda.is_available()); print('ultralytics', ultralytics.__version__); print('opencv', cv2.__version__)"

Write-Host "Ferdig. Start med yolo_trainer\start_trainer.bat"
