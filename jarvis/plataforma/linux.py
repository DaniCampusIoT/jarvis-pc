"""Implementación para Linux (GNOME, KDE, XFCE... con systemd)."""

from __future__ import annotations

import configparser
import os
import shlex
from pathlib import Path

from .base import NoSoportado, Plataforma, ejecutar, existe, lanzar


def apps_de_source_outputs(texto: str, pid_propio: int) -> list[str]:
    """Extrae los programas que graban audio de la salida de ``pactl list source-outputs``."""
    apps: list[str] = []
    for bloque in texto.split("Source Output #")[1:]:
        props: dict[str, str] = {}
        for linea in bloque.splitlines():
            clave, sep, valor = linea.strip().partition(" = ")
            if sep:
                props[clave] = valor.strip().strip('"')
        if props.get("application.process.id") == str(pid_propio):
            continue
        nombre = props.get("application.process.binary") or props.get("application.name") or ""
        if nombre:
            apps.append(nombre.lower())
    return apps


class PlataformaLinux(Plataforma):
    nombre = "linux"

    def abrir(self, objetivo) -> None:
        lanzar(["xdg-open", str(objetivo)])

    def descubrir_apps(self) -> dict[str, str]:
        """Lee los lanzadores .desktop (incluye Flatpak y Snap)."""
        apps: dict[str, str] = {}
        datos = os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":")
        raices = [Path.home() / ".local/share/applications"] + [Path(d) / "applications" for d in datos]
        raices += [Path("/var/lib/flatpak/exports/share/applications"), Path("/var/lib/snapd/desktop/applications")]
        for raiz in raices:
            if not raiz.is_dir():
                continue
            for archivo in raiz.glob("*.desktop"):
                cp = configparser.ConfigParser(interpolation=None, strict=False)
                try:
                    cp.read(archivo, encoding="utf-8")
                    entrada = cp["Desktop Entry"]
                except Exception:
                    continue
                if entrada.get("NoDisplay", "false").lower() == "true" or entrada.get("Type") != "Application":
                    continue
                for clave in ("Name[es]", "Name", "GenericName[es]"):
                    if entrada.get(clave):
                        apps.setdefault(entrada[clave].lower(), str(archivo))
                apps.setdefault(archivo.stem.lower(), str(archivo))
        return apps

    def lanzar_app(self, destino: str) -> None:
        if destino.endswith(".desktop"):
            if existe("gtk-launch"):
                lanzar(["gtk-launch", Path(destino).stem])
                return
            cp = configparser.ConfigParser(interpolation=None, strict=False)
            cp.read(destino, encoding="utf-8")
            exec_ = cp["Desktop Entry"].get("Exec", "")
            args = [a for a in shlex.split(exec_) if not a.startswith("%")]
            lanzar(args)
            return
        lanzar(shlex.split(destino))

    def bloquear(self) -> None:
        for cmd in (
            ["loginctl", "lock-session"],
            ["xdg-screensaver", "lock"],
            ["gnome-screensaver-command", "-l"],
            ["dm-tool", "lock"],
        ):
            if existe(cmd[0]) and ejecutar(cmd, comprobar=False).returncode == 0:
                return
        raise NoSoportado("No encuentro cómo bloquear la sesión en este escritorio.")

    def suspender(self) -> None:
        ejecutar(["systemctl", "suspend"])

    def apagar(self, retraso_s: int) -> None:
        minutos = max(1, round(retraso_s / 60))
        ejecutar(["shutdown", "-h", f"+{minutos}"])

    def reiniciar(self, retraso_s: int) -> None:
        minutos = max(1, round(retraso_s / 60))
        ejecutar(["shutdown", "-r", f"+{minutos}"])

    def cancelar_apagado(self) -> bool:
        return existe("shutdown") and ejecutar(["shutdown", "-c"], comprobar=False).returncode == 0

    def volumen(self, nivel: int) -> None:
        nivel = max(0, min(100, nivel))
        if existe("wpctl"):
            ejecutar(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", f"{nivel / 100:.2f}"])
        elif existe("pactl"):
            ejecutar(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"{nivel}%"])
        elif existe("amixer"):
            ejecutar(["amixer", "-q", "sset", "Master", f"{nivel}%"])
        else:
            raise NoSoportado("Instala wpctl, pactl o amixer para controlar el volumen.")

    def subir_volumen(self, pasos: int = 5) -> None:
        if existe("pactl"):
            ejecutar(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"+{pasos * 2}%"])
        else:
            super().subir_volumen(pasos)

    def bajar_volumen(self, pasos: int = 5) -> None:
        if existe("pactl"):
            ejecutar(["pactl", "set-sink-volume", "@DEFAULT_SINK@", f"-{pasos * 2}%"])
        else:
            super().bajar_volumen(pasos)

    def silenciar(self) -> None:
        if existe("pactl"):
            ejecutar(["pactl", "set-sink-mute", "@DEFAULT_SINK@", "toggle"])
        else:
            super().silenciar()

    def dispositivos_audio(self) -> list[str] | None:
        if not existe("pactl"):
            return None
        res = ejecutar(["pactl", "list", "sinks"], comprobar=False, timeout=5)
        return [linea.split(":", 1)[1].strip() for linea in res.stdout.splitlines() if linea.strip().startswith("Description:")]

    def apps_usando_microfono(self) -> list[str] | None:
        if not existe("pactl"):
            return None
        res = ejecutar(["pactl", "list", "source-outputs"], comprobar=False, timeout=5)
        if res.returncode != 0:
            return None
        return apps_de_source_outputs(res.stdout, os.getpid())

    def multimedia(self, accion: str) -> None:
        if existe("playerctl"):
            ejecutar(["playerctl", {"play_pause": "play-pause", "siguiente": "next", "anterior": "previous"}[accion]])
        else:
            super().multimedia(accion)

    def notificar(self, titulo: str, mensaje: str) -> None:
        if existe("notify-send"):
            ejecutar(["notify-send", "-a", "Jarvis", titulo, mensaje], comprobar=False)
        else:
            super().notificar(titulo, mensaje)

    def captura(self, destino: Path) -> Path:
        try:
            return super().captura(destino)
        except Exception:
            from datetime import datetime

            archivo = destino / f"captura_{datetime.now():%Y%m%d_%H%M%S}.png"
            for cmd in (["gnome-screenshot", "-f", str(archivo)], ["spectacle", "-b", "-n", "-o", str(archivo)], ["scrot", str(archivo)]):
                if existe(cmd[0]):
                    ejecutar(cmd)
                    return archivo
            raise
