"""
Gmail y Google Calendar con tu cuenta de Google (OAuth, sin contraseñas).

Puesta en marcha (una vez):
  1. Google Cloud Console → crea un proyecto → habilita «Gmail API» y
     «Google Calendar API».
  2. Pantalla de consentimiento OAuth (tipo Externo, añádete como usuario de
     prueba) → Credenciales → «ID de cliente OAuth» de tipo «App de escritorio»
     → descarga el JSON como ``data/google_credentials.json``.
  3. ``python -m jarvis --conectar google`` abre el navegador para dar permiso.

El permiso se guarda en ``data/google_token.json`` (solo en tu equipo, fuera
de git). Para revocarlo: borra ese archivo o quita el acceso en
https://myaccount.google.com/permissions.

Si Google no está conectado, «agenda» y «correos» siguen usando iCal/IMAP.
"""

from __future__ import annotations

import base64
import logging
import os
import re
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path

from ..core.comandos import Resultado, comando
from ..core.tiempo import parsear_momento

PERMISOS = [
    "https://www.googleapis.com/auth/gmail.modify",     # leer y marcar como leído (no borra definitivamente)
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/calendar.events",
]
GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDARIO = "https://www.googleapis.com/calendar/v3/calendars/primary"


def rutas(carpeta_datos: Path) -> tuple[Path, Path]:
    return carpeta_datos / "google_credentials.json", carpeta_datos / "google_token.json"


def conectar(carpeta_datos: Path) -> str:
    """Flujo OAuth en el navegador (``--conectar google``)."""
    try:
        from google_auth_oauthlib.flow import InstalledAppFlow
    except ImportError:
        return "Falta la librería: pip install google-auth google-auth-oauthlib requests"
    credenciales, token = rutas(carpeta_datos)
    if not credenciales.exists():
        return (f"No encuentro {credenciales}. Descarga el «ID de cliente OAuth» (App de escritorio) "
                "desde Google Cloud Console y guárdalo con ese nombre.")
    flujo = InstalledAppFlow.from_client_secrets_file(str(credenciales), PERMISOS)
    creds = flujo.run_local_server(port=0, open_browser=True, prompt="consent",
                                   success_message="Listo: Jarvis ya puede usar tu Gmail y tu calendario. Puedes cerrar esta pestaña.")
    token.write_text(creds.to_json(), encoding="utf-8")
    try:
        os.chmod(token, 0o600)
    except OSError:
        pass
    return "Cuenta de Google conectada."


def sesion(ctx):
    """Sesión HTTP autorizada, o None si Google no está conectado."""
    _, token = rutas(ctx.aj.ruta("datos"))
    if not token.exists():
        return None
    try:
        from google.auth.transport.requests import AuthorizedSession, Request
        from google.oauth2.credentials import Credentials
    except ImportError:
        logging.warning("Google conectado pero faltan google-auth / requests.")
        return None
    creds = Credentials.from_authorized_user_file(str(token), PERMISOS)
    if not creds.valid and creds.refresh_token:
        creds.refresh(Request())
        token.write_text(creds.to_json(), encoding="utf-8")
    return AuthorizedSession(creds)


def conectado(ctx) -> bool:
    return rutas(ctx.aj.ruta("datos"))[1].exists()


def _pedir(s, metodo: str, url: str, **kw) -> dict:
    r = s.request(metodo, url, timeout=20, **kw)
    if r.status_code >= 400:
        raise RuntimeError(f"Google respondió {r.status_code}: {r.text[:200]}")
    return r.json() if r.content else {}


# ─────────────────────────────────────────────────────────────────
#  Gmail
# ─────────────────────────────────────────────────────────────────

def _cabeceras(mensaje: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in mensaje.get("payload", {}).get("headers", [])}


def _remitente(valor: str) -> str:
    return re.sub(r"\s*<.*?>", "", valor).strip('" ') or valor


def texto_de_mensaje(payload: dict) -> str:
    """Cuerpo en texto plano (o HTML sin etiquetas) de un mensaje de la API de Gmail."""
    partes = [payload]
    html = ""
    while partes:
        p = partes.pop(0)
        partes.extend(p.get("parts", []) or [])
        datos = (p.get("body") or {}).get("data")
        if not datos:
            continue
        texto = base64.urlsafe_b64decode(datos + "=" * (-len(datos) % 4)).decode("utf-8", "replace")
        if p.get("mimeType") == "text/plain":
            return texto.strip()
        if p.get("mimeType") == "text/html" and not html:
            html = re.sub(r"(?is)<(script|style).*?</\1>", " ", texto)
            html = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", html).strip()


def correos_gmail(ctx, cuantos: int = 5, consulta: str = "is:unread in:inbox") -> str:
    s = sesion(ctx)
    lista = _pedir(s, "GET", f"{GMAIL}/messages", params={"q": consulta, "maxResults": cuantos})
    ids = [m["id"] for m in lista.get("messages", [])]
    if not ids:
        return "No tienes correos sin leer." if "unread" in consulta else "No he encontrado correos."
    resumen = []
    for i in ids:
        m = _pedir(s, "GET", f"{GMAIL}/messages/{i}",
                   params={"format": "metadata", "metadataHeaders": ["From", "Subject"]})
        c = _cabeceras(m)
        resumen.append(f"{_remitente(c.get('from', 'alguien'))}: {c.get('subject') or 'sin asunto'}")
    total = lista.get("resultSizeEstimate", len(ids))
    cabeza = f"Tienes {total} sin leer. Los últimos" if "unread" in consulta else f"He encontrado {total}. Los primeros"
    return f"{cabeza}: " + "; ".join(resumen) + "."


@comando(
    "leer_correo", "Lee el contenido de un correo de Gmail (el último sin leer, o el que coincida con una búsqueda) "
    "para resumirlo o responderlo.",
    parametros={"busqueda": "Opcional: remitente o tema, o una búsqueda de Gmail (from:ana subject:factura)"},
    patrones=[r"(lee|leeme|resume|resumeme)( el)? (ultimo )?(correo|email|mail)( de| sobre)? ?(?P<busqueda>.*)"],
    categoria="integraciones", ejemplos=["léeme el último correo", "resume el correo de Ana"], prioridad=76,
)
def leer_correo(ctx, busqueda: str = ""):
    if not conectado(ctx):
        return "Conecta tu cuenta de Google primero: python -m jarvis --conectar google."
    s = sesion(ctx)
    q = busqueda.strip()
    if q and ":" not in q:
        q = f"from:{q} OR subject:{q}" if " " not in q else q
    lista = _pedir(s, "GET", f"{GMAIL}/messages", params={"q": q or "is:unread in:inbox", "maxResults": 1})
    if not lista.get("messages"):
        return "No he encontrado ese correo." if q else "No tienes correos sin leer."
    m = _pedir(s, "GET", f"{GMAIL}/messages/{lista['messages'][0]['id']}", params={"format": "full"})
    c = _cabeceras(m)
    cuerpo = texto_de_mensaje(m.get("payload", {})) or m.get("snippet", "")
    return Resultado(
        f"Correo de {_remitente(c.get('from', '?'))} ({c.get('date', '')[:22]}), asunto «{c.get('subject', 'sin asunto')}»:\n"
        f"{cuerpo[:3000]}",
        datos={"id": m["id"], "de": c.get("from", ""), "asunto": c.get("subject", "")},
    )


@comando(
    "buscar_correo", "Busca correos en Gmail (admite la sintaxis de Gmail: from:, subject:, newer_than:7d...).",
    parametros={"consulta": "Qué buscar"},
    patrones=[r"busca (en mi|en el) correo (?P<consulta>.+)", r"busca (correos|emails|mails) (de |sobre )?(?P<consulta>.+)"],
    categoria="integraciones", ejemplos=["busca correos de Amazon"], prioridad=76,
)
def buscar_correo(ctx, consulta: str):
    if not conectado(ctx):
        return "Conecta tu cuenta de Google primero: python -m jarvis --conectar google."
    return correos_gmail(ctx, 5, consulta)


def enviar_gmail(ctx, para: str, asunto: str, cuerpo: str) -> str:
    msg = EmailMessage()
    msg["To"], msg["Subject"] = para, asunto
    msg.set_content(cuerpo)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    _pedir(sesion(ctx), "POST", f"{GMAIL}/messages/send", json={"raw": raw})
    return f"Correo enviado a {para}."


# ─────────────────────────────────────────────────────────────────
#  Calendario
# ─────────────────────────────────────────────────────────────────

def _rfc3339(dt: datetime) -> str:
    return (dt if dt.tzinfo else dt.astimezone()).isoformat()


def eventos_google(ctx, desde: datetime, hasta: datetime) -> list[tuple[datetime, str]]:
    datos = _pedir(sesion(ctx), "GET", f"{CALENDARIO}/events", params={
        "timeMin": _rfc3339(desde), "timeMax": _rfc3339(hasta), "singleEvents": "true",
        "orderBy": "startTime", "maxResults": 25})
    eventos = []
    for ev in datos.get("items", []):
        inicio = ev.get("start", {})
        if "dateTime" in inicio:
            dt = datetime.fromisoformat(inicio["dateTime"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
        else:
            dt = datetime.combine(date.fromisoformat(inicio["date"]), datetime.min.time())
        eventos.append((dt, ev.get("summary", "(sin título)")))
    return eventos


@comando(
    "crear_evento", "Crea un evento en Google Calendar.",
    parametros={
        "titulo": "Título del evento",
        "cuando": "Cuándo empieza: fecha y hora ISO (2026-05-04T10:00) o en lenguaje natural ('mañana a las 10')",
        "duracion_minutos": {"type": "integer", "description": "Duración (por defecto 60)"},
        "invitados": {"type": "array", "items": {"type": "string"}, "description": "Correos de los invitados (opcional)"},
    },
    patrones=[r"(crea|anade|pon|apunta)( un)? (evento|reunion|cita)( en (el|mi) calendario)? (?P<titulo>.+?) (?P<cuando>(el |manana|pasado manana|hoy|a las|en ).+)"],
    categoria="integraciones", ejemplos=["crea un evento dentista mañana a las 10"], prioridad=77,
)
def crear_evento(ctx, titulo: str, cuando: str, duracion_minutos: int = 60, invitados: list | None = None):
    if not conectado(ctx):
        return "Conecta tu cuenta de Google primero: python -m jarvis --conectar google."
    try:
        inicio = datetime.fromisoformat(cuando)
    except ValueError:
        inicio = parsear_momento(cuando)
    if inicio is None:
        return Resultado(f"No entiendo cuándo es «{cuando}».", ok=False)
    fin = inicio + timedelta(minutes=duracion_minutos or 60)
    cuerpo = {"summary": titulo[:1].upper() + titulo[1:], "start": {"dateTime": _rfc3339(inicio)}, "end": {"dateTime": _rfc3339(fin)}}
    invitados = [i for i in (invitados or []) if re.fullmatch(r"[^@\s]+@[^@\s]+\.\w+", str(i))]
    if invitados:
        cuerpo["attendees"] = [{"email": i} for i in invitados]

    def hacer():
        _pedir(sesion(ctx), "POST", f"{CALENDARIO}/events",
               params={"sendUpdates": "all" if invitados else "none"}, json=cuerpo)
        return f"Evento «{cuerpo['summary']}» creado para el {inicio:%d/%m a las %H:%M}."

    if invitados:  # avisa a otras personas: pide confirmación
        return Resultado(f"Voy a crear «{cuerpo['summary']}» el {inicio:%d/%m a las %H:%M} e invitar a "
                         f"{', '.join(invitados)}. ¿Confirmas?", confirmar=hacer)
    return hacer()
