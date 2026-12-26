"""
Integraciones externas: calendario (iCal), correo (IMAP/SMTP) y Home Assistant.
Telegram vive en ``jarvis/io/telegram.py`` porque es una vía de entrada.

Secretos en ``.env`` (nunca en config.yaml):
    JARVIS_CORREO_PASSWORD   contraseña de aplicación del correo
    HA_TOKEN                 token de larga duración de Home Assistant
"""

from __future__ import annotations

import email
import imaplib
import json
import logging
import os
import re
import smtplib
import urllib.request
from datetime import date, datetime, timedelta
from email.header import decode_header, make_header
from email.message import EmailMessage

from ..core.comandos import Resultado, comando, normalizar

# ─────────────────────────────────────────────────────────────────
#  Calendario (URLs iCal: Google Calendar, Outlook, Nextcloud...)
# ─────────────────────────────────────────────────────────────────


def _fecha_ics(valor: str, params: str) -> datetime:
    valor = valor.strip()
    if "VALUE=DATE" in params or re.fullmatch(r"\d{8}", valor):
        return datetime.strptime(valor[:8], "%Y%m%d")
    dt = datetime.strptime(valor[:15], "%Y%m%dT%H%M%S")
    if valor.endswith("Z"):
        from datetime import timezone

        dt = dt.replace(tzinfo=timezone.utc).astimezone().replace(tzinfo=None)
    return dt


def parsear_ics(texto: str) -> list[tuple[datetime, str]]:
    """Parser mínimo de VEVENT (sin recurrencias; para ellas instala recurring-ical-events)."""
    texto = re.sub(r"\r?\n[ \t]", "", texto)  # líneas plegadas
    eventos = []
    for bloque in re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", texto, re.S):
        inicio, titulo = None, "(sin título)"
        for linea in bloque.splitlines():
            clave, _, valor = linea.partition(":")
            nombre, _, params = clave.partition(";")
            if nombre == "DTSTART":
                try:
                    inicio = _fecha_ics(valor, params)
                except ValueError:
                    pass
            elif nombre == "SUMMARY":
                titulo = valor.replace("\\,", ",").replace("\\n", " ").strip()
        if inicio:
            eventos.append((inicio, titulo))
    return eventos


def _eventos_entre(ctx, desde: datetime, hasta: datetime) -> list[tuple[datetime, str]]:
    eventos: list[tuple[datetime, str]] = []
    from . import google

    if google.conectado(ctx):
        try:
            eventos += google.eventos_google(ctx, desde, hasta)
        except Exception as error:
            logging.warning("Google Calendar: %s", error)
    for url in ctx.aj.get("integraciones.calendarios_ics", []) or []:
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "JarvisPC"}), timeout=10) as r:
                contenido = r.read().decode("utf-8", "replace")
        except Exception as error:
            logging.warning("Calendario %s: %s", url[:40], error)
            continue
        try:
            import icalendar
            import recurring_ical_events

            cal = icalendar.Calendar.from_ical(contenido)
            for ev in recurring_ical_events.of(cal).between(desde, hasta):
                inicio = ev.get("DTSTART").dt
                if not isinstance(inicio, datetime):
                    inicio = datetime.combine(inicio, datetime.min.time())
                eventos.append((inicio.replace(tzinfo=None) if inicio.tzinfo is None else inicio.astimezone().replace(tzinfo=None), str(ev.get("SUMMARY", ""))))
        except ImportError:
            eventos += [(i, t) for i, t in parsear_ics(contenido) if desde <= i < hasta]
    return sorted(eventos)


@comando(
    "agenda", "Lee los eventos del calendario de hoy, mañana o de los próximos días.",
    parametros={"cuando": {"type": "string", "enum": ["hoy", "manana", "semana"]}},
    patrones=[r"(que tengo|mi agenda|agenda|que hay en (mi|el) calendario|eventos|citas)( para)? (?P<cuando>hoy|manana|esta semana|semana)?",
              r"(que tengo|mi agenda|agenda)"],
    categoria="integraciones", ejemplos=["qué tengo hoy"], prioridad=74,
)
def agenda(ctx, cuando: str = "hoy"):
    from . import google

    if not ctx.aj.get("integraciones.calendarios_ics") and not google.conectado(ctx):
        return ("No tengo ningún calendario. Conecta Google (python -m jarvis --conectar google) "
                "o añade una URL iCal en config.yaml.")
    cuando = "semana" if "semana" in cuando else cuando
    hoy = datetime.combine(date.today(), datetime.min.time())
    desde, hasta = {"hoy": (datetime.now() - timedelta(hours=1), hoy + timedelta(days=1)),
                    "manana": (hoy + timedelta(days=1), hoy + timedelta(days=2)),
                    "semana": (datetime.now(), hoy + timedelta(days=7))}[cuando]
    eventos = _eventos_entre(ctx, desde, hasta)
    etiqueta = {"hoy": "hoy", "manana": "mañana", "semana": "esta semana"}[cuando]
    if not eventos:
        return f"No tienes nada {etiqueta}."
    partes = [f"{'a las ' + i.strftime('%H:%M') if i.time() != datetime.min.time() else 'todo el día'}"
              f"{i.strftime(' del %d/%m') if cuando == 'semana' else ''}, {t}" for i, t in eventos[:8]]
    return f"{etiqueta.capitalize()} tienes: " + "; ".join(partes) + "."


# ─────────────────────────────────────────────────────────────────
#  Correo
# ─────────────────────────────────────────────────────────────────


def _cabecera(valor: str | None) -> str:
    return str(make_header(decode_header(valor or ""))).strip()


@comando(
    "correos", "Dice cuántos correos sin leer hay y de quién son los más recientes.",
    patrones=[r"(tengo (correos|emails|mails)( nuevos| sin leer)?|correos( nuevos| sin leer)?|mira (el|mi) correo|lee (el|mi) correo)"],
    categoria="integraciones", ejemplos=["¿tengo correos nuevos?"],
)
def correos(ctx, cuantos: int = 5):
    from . import google

    if google.conectado(ctx):
        return google.correos_gmail(ctx, cuantos)
    cfg = ctx.aj.get("integraciones.correo", {})
    clave = os.getenv("JARVIS_CORREO_PASSWORD")
    if not (cfg.get("imap") and cfg.get("usuario") and clave):
        return "El correo no está configurado: conecta Google (python -m jarvis --conectar google) o pon IMAP en config.yaml."
    with imaplib.IMAP4_SSL(cfg["imap"]) as imap:
        imap.login(cfg["usuario"], clave)
        imap.select("INBOX", readonly=True)
        _, datos = imap.search(None, "UNSEEN")
        ids = datos[0].split()
        if not ids:
            return "No tienes correos sin leer."
        resumen = []
        for i in reversed(ids[-cuantos:]):
            _, partes = imap.fetch(i, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT)])")
            msg = email.message_from_bytes(partes[0][1])
            remitente = re.sub(r"\s*<.*?>", "", _cabecera(msg.get("From"))) or "alguien"
            resumen.append(f"{remitente}: {_cabecera(msg.get('Subject')) or 'sin asunto'}")
    return f"Tienes {len(ids)} sin leer. Los últimos: " + "; ".join(resumen) + "."


@comando(
    "enviar_correo", "Envía un correo electrónico.",
    parametros={"para": "Dirección de correo del destinatario", "asunto": "Asunto", "cuerpo": "Texto del mensaje"},
    categoria="integraciones", peligroso=True,
)
def enviar_correo(ctx, para: str, asunto: str, cuerpo: str):
    from . import google

    if google.conectado(ctx):
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", para):
            return Resultado(f"'{para}' no parece una dirección de correo.", ok=False)
        return google.enviar_gmail(ctx, para, asunto, cuerpo)
    cfg = ctx.aj.get("integraciones.correo", {})
    clave = os.getenv("JARVIS_CORREO_PASSWORD")
    if not (cfg.get("smtp") and cfg.get("usuario") and clave):
        return Resultado("El envío de correo no está configurado.", ok=False)
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", para):
        return Resultado(f"'{para}' no parece una dirección de correo.", ok=False)
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = cfg["usuario"], para, asunto
    msg.set_content(cuerpo)
    with smtplib.SMTP(cfg["smtp"], int(cfg.get("puerto_smtp", 587)), timeout=20) as smtp:
        smtp.starttls()
        smtp.login(cfg["usuario"], clave)
        smtp.send_message(msg)
    return f"Correo enviado a {para}."


# ─────────────────────────────────────────────────────────────────
#  Home Assistant
# ─────────────────────────────────────────────────────────────────


def _ha(ctx, metodo: str, ruta: str, cuerpo: dict | None = None):
    url = (ctx.aj.get("integraciones.home_assistant.url") or "").rstrip("/")
    token = os.getenv("HA_TOKEN")
    if not (url and token):
        raise RuntimeError("Home Assistant no está configurado (url en config.yaml y HA_TOKEN en .env).")
    req = urllib.request.Request(
        f"{url}/api/{ruta}", method=metodo,
        data=json.dumps(cuerpo).encode() if cuerpo is not None else None,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as r:
        return json.loads(r.read() or b"null")


def _entidad(ctx, nombre: str) -> tuple[str, str]:
    """Alias de config → entity_id; si no, busca por nombre amigable."""
    alias = {normalizar(k): v for k, v in (ctx.aj.get("integraciones.home_assistant.entidades") or {}).items()}
    objetivo = normalizar(nombre)
    if objetivo in alias:
        return alias[objetivo], nombre
    if "." in nombre and " " not in nombre:
        return nombre, nombre
    mejor = None
    for estado in _ha(ctx, "GET", "states"):
        amigable = normalizar(estado.get("attributes", {}).get("friendly_name", ""))
        if amigable == objetivo:
            return estado["entity_id"], amigable
        if objetivo in amigable and (mejor is None or len(amigable) < len(mejor[1])):
            mejor = (estado["entity_id"], amigable)
    if mejor:
        return mejor
    raise LookupError(f"No encuentro '{nombre}' en Home Assistant.")


@comando(
    "domotica", "Enciende, apaga o alterna un dispositivo de Home Assistant (luces, enchufes, ventiladores...).",
    parametros={"accion": {"type": "string", "enum": ["encender", "apagar", "alternar"]}, "dispositivo": "Nombre del dispositivo o entity_id"},
    patrones=[r"(?P<accion>enciende|apaga|alterna) (el |la |los |las )?(?P<dispositivo>(luz|luces|lampara|enchufe|ventilador|calefaccion|aire|tele|television)( .+)?)"],
    categoria="integraciones", ejemplos=["enciende la luz del salón"], prioridad=66,
)
def domotica(ctx, accion: str, dispositivo: str):
    servicio = {"enciende": "turn_on", "encender": "turn_on", "apaga": "turn_off", "apagar": "turn_off"}.get(accion, "toggle")
    try:
        entidad, nombre = _entidad(ctx, dispositivo)
        _ha(ctx, "POST", "services/homeassistant/" + servicio, {"entity_id": entidad})
    except (RuntimeError, LookupError) as error:
        return Resultado(str(error), ok=False)
    verbo = {"turn_on": "Enciendo", "turn_off": "Apago"}.get(servicio, "Cambio")
    return f"{verbo} {nombre}."


@comando(
    "estado_domotica", "Consulta el estado de un sensor o dispositivo de Home Assistant (temperatura, puerta, luz...).",
    parametros={"dispositivo": "Nombre del sensor/dispositivo o entity_id"},
    patrones=[r"(como esta|estado de|que temperatura hace en|esta encendida) (el |la )?(?P<dispositivo>.+)"],
    categoria="integraciones", prioridad=34,
)
def estado_domotica(ctx, dispositivo: str):
    try:
        entidad, nombre = _entidad(ctx, dispositivo)
        estado = _ha(ctx, "GET", f"states/{entidad}")
    except (RuntimeError, LookupError) as error:
        return Resultado(str(error), ok=False)
    unidad = estado.get("attributes", {}).get("unit_of_measurement", "")
    valor = {"on": "encendido", "off": "apagado", "open": "abierto", "closed": "cerrado"}.get(estado["state"], estado["state"])
    return f"{nombre.capitalize()}: {valor}{' ' + unidad if unidad else ''}."
