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
    "enviar_correo", "Envía un correo electrónico. 'para' puede ser una dirección o el nombre de un contacto. "
    "Muestra el correo y pide confirmación al usuario antes de enviarlo.",
    parametros={"para": "Dirección de correo o nombre del contacto", "asunto": "Asunto", "cuerpo": "Texto del mensaje"},
    categoria="integraciones",
)
def enviar_correo(ctx, para: str, asunto: str, cuerpo: str):
    from . import google

    direccion, problema = google.resolver_destinatario(ctx, para)
    if direccion is None:
        return Resultado(problema, ok=False)
    if google.conectado(ctx):
        hacer = lambda: google.enviar_gmail(ctx, direccion, asunto, cuerpo)  # noqa: E731
    else:
        cfg = ctx.aj.get("integraciones.correo", {})
        clave = os.getenv("JARVIS_CORREO_PASSWORD")
        if not (cfg.get("smtp") and cfg.get("usuario") and clave):
            return Resultado("El envío de correo no está configurado.", ok=False)

        def hacer():
            msg = EmailMessage()
            msg["From"], msg["To"], msg["Subject"] = cfg["usuario"], direccion, asunto
            msg.set_content(cuerpo)
            with smtplib.SMTP(cfg["smtp"], int(cfg.get("puerto_smtp", 587)), timeout=20) as smtp:
                smtp.starttls()
                smtp.login(cfg["usuario"], clave)
                smtp.send_message(msg)
            return f"Correo enviado a {direccion}."

    vista = cuerpo if len(cuerpo) <= 300 else cuerpo[:300] + "…"
    return Resultado(f"Voy a enviar a {direccion} el correo «{asunto}»: {vista}", confirmar=hacer, datos={"sensible": True})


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


def _entidad_de(ctx, nombre: str, dominios: tuple[str, ...]) -> tuple[str, str]:
    """Como _entidad, pero solo entre ciertos tipos (light, cover, climate, scene...)."""
    alias = {normalizar(k): v for k, v in (ctx.aj.get("integraciones.home_assistant.entidades") or {}).items()}
    objetivo = normalizar(nombre)
    if objetivo in alias and alias[objetivo].split(".")[0] in dominios:
        return alias[objetivo], nombre
    if "." in nombre and " " not in nombre and nombre.split(".")[0] in dominios:
        return nombre, nombre
    candidatos = []
    for estado in _ha(ctx, "GET", "states"):
        if estado["entity_id"].split(".")[0] not in dominios:
            continue
        visible = estado.get("attributes", {}).get("friendly_name", "") or estado["entity_id"]
        amigable = normalizar(visible)
        if amigable == objetivo:
            return estado["entity_id"], visible
        if objetivo in amigable or all(w in amigable for w in objetivo.split() if len(w) > 2):
            candidatos.append((estado["entity_id"], visible))
    if candidatos:
        return min(candidatos, key=lambda c: len(c[1]))
    raise LookupError(f"No encuentro '{nombre}' en Home Assistant.")


def _servicio(ctx, dominio_servicio: str, datos: dict) -> None:
    _ha(ctx, "POST", f"services/{dominio_servicio}", datos)


@comando(
    "escena", "Activa una escena o ejecuta un script de Home Assistant (p. ej. 'cine', 'buenas noches').",
    parametros={"nombre": "Nombre de la escena o script"},
    patrones=[r"(activa|pon|ejecuta|lanza) (la )?(escena|modo casa|script) (?P<nombre>.+)"],
    categoria="integraciones", ejemplos=["activa la escena cine"], prioridad=67,
)
def escena(ctx, nombre: str):
    try:
        entidad, visible = _entidad_de(ctx, nombre, ("scene", "script"))
        _servicio(ctx, f"{entidad.split('.')[0]}/turn_on", {"entity_id": entidad})
    except (RuntimeError, LookupError) as error:
        return Resultado(str(error), ok=False)
    return f"Escena {visible} activada."


@comando(
    "brillo_luz", "Pone el brillo de una luz de Home Assistant en un porcentaje (0-100).",
    parametros={"dispositivo": "Nombre de la luz", "porcentaje": {"type": "integer", "description": "0 a 100"},
                "accion": {"type": "string", "enum": ["", "sube", "baja"], "description": "Subir o bajar un poco en vez de un porcentaje"}},
    patrones=[r"pon (el brillo de )?(la |las )?(?P<dispositivo>(luz|luces|lampara)( .+?)?) al? (?P<porcentaje>\d{1,3})( ?%| por ciento)?",
              r"(?P<accion>sube|baja) (la |las )?(?P<dispositivo>(luz|luces|lampara)( .+)?)"],
    categoria="integraciones", ejemplos=["pon la luz del salón al 40%", "baja la luz del dormitorio"], prioridad=67,
)
def brillo_luz(ctx, dispositivo: str, porcentaje: int | None = None, accion: str = ""):
    try:
        entidad, visible = _entidad_de(ctx, dispositivo, ("light",))
        if accion in ("sube", "baja") or porcentaje is None:
            sube = accion != "baja"
            _servicio(ctx, "light/turn_on", {"entity_id": entidad, "brightness_step_pct": 25 if sube else -25})
            return f"{'Subo' if sube else 'Bajo'} {visible}."
        valor = max(0, min(100, int(porcentaje)))
        if valor == 0:
            _servicio(ctx, "light/turn_off", {"entity_id": entidad})
        else:
            _servicio(ctx, "light/turn_on", {"entity_id": entidad, "brightness_pct": valor})
    except (RuntimeError, LookupError, ValueError) as error:
        return Resultado(str(error), ok=False)
    return f"{visible.capitalize()} al {valor} por ciento."


@comando(
    "termostato", "Pone la temperatura objetivo de un termostato o aire acondicionado de Home Assistant.",
    parametros={"grados": {"type": "number"}, "dispositivo": "Opcional: termostato (por defecto el primero)"},
    patrones=[r"pon (la |el )?(?P<dispositivo>calefaccion|termostato|aire( acondicionado)?|clima)( de[l]? .+?)? a (?P<grados>\d{1,2}([.,]\d)?)( grados)?"],
    categoria="integraciones", ejemplos=["pon la calefacción a 21 grados"], prioridad=68,
)
def termostato(ctx, grados: float, dispositivo: str = ""):
    try:
        if dispositivo and normalizar(dispositivo) not in {"calefaccion", "termostato", "aire", "aire acondicionado", "clima"}:
            entidad, visible = _entidad_de(ctx, dispositivo, ("climate",))
        else:
            climas = [e for e in _ha(ctx, "GET", "states") if e["entity_id"].startswith("climate.")]
            if not climas:
                raise LookupError("No hay ningún termostato en Home Assistant.")
            entidad, visible = climas[0]["entity_id"], climas[0].get("attributes", {}).get("friendly_name", "el termostato")
        _servicio(ctx, "climate/set_temperature", {"entity_id": entidad, "temperature": float(grados)})
    except (RuntimeError, LookupError) as error:
        return Resultado(str(error), ok=False)
    return f"{visible.capitalize()} a {float(grados):g} grados."


@comando(
    "persiana", "Sube, baja, para o pone en un porcentaje una persiana o toldo de Home Assistant.",
    parametros={"accion": {"type": "string", "enum": ["subir", "bajar", "parar", "posicion"]}, "dispositivo": "Nombre de la persiana",
                "porcentaje": {"type": "integer", "description": "Para 'posicion': 0 cerrada, 100 abierta"}},
    patrones=[r"(?P<accion>sube|abre|baja|cierra|para|deten) (la |las |el |los )?(?P<dispositivo>(persiana|persianas|toldo|estor|cortina)s?( .+)?)",
              r"pon (la |el )?(?P<dispositivo>(persiana|toldo|estor|cortina)( .+?)?) al? (?P<porcentaje>\d{1,3})( ?%| por ciento)?"],
    categoria="integraciones", ejemplos=["baja la persiana del salón", "pon la persiana al 30%"], prioridad=67,
)
def persiana(ctx, dispositivo: str, accion: str = "posicion", porcentaje: int | None = None):
    accion = {"sube": "subir", "abre": "subir", "baja": "bajar", "cierra": "bajar", "para": "parar", "deten": "parar"}.get(accion, accion)
    try:
        if normalizar(dispositivo) in {"persianas", "todas las persianas", "toldos", "estores", "cortinas"}:
            entidad, visible = "all", "las persianas"
        else:
            entidad, visible = _entidad_de(ctx, dispositivo, ("cover",))
        if porcentaje is not None:
            _servicio(ctx, "cover/set_cover_position", {"entity_id": entidad, "position": max(0, min(100, int(porcentaje)))})
            return f"{visible.capitalize()} al {int(porcentaje)} por ciento."
        servicio = {"subir": "open_cover", "bajar": "close_cover", "parar": "stop_cover"}[accion]
        _servicio(ctx, f"cover/{servicio}", {"entity_id": entidad})
    except (RuntimeError, LookupError, KeyError) as error:
        return Resultado(str(error), ok=False)
    return {"subir": "Subiendo", "bajar": "Bajando", "parar": "Parando"}[accion] + f" {visible}."


@comando(
    "encendidos_casa", "Dice qué luces, enchufes y aparatos están encendidos en casa (Home Assistant).",
    patrones=[r"(que (luces|cosas|aparatos|dispositivos) (hay |estan |tengo )?encendid[oa]s|me he dejado algo encendido|hay algo encendido)( en casa)?"],
    categoria="integraciones", ejemplos=["¿me he dejado algo encendido?"], prioridad=68,
)
def encendidos_casa(ctx):
    try:
        estados = _ha(ctx, "GET", "states")
    except RuntimeError as error:
        return Resultado(str(error), ok=False)
    encendidos = [e.get("attributes", {}).get("friendly_name", e["entity_id"]) for e in estados
                  if e["entity_id"].split(".")[0] in {"light", "switch", "fan", "media_player", "climate"}
                  and e["state"] in {"on", "playing", "heat", "cool", "heat_cool", "auto"}]
    if not encendidos:
        return "No hay nada encendido."
    return f"Hay {len(encendidos)} encendidos: " + ", ".join(encendidos[:12]) + "."


# ─────────────────────────────────────────────────────────────────
#  Al móvil (Telegram)
# ─────────────────────────────────────────────────────────────────

@comando(
    "enviar_al_movil", "Envía al móvil del usuario (por Telegram) un texto, lo que hay en el portapapeles o un archivo.",
    parametros={"texto": "Texto a enviar ('esto' o 'el portapapeles' = lo copiado)", "archivo": "Opcional: nombre o ruta de un archivo"},
    patrones=[r"(mandame|enviame|pasame|manda|envia)( esto| lo copiado| el portapapeles)? al movil( (?P<texto>.+))?",
              r"(mandame|enviame|pasame) al movil (el archivo |el documento |el pdf |la foto )(?P<archivo>.+)",
              r"(mandame|enviame|pasame) (?P<texto>.+?) al movil"],
    categoria="integraciones", ejemplos=["mándame esto al móvil", "envíame al móvil el pdf factura"], prioridad=69,
)
def enviar_al_movil(ctx, texto: str = "", archivo: str = ""):
    bot = ctx.servicios.get("telegram")
    chats = list(getattr(bot, "permitidos", []) or [])
    if bot is None or not chats:
        return Resultado("Para enviarte cosas al móvil activa Telegram (TELEGRAM_BOT_TOKEN en .env y tu chat en config.yaml).", ok=False)
    from .documentos import DOCUMENTOS, IMAGENES, localizar

    t = normalizar(texto)
    if not archivo and re.match(r"^(el |la )?(archivo|documento|pdf|foto|imagen) ", t):
        archivo = re.sub(r"^(el |la )?(archivo|documento|pdf|foto|imagen) ", "", texto, flags=re.I)
    if archivo:
        ruta = localizar(ctx, archivo, DOCUMENTOS | IMAGENES | {".zip", ".mp3", ".mp4"})
        if ruta is None:
            return Resultado(f"No encuentro {archivo}.", ok=False)
        bot.enviar_archivo(chats[0], ruta)
        return f"Te he enviado {ruta.name} al móvil."
    if not texto or t in {"esto", "lo copiado", "el portapapeles", "lo que he copiado"}:
        texto = ctx.plataforma.portapapeles_leer()
        if not texto:
            return Resultado("El portapapeles está vacío.", ok=False)
    bot.enviar(chats[0], texto)
    return "Enviado al móvil."
