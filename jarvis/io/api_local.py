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
import re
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


def _foco(asistente):
    from ..core.foco import ModoFoco

    return asistente.servicios.setdefault("foco", ModoFoco(asistente))


def estado_burbuja(asistente) -> dict:
    """Lo mínimo para la burbuja flotante: qué hace Jarvis y lo último que dijo."""
    from .bandeja import estado_visual

    from .avatar import avisos_burbuja

    # Lo que responde a lo que pides desde la propia burbuja (archivos soltados) se enseña siempre.
    respuesta = asistente.servicios.get("respuesta_avatar", "")
    if asistente.aj.get("avatar.mostrar_respuestas", False):
        respuesta = (getattr(asistente, "ultima_respuesta", "") or "")[:400]
    return {"estado": estado_visual(asistente), "respuesta": respuesta, "avisos": avisos_burbuja(asistente),
            "situacion": asistente.situacion, "perfil": asistente.perfil}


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
        "foco": _foco(asistente).estadisticas(),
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



def datos_panel(asistente, ruta: str, params: dict) -> dict:
    """GET de las pestañas Correo, Agenda, Resumen y Encargos."""
    from datetime import date, datetime, timedelta

    from ..skills import google

    if ruta == "/api/ia":
        from ..ia.orquestador import Orquestador

        agente = asistente.agente
        if not isinstance(agente, Orquestador):
            return {"auto": False, "ia": bool(agente.disponible), "nombre": agente.nombre}
        return {"auto": True, **agente.estado()}
    if ruta.startswith("/api/mantenimiento"):
        from ..core.mantenimiento import candidatos_limpieza
        from ..skills.mantenimiento import servicio

        m = servicio(asistente)
        if ruta == "/api/mantenimiento/limpieza":
            c = candidatos_limpieza(int(asistente.aj.get("mantenimiento.dias_temporales", 7)))
            return {"total": sum(x["bytes"] for x in c), "candidatos": [{"nombre": x["nombre"], "bytes": x["bytes"]} for x in c]}
        if ruta != "/api/mantenimiento":
            raise KeyError(ruta)
        return {"destino": asistente.aj.get("copias.destino", ""), "carpetas": [n for n, _ in m.carpetas_copia()],
                "copia_en_curso": m.copia_en_curso, "ultima_copia": m.estado.get("ultima_copia"),
                "actualizaciones": m.estado.get("actualizaciones"),
                "actualizando": m.actualizando, "ultima_actualizacion": m.estado.get("ultima_actualizacion"),
                "discos_llenos": [{"punto": p, "pct": pct, "libre": libre} for p, pct, libre in m.discos_llenos()]}
    if ruta == "/api/resumen":
        from ..skills.resumen import datos_resumen

        return datos_resumen(asistente, github=params.get("github", "1") != "0")
    if ruta == "/api/encargos/informe":
        from ..skills.encargos import gestor

        e = next((x for x in gestor(asistente).encargos if x.id == params["id"] and x.informe), None)
        if e is None or not Path(e.informe).exists():
            raise KeyError(ruta)
        return {"texto": Path(e.informe).read_text(encoding="utf-8"), "ruta": e.informe}
    if ruta == "/api/encargos":
        from ..skills.encargos import gestor

        return {"ia": bool(asistente.agente.disponible),
                "encargos": [e.publico() for e in reversed(gestor(asistente).encargos)][:30]}
    if ruta == "/api/correo":
        if not google.conectado(asistente):
            return {"conectado": False, "correos": []}
        consulta = params.get("q", "").strip()
        if consulta and not re.search(r"\w+:", consulta):
            consulta = google.consulta_gmail(consulta)
        filtro = {"sin_leer": "is:unread", "destacados": "is:starred", "importantes": "is:important"}.get(params.get("filtro", ""), "")
        return google.bandeja(asistente, " ".join(x for x in ("in:inbox", filtro, consulta) if x), int(params.get("n", 25)))
    if ruta == "/api/correo/mensaje":
        if not google.conectado(asistente):
            return {"conectado": False}
        datos = google.mensaje(asistente, params["id"])
        if datos.get("sin_leer") and params.get("marcar", "1") == "1":
            google.modificar(asistente, params["id"], "leido")
        return datos
    if ruta == "/api/agenda":
        inicio = date.fromisoformat(params["desde"]) if params.get("desde") else date.today() - timedelta(days=date.today().weekday())
        dias = max(1, min(int(params.get("dias", 7)), 42))
        desde = datetime.combine(inicio, datetime.min.time())
        hasta = desde + timedelta(days=dias)
        if google.conectado(asistente):
            return {"fuente": "google", "desde": inicio.isoformat(), "dias": dias,
                    "eventos": google.eventos_rango(asistente, desde, hasta)}
        from ..skills.integraciones import _eventos_entre

        eventos = [{"id": f"ics{n}", "titulo": t, "inicio": i.isoformat(timespec="minutes"),
                    "fin": (i + timedelta(hours=1)).isoformat(timespec="minutes"),
                    "todo_el_dia": i.time() == datetime.min.time(), "lugar": "", "enlace": None, "url": ""}
                   for n, (i, t) in enumerate(_eventos_entre(asistente, desde, hasta))]
        return {"fuente": "ics" if asistente.aj.get("integraciones.calendarios_ics") else "ninguna",
                "desde": inicio.isoformat(), "dias": dias, "eventos": eventos}
    raise KeyError(ruta)


def accion_panel(asistente, ruta: str, cuerpo: dict) -> dict:
    """POST de las pestañas Correo y Encargos. Lo pide el usuario a mano desde el panel (con su token)."""
    from ..skills import google

    if ruta == "/api/correo/accion":
        accion = str(cuerpo["accion"])
        if accion not in {"archivar", "leido", "no_leido", "destacar", "quitar_destacado"}:
            raise ValueError(accion)
        google.modificar(asistente, str(cuerpo["id"]), accion)
        return {"respuesta": "Hecho."}
    if ruta == "/api/correo/responder":
        texto = str(cuerpo["texto"]).strip()
        if not texto:
            raise ValueError("texto vacío")
        _, enviar = google.preparar_respuesta(google.sesion(asistente), str(cuerpo["id"]), texto)
        return {"respuesta": enviar()}
    if ruta == "/api/ia":
        registro = asistente.registro
        if "modo" in cuerpo:
            res = registro.obtener("modo_ia").ejecutar(asistente, modo=str(cuerpo["modo"]))
        elif "local_primero" in cuerpo:
            res = registro.obtener("local_primero").ejecutar(asistente, accion="pon" if cuerpo["local_primero"] else "quita")
        elif "privacidad" in cuerpo:
            res = registro.obtener("privacidad_ia").ejecutar(asistente, accion="activa" if cuerpo["privacidad"] else "desactiva")
        else:
            raise ValueError("Falta modo o privacidad.")
        if not res.ok:
            raise ValueError(res.texto)
        return {"respuesta": res.texto}
    if ruta.startswith("/api/mantenimiento"):
        from ..core.mantenimiento import candidatos_limpieza, limpiar, tamano
        from ..skills.mantenimiento import servicio

        m = servicio(asistente)
        if ruta == "/api/mantenimiento/copia":
            error = m.comprobar_destino()
            if error:
                raise ValueError(error)
            return {"respuesta": "Copia en marcha. Te aviso al terminar." if m.lanzar_copia() else "Ya hay una copia en marcha."}
        if ruta == "/api/mantenimiento/actualizaciones":
            return {"pendientes": m.comprobar_actualizaciones()}
        if ruta == "/api/mantenimiento/actualizar":  # el clic en el panel es la confirmación
            lanzada, texto = m.lanzar_actualizacion(lambda t: asistente.notificar(t, titulo="Actualizaciones"))
            if not lanzada:
                raise ValueError(texto)
            return {"respuesta": texto}
        liberado = limpiar(candidatos_limpieza(int(asistente.aj.get("mantenimiento.dias_temporales", 7))))
        return {"respuesta": f"He liberado {tamano(liberado)}."}
    from ..skills.encargos import gestor

    if ruta == "/api/encargo":
        return {"respuesta": "En marcha.", "encargo": gestor(asistente).lanzar(str(cuerpo["peticion"])).publico()}
    if ruta == "/api/encargo/abrir":
        e = next((x for x in gestor(asistente).encargos if x.id == str(cuerpo["id"]) and x.informe), None)
        if e is None or not Path(e.informe).exists():
            raise ValueError("ese informe ya no existe")
        asistente.plataforma.abrir(Path(e.informe))
        return {"respuesta": "Abriendo el informe."}
    if ruta == "/api/encargo/cancelar":
        g = gestor(asistente)
        e = next((x for x in g.encargos if x.id == str(cuerpo["id"])), None)
        return {"respuesta": "Cancelado." if e and g.cancelar(e) else "No estaba en marcha."}
    raise KeyError(ruta)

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
            if self.path == "/api/burbuja":
                return self._responder(200, estado_burbuja(asistente))
            ruta_get, _, query = self.path.partition("?")
            if ruta_get.startswith(("/api/correo", "/api/agenda", "/api/resumen", "/api/encargos", "/api/mantenimiento", "/api/ia")):
                from urllib.parse import parse_qs

                params = {k: v[0] for k, v in parse_qs(query).items()}
                try:
                    return self._responder(200, datos_panel(asistente, ruta_get, params))
                except KeyError:
                    return self._responder(404, {"error": "ruta desconocida"})
                except Exception as error:
                    logging.warning("Panel %s: %s", ruta_get, error)
                    return self._responder(502, {"error": str(error)})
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
            if self.path == "/api/burbuja/vistos":
                cola = asistente.servicios.get("avisos_recientes")
                if cola is not None:
                    cola.clear()
                return self._responder(200, {"respuesta": "ok"})
            if self.path == "/api/burbuja/archivo":
                from .avatar import accion_archivo

                def trabajar(ruta=str(cuerpo.get("ruta", "")), accion=str(cuerpo.get("accion", "resumir")),
                             pregunta=str(cuerpo.get("pregunta", ""))[:500]):
                    asistente.ocupado.set()
                    try:
                        texto = accion_archivo(asistente, ruta, accion, pregunta)
                    except Exception as error:
                        logging.exception("Archivo soltado en la burbuja")
                        texto = f"No he podido: {error}"
                    finally:
                        asistente.ocupado.clear()
                    asistente.servicios["respuesta_avatar"] = texto
                    asistente.decir(texto)

                threading.Thread(target=trabajar, name="burbuja-archivo", daemon=True).start()
                return self._responder(200, {"respuesta": "ok"})
            if self.path == "/api/burbuja/accion":
                accion = (asistente.servicios.get("acciones") or {}).get(str(cuerpo.get("accion", "")))
                if accion is None:
                    return self._responder(400, {"error": "acción desconocida"})
                threading.Thread(target=accion, name="burbuja-accion", daemon=True).start()
                return self._responder(200, {"respuesta": "ok"})
            if self.path == "/api/automatizar":
                from ..skills.rutinas import automatizar

                orden, hora = str(cuerpo.get("orden", "")).strip(), str(cuerpo.get("hora", "")).strip()
                if not orden or not hora:
                    return self._responder(400, {"error": "faltan 'orden' u 'hora'"})
                return self._responder(200, {"respuesta": automatizar(asistente, orden, hora, str(cuerpo.get("dias", "todos")))})
            if self.path == "/api/atajo/borrar":
                n = asistente.memoria.borrar_atajo(str(cuerpo.get("frase", "")))
                return self._responder(200, {"respuesta": "Atajo olvidado." if n else "No existía."})
            if self.path in ("/api/correo/accion", "/api/correo/responder", "/api/encargo", "/api/encargo/cancelar", "/api/encargo/abrir",
                             "/api/mantenimiento/copia", "/api/mantenimiento/actualizaciones", "/api/mantenimiento/actualizar",
                             "/api/mantenimiento/limpiar", "/api/ia"):
                try:
                    return self._responder(200, accion_panel(asistente, self.path, cuerpo))
                except (KeyError, ValueError) as error:
                    return self._responder(400, {"error": f"petición no válida: {error}"})
                except Exception as error:
                    logging.warning("Panel %s: %s", self.path, error)
                    return self._responder(502, {"error": str(error)})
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
