"""Automejora por voz: pedirle una mejora, que proponga él, aplicarla o descartarla."""

from __future__ import annotations

from ..core.comandos import Resultado, comando

_NUMEROS = {"una": 1, "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5}


def _s(ctx):
    from ..core.automejora import servicio

    return servicio(ctx)


@comando(
    "mejora_jarvis", "Jarvis se programa una mejora a sí mismo (en una copia aparte, con pruebas) y avisa al terminar.",
    parametros={"peticion": "qué debe aprender o mejorar"},
    patrones=[r"(mejorate|automejorate|programate)( para)?[:,]? (?P<peticion>.+)",
              r"(quiero|me gustaria) que (aprendas a|sepas hacer|puedas|seas capaz de) (?P<peticion>.+)",
              r"(programa|implementa|anade|anadete|programate) (una )?(mejora|funcion|funcionalidad|orden)( nueva)? (para|que|de|con) (?P<peticion>.+)",
              r"aprende a (?P<peticion>.+)"],
    categoria="jarvis", ejemplos=["quiero que aprendas a decirme el precio de la luz", "mejórate: que me avises al acabar una descarga"],
    prioridad=72, para_ia=False,
)
def mejora_jarvis(ctx, peticion: str):
    return _s(ctx).empezar(peticion)


@comando(
    "proponer_mejoras", "Jarvis mira su historial y propone mejoras (sin IA).",
    patrones=[r"(que|como) (mejorarias|te mejorarias|podrias mejorar(te)?)( de ti)?|que mejoras (harias|propones|se te ocurren)|"
              r"propon(me)? mejoras|en que (puedes|podrias) mejorar"],
    categoria="jarvis", ejemplos=["¿qué mejorarías?"], prioridad=72, para_ia=False,
)
def proponer_mejoras(ctx):
    ideas = _s(ctx).propuestas()
    if not ideas:
        return ("Mirando mi historial no veo nada que falle a menudo. Dime tú qué quieres que aprenda: "
                "«quiero que aprendas a…».")
    return "Se me ocurre: " + " ".join(f"{i}. {t}." for i, t in enumerate(ideas, 1)) + " Di «haz la mejora 1», por ejemplo."


@comando(
    "hacer_propuesta", "Programa una de las mejoras propuestas, por su número.",
    parametros={"n": "número de la propuesta"},
    patrones=[r"(haz|programa|implementa) la (mejora|propuesta) (numero )?(?P<n>\d+|una|uno|dos|tres|cuatro|cinco)"],
    categoria="jarvis", prioridad=73, para_ia=False,
)
def hacer_propuesta(ctx, n: str):
    s = _s(ctx)
    i = int(n) if n.isdigit() else _NUMEROS.get(n, 0)
    if not s.propuestas_hechas:
        s.propuestas()
    if not 1 <= i <= len(s.propuestas_hechas):
        return Resultado("No tengo esa propuesta. Pregúntame «¿qué mejorarías?».", ok=False)
    return s.empezar(s.propuestas_hechas[i - 1])


@comando(
    "aplicar_mejora", "Instala la mejora que Jarvis ha programado y lo reinicia.",
    patrones=[r"(aplica|instala|integra) la mejora|aplicala|instalala"],
    categoria="jarvis", prioridad=73, para_ia=False,
)
def aplicar_mejora(ctx):
    return _s(ctx).aplicar()


@comando(
    "descartar_mejora", "Descarta la mejora que Jarvis ha programado.",
    patrones=[r"(descarta|borra|tira|olvida) la mejora|no (la )?apliques( la mejora)?"],
    categoria="jarvis", prioridad=73, para_ia=False,
)
def descartar_mejora(ctx):
    return _s(ctx).descartar()


@comando(
    "estado_mejora", "Dice cómo va la mejora que Jarvis está programando.",
    patrones=[r"(como va|estado de|que tal va) la mejora|(has terminado|terminaste) la mejora"],
    categoria="jarvis", prioridad=73, para_ia=False,
)
def estado_mejora(ctx):
    return _s(ctx).texto_estado()
