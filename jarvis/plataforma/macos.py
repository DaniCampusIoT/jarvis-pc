"""Implementación básica para macOS (extra: el objetivo es Windows y Linux)."""

from __future__ import annotations

from pathlib import Path

from .base import Plataforma, ejecutar, lanzar


class PlataformaMac(Plataforma):
    nombre = "macos"

    def abrir(self, objetivo) -> None:
        lanzar(["open", str(objetivo)])

    def descubrir_apps(self) -> dict[str, str]:
        apps = {}
        for raiz in (Path("/Applications"), Path.home() / "Applications"):
            if raiz.exists():
                for app in raiz.glob("*.app"):
                    apps[app.stem.lower()] = str(app)
        return apps

    def lanzar_app(self, destino: str) -> None:
        lanzar(["open", destino])

    def bloquear(self) -> None:
        ejecutar(["pmset", "displaysleepnow"])

    def suspender(self) -> None:
        ejecutar(["pmset", "sleepnow"])

    def apagar(self, retraso_s: int) -> None:
        ejecutar(["osascript", "-e", 'tell app "System Events" to shut down'])

    def reiniciar(self, retraso_s: int) -> None:
        ejecutar(["osascript", "-e", 'tell app "System Events" to restart'])

    def volumen(self, nivel: int) -> None:
        ejecutar(["osascript", "-e", f"set volume output volume {max(0, min(100, nivel))}"])

    def notificar(self, titulo: str, mensaje: str) -> None:
        ejecutar(
            ["osascript", "-e", f'display notification "{mensaje}" with title "{titulo}"'],
            comprobar=False,
        )
