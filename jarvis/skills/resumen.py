"""
Resumen del día: tiempo, agenda, correos importantes, tareas, recordatorios
y GitHub en una sola frase larga, para empezar la mañana.

Se dice solo la primera vez que arrancas Jarvis cada día (``resumen_manana``
en config.yaml) y cuando lo pides: «buenos días», «resumen del día»,
«ponme al día». Para programarlo a una hora: «automatiza resumen del día a
las 8:30 entre semana».
"""

from __future__ import annotations

import logging
import threading
from datetime import date, datetime, timedelta

from ..core.comandos import comando

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre",
         "noviembre", "diciembre"]


def datos_resumen(ctx, *, clima: bool = True, github: bool = True) -> dict:
    """Las piezas del resumen por separado (las usa también el panel). Cada una puede faltar."""
    from . import google

    datos: dict = {"fecha": date.today().isoformat()}
    if clima:
        try:
            from .web import clima as _clima

            texto = _clima(ctx)
            if not texto.startswith("No he podido"):
                datos["clima"] = texto
        except Exception as error:
            logging.debug("Resumen, clima: %s", error)
    try:
        from .integraciones import _eventos_entre

        hoy = datetime.combine(date.today(), datetime.min.time())
        datos["agenda"] = [{"hora": i.strftime("%H:%M") if i.time() != datetime.min.time() else "", "titulo": t}
                           for i, t in _eventos_entre(ctx, max(datetime.now() - timedelta(minutes=30), hoy), hoy + timedelta(days=1))]
    except Exception as error:
        logging.debug("Resumen, agenda: %s", error)
    if google.conectado(ctx):
        try:
            s = google.sesion(ctx)
            sin_leer = google._pedir(s, "GET", f"{google.GMAIL}/labels/INBOX").get("messagesUnread", 0)
            datos["correos_sin_leer"] = sin_leer
            q = google.consulta_importantes(google.leer_avisos(ctx))
            importantes = []
            if q:
                for m in google._pedir(s, "GET", f"{google.GMAIL}/messages", params={"q": q, "maxResults": 5}).get("messages", []):
                    c = google._cabeceras(google._pedir(s, "GET", f"{google.GMAIL}/messages/{m['id']}",
                                                        params={"format": "metadata", "metadataHeaders": ["From", "Subject"]}))
                    importantes.append({"de": google._remitente(c.get("from", "")), "asunto": c.get("subject", "")})
            datos["correos_importantes"] = importantes
        except Exception as error:
            logging.debug("Resumen, correo: %s", error)
    try:
        datos["tareas"] = [f["texto"] for f in ctx.memoria.tareas_pendientes()]
        fin = datetime.combine(date.today() + timedelta(days=1), datetime.min.time())
        datos["recordatorios"] = [{"hora": datetime.fromisoformat(str(r["cuando"])).strftime("%H:%M"), "texto": r["texto"]}
                                  for r in ctx.memoria.recordatorios_pendientes()
                                  if datetime.fromisoformat(str(r["cuando"])) < fin]
    except Exception as error:
        logging.debug("Resumen, tareas: %s", error)
    if github:
        try:
            from .github import api

            avisos = api("/notifications?per_page=50")
            datos["github"] = {"total": len(avisos),
                               "revisiones": sum(1 for a in avisos if a.get("reason") == "review_requested")}
        except Exception as error:
            logging.debug("Resumen, GitHub: %s", error)
    return datos


def texto_resumen(datos: dict, nombre: str = "") -> str:
    hora = datetime.now().hour
    saludo = "Buenos días" if 5 <= hora < 14 else "Buenas tardes" if hora < 21 else "Buenas noches"
    hoy = datetime.now()
    partes = [f"{saludo}{', ' + nombre if nombre else ''}. Hoy es {DIAS[hoy.weekday()]} {hoy.day} de {MESES[hoy.month - 1]}."]
    if datos.get("clima"):
        partes.append(datos["clima"])
    agenda = datos.get("agenda")
    if agenda is not None:
        if agenda:
            eventos = [f"{'a las ' + e['hora'] + ' ' if e['hora'] else ''}{e['titulo']}" for e in agenda[:6]]
            partes.append(f"En la agenda tienes {len(agenda)}: " + "; ".join(eventos) + ".")
        else:
            partes.append("No tienes nada en la agenda.")
    if "correos_sin_leer" in datos:
        texto = f"Tienes {datos['correos_sin_leer']} correos sin leer"
        imp = datos.get("correos_importantes") or []
        if imp:
            texto += ", y de los que me pediste que te avisara: " + "; ".join(f"{c['de']}, {c['asunto']}" for c in imp[:3])
        partes.append(texto + ".")
    recordatorios = datos.get("recordatorios") or []
    if recordatorios:
        partes.append("Recordatorios: " + "; ".join(f"a las {r['hora']}, {r['texto']}" for r in recordatorios[:5]) + ".")
    tareas = datos.get("tareas") or []
    if tareas:
        partes.append(f"Tareas pendientes: {len(tareas)}, " + "; ".join(tareas[:4]) + ("…" if len(tareas) > 4 else "") + ".")
    gh = datos.get("github")
    if gh and gh["total"]:
        partes.append(f"En GitHub tienes {gh['total']} notificaciones" +
                      (f"; en {gh['revisiones']} te piden revisión." if gh["revisiones"] else "."))
    return " ".join(partes)


@comando(
    "resumen_dia", "Resumen del día: tiempo, agenda, correos sin leer e importantes, recordatorios, tareas y GitHub.",
    patrones=[r"(dame |hazme |quiero )?(el )?resumen (de la manana|del dia|de hoy|diario)",
              r"(ponme al dia|que hay para hoy|como pinta (el dia|hoy)|briefing|buenos dias jarvis)"],
    categoria="productividad", ejemplos=["resumen del día", "ponme al día"], prioridad=80,
)
def resumen_dia(ctx):
    return texto_resumen(datos_resumen(ctx), ctx.aj.get("nombre_usuario", ""))


def al_arrancar(asistente) -> None:
    """La primera vez que arranca Jarvis cada día (a partir de la hora mínima), dice el resumen."""
    cfg = asistente.aj.get("resumen_manana", {}) or {}
    if not cfg.get("al_iniciar", True):
        return

    def tarea():
        hoy = date.today().isoformat()
        if datetime.now().hour < int(cfg.get("desde_hora", 5)) or datetime.now().hour >= int(cfg.get("hasta_hora", 13)):
            return
        if asistente.memoria.kv_get("resumen_manana_fecha") == hoy:
            return
        asistente.memoria.kv_set("resumen_manana_fecha", hoy)
        try:
            asistente.notificar(resumen_dia(asistente), titulo="Resumen del día")
        except Exception:
            logging.exception("Resumen de la mañana")

    temporizador = threading.Timer(float(cfg.get("retraso_segundos", 8)), tarea)
    temporizador.daemon = True
    temporizador.start()
