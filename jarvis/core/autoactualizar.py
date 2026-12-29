"""
Actualización de Jarvis desde GitHub.

Jarvis se instala clonando el repositorio, así que actualizarse es:
``git fetch`` → ver si la rama remota tiene commits nuevos → ``git pull --ff-only``
→ si cambió ``requirements.txt``, ``pip install -r requirements.txt`` → reiniciarse.

No toca tus archivos: ``config.yaml``, ``.env`` y ``data/`` no están en el
repositorio. Si has cambiado a mano algún archivo del código, no se fuerza
nada: avisa y lo deja como está.
"""

from __future__ import annotations

import logging
import os
import subprocess
import sys
import threading
from pathlib import Path

from ..settings import BASE_DIR


class Autoactualizador:
    def __init__(self, raiz: Path = BASE_DIR):
        self.raiz = raiz
        self.ocupado = threading.Lock()
        self.ultima: dict = {}

    def _git(self, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
        # LC_ALL=C: mensajes en inglés, que «actualizar» interpreta, sea cual sea el idioma del sistema.
        return subprocess.run(["git", "-C", str(self.raiz), *args], capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL, env={**os.environ, "LC_ALL": "C"})

    def disponible(self) -> bool:
        return (self.raiz / ".git").exists() and not getattr(sys, "frozen", False)

    def _rama_remota(self) -> str:
        r = self._git("rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "origin/main"

    def comprobar(self) -> dict:
        """Busca versión nueva. Devuelve {"hay": bool, "cambios": [títulos], "error": str}."""
        if not self.disponible():
            return {"hay": False, "error": "Esta copia de Jarvis no se instaló con git, así que no puedo actualizarla sola."}
        remota = self._rama_remota()
        r = self._git("fetch", "--quiet", *remota.split("/", 1))
        if r.returncode != 0:
            logging.warning("git fetch: %s", r.stderr.strip())
            return {"hay": False, "error": "No he podido conectar con GitHub para buscar actualizaciones."}
        r = self._git("log", "--no-merges", "--format=%s", f"HEAD..{remota}")
        cambios = [c for c in r.stdout.splitlines() if c.strip()]
        self.ultima = {"hay": bool(cambios), "cambios": cambios, "remota": remota}
        return self.ultima

    def actualizar(self) -> dict:
        """Descarga e instala. Devuelve {"ok": bool, "texto": str, "reiniciar": bool}."""
        if not self.ocupado.acquire(blocking=False):
            return {"ok": False, "texto": "Ya me estoy actualizando.", "reiniciar": False}
        try:
            info = self.comprobar()
            if info.get("error"):
                return {"ok": False, "texto": info["error"], "reiniciar": False}
            if not info["hay"]:
                return {"ok": True, "texto": "Ya tengo la última versión.", "reiniciar": False}
            antes = self._git("rev-parse", "HEAD").stdout.strip()
            r = self._git("pull", "--ff-only", "--quiet", timeout=120)
            if r.returncode != 0:
                logging.warning("git pull: %s", r.stderr.strip())
                detalle = "tienes cambios propios en el código" if "overwritten" in r.stderr or "local changes" in r.stderr \
                    else "git no ha podido aplicar los cambios"
                return {"ok": False, "texto": f"No he podido actualizarme: {detalle}. Mira «git status» en la carpeta de Jarvis.",
                        "reiniciar": False}
            cambiados = self._git("diff", "--name-only", antes, "HEAD").stdout.split()
            if "requirements.txt" in cambiados:
                p = subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", str(self.raiz / "requirements.txt")],
                                   capture_output=True, text=True, timeout=900)
                if p.returncode != 0:
                    logging.warning("pip install: %s", p.stderr[-500:])
                    return {"ok": False, "reiniciar": True, "texto": "He descargado la versión nueva, pero no he podido instalar "
                                                                     "las dependencias. Revisa el registro."}
            n = len(info["cambios"])
            return {"ok": True, "reiniciar": True,
                    "texto": f"Actualizado con {n} cambio{'s' if n != 1 else ''}. Me reinicio para aplicarlo."}
        finally:
            self.ocupado.release()


def resumen_cambios(cambios: list[str], maximo: int = 5) -> str:
    lista = "; ".join(cambios[:maximo])
    return lista + (f" y {len(cambios) - maximo} más" if len(cambios) > maximo else "")


def lanzar(asistente, avisar_si_no_hay: bool = True) -> bool:
    """Busca e instala la versión nueva en segundo plano, avisa y reinicia Jarvis. False si ya estaba en marcha."""
    auto: Autoactualizador = asistente.servicios.setdefault("autoactualizador", Autoactualizador())
    if auto.ocupado.locked():
        return False

    def trabajo():
        try:
            res = auto.actualizar()
        except Exception as error:  # git o pip colgados, sin red...
            logging.exception("Autoactualización")
            res = {"ok": False, "texto": f"No he podido actualizarme: {error}", "reiniciar": False}
        if res["ok"] and not res["reiniciar"] and not avisar_si_no_hay:
            return
        asistente.notificar(res["texto"], "Actualización de Jarvis")
        if res["reiniciar"]:
            asistente.reiniciar = True
            threading.Timer(4, asistente.salir.set).start()  # deja terminar de hablar

    threading.Thread(target=trabajo, name="autoactualizar", daemon=True).start()
    return True


def reiniciar_proceso() -> None:
    """Sustituye este proceso por un Jarvis nuevo con los mismos argumentos (los sockets se cierran solos)."""
    logging.info("Reiniciando Jarvis…")
    os.chdir(BASE_DIR)
    os.execv(sys.executable, [sys.executable, "-m", "jarvis", *sys.argv[1:]])
