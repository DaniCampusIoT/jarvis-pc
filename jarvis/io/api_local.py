"""
API HTTP local (solo 127.0.0.1) para enviar órdenes a Jarvis desde
fuera: atajos de Wayland, scripts, Stream Deck, otras apps...

    POST http://127.0.0.1:8765/orden
    Cabecera:  X-Jarvis-Token: <contenido de data/api_token>
    Cuerpo:    {"texto": "pon un temporizador de 5 minutos"}

Responde con {"respuesta": "..."}. El token se genera al primer
arranque y protege frente a otras webs/procesos que llamen al puerto.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

PUERTO_POR_DEFECTO = 8765


def obtener_token(carpeta_datos: Path) -> str:
    ruta = carpeta_datos / "api_token"
    if ruta.exists():
        return ruta.read_text(encoding="utf-8").strip()
    carpeta_datos.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(24)
    ruta.write_text(token, encoding="utf-8")
    try:
        ruta.chmod(0o600)
    except OSError:
        pass
    return token


def iniciar_api(carpeta_datos: Path, procesar: Callable[[str, str], str], puerto: int = PUERTO_POR_DEFECTO):
    token = obtener_token(carpeta_datos)

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *args):  # silencio en consola
            pass

        def _responder(self, codigo: int, cuerpo: dict) -> None:
            datos = json.dumps(cuerpo, ensure_ascii=False).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(datos)))
            self.end_headers()
            self.wfile.write(datos)

        def do_POST(self):
            if self.path != "/orden":
                return self._responder(404, {"error": "ruta desconocida"})
            if not secrets.compare_digest(self.headers.get("X-Jarvis-Token", ""), token):
                return self._responder(401, {"error": "token inválido"})
            try:
                largo = min(int(self.headers.get("Content-Length", 0)), 10_000)
                texto = json.loads(self.rfile.read(largo) or b"{}").get("texto", "").strip()
            except (ValueError, AttributeError):
                return self._responder(400, {"error": "JSON inválido"})
            if not texto:
                return self._responder(400, {"error": "falta 'texto'"})
            self._responder(200, {"respuesta": procesar(texto, "api")})

    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    except OSError as error:
        logging.warning("API local no iniciada en el puerto %s: %s", puerto, error)
        return None
    threading.Thread(target=servidor.serve_forever, name="api-local", daemon=True).start()
    logging.info("API local escuchando en http://127.0.0.1:%s/orden", puerto)
    return servidor


def enviar_orden(carpeta_datos: Path, texto: str, puerto: int = PUERTO_POR_DEFECTO) -> str:
    """Cliente: manda una orden a un Jarvis que ya está en marcha."""
    import urllib.request

    peticion = urllib.request.Request(
        f"http://127.0.0.1:{puerto}/orden",
        data=json.dumps({"texto": texto}).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Jarvis-Token": obtener_token(carpeta_datos)},
        method="POST",
    )
    with urllib.request.urlopen(peticion, timeout=120) as r:
        return json.loads(r.read()).get("respuesta", "")
