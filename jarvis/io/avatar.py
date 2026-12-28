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


# ── datos para la burbuja ─────────────────────────────────────────
AVISO_HORAS = 2  # las notificaciones se muestran en la burbuja hasta que las ves o pasan 2 h
IMAGENES = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}


def _recientes(asistente):
    """Cola de notificaciones recientes; se engancha a ``al_notificar`` la primera vez."""
    from collections import deque

    cola = asistente.servicios.get("avisos_recientes")
    if cola is None:
        import time

        cola = asistente.servicios["avisos_recientes"] = deque(maxlen=10)
        asistente.al_notificar.append(lambda titulo, texto: cola.append((time.time(), texto)))
    return cola


def _correos_sin_leer(asistente) -> int:
    """Cuántos correos sin leer hay (Gmail), consultado como mucho cada 5 minutos y en segundo plano."""
    import threading
    import time

    cache = asistente.servicios.setdefault("avatar_correo", {"n": 0, "ts": 0.0})
    if time.time() - cache["ts"] > 300:
        cache["ts"] = time.time()

        def consultar():
            try:
                from ..skills import google

                if google.conectado(asistente):
                    s = google.sesion(asistente)
                    cache["n"] = int(google._pedir(s, "GET", f"{google.GMAIL}/labels/INBOX").get("messagesUnread", 0))
            except Exception:
                logging.debug("Avatar: correo", exc_info=True)

        threading.Thread(target=consultar, daemon=True).start()
    return cache["n"]


def avisos_burbuja(asistente) -> list[str]:
    """Líneas cortas con lo que está pendiente: temporizadores, recordatorios cercanos, foco, vigilancias, avisos."""
    import time
    from datetime import datetime, timedelta

    lineas = []
    plan = asistente.servicios.get("planificador")
    for t in list(plan.temporizadores.values()) if plan else []:
        r = t.restante()
        lineas.append(f"Temporizador{' ' + t.etiqueta if t.etiqueta else ''}: {r // 60}:{r % 60:02d}")
    foco = asistente.servicios.get("foco")
    if foco is not None and foco.activo:
        lineas.append(f"Foco: quedan {max(1, foco.restante() // 60)} min")
    try:
        limite = datetime.now() + timedelta(hours=1)
        for r in asistente.memoria.recordatorios_pendientes():
            cuando = datetime.fromisoformat(str(r["cuando"]))
            if cuando <= limite:
                lineas.append(f"{cuando:%H:%M} · {r['texto']}")
    except Exception:
        logging.debug("Avatar: recordatorios", exc_info=True)
    vig = asistente.servicios.get("vigilante_pc")
    for c in list(vig.activas) if vig else []:
        lineas.append(f"Vigilando: {c.descripcion}")
    ahora = time.time()
    lineas += [texto for ts, texto in _recientes(asistente) if ahora - ts < AVISO_HORAS * 3600]
    if asistente.aj.get("avatar.correos", True):
        n = _correos_sin_leer(asistente)
        if n:
            lineas.append(f"{n} correo{'s' if n != 1 else ''} sin leer")
    return [" ".join(x.split())[:90] for x in lineas[:8]]


def accion_archivo(asistente, ruta: str, accion: str, pregunta: str = "") -> str:
    """Lo que se hace con un archivo soltado en la burbuja. Devuelve el texto de la respuesta."""
    from pathlib import Path

    p = Path(ruta)
    if not p.is_file():
        return "No encuentro ese archivo."
    if accion == "abrir":
        asistente.plataforma.abrir(p)
        return f"Abro {p.name}."
    if accion == "movil":
        from ..core.comandos import REGISTRO

        res = REGISTRO.obtener("enviar_al_movil").funcion(asistente, texto="", archivo=str(p))
        return getattr(res, "texto", str(res))
    agente = asistente.agente
    if not agente.disponible:
        return "Necesito una IA configurada para eso."
    if p.suffix.lower() in IMAGENES:
        if accion == "texto":
            texto = agente.ver_imagen(p, "Transcribe el texto de esta imagen tal cual, sin comentarios.")
            asistente.plataforma.portapapeles_escribir(texto)
            return "He copiado el texto de la imagen."
        consulta = pregunta or "Describe esta imagen en español en dos o tres frases cortas, sin listas."
        return agente.ver_imagen(p, consulta + (" Responde breve, en dos o tres frases." if pregunta else ""))
    from ..skills.documentos import extraer_texto

    contenido = extraer_texto(p, 12000)  # recortado: menos tokens
    if not contenido.strip():
        return f"No he podido leer el texto de {p.name}."
    peticiones = {
        "resumir": "Resume este documento en español en tres o cuatro frases cortas, sin listas: se leerá en voz alta.",
        "traducir": "Traduce este texto al español (o al inglés si ya está en español). Devuelve solo la traducción.",
        "preguntar": f"Responde en español, en dos o tres frases y sin listas, usando solo este documento: {pregunta}",
    }
    respuesta = agente.completar(f"{peticiones.get(accion, peticiones['resumir'])}\n\n---\n{contenido}\n---",
                                 max_tokens=2500 if accion == "traducir" else 400)
    if not respuesta:
        return "La IA no ha respondido."
    if accion == "traducir":
        asistente.plataforma.portapapeles_escribir(respuesta.strip())
        return "Traducción copiada al portapapeles."
    return respuesta.strip()
