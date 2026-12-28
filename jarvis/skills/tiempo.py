"""Temporizadores (varios a la vez) y recordatorios persistentes."""

from __future__ import annotations

from datetime import datetime

from ..core.comandos import comando
from ..core.tiempo import describir_duracion, parsear_duracion, parsear_momento


def _planificador(ctx):
    plan = ctx.servicios.get("planificador")
    if plan is None:
        raise RuntimeError("El planificador no está en marcha.")
    return plan


@comando(
    "temporizador", "Inicia un temporizador. Puede haber varios a la vez.",
    parametros={
        "duracion": "Duración en lenguaje natural, p. ej. '5 minutos' o '1 hora y 20 minutos'",
        "etiqueta": "Para qué es (opcional), p. ej. 'pasta'",
    },
    patrones=[
        r"(pon|ponme|activa|inicia|crea)( un)? temporizador (de |para )?(?P<duracion>.+?)( para (?P<etiqueta>.+))?",
        r"temporizador (de )?(?P<duracion>.+?)( para (?P<etiqueta>.+))?",
        r"(cuenta atras|cuenta regresiva) de (?P<duracion>.+)",
        r"avisame en (?P<duracion>.+)",
    ],
    categoria="tiempo", ejemplos=["temporizador de 10 minutos para la pasta"], prioridad=80,
)
def temporizador(ctx, duracion: str, etiqueta: str = ""):
    segundos = parsear_duracion(duracion)
    if not segundos:
        return f"No he entendido la duración '{duracion}'."
    legible = describir_duracion(segundos)
    _planificador(ctx).nuevo_temporizador(segundos, etiqueta or legible)
    return f"Temporizador de {legible} iniciado" + (f" para {etiqueta}." if etiqueta else ".")


@comando(
    "cancelar_temporizador", "Cancela temporizadores (todos o los que coincidan con la etiqueta).",
    parametros={"etiqueta": "Etiqueta del temporizador (opcional)"},
    patrones=[r"(cancela|para|quita|borra)( el| los| todos los)? temporizador(es)?( de (?P<etiqueta>.+))?"],
    categoria="tiempo", prioridad=85,
)
def cancelar_temporizador(ctx, etiqueta: str = ""):
    from ..core.comandos import normalizar

    if normalizar(etiqueta) in {"sueno", "musica", "spotify", "la musica"} and ctx.servicios.get("spotify_sueno"):
        ctx.servicios.pop("spotify_sueno").set()
        return "Temporizador de música cancelado."
    n = _planificador(ctx).cancelar_temporizadores(etiqueta or None)
    return f"{n} temporizador{'es' if n != 1 else ''} cancelado{'s' if n != 1 else ''}." if n else "No hay temporizadores activos."


@comando(
    "ver_temporizadores", "Dice cuánto queda en los temporizadores activos.",
    patrones=[r"(cuanto (le )?queda( al temporizador)?|que temporizadores (hay|tengo)|temporizadores activos)"],
    categoria="tiempo", prioridad=85,
)
def ver_temporizadores(ctx):
    activos = list(_planificador(ctx).temporizadores.values())
    if not activos:
        return "No hay temporizadores activos."
    return " ".join(f"Temporizador {t.etiqueta}: quedan {describir_duracion(t.restante())}." for t in activos)


@comando(
    "recordatorio", "Crea un recordatorio para un momento concreto. Se guarda aunque se cierre Jarvis.",
    parametros={
        "cuando": "Momento en lenguaje natural: 'en 20 minutos', 'a las 18:30', 'mañana a las 9', 'el lunes a las 8'",
        "texto": "Qué hay que recordar",
    },
    patrones=[
        r"(recuerdame|recordatorio|avisame) (?P<cuando>(en|dentro de) .+?) (que |de |para )?(?P<texto>(?!minuto|hora|segundo).+)",
        r"(recuerdame|recordatorio|avisame) (?P<cuando>((pasado )?manana |el \w+ )?a las? [\d:. ]+( y (media|cuarto))?( de la (manana|tarde|noche))?) (que |de |para )?(?P<texto>.+)",
        r"(recuerdame|avisame) (que |de )?(?P<texto>.+?) (?P<cuando>((pasado )?manana |el \w+ )?a las? .+|(en|dentro de) .+)",
    ],
    categoria="tiempo", ejemplos=["recuérdame mañana a las 9 llamar a Ana"], prioridad=82,
)
def recordatorio(ctx, cuando: str, texto: str):
    momento = parsear_momento(cuando)
    if momento is None or momento <= datetime.now():
        return f"No he entendido cuándo: '{cuando}'."
    ctx.memoria.nuevo_recordatorio(momento, texto)
    dia = "hoy" if momento.date() == datetime.now().date() else momento.strftime("el %d/%m")
    return f"Te recordaré {texto} {dia} a las {momento:%H:%M}."


@comando(
    "ver_recordatorios", "Lista los recordatorios pendientes.",
    patrones=[r"(que recordatorios (hay|tengo)|mis recordatorios|recordatorios pendientes|que tengo pendiente)"],
    categoria="tiempo",
)
def ver_recordatorios(ctx):
    filas = ctx.memoria.recordatorios_pendientes()
    if not filas:
        return "No tienes recordatorios pendientes."
    partes = [f"{datetime.fromisoformat(f['cuando']):%d/%m a las %H:%M}: {f['texto']}" for f in filas[:8]]
    return "Recordatorios: " + "; ".join(partes) + "."
