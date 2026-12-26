"""
Navegador y vigilancias.

* Vigilar precios y páginas: «avísame si esto baja de 80 euros» (con el
  enlace copiado), «vigila el precio de <url>», «avísame cuando cambie <url>».
* Herramientas de navegador para la IA (sobre todo en encargos): abrir una
  web, leerla, pulsar, escribir y descargar. Lo que podría costar dinero o no
  tener vuelta atrás (comprar, pagar, enviar, borrar...) pide confirmación.
"""

from __future__ import annotations

import re

from ..core.comandos import Resultado, comando
from ..core.navegador import Navegador, SinNavegador

_URL = re.compile(r"https?://\S+")


def vigilante(ctx):
    from ..core.vigilancias import Vigilante

    if "vigilancias" not in ctx.servicios:
        ctx.servicios["vigilancias"] = Vigilante(ctx)
    return ctx.servicios["vigilancias"]


def _url_de(ctx, objetivo: str) -> str | None:
    """URL dicha, o la del portapapeles si dice «esto», «este enlace»..."""
    m = _URL.search(objetivo or "")
    if m:
        return m.group(0).rstrip(".,)")
    if re.fullmatch(r"\s*[\w-]+\.[a-z]{2,}(/\S*)?\s*", objetivo or ""):
        return "https://" + objetivo.strip()
    try:
        copiado = ctx.plataforma.portapapeles_leer() or ""
    except Exception:
        copiado = ""
    m = _URL.search(copiado)
    return m.group(0) if m else None


_SIN_URL = ("Necesito el enlace de la página. Ábrela, copia la dirección y dime «avísame si esto baja de …». "
            "Para vuelos u hoteles usa la página de una búsqueda concreta (con fechas).")


@comando(
    "vigilar_precio", "Vigila el precio de un producto o servicio en una web y avisa cuando baja (de un umbral o en general).",
    parametros={"url": "Dirección de la página (si es 'esto', se usa el enlace copiado)",
                "umbral": {"type": "number", "description": "Opcional: avisar cuando baje de este precio en euros"},
                "texto": "Opcional: descripción corta (p. ej. 'auriculares Sony')"},
    patrones=[r"avisame (si|cuando) (el precio de )?(?P<url>.+?) (baja|baje|bajen|cueste menos|este por debajo)( de| a)? "
              r"(?P<umbral>\d+(?:[.,]\d+)?)( ?€| euros)?",
              r"(vigila|sigue|controla) el precio( de)? (?P<url>.+)",
              r"avisame (si|cuando) (baja|bajen) (de precio )?(?P<url>.+)"],
    categoria="web", ejemplos=["avísame si esto baja de 80 euros", "vigila el precio de amazon.es/dp/B0…"], prioridad=74,
)
def vigilar_precio(ctx, url: str = "", umbral: float | None = None, texto: str = ""):
    direccion = _url_de(ctx, url)
    if not direccion:
        return Resultado(_SIN_URL, ok=False)
    if not texto and url and not _URL.search(url) and url.strip().lower() not in {"esto", "este", "esta", "esta pagina", "este enlace", "el precio"}:
        texto = url.strip()
    try:
        v = vigilante(ctx).anadir(direccion, "precio", float(umbral) if umbral not in (None, "") else None, texto)
    except ValueError as error:
        return Resultado(f"{error} Prueba con la página del producto.", ok=False)
    except Exception as error:
        return Resultado(f"No he podido abrir la página: {error}", ok=False)
    condicion = f"cuando baje de {v.umbral:g} €" if v.umbral is not None else "si baja"
    return f"Vigilando: ahora cuesta {v.valor:g} €. Te aviso {condicion}."


@comando(
    "vigilar_pagina", "Avisa cuando cambie el contenido de una página web.",
    parametros={"url": "Dirección de la página (o 'esto' = enlace copiado)"},
    patrones=[r"avisame (si|cuando) (cambie|cambia|se actualice|actualicen|publiquen algo en) (?P<url>.+)",
              r"vigila (la pagina|la web|los cambios de) (?P<url>.+)"],
    categoria="web", ejemplos=["avísame cuando cambie esta página"], prioridad=73,
)
def vigilar_pagina(ctx, url: str = ""):
    direccion = _url_de(ctx, url)
    if not direccion:
        return Resultado(_SIN_URL, ok=False)
    try:
        vigilante(ctx).anadir(direccion, "cambio")
    except Exception as error:
        return Resultado(f"No he podido abrir la página: {error}", ok=False)
    return "Hecho, te aviso cuando cambie."


@comando(
    "ver_vigilancias", "Lista los precios y páginas que está vigilando.",
    patrones=[r"(que (precios|paginas|webs) (estas vigilando|vigilas)|que vigilas|mis vigilancias|que precios sigues)"],
    categoria="web", prioridad=74,
)
def ver_vigilancias(ctx):
    lista = vigilante(ctx).lista
    if not lista:
        return "No estoy vigilando nada."
    partes = []
    for v in lista:
        nombre = v.descripcion or re.sub(r"^https?://(www\.)?", "", v.url)[:40]
        if v.tipo == "precio":
            partes.append(f"{nombre}: {v.valor:g} €" + (f" (aviso por debajo de {v.umbral:g})" if v.umbral is not None else "")
                          if v.valor is not None else f"{nombre}: sin precio")
        else:
            partes.append(f"cambios en {nombre}")
    return "Vigilo: " + "; ".join(partes) + "."


@comando(
    "dejar_de_vigilar", "Deja de vigilar un precio o página (la última si no se dice cuál).",
    parametros={"texto": "Parte de la descripción o de la dirección"},
    patrones=[r"(deja de vigilar|no vigiles|olvida la vigilancia de|ya no me avises de)( el precio de| la pagina)?( (?P<texto>.+))?"],
    categoria="web", prioridad=74,
)
def dejar_de_vigilar(ctx, texto: str = ""):
    fuera = vigilante(ctx).quitar(texto)
    return f"Ya no vigilo {', '.join(v.descripcion or v.url for v in fuera)}." if fuera else "No vigilaba nada con ese nombre."


# ─────────────────────────────────────────────────────────────────
#  Herramientas de navegador (para la IA)
# ─────────────────────────────────────────────────────────────────

def _nav(ctx) -> Navegador:
    return Navegador.del_hilo(ctx.aj)


def _seguro(fn):
    import functools

    @functools.wraps(fn)
    def envoltura(ctx, *a, **kw):
        try:
            return fn(ctx, *a, **kw)
        except SinNavegador as error:
            return Resultado(str(error), ok=False)
        except (LookupError, PermissionError) as error:
            return Resultado(str(error), ok=False)
        except Exception as error:
            return Resultado(f"Error del navegador: {error}", ok=False)

    return envoltura


@comando(
    "navegador_abrir", "Abre una página en el navegador de Jarvis (sin ventana) y devuelve su texto y los elementos "
    "numerados con los que se puede interactuar. Úsalo para tareas web de varios pasos: consultar, rellenar formularios, "
    "descargar facturas... Si no es una URL, busca el texto.",
    parametros={"url": "Dirección o búsqueda"}, categoria="navegador",
)
@_seguro
def navegador_abrir(ctx, url: str):
    return _nav(ctx).abrir(url)


@comando(
    "navegador_clic", "Pulsa el elemento [número] de la página abierta en el navegador de Jarvis. Los botones de comprar, "
    "pagar, enviar o borrar piden confirmación al usuario.",
    parametros={"numero": {"type": "integer", "description": "Número del elemento"}}, categoria="navegador",
)
@_seguro
def navegador_clic(ctx, numero: int):
    nav = _nav(ctx)
    if nav.es_peligroso(numero):
        etiqueta = nav.describir(numero)
        return Resultado(f"Voy a pulsar «{etiqueta}» en {nav.titulo()}.", confirmar=lambda: nav.clic(numero),
                         datos={"sensible": True})
    return nav.clic(numero)


@comando(
    "navegador_escribir", "Escribe texto en el campo [número] de la página abierta (nunca contraseñas). Con enviar=true pulsa Intro.",
    parametros={"numero": {"type": "integer"}, "texto": "Lo que escribir",
                "enviar": {"type": "boolean", "description": "Pulsar Intro al terminar"}},
    categoria="navegador",
)
@_seguro
def navegador_escribir(ctx, numero: int, texto: str, enviar: bool = False):
    return _nav(ctx).escribir(numero, texto, enviar)


@comando(
    "navegador_leer", "Vuelve a leer la página abierta en el navegador de Jarvis (texto y elementos numerados).",
    categoria="navegador",
)
@_seguro
def navegador_leer(ctx):
    return _nav(ctx).leer()


@comando(
    "navegador_atras", "Vuelve a la página anterior en el navegador de Jarvis.", categoria="navegador",
)
@_seguro
def navegador_atras(ctx):
    return _nav(ctx).atras()
