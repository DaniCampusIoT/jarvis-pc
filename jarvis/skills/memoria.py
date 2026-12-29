"""Memoria del usuario, hábitos aprendidos y atajos."""

from __future__ import annotations

import re
from datetime import date

from ..core.comandos import Resultado, comando, normalizar
from ..core.tiempo import parsear_dia_mes, proximo_aniversario
from .basico import DIAS, MESES

# Datos recordados que dicen el cumpleaños del usuario (no el de otra persona).
_ES_MI_CUMPLE = re.compile(
    r"((mi|su|tu) cumple(anos)? (es|cae)|(el )?cumple(anos)? del usuario (es|cae)"
    r"|naci|(el usuario )?nacio|el usuario cumple anos) .+"
)


@comando(
    "recordar_dato", "Guarda un dato sobre el usuario o sus preferencias para tenerlo en cuenta siempre.",
    parametros={"dato": "El dato a recordar, en tercera persona si es posible"},
    patrones=[r"(recuerda|acuerdate de|no olvides|ten en cuenta)( que)? (?P<dato>.+)"],
    categoria="memoria", ejemplos=["recuerda que mi equipo favorito es el Betis"], prioridad=70,
)
def recordar_dato(ctx, dato: str):
    ctx.memoria.recordar(dato)
    ctx.indexar("dato", dato)
    return "Lo recordaré."


@comando(
    "que_sabes", "Dice lo que Jarvis recuerda del usuario.",
    patrones=[r"(que sabes de mi|que recuerdas( de mi)?|que te he contado)"],
    categoria="memoria",
)
def que_sabes(ctx):
    hechos = ctx.memoria.hechos()
    return "Recuerdo que " + "; ".join(hechos[-10:]) + "." if hechos else "Aún no me has pedido que recuerde nada."


@comando(
    "olvidar_dato", "Borra los datos recordados que contengan un texto.",
    parametros={"dato": "Texto a olvidar"},
    patrones=[r"(olvida|borra)( que| el dato)? (?P<dato>.+)"],
    categoria="memoria", prioridad=69,
)
def olvidar_dato(ctx, dato: str):
    n = ctx.memoria.olvidar(dato)
    return f"Olvidado ({n})." if n else "No tenía nada parecido guardado."


def _cumpleanos(ctx) -> tuple[int, int] | None:
    """(día, mes) del cumpleaños del usuario según el dato recordado más reciente."""
    for hecho in reversed(ctx.memoria.hechos()):
        texto = normalizar(hecho)
        if _ES_MI_CUMPLE.fullmatch(texto) and (dia_mes := parsear_dia_mes(texto)):
            return dia_mes
    return None


def _cuenta_cumpleanos(dia: int, mes: int) -> str:
    hoy = date.today()
    proximo = proximo_aniversario(dia, mes, hoy)
    faltan = (proximo - hoy).days
    if faltan == 0:
        return "¡Es hoy! ¡Feliz cumpleaños!"
    cuenta = "Falta 1 día" if faltan == 1 else f"Faltan {faltan} días"
    return f"{cuenta} para tu cumpleaños: es el {DIAS[proximo.weekday()]} {proximo.day} de {MESES[proximo.month]}."


@comando(
    "guardar_cumpleanos", "Guarda la fecha del cumpleaños del usuario.",
    parametros={"fecha": "Día y mes, p. ej. '14 de marzo' o '14/3'"},
    patrones=[
        r"mi cumple(anos)? (es|cae) (el )?(dia )?"
        r"(?P<fecha>(\d{1,2}|[a-z]+( y [a-z]+)?) de [a-z]+( del? \d{4})?|\d{1,2}[/-]\d{1,2}([/-]\d{2,4})?)"
    ],
    categoria="memoria", ejemplos=["mi cumpleaños es el 14 de marzo"], prioridad=70,
)
def guardar_cumpleanos(ctx, fecha: str):
    dia_mes = parsear_dia_mes(normalizar(fecha))
    if dia_mes is None:
        return Resultado(f"No he entendido la fecha '{fecha}'. Dime el día y el mes, por ejemplo '14 de marzo'.", ok=False)
    for hecho in ctx.memoria.hechos():
        if re.match(r"mi cumple(anos)? (es|cae) ", normalizar(hecho)):
            ctx.memoria.olvidar(hecho)
    dato = f"mi cumpleaños es el {dia_mes[0]} de {MESES[dia_mes[1]]}"
    ctx.memoria.recordar(dato)
    ctx.indexar("dato", dato)
    return "Apuntado. " + _cuenta_cumpleanos(*dia_mes)


@comando(
    "dias_cumpleanos", "Dice cuántos días faltan para el cumpleaños del usuario.",
    patrones=[
        r"((dime|sabes) )?cuant[oa]s? (dias |tiempo )?(faltan?|quedan?) (para|hasta) (que sea )?mi cumple(anos)?",
        r"(cuando (es|cae)|que dia (es|cae)) mi cumple(anos)?",
    ],
    categoria="memoria", ejemplos=["cuántos días faltan para mi cumpleaños"], prioridad=86,
)
def dias_cumpleanos(ctx):
    dia_mes = _cumpleanos(ctx)
    if dia_mes is None:
        return "No sé cuándo es tu cumpleaños. Dime, por ejemplo: 'mi cumpleaños es el 14 de marzo'."
    return _cuenta_cumpleanos(*dia_mes)


@comando(
    "habitos", "Describe las costumbres y patrones de uso que Jarvis ha aprendido del usuario.",
    patrones=[r"(que (has aprendido|sabes) de mis (costumbres|habitos)|mis habitos|mis costumbres|que suelo hacer)"],
    categoria="memoria", ejemplos=["qué suelo hacer"],
)
def habitos(ctx):
    ctx.reentrenar_habitos()
    return ctx.habitos.resumen()


@comando(
    "sugerencias", "Propone automatizar las costumbres detectadas.",
    patrones=[r"(que me sugieres|sugerencias|que podria automatizar|automatiza mis habitos)"],
    categoria="memoria", ejemplos=["qué podría automatizar"],
)
def sugerencias(ctx):
    ctx.reentrenar_habitos()
    if not ctx.habitos.habitos:
        return "Aún no he detectado costumbres repetidas. Sigue usándome unos días."
    h = ctx.habitos.habitos[0]
    dias = "lunes a viernes" if h.laborable else "sábado y domingo"
    return (
        f"Podría hacer {h.accion.describir()} automáticamente a las {h.hora_media} de {dias}. "
        f"Si quieres, añádelo en rutinas.yaml o dime 'automatiza {h.accion.describir()} a las {h.hora_media}'."
    )


@comando(
    "ver_atajos", "Lista las frases que Jarvis ha aprendido a resolver sin IA.",
    patrones=[r"(que atajos (has aprendido|tienes)|atajos aprendidos|que frases has aprendido)"],
    categoria="memoria",
)
def ver_atajos(ctx):
    filas = ctx.memoria.atajos()
    if not filas:
        return "Todavía no he aprendido atajos."
    return "He aprendido: " + "; ".join(f"'{f['frase']}' → {f['comando']}" for f in filas[:10]) + "."


@comando(
    "olvidar_atajo", "Olvida un atajo aprendido (si Jarvis entendió mal una frase).",
    parametros={"frase": "La frase exacta del atajo"},
    patrones=[r"olvida el atajo (?P<frase>.+)"],
    categoria="memoria", prioridad=75,
)
def olvidar_atajo(ctx, frase: str):
    return "Atajo olvidado." if ctx.memoria.borrar_atajo(normalizar(frase)) else "No tenía ese atajo."
