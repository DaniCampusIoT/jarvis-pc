# Instalador para Windows 10/11. Uso (PowerShell):
#   powershell -ExecutionPolicy Bypass -File scripts\instalar.ps1 [-Completo]
#   -Completo  añade voz neuronal (Piper), openWakeWord, verificación de voz y memoria semántica.
param([switch]$Completo)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

Write-Host "==> Entorno virtual"
python -m venv .venv
.\.venv\Scripts\python -m pip install --upgrade pip
.\.venv\Scripts\pip install -r requirements.txt
if ($Completo) { .\.venv\Scripts\pip install -r requirements-extra.txt }

Write-Host "==> Modelos"
New-Item -ItemType Directory -Force models | Out-Null
if (-not (Test-Path models\vosk-model-small-es-0.42)) {
  $zip = Join-Path $env:TEMP "vosk-es.zip"
  Invoke-WebRequest https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip -OutFile $zip
  Expand-Archive $zip -DestinationPath models -Force
  Remove-Item $zip
}
if ($Completo -and -not (Test-Path models\es_ES-davefx-medium.onnx)) {
  $base = "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium"
  Invoke-WebRequest "$base/es_ES-davefx-medium.onnx" -OutFile models\es_ES-davefx-medium.onnx
  Invoke-WebRequest "$base/es_ES-davefx-medium.onnx.json" -OutFile models\es_ES-davefx-medium.onnx.json
}

Write-Host "==> Configuración"
if (-not (Test-Path config.yaml)) { Copy-Item config.example.yaml config.yaml }
if (-not (Test-Path rutinas.yaml)) { Copy-Item rutinas.example.yaml rutinas.yaml }
if (-not (Test-Path .env)) { Copy-Item .env.example .env }

.\.venv\Scripts\python -m jarvis --diagnostico
$r = Read-Host "¿Arrancar Jarvis automáticamente al iniciar sesión? [s/N]"
if ($r -match "^[sS]") { .\.venv\Scripts\python -m jarvis --instalar-autoarranque }
Write-Host "Listo. Ejecuta: .venv\Scripts\python -m jarvis"
