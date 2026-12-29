"""
Instala solo lo que le falta: módulos de Python (pip, en el mismo entorno de Jarvis) y programas del sistema
(apt/dnf/pacman en Linux, winget en Windows).

Para no instalar cualquier cosa, solo acepta:
- módulos que estén en requirements*.txt o en MODULOS;
- programas que estén en PROGRAMAS o que el propio código de Jarvis pida con «sudo apt install X».
En Linux, si hace falta contraseña de administrador, la pide la ventana del sistema (pkexec); sin ella, avisa.
"""

from __future__ import annotations

import importlib
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
from pathlib import Path

from ..settings import BASE_DIR

# módulo que se importa → paquete de pip
MODULOS = {
    "PIL": "Pillow", "yaml": "PyYAML", "cv2": "opencv-python", "sklearn": "scikit-learn", "docx": "python-docx",
    "pptx": "python-pptx", "fitz": "pymupdf", "bs4": "beautifulsoup4", "googleapiclient": "google-api-python-client",
    "google_auth_oauthlib": "google-auth-oauthlib", "PySide6": "PySide6-Essentials", "dotenv": "python-dotenv",
    "faster_whisper": "faster-whisper", "openwakeword": "openwakeword", "sounddevice": "sounddevice",
    "pytest": "pytest", "spotipy": "spotipy", "pystray": "pystray", "pynput": "pynput", "pyperclip": "pyperclip",
    "psutil": "psutil", "vosk": "vosk", "openpyxl": "openpyxl", "pypdf": "pypdf", "playwright": "playwright",
}
# programa → paquete del sistema (Linux) y id de winget (Windows)
PROGRAMAS = {
    "wmctrl": ("wmctrl", None), "xdotool": ("xdotool", None), "ydotool": ("ydotool", None), "xprop": ("x11-utils", None),
    "xprintidle": ("xprintidle", None), "playerctl": ("playerctl", None), "ffmpeg": ("ffmpeg", "Gyan.FFmpeg"),
    "ffprobe": ("ffmpeg", "Gyan.FFmpeg"), "lp": ("cups-client", None), "tesseract": ("tesseract-ocr", "UB-Mannheim.TesseractOCR"),
    "pdftotext": ("poppler-utils", None), "notify-send": ("libnotify-bin", None), "xclip": ("xclip", None),
    "xsel": ("xsel", None), "wl-copy": ("wl-clipboard", None), "gdbus": ("libglib2.0-bin", None),
    "espeak-ng": ("espeak-ng", None), "git": ("git", "Git.Git"),
}

_PISTA = re.compile(r"(?:sudo )?(?:apt(?:-get)?|dnf|pacman -S) install (?:-y )?([a-z0-9][a-z0-9.+-]+)"
                    r"|pip install (?:-U )?([A-Za-z0-9][A-Za-z0-9._-]+)"
                    r"|(?:instala|instalar|necesito|falta) (?:el programa |el módulo |el paquete )?([a-z0-9][a-z0-9.+-]+)\b", re.I)
_cerrojo = threading.Lock()
_intentados: set[str] = set()  # una vez por sesión: si falló, no insistir en cada orden


def _permitidos_pip() -> set[str]:
    nombres = {p.lower() for p in MODULOS.values()}
    for f in Path(BASE_DIR).glob("requirements*.txt"):
        for linea in f.read_text(encoding="utf-8", errors="ignore").splitlines():
            nombre = re.split(r"[\s<>=!~\[;#]", linea.strip(), maxsplit=1)[0]
            if nombre:
                nombres.add(nombre.lower())
    return nombres


def detectar(texto: str) -> tuple[str, str] | None:
    """De un mensaje de error («instala wmctrl: sudo apt install wmctrl») saca ("programa", "wmctrl") o ("modulo", "x")."""
    for m in _PISTA.finditer(texto or ""):
        apt, pip, suelto = m.groups()
        if pip:
            return "pip", pip
        nombre = (apt or suelto or "").lower()
        if apt or nombre in PROGRAMAS or nombre in {p for p, _ in PROGRAMAS.values()}:
            return "programa", nombre
    return None


def falta_de_error(error: BaseException) -> tuple[str, str] | None:
    if isinstance(error, ModuleNotFoundError) and error.name:
        return "modulo", error.name.split(".")[0]
    if isinstance(error, FileNotFoundError) and error.filename:
        nombre = os.path.basename(str(error.filename))
        if nombre in PROGRAMAS and not shutil.which(nombre):
            return "programa", nombre
    return detectar(str(error))


def _pip(paquete: str) -> bool:
    if paquete.lower() not in _permitidos_pip():
        logging.warning("No instalo %s: no está entre las dependencias de Jarvis.", paquete)
        return False
    p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", paquete], capture_output=True, text=True,
                       timeout=900, stdin=subprocess.DEVNULL)
    if p.returncode != 0:
        logging.warning("pip install %s: %s", paquete, p.stderr[-400:])
    importlib.invalidate_caches()
    return p.returncode == 0


def _sistema(nombre: str) -> bool:
    paquete, winget = PROGRAMAS.get(nombre, (nombre, None))
    if os.name == "nt":
        if not winget or not shutil.which("winget"):
            return False
        orden = ["winget", "install", "--id", winget, "-e", "--silent", "--accept-package-agreements",
                 "--accept-source-agreements"]
    else:
        gestor = next((g for g in (["apt-get", "install", "-y"], ["dnf", "install", "-y"], ["pacman", "-S", "--noconfirm"])
                       if shutil.which(g[0])), None)
        if gestor is None:
            return False
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            prefijo = []
        elif shutil.which("sudo") and subprocess.run(["sudo", "-n", "true"], capture_output=True).returncode == 0:
            prefijo = ["sudo", "-n"]
        elif shutil.which("pkexec") and (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
            prefijo = ["pkexec"]  # el sistema pide la contraseña en una ventana
        else:
            return False
        orden = prefijo + gestor + [paquete]
    p = subprocess.run(orden, capture_output=True, text=True, timeout=900, stdin=subprocess.DEVNULL,
                       env={**os.environ, "DEBIAN_FRONTEND": "noninteractive"})
    if p.returncode != 0:
        logging.warning("%s: %s", " ".join(orden), (p.stderr or p.stdout)[-400:])
    return p.returncode == 0


def instalar(falta: tuple[str, str], avisar=None) -> bool:
    """Instala lo que falta. True si ya está disponible. avisar(texto) para contarlo al usuario."""
    tipo, nombre = falta
    clave = f"{tipo}:{nombre}"
    with _cerrojo:
        if clave in _intentados:
            return False
        _intentados.add(clave)
        if tipo in {"modulo", "pip"}:
            paquete = MODULOS.get(nombre, nombre) if tipo == "modulo" else nombre
            if avisar:
                avisar(f"Me falta el módulo {paquete}. Lo instalo y sigo…")
            ok = _pip(paquete)
        else:
            if shutil.which(nombre):
                return True
            if avisar:
                avisar(f"Me falta el programa {nombre}. Lo instalo y sigo…")
            ok = _sistema(nombre)
        if ok:
            _intentados.discard(clave)
            logging.info("Instalado %s", nombre)
        return ok


def asegurar_modulo(modulo: str, avisar=None):
    """import modulo, instalándolo antes si falta."""
    try:
        return importlib.import_module(modulo)
    except ModuleNotFoundError:
        if not instalar(("modulo", modulo), avisar):
            raise
        return importlib.import_module(modulo)


def asegurar_programa(nombre: str, avisar=None) -> bool:
    return bool(shutil.which(nombre)) or instalar(("programa", nombre), avisar)
