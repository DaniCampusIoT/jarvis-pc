"""Arranca el avatar flotante (jarvis/io/burbuja.py) en un proceso aparte, si hay escritorio y PySide6."""

from __future__ import annotations

import importlib.util
import logging
import os
import subprocess
import sys


def lanzar_avatar(ajustes) -> subprocess.Popen | None:
    if getattr(sys, "frozen", False):
        logging.info("Avatar: no disponible en la versión empaquetada.")
        return None
    if sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return None  # sin escritorio (servidor, SSH)
    if importlib.util.find_spec("PySide6") is None:
        logging.info("Avatar desactivado: falta PySide6 (.venv/bin/pip install PySide6-Essentials).")
        return None
    orden = [sys.executable, "-m", "jarvis.io.burbuja", "--datos", str(ajustes.ruta("datos")),
             "--puerto", str(int(ajustes.get("api.puerto", 8765))), "--escala", str(float(ajustes.get("avatar.tamano", 1.0)))]
    try:
        registro = open(ajustes.ruta("logs") / "avatar.log", "a", encoding="utf-8")
        return subprocess.Popen(orden, stdout=registro, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL)
    except OSError as error:
        logging.warning("No se pudo abrir el avatar: %s", error)
        return None
