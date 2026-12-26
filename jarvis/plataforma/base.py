"""Interfaz común y utilidades compartidas entre sistemas operativos."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import webbrowser
from datetime import datetime
from pathlib import Path


class NoSoportado(RuntimeError):
    pass


def ejecutar(args: list[str], comprobar: bool = True, timeout: float = 15) -> subprocess.CompletedProcess:
    logging.debug("Ejecutando: %s", args)
    return subprocess.run(args, check=comprobar, capture_output=True, text=True, timeout=timeout)


def lanzar(args: list[str]) -> None:
    """Lanza un proceso sin esperar ni heredar la consola."""
    kwargs: dict = {"stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name == "nt":
        kwargs["creationflags"] = 0x00000008 | 0x00000200  # DETACHED | NEW_GROUP
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(args, **kwargs)


def existe(binario: str) -> bool:
    return shutil.which(binario) is not None


class Plataforma:
    nombre = "generica"

    # ── carpetas ──────────────────────────────────────────────────
    def carpeta(self, nombre: str) -> Path | None:
        casa = Path.home()
        alias = {
            "inicio": casa, "home": casa, "casa": casa,
            "descargas": casa / "Downloads", "documentos": casa / "Documents",
            "escritorio": casa / "Desktop", "imagenes": casa / "Pictures",
            "musica": casa / "Music", "videos": casa / "Videos",
        }
        ruta = alias.get(nombre)
        if ruta is None:
            return None
        if not ruta.exists():
            # Linux en español: ~/Descargas, ~/Escritorio...
            for alternativa in (casa / nombre.capitalize(), casa / nombre):
                if alternativa.exists():
                    return alternativa
        return ruta

    # ── apertura ──────────────────────────────────────────────────
    def abrir(self, objetivo: str | Path) -> None:
        """Abre un archivo, carpeta o URL con la aplicación por defecto."""
        raise NotImplementedError

    def abrir_url(self, url: str) -> None:
        webbrowser.open(url, new=2)

    def descubrir_apps(self) -> dict[str, str]:
        """Aplicaciones instaladas: nombre en minúsculas → ejecutable/lanzador."""
        return {}

    def lanzar_app(self, destino: str) -> None:
        lanzar([destino])

    def cerrar_app(self, nombre: str) -> int:
        """Cierra procesos cuyo nombre contenga ``nombre``. Devuelve cuántos."""
        import psutil

        nombre = nombre.lower()
        cerrados = 0
        for proc in psutil.process_iter(["name", "pid"]):
            if nombre in (proc.info["name"] or "").lower() and proc.pid != os.getpid():
                try:
                    proc.terminate()
                    cerrados += 1
                except Exception:
                    pass
        return cerrados

    # ── energía ───────────────────────────────────────────────────
    def bloquear(self) -> None:
        raise NoSoportado("bloquear")

    def suspender(self) -> None:
        raise NoSoportado("suspender")

    def apagar(self, retraso_s: int) -> None:
        raise NoSoportado("apagar")

    def reiniciar(self, retraso_s: int) -> None:
        raise NoSoportado("reiniciar")

    def cancelar_apagado(self) -> bool:
        return False

    # ── audio y multimedia ────────────────────────────────────────
    def _tecla_multimedia(self, nombre: str, veces: int = 1) -> None:
        from pynput.keyboard import Controller, Key

        tecla = getattr(Key, nombre)
        teclado = Controller()
        for _ in range(veces):
            teclado.press(tecla)
            teclado.release(tecla)

    def volumen(self, nivel: int) -> None:
        raise NoSoportado("volumen")

    def subir_volumen(self, pasos: int = 5) -> None:
        self._tecla_multimedia("media_volume_up", pasos)

    def bajar_volumen(self, pasos: int = 5) -> None:
        self._tecla_multimedia("media_volume_down", pasos)

    def silenciar(self) -> None:
        self._tecla_multimedia("media_volume_mute")

    def multimedia(self, accion: str) -> None:
        """accion: play_pause | siguiente | anterior."""
        tecla = {
            "play_pause": "media_play_pause",
            "siguiente": "media_next",
            "anterior": "media_previous",
        }[accion]
        self._tecla_multimedia(tecla)

    def dispositivos_audio(self) -> list[str] | None:
        """Nombres de salidas de audio conectadas; None si no se puede saber."""
        return None

    def apps_usando_microfono(self) -> list[str] | None:
        """Programas (sin contar Jarvis) que graban del micrófono; None si no se puede saber."""
        return None

    # ── pantalla y escritorio ─────────────────────────────────────
    def captura(self, destino: Path) -> Path:
        destino.mkdir(parents=True, exist_ok=True)
        archivo = destino / f"captura_{datetime.now():%Y%m%d_%H%M%S}.png"
        try:
            import mss
            import mss.tools

            with mss.mss() as sct:
                img = sct.grab(sct.monitors[0])
                mss.tools.to_png(img.rgb, img.size, output=str(archivo))
            return archivo
        except ImportError:
            from PIL import ImageGrab

            ImageGrab.grab(all_screens=True).save(archivo)
            return archivo

    def notificar(self, titulo: str, mensaje: str) -> None:
        try:
            from plyer import notification

            notification.notify(title=titulo, message=mensaje, app_name="Jarvis", timeout=8)
        except Exception:
            logging.info("[Notificación] %s: %s", titulo, mensaje)

    def escribir_texto(self, texto: str) -> None:
        from pynput.keyboard import Controller

        Controller().type(texto)

    def portapapeles_leer(self) -> str:
        import pyperclip

        return pyperclip.paste()

    def portapapeles_escribir(self, texto: str) -> None:
        import pyperclip

        pyperclip.copy(texto)

    def ejecutar_shell(self, comando: str, timeout: float = 60) -> str:
        res = subprocess.run(comando, shell=True, capture_output=True, text=True, timeout=timeout)
        salida = (res.stdout or "") + (res.stderr or "")
        return salida.strip()[-2000:] or f"Código de salida {res.returncode}."
