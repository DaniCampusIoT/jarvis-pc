"""
API HTTP local (solo 127.0.0.1) y panel web de Jarvis.

    Panel:  http://127.0.0.1:8765/   (di "abre el panel" o usa el menú de la bandeja)

    POST /orden          {"texto": "..."}            → {"respuesta": "..."}
    GET  /api/estado     resumen para el panel
    GET  /api/sistema    CPU, memoria, discos, batería, red y procesos
    GET  /api/rutinas    contenido de rutinas.yaml
    PUT  /api/rutinas    guarda rutinas.yaml (se valida antes)
    POST /api/automatizar {"orden", "hora", "dias"}
    POST /api/atajo/borrar {"frase"}
    POST /api/tarea/completar {"texto"}

Todas las rutas de datos exigen la cabecera ``X-Jarvis-Token`` con el
contenido de ``data/api_token``. Además se rechaza cualquier petición cuyo
``Host`` no sea 127.0.0.1/localhost (protección frente a DNS rebinding) y
no se envían cabeceras CORS, así que otras webs no pueden usar la API.
"""

from __future__ import annotations

import json
import logging
import secrets
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable

PUERTO_POR_DEFECTO = 8765
_PANEL = Path(__file__).with_name("panel.html")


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


def url_panel(carpeta_datos: Path, puerto: int = PUERTO_POR_DEFECTO) -> str:
    # El token va en el fragmento (#): el navegador no lo envía al servidor ni queda en logs.
    return f"http://127.0.0.1:{puerto}/#token={obtener_token(carpeta_datos)}"


def estado_panel(asistente) -> dict:
    m = asistente.memoria
    plan = asistente.servicios.get("planificador")
    monitor = asistente.servicios.get("monitor")
    habitos = []
    for h in asistente.habitos.habitos[:20]:
        habitos.append({
            "descripcion": h.describir(),
            "hora": h.hora_media,
            "laborable": h.laborable,
            "orden": asistente.habitos.ejemplos.get(h.accion, ""),
        })
    return {
        "perfil": asistente.perfil,
        "situacion": asistente.situacion,
        "ia": asistente.agente.nombre if asistente.agente.disponible else "ninguna",
        "resumen_habitos": asistente.habitos.resumen(),
        "habitos": habitos,
        "temporizadores": [{"etiqueta": t.etiqueta, "restante": t.restante()} for t in (plan.temporizadores.values() if plan else [])],
        "automatizaciones": [{"nombre": a.nombre, "hora": a.hora, "ordenes": a.ordenes} for a in (plan.automatizaciones if plan else [])],
        "eventos": [{"evento": r.evento, "app": r.app, "ordenes": r.ordenes} for r in (monitor.reglas if monitor else [])],
        "recordatorios": [{"cuando": r["cuando"], "texto": r["texto"]} for r in m.recordatorios_pendientes()],
        "tareas": [r["texto"] for r in m.tareas_pendientes()],
        "notas": [{"ts": r["ts"], "texto": r["texto"]} for r in m.notas(20)],
        "hechos": m.hechos(),
        "atajos": [{"frase": r["frase"], "comando": r["comando"], "usos": r["usos"]} for r in m.atajos()],
        "historial": [
            {"ts": r["ts"], "origen": r["origen"], "texto": r["texto"], "comando": r["comando"], "via": r["via"], "ok": bool(r["ok"])}
            for r in m.ultimas_ordenes(60)
        ],
        "ahora": datetime.now().isoformat(timespec="seconds"),
    }


def estado_sistema() -> dict:
    """Uso del equipo para la pestaña Sistema del panel."""
    import os
    import platform
    import time

    import psutil

    memoria = psutil.virtual_memory()
    swap = psutil.swap_memory()
    discos = []
    vistos = set()
    for d in psutil.disk_partitions(all=False):
        if d.fstype in {"squashfs", "tmpfs", "overlay"} or "/snap/" in d.mountpoint or d.device in vistos:
            continue
        vistos.add(d.device)
        try:
            uso = psutil.disk_usage(d.mountpoint)
        except OSError:
            continue
        discos.append({"nombre": d.mountpoint, "usado": uso.used, "total": uso.total, "pct": uso.percent})
    bateria = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    red = psutil.net_io_counters()
    procesos = []
    for p in psutil.process_iter(["name", "memory_info", "cpu_percent"]):
        try:
            procesos.append({"nombre": p.info["name"] or "?", "ram": p.info["memory_info"].rss,
                             "cpu": p.info["cpu_percent"] or 0.0})
        except (psutil.Error, AttributeError, TypeError):
            continue
    procesos.sort(key=lambda x: (x["cpu"], x["ram"]), reverse=True)
    return {
        "equipo": platform.node(),
        "sistema": f"{platform.system()} {platform.release()}",
        "cpu": psutil.cpu_percent(interval=None),
        "nucleos": psutil.cpu_count() or 1,
        "carga": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
        "ram": {"usado": memoria.used, "total": memoria.total, "pct": memoria.percent},
        "swap": {"usado": swap.used, "total": swap.total, "pct": swap.percent},
        "discos": discos[:6],
        "bateria": None if bateria is None else {"pct": round(bateria.percent), "cargando": bool(bateria.power_plugged)},
        "red": {"enviado": red.bytes_sent, "recibido": red.bytes_recv},
        "arranque": psutil.boot_time(),
        "ahora": time.time(),
        "procesos": procesos[:8],
    }


def iniciar_api(carpeta_datos: Path, procesar: Callable[[str, str], str], puerto: int = PUERTO_POR_DEFECTO, asistente=None):
    token = obtener_token(carpeta_datos)
    hosts = {f"127.0.0.1:{puerto}", f"localhost:{puerto}"}

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *args):  # silencio en consola
            pass

        def _responder(self, codigo: int, cuerpo: dict | str, tipo: str = "application/json") -> None:
            datos = (json.dumps(cuerpo, ensure_ascii=False) if isinstance(cuerpo, dict) else cuerpo).encode("utf-8")
            self.send_response(codigo)
            self.send_header("Content-Type", f"{tipo}; charset=utf-8")
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(datos)

        def _permitido(self) -> bool:
            if self.headers.get("Host", "") not in hosts:
                self._responder(403, {"error": "host no permitido"})
                return False
            if self.path == "/" or self.path.startswith("/?"):
                return True
            if not secrets.compare_digest(self.headers.get("X-Jarvis-Token", ""), token):
                self._responder(401, {"error": "token inválido"})
                return False
            return True

        def _json(self) -> dict:
            largo = min(int(self.headers.get("Content-Length", 0) or 0), 200_000)
            return json.loads(self.rfile.read(largo) or b"{}")

        def do_GET(self):
            if not self._permitido():
                return
            if self.path == "/" or self.path.startswith("/?"):
                return self._responder(200, _PANEL.read_text(encoding="utf-8"), "text/html")
            if asistente is None:
                return self._responder(404, {"error": "panel no disponible"})
            if self.path == "/api/estado":
                return self._responder(200, estado_panel(asistente))
            if self.path == "/api/sistema":
                return self._responder(200, estado_sistema())
            if self.path == "/api/rutinas":
                ruta = asistente.aj.ruta("rutinas")
                return self._responder(200, {"yaml": ruta.read_text(encoding="utf-8") if ruta.exists() else ""})
            self._responder(404, {"error": "ruta desconocida"})

        def do_PUT(self):
            if not self._permitido():
                return
            if self.path != "/api/rutinas" or asistente is None:
                return self._responder(404, {"error": "ruta desconocida"})
            import yaml

            texto = self._json().get("yaml", "")
            try:
                datos = yaml.safe_load(texto) or {}
                if not isinstance(datos, dict):
                    raise ValueError("el documento debe ser un diccionario")
            except Exception as error:
                return self._responder(400, {"error": f"YAML no válido: {error}"})
            asistente.aj.ruta("rutinas").write_text(texto, encoding="utf-8")
            return self._responder(200, {"respuesta": procesar("recarga las rutinas", "panel")})

        def do_POST(self):
            if not self._permitido():
                return
            try:
                cuerpo = self._json()
            except (ValueError, AttributeError):
                return self._responder(400, {"error": "JSON inválido"})
            if self.path == "/orden":
                texto = str(cuerpo.get("texto", "")).strip()
                if not texto:
                    return self._responder(400, {"error": "falta 'texto'"})
                return self._responder(200, {"respuesta": procesar(texto, "api")})
            if asistente is None:
                return self._responder(404, {"error": "ruta desconocida"})
            if self.path == "/api/automatizar":
                from ..skills.rutinas import automatizar

                orden, hora = str(cuerpo.get("orden", "")).strip(), str(cuerpo.get("hora", "")).strip()
                if not orden or not hora:
                    return self._responder(400, {"error": "faltan 'orden' u 'hora'"})
                return self._responder(200, {"respuesta": automatizar(asistente, orden, hora, str(cuerpo.get("dias", "todos")))})
            if self.path == "/api/atajo/borrar":
                n = asistente.memoria.borrar_atajo(str(cuerpo.get("frase", "")))
                return self._responder(200, {"respuesta": "Atajo olvidado." if n else "No existía."})
            if self.path == "/api/tarea/completar":
                hecha = asistente.memoria.completar_tarea(str(cuerpo.get("texto", "")))
                return self._responder(200, {"respuesta": f"Tachada: {hecha}" if hecha else "No encontrada."})
            self._responder(404, {"error": "ruta desconocida"})

    try:
        servidor = ThreadingHTTPServer(("127.0.0.1", puerto), Manejador)
    except OSError as error:
        logging.warning("API local no iniciada en el puerto %s (¿hay otro Jarvis en marcha?): %s", puerto, error)
        return None
    threading.Thread(target=servidor.serve_forever, name="api-local", daemon=True).start()
    logging.info("API local y panel en http://127.0.0.1:%s/", puerto)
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
