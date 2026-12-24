"""Hora, fecha, saludos, ayuda y control del propio Jarvis."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime

from ..core.comandos import REGISTRO, Resultado, comando

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


@comando(
    "hora", "Dice la hora actual.",
    patrones=[r"(que hora es|dime la hora|hora|que hora tienes|que horas son)"],
    categoria="basico", para_ia=False,
)
def hora(ctx):
    return f"Son las {datetime.now():%H:%M}."


@comando(
    "fecha", "Dice la fecha de hoy.",
    patrones=[r"(que dia es hoy|que fecha es hoy|fecha|dime la fecha|que dia es|a que estamos)"],
    categoria="basico", para_ia=False,
)
def fecha(ctx):
    h = datetime.now()
    return f"Hoy es {DIAS[h.weekday()]}, {h.day} de {MESES[h.month]} de {h.year}."


@comando(
    "saludo", "Saluda.",
    patrones=[r"(hola|hola jarvis|buenos dias|buenas tardes|buenas noches|buenas|hey)"],
    categoria="basico", para_ia=False,
)
def saludo(ctx):
    h = datetime.now().hour
    momento = "Buenos días" if h < 13 else "Buenas tardes" if h < 21 else "Buenas noches"
    return f"{momento}, {ctx.aj.get('nombre_usuario')}. ¿En qué te ayudo?"


@comando(
    "ayuda", "Explica lo que sabe hacer Jarvis.",
    patrones=[r"(que puedes hacer|que sabes hacer|ayuda|comandos|que haces)"],
    categoria="basico", para_ia=False, prioridad=60,
)
def ayuda(ctx):
    por_categoria: dict[str, list[str]] = defaultdict(list)
    for cmd in REGISTRO:
        if cmd.ejemplos:
            por_categoria[cmd.categoria].append(cmd.ejemplos[0])
    partes = [f"{cat}: {', '.join(ej[:3])}" for cat, ej in sorted(por_categoria.items())]
    extra = " Y si tengo IA activada, puedes pedirme casi cualquier cosa con tus palabras."
    return "Algunas cosas que puedo hacer. " + ". ".join(partes) + "." + extra


@comando(
    "repetir", "Repite la última respuesta.",
    patrones=[r"(repite|repitelo|que has dicho|como dices|perdona)"],
    categoria="basico", para_ia=False,
)
def repetir(ctx):
    return ctx.ultima_respuesta or "Todavía no he dicho nada."


@comando(
    "salir", "Cierra Jarvis.",
    patrones=[r"(apagate|apaga jarvis|cierra jarvis|desconectate|hasta luego|adios|salir)"],
    categoria="basico", para_ia=False, prioridad=90,
)
def salir(ctx):
    return Resultado(f"Hasta luego, {ctx.aj.get('nombre_usuario')}.", salir=True)


@comando(
    "silencio", "Silencia o reactiva la voz de Jarvis (sigue mostrando texto).",
    patrones=[r"(?P<modo>callate|silencio|modo silencio|habla|vuelve a hablar|activa la voz)"],
    categoria="basico", ejemplos=["modo silencio"],
)
def silencio(ctx, modo: str = "callate"):
    voz = ctx.servicios.get("tts")
    if voz is None:
        return "No tengo voz configurada."
    voz.silenciada = modo in {"callate", "silencio", "modo silencio"}
    if voz.silenciada:
        voz.parar()
        return "Vale, me quedo en silencio. Di 'vuelve a hablar' cuando quieras."
    return "Vuelvo a hablar."


@comando(
    "nueva_conversacion", "Olvida el hilo de la conversación con la IA.",
    patrones=[r"(nueva conversacion|olvida la conversacion|empecemos de nuevo|cambia de tema)"],
    categoria="basico", para_ia=False, prioridad=80,
)
def nueva_conversacion(ctx):
    ctx.agente.olvidar_conversacion()
    return "Hecho, empezamos de cero."
