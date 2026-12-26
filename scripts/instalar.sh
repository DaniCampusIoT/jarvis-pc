#!/usr/bin/env bash
# Instalador para Linux (Debian/Ubuntu/Fedora/Arch). Uso: bash scripts/instalar.sh [--completo]
#   --completo  añade voz neuronal (Piper), openWakeWord, verificación de voz y memoria semántica.
set -euo pipefail
cd "$(dirname "$0")/.."

echo "==> Paquetes del sistema"
if command -v apt-get >/dev/null; then
  sudo apt-get install -y python3-venv python3-tk espeak-ng libportaudio2 libnotify-bin playerctl pulseaudio-utils wmctrl xdotool unzip curl
elif command -v dnf >/dev/null; then
  sudo dnf install -y python3-tkinter espeak-ng portaudio libnotify playerctl pulseaudio-utils wmctrl xdotool unzip curl
elif command -v pacman >/dev/null; then
  sudo pacman -S --needed --noconfirm python tk espeak-ng portaudio libnotify playerctl libpulse wmctrl xdotool unzip curl
fi

echo "==> Entorno virtual"
python3 -m venv .venv
.venv/bin/pip install --upgrade pip
.venv/bin/pip install -r requirements.txt
if [[ "${1:-}" == "--completo" ]]; then
  .venv/bin/pip install -r requirements-extra.txt
fi

echo "==> Modelos"
mkdir -p models
if [[ ! -d models/vosk-model-small-es-0.42 ]]; then
  curl -L -o /tmp/vosk-es.zip https://alphacephei.com/vosk/models/vosk-model-small-es-0.42.zip
  unzip -q /tmp/vosk-es.zip -d models && rm /tmp/vosk-es.zip
fi
if [[ "${1:-}" == "--completo" && ! -f models/es_ES-davefx-medium.onnx ]]; then
  base=https://huggingface.co/rhasspy/piper-voices/resolve/main/es/es_ES/davefx/medium
  curl -L -o models/es_ES-davefx-medium.onnx "$base/es_ES-davefx-medium.onnx"
  curl -L -o models/es_ES-davefx-medium.onnx.json "$base/es_ES-davefx-medium.onnx.json"
fi

echo "==> Configuración"
[[ -f config.yaml ]] || cp config.example.yaml config.yaml
[[ -f rutinas.yaml ]] || cp rutinas.example.yaml rutinas.yaml
[[ -f .env ]] || cp .env.example .env

.venv/bin/python -m jarvis --diagnostico
read -r -p "¿Arrancar Jarvis automáticamente al iniciar sesión? [s/N] " r
if [[ "$r" =~ ^[sS] ]]; then .venv/bin/python -m jarvis --instalar-autoarranque; fi
echo "Listo. Ejecuta: .venv/bin/python -m jarvis"
