"""
Arranque automático con la sesión del usuario.

    python -m jarvis --instalar-autoarranque
    python -m jarvis --quitar-autoarranque

* Windows: script .vbs en la carpeta Inicio que lanza ``pythonw`` sin consola.
* Linux:   lanzador XDG en ``~/.config/autostart`` (GNOME, KDE, XFCE...).
* macOS:   LaunchAgent en ``~/Library/LaunchAgents``.
"""

from __future__ import annotations

import os
import platform
import sys
from pathlib import Path

from .settings import BASE_DIR


def _python_sin_consola() -> str:
    ejecutable = Path(sys.executable)
    if platform.system() == "Windows":
        candidato = ejecutable.with_name("pythonw.exe")
        if candidato.exists():
            return str(candidato)
    return str(ejecutable)


def _ruta() -> Path:
    sistema = platform.system()
    if sistema == "Windows":
        return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Startup/Jarvis.vbs"
    if sistema == "Darwin":
        return Path.home() / "Library/LaunchAgents/com.jarvispc.asistente.plist"
    base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "autostart/jarvis.desktop"


def contenido(perfil: str = "") -> str:
    sistema = platform.system()
    python = _python_sin_consola()
    args = ["-m", "jarvis"] + (["--perfil", perfil] if perfil else [])
    if sistema == "Windows":
        comando = " ".join(f'""{a}""' for a in [python, *args])
        return (
            'Set shell = CreateObject("WScript.Shell")\r\n'
            f'shell.CurrentDirectory = "{BASE_DIR}"\r\n'
            f'shell.Run "{comando}", 0, False\r\n'
        )
    if sistema == "Darwin":
        argumentos = "".join(f"<string>{a}</string>" for a in [python, *args])
        return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
<key>Label</key><string>com.jarvispc.asistente</string>
<key>ProgramArguments</key><array>{argumentos}</array>
<key>WorkingDirectory</key><string>{BASE_DIR}</string>
<key>RunAtLoad</key><true/>
</dict></plist>
"""
    exec_ = " ".join(f'"{a}"' if " " in a else a for a in [python, *args])
    return (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Jarvis\n"
        "Comment=Asistente de escritorio por voz y teclado\n"
        f"Exec=sh -c 'cd \"{BASE_DIR}\" && exec {exec_}'\n"
        "X-GNOME-Autostart-enabled=true\n"
        "X-GNOME-Autostart-Delay=10\n"
        "Terminal=false\n"
    )


def instalar(perfil: str = "") -> Path:
    ruta = _ruta()
    ruta.parent.mkdir(parents=True, exist_ok=True)
    ruta.write_text(contenido(perfil), encoding="utf-8")
    return ruta


def quitar() -> Path | None:
    ruta = _ruta()
    if ruta.exists():
        ruta.unlink()
        return ruta
    return None
