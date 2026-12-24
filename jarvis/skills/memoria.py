"""Memoria del usuario, hábitos aprendidos y atajos."""

from __future__ import annotations

from ..core.comandos import comando, normalizar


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
