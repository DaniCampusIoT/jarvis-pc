"""Búsquedas web, YouTube, Wikipedia, tiempo atmosférico y noticias."""

from __future__ import annotations

import json
import logging
import urllib.parse
import urllib.request

from ..core.comandos import comando

_UA = {"User-Agent": "JarvisPC/2.0 (asistente de escritorio)"}


def _get_json(url: str, timeout: float = 8) -> dict:
    req = urllib.request.Request(url, headers=_UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


@comando(
    "buscar_web", "Abre una búsqueda de Google en el navegador.",
    parametros={"consulta": "Texto a buscar"},
    patrones=[r"(busca en google|buscar en google|googlea|busca|buscar) (?P<consulta>.+)"],
    categoria="web", ejemplos=["busca recetas de paella"], prioridad=35,
)
def buscar_web(ctx, consulta: str = ""):
    if not consulta:
        ctx.plataforma.abrir_url("https://www.google.com")
        return "Abriendo Google."
    ctx.plataforma.abrir_url("https://www.google.com/search?q=" + urllib.parse.quote_plus(consulta))
    return f"Buscando {consulta}."


@comando(
    "youtube", "Busca vídeos en YouTube en el navegador.",
    parametros={"consulta": "Texto a buscar en YouTube"},
    patrones=[r"(busca en youtube|pon en youtube|busca youtube|youtube|ver en youtube) (?P<consulta>.+)", r"(abre )?(el )?youtube"],
    categoria="web", ejemplos=["pon en YouTube lofi"], prioridad=55,
)
def youtube(ctx, consulta: str = ""):
    if not consulta:
        ctx.plataforma.abrir_url("https://www.youtube.com")
        return "Abriendo YouTube."
    ctx.plataforma.abrir_url("https://www.youtube.com/results?search_query=" + urllib.parse.quote_plus(consulta))
    return f"Buscando {consulta} en YouTube."


@comando(
    "abrir_web", "Abre una página web por su dirección.",
    parametros={"url": "Dirección web, p. ej. github.com"},
    patrones=[r"(abre|ve a|entra en) (la (web|pagina) )?(?P<url>[a-z0-9-]+\.(com|es|org|net|io|dev|ai)(/\S*)?)"],
    categoria="web", ejemplos=["abre github.com"], prioridad=58,
)
def abrir_web(ctx, url: str):
    if not url.startswith(("http://", "https://")):
        url = "https://" + url
    ctx.plataforma.abrir_url(url)
    return f"Abriendo {url.split('//', 1)[1]}."


@comando(
    "wikipedia", "Resume un tema de Wikipedia en español (offline no disponible).",
    parametros={"tema": "Tema a consultar"},
    patrones=[r"(que es|quien es|quien fue|que son|dime algo sobre|wikipedia) (un |una |el |la |los |las )?(?P<tema>.+)"],
    categoria="web", ejemplos=["quién fue Cervantes"], prioridad=36,
)
def wikipedia(ctx, tema: str):
    base = f"https://{ctx.aj.get('idioma', 'es')}.wikipedia.org"
    try:
        busqueda = _get_json(
            f"{base}/w/api.php?action=opensearch&limit=1&format=json&search=" + urllib.parse.quote(tema)
        )
        if not busqueda[1]:
            return f"No encuentro nada sobre {tema} en Wikipedia."
        titulo = busqueda[1][0]
        resumen = _get_json(f"{base}/api/rest_v1/page/summary/" + urllib.parse.quote(titulo.replace(" ", "_")))
        extracto = resumen.get("extract", "")
        frases = extracto.split(". ")
        return ". ".join(frases[:2]).rstrip(".") + "." if extracto else f"No hay resumen de {titulo}."
    except Exception as error:
        logging.warning("Wikipedia: %s", error)
        return "No he podido consultar Wikipedia ahora mismo."


@comando(
    "clima", "Da el tiempo atmosférico actual y la previsión de hoy para una ciudad.",
    parametros={"ciudad": "Ciudad (opcional; por defecto la configurada o la detectada por IP)"},
    patrones=[r"(que tiempo hace|como esta el tiempo|el tiempo|tiempo|clima|va a llover|hace frio|hace calor)( hoy)?( en (?P<ciudad>.+))?"],
    categoria="web", ejemplos=["qué tiempo hace en Madrid"], prioridad=45,
)
def clima(ctx, ciudad: str = ""):
    ciudad = ciudad or ctx.aj.get("clima.ciudad", "")
    try:
        datos = _get_json(f"https://wttr.in/{urllib.parse.quote(ciudad)}?format=j1&lang=es")
        actual = datos["current_condition"][0]
        hoy = datos["weather"][0]
        lugar = ciudad or datos.get("nearest_area", [{}])[0].get("areaName", [{}])[0].get("value", "tu zona")
        desc = (actual.get("lang_es") or actual.get("weatherDesc"))[0]["value"].lower()
        lluvia = max(int(h.get("chanceofrain", 0)) for h in hoy.get("hourly", [{"chanceofrain": 0}]))
        return (
            f"En {lugar}: {desc}, {actual['temp_C']} grados, sensación de {actual['FeelsLikeC']}. "
            f"Hoy entre {hoy['mintempC']} y {hoy['maxtempC']} grados, con {lluvia} por ciento de probabilidad de lluvia."
        )
    except Exception as error:
        logging.warning("Clima: %s", error)
        return "No he podido consultar el tiempo."


@comando(
    "noticias", "Lee los titulares principales de noticias.",
    patrones=[r"(noticias|que noticias hay|titulares|lee las noticias|novedades)( de hoy)?"],
    categoria="web", ejemplos=["noticias de hoy"],
)
def noticias(ctx, cuantas: int = 5):
    import xml.etree.ElementTree as ET

    url = "https://news.google.com/rss?hl=es&gl=ES&ceid=ES:es"
    try:
        req = urllib.request.Request(url, headers=_UA)
        with urllib.request.urlopen(req, timeout=8) as r:
            raiz = ET.fromstring(r.read())
        titulares = [i.findtext("title", "").rsplit(" - ", 1)[0] for i in raiz.iter("item")][:cuantas]
        return "Titulares: " + ". ".join(titulares) + "." if titulares else "No hay titulares."
    except Exception as error:
        logging.warning("Noticias: %s", error)
        return "No he podido obtener las noticias."
