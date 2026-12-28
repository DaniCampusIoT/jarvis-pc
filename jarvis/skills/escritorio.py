"""
Manejar otras aplicaciones: traerlas al frente, pulsar atajos de teclado y
acciones con nombre («silencia el micro en Teams», «cuelga», «me gusta en
Spotify»). Los atajos de cada app están en ``apps_acciones`` (settings.py y
config.yaml).

Linux con Wayland: para pulsar teclas en apps nativas instala ydotool
(``sudo apt install ydotool`` y activa el servicio ydotoold); para traer
ventanas al frente sirven wmctrl/xdotool con apps XWayland (Teams, Chrome,
Spotify). Si no se puede enfocar, Jarvis vuelve a abrir la app, que en la
mayoría de programas la pone delante.
"""

from __future__ import annotations

import difflib
import logging
import time

from ..core.comandos import Resultado, comando, normalizar
from ..plataforma.base import parsear_combinacion

# Palabras que dice el usuario → acción del catálogo apps_acciones
SINONIMOS = {
    "micro": ["silencia", "silenciame", "mutea", "muteame", "microfono", "micro", "quita el micro", "activa el micro",
              "desilencia", "desmutea", "abre el micro", "cierra el micro"],
    "camara": ["camara", "video", "quita la camara", "pon la camara", "activa la camara", "apaga la camara"],
    "colgar": ["cuelga", "colgar", "sal de la llamada", "sal de la reunion", "terminar llamada", "abandona"],
    "mano": ["levanta la mano", "baja la mano", "mano"],
    "aceptar": ["acepta", "aceptar", "coge", "contesta", "responde la llamada"],
    "rechazar": ["rechaza", "rechazar", "no contestes"],
    "compartir": ["comparte", "compartir pantalla", "comparte pantalla", "deja de compartir"],
    "me gusta": ["me gusta", "dale like", "like", "guarda esta cancion", "favorita"],
    "pantalla completa": ["pantalla completa", "maximiza el video"],
    "subtitulos": ["subtitulos"],
    "silenciar": ["silencia", "silenciar", "quita el sonido"],
    "ensordecer": ["ensordece", "ensordecer", "cascos"],
}


def _acciones(ctx) -> dict[str, dict[str, str]]:
    return {normalizar(k): {normalizar(a): c for a, c in v.items()} for k, v in (ctx.aj.get("apps_acciones", {}) or {}).items()}


def resolver_accion(catalogo: dict[str, str], dicho: str) -> str | None:
    dicho = normalizar(dicho)
    if dicho in catalogo:
        return dicho
    for accion, palabras in SINONIMOS.items():
        if accion in catalogo and any(p in dicho for p in palabras):
            return accion
    for accion in catalogo:
        if accion in dicho:
            return accion
    cerca = difflib.get_close_matches(dicho, list(catalogo), n=1, cutoff=0.7)
    return cerca[0] if cerca else None


def enfocar(ctx, nombre: str) -> bool:
    """Trae la app al frente; si no se puede, la abre (las apps de instancia única se ponen delante)."""
    if ctx.plataforma.enfocar_app(nombre):
        time.sleep(0.35)
        return True
    from .apps import resolver_app

    encontrada = resolver_app(ctx, nombre)
    if encontrada is None:
        return False
    destino = encontrada[1]
    if destino.startswith(("http://", "https://")):
        return False
    ctx.plataforma.lanzar_app(destino)
    time.sleep(1.2)
    return True


@comando(
    "pulsar_teclas", "Pulsa una combinación de teclas en la ventana activa (o en una app concreta), p. ej. 'ctrl+shift+m', 'alt+f4', 'f5'.",
    parametros={"combinacion": "Teclas separadas por + (ctrl, shift, alt, cmd/windows, enter, esc, tab, f1-f12, letras...)",
                "app": "Opcional: app que hay que traer al frente antes"},
    patrones=[r"(pulsa|presiona|teclea el atajo|dale a)( la tecla| las teclas)? (?P<combinacion>(control|ctrl|alt|shift|mayusculas|windows|super|f\d+|escape|intro|enter|tab|espacio|suprimir)\b.*?)( en (?P<app>.+))?"],
    categoria="apps", ejemplos=["pulsa control shift m", "pulsa f5 en el navegador"], prioridad=62,
)
def pulsar_teclas(ctx, combinacion: str, app: str = ""):
    try:
        teclas = parsear_combinacion(combinacion)
    except ValueError as error:
        return Resultado(str(error), ok=False)
    if {"alt", "f4"} <= set(teclas) or {"ctrl", "alt", "delete"} <= set(teclas):
        return Resultado(f"¿Pulso {'+'.join(teclas)}? Puede cerrar ventanas.",
                         confirmar=lambda: _pulsar(ctx, teclas, app))
    return _pulsar(ctx, teclas, app)


def _pulsar(ctx, teclas: list[str], app: str = "") -> str:
    if app and not enfocar(ctx, app):
        return f"No encuentro {app} abierto."
    time.sleep(0.25)  # que se suelte el atajo de Jarvis antes de pulsar
    ctx.plataforma.pulsar_teclas(teclas)
    return "Hecho."


@comando(
    "enfocar_app", "Trae al frente la ventana de una aplicación abierta (o la abre si no lo está).",
    parametros={"nombre": "Nombre de la aplicación"},
    patrones=[r"(cambia a|pon delante|trae|enfoca) (la ventana de |el |la )?(?P<nombre>.+?)( delante| al frente)",
              r"(cambia a|enfoca) (la ventana de )?(?P<nombre>teams|spotify|zoom|discord|chrome|firefox|el navegador|code|vs code|la terminal|slack|outlook)"],
    categoria="apps", ejemplos=["cambia a Teams", "trae Spotify al frente"], prioridad=45,
)
def enfocar_app(ctx, nombre: str):
    return f"Aquí tienes {nombre}." if enfocar(ctx, nombre) else f"No encuentro {nombre}."


_VERBOS = (r"(silencia|desilencia|mutea|desmutea)\w*( el micro(fono)?)?|(activa|quita|abre|cierra) el micro(fono)?|"
           r"(quita|pon|activa|apaga|enciende) la camara|cuelga( la llamada)?|(levanta|baja) la mano|"
           r"(acepta|rechaza|coge|contesta)( la llamada)?|(comparte|deja de compartir)( la)? pantalla|"
           r"(dale )?(a )?me gusta|pantalla completa|(pon |quita )?(los )?subtitulos|(pon |activa )?(el )?aleatorio|ensordece\w*")


@comando(
    "accion_app", "Hace una acción con nombre en una app: silenciar o activar el micro, la cámara, colgar, levantar la mano, "
    "aceptar llamada (Teams, Zoom, Meet, Discord), me gusta o aleatorio (Spotify), pantalla completa o subtítulos (YouTube)... "
    "Trae la app al frente y pulsa su atajo.",
    parametros={"app": "teams, zoom, meet, discord, spotify, youtube u otra de apps_acciones", "accion": "Qué hacer"},
    patrones=[r"(?P<accion>" + _VERBOS + r") (en|de|del|al) (?P<app>teams|zoom|meet|google meet|discord|spotify|youtube)",
              r"(?P<accion>silencia(me)?( el micro(fono)?)?|activa el micro(fono)?|quita la camara|pon la camara|activa la camara|"
              r"apaga la camara|cuelga( la llamada)?|levanta la mano|baja la mano|sal de la reunion)"],
    categoria="apps", ejemplos=["silencia el micro en Teams", "cuelga", "me gusta en Spotify"], prioridad=64,
)
def accion_app(ctx, accion: str, app: str = ""):
    catalogo = _acciones(ctx)
    app = normalizar(app).replace("google meet", "meet")
    if not app:
        # Sin app: la primera app de reuniones abierta que tenga esa acción.
        app = next((a for a in ("teams", "zoom", "meet", "discord") if ctx.plataforma.enfocar_app(a)), "teams")
    if app not in catalogo:
        return Resultado(f"No sé manejar {app}. Añade sus atajos en apps_acciones de config.yaml.", ok=False)
    clave = resolver_accion(catalogo[app], accion)
    if clave is None:
        return Resultado(f"En {app} sé hacer: {', '.join(catalogo[app])}.", ok=False)
    objetivo = "youtube" if app == "youtube" else app
    if not enfocar(ctx, objetivo):
        return f"No encuentro {app} abierto."
    try:
        ctx.plataforma.pulsar_teclas(parsear_combinacion(catalogo[app][clave]))
    except Exception as error:
        logging.exception("accion_app")
        return Resultado(f"No he podido pulsar el atajo: {error}", ok=False)
    return {"micro": "Micro cambiado.", "camara": "Cámara cambiada.", "colgar": "Colgado."}.get(clave, "Hecho.")


@comando(
    "que_suena", "Dice qué canción o vídeo se está reproduciendo.",
    patrones=[r"(que (cancion )?(suena|esta sonando|es esto|estoy escuchando)|que cancion es( esta)?)"],
    categoria="multimedia", ejemplos=["¿qué suena?"], prioridad=66,
)
def que_suena(ctx):
    from .spotify import ahora_suena_texto

    texto = ahora_suena_texto(ctx)
    if texto:
        return texto
    ahora = ctx.plataforma.que_suena()
    if ahora is None:
        return "No puedo saber qué suena en este equipo (en Linux instala playerctl)."
    return f"Está sonando {ahora}." if ahora else "Ahora mismo no suena nada."
