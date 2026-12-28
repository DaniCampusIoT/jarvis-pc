"""Portapapeles inteligente: historial, pegar lo de antes y transformar lo copiado con la IA."""

from __future__ import annotations

import re

from ..core.comandos import Resultado, comando
from ..core.tiempo import palabras_a_numeros
from .avanzado import ORIGENES_VOZ, sin_formato

_ORDINALES = {"ultimo": 1, "penultimo": 2, "antepenultimo": 3, "anterior": 2, "primero": 1, "segundo": 2, "tercero": 3,
              "cuarto": 4, "quinto": 5}
_PETICIONES = {
    "traduce": "Traduce este texto al {idioma}. Devuelve solo la traducción, con el mismo formato.",
    "resume": "Resume este texto en español en pocas frases claras.",
    "corrige": "Corrige la ortografía, la gramática y la puntuación de este texto sin cambiar su sentido ni su idioma. "
               "Devuelve solo el texto corregido.",
    "mejora": "Reescribe este texto para que suene más claro y profesional, en su mismo idioma. Devuelve solo el texto.",
    "simplifica": "Reescribe este texto con palabras sencillas y frases cortas, en su mismo idioma. Devuelve solo el texto.",
    "explica": "Explica en español, de forma sencilla, qué significa o qué hace este texto.",
}
_COPIA_RESULTADO = {"traduce", "corrige", "mejora", "simplifica"}  # el resultado sustituye a lo copiado


def _historial(ctx):
    h = ctx.servicios.get("portapapeles")
    if h is not None:
        h.anotar(ctx.plataforma.portapapeles_leer() or "")  # por si se copió hace menos de un segundo
    return h


@comando(
    "historial_portapapeles", "Dice lo último que el usuario ha copiado (historial del portapapeles), numerado.",
    patrones=[r"(que he copiado|historial del portapapeles|que hay en el historial( del portapapeles)?|lo (ultimo )?que he copiado)"],
    categoria="productividad", ejemplos=["¿qué he copiado?"], prioridad=46,
)
def historial_portapapeles(ctx):
    h = _historial(ctx)
    if h is None:
        return Resultado("El historial del portapapeles está desactivado (portapapeles.historial).", ok=False)
    lista = h.lista()[:5]
    if not lista:
        return "Aún no has copiado nada."
    trozos = [f"{i}: {' '.join(t.split())[:70]}{'…' if len(t) > 70 else ''}" for i, t in enumerate(lista, 1)]
    return "Lo último que has copiado. " + " · ".join(trozos) + ". Di «pega el 2», por ejemplo."


@comando(
    "pegar_anterior", "Pega en la ventana activa algo copiado antes (1 = lo último, 2 = lo anterior...).",
    parametros={"numero": {"type": "integer", "description": "1 = lo último copiado, 2 = lo anterior..."}},
    patrones=[r"pega (lo que (he )?copie|lo copiado|lo que copiaste) (antes|hace un rato|anteriormente)",
              r"pega (el|la) (?P<numero>penultimo|antepenultimo|anterior|primero|segundo|tercero|cuarto|quinto)( que copie)?",
              r"pega (el|la) (numero )?(?P<numero>\d+|uno|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez)( del historial)?"],
    categoria="productividad", ejemplos=["pega lo que copié antes", "pega el 3"], prioridad=46,
)
def pegar_anterior(ctx, numero=2):
    h = _historial(ctx)
    if h is None:
        return Resultado("El historial del portapapeles está desactivado (portapapeles.historial).", ok=False)
    if isinstance(numero, int):
        n = numero
    else:
        cifras = re.sub(r"\D", "", palabras_a_numeros(str(numero)))
        n = _ORDINALES.get(str(numero)) or (int(cifras) if cifras else 2)
    texto = h.pegar(n - 1)
    if texto is None:
        return Resultado(f"No tengo tantas cosas copiadas (hay {len(h.lista())}).", ok=False)
    return Resultado("Pegado.", datos={"texto": texto})


@comando(
    "transformar_copiado", "Traduce, resume, corrige, mejora, simplifica o explica el texto que el usuario ha copiado "
                           "(portapapeles). Si lo cambia, deja el resultado copiado.",
    parametros={"accion": {"type": "string", "enum": list(_PETICIONES)},
                "idioma": {"type": "string", "description": "solo para traducir; por defecto inglés (o español si ya está en inglés)"}},
    patrones=[r"(?P<accion>traduce|resume|corrige|mejora|simplifica|explica)(me|melo)? (lo que (he|has|hemos) copiado|lo copiado|"
              r"el portapapeles|lo del portapapeles|el texto copiado|lo que tengo copiado)( al (?P<idioma>[a-z]+))?"],
    categoria="productividad", ejemplos=["traduce lo que he copiado al inglés", "resume lo copiado", "corrige lo que he copiado"],
    prioridad=47,
)
def transformar_copiado(ctx, accion: str, idioma: str = ""):
    texto = (ctx.plataforma.portapapeles_leer() or "").strip()
    if not texto:
        return Resultado("No tienes nada copiado.", ok=False)
    if not ctx.agente.disponible:
        return Resultado("Necesito una IA configurada para eso.", ok=False)
    accion = accion if accion in _PETICIONES else "resume"
    instruccion = _PETICIONES[accion].format(idioma=idioma or "inglés (o al español si ya está en inglés)")
    por_voz = getattr(ctx, "origen_actual", "") in ORIGENES_VOZ
    if accion in {"resume", "explica"} and por_voz:
        instruccion += " Que sean dos o tres frases cortas, sin listas: se leerá en voz alta."
    resultado = ctx.agente.completar(f"{instruccion}\n\n---\n{texto[:15000]}\n---", max_tokens=3000)
    if not resultado:
        return Resultado("La IA no ha respondido.", ok=False)
    resultado = resultado.strip()
    if accion in _COPIA_RESULTADO:
        h = ctx.servicios.get("portapapeles")
        ctx.plataforma.portapapeles_escribir(resultado)
        if h is not None:
            h.anotar(resultado)
        breve = sin_formato(resultado) if len(resultado) <= 300 else sin_formato(resultado[:280]).rsplit(" ", 1)[0] + "…"
        return Resultado(f"Copiado. {breve}" if por_voz else f"Listo, lo tienes copiado:\n\n{resultado}", datos={"texto": resultado})
    return sin_formato(resultado) if por_voz else resultado
