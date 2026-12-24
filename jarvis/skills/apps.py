"""
Abrir aplicaciones, carpetas y archivos.

Primero mira ``apps.json`` (alias del usuario: "editor" → VS Code) y
después las aplicaciones instaladas que descubre automáticamente en el
sistema (menú Inicio en Windows, lanzadores .desktop en Linux).
"""

from __future__ import annotations

import difflib
import json
import logging
import shutil
import time
from pathlib import Path

from ..core.comandos import comando, normalizar

_cache: dict[str, object] = {"apps": None, "ts": 0.0}


def _apps_usuario(ctx) -> dict[str, str]:
    ruta = ctx.aj.ruta("apps")
    if not ruta.exists():
        return {}
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8-sig"))
        return {normalizar(k): v for k, v in datos.items() if not k.startswith("_")}
    except (json.JSONDecodeError, AttributeError) as error:
        logging.error("apps.json no es válido: %s", error)
        return {}


def catalogo(ctx) -> dict[str, str]:
    if _cache["apps"] is None or time.monotonic() - float(_cache["ts"]) > 600:
        try:
            descubiertas = {normalizar(k): v for k, v in ctx.plataforma.descubrir_apps().items()}
        except Exception:
            logging.exception("Error descubriendo aplicaciones")
            descubiertas = {}
        _cache["apps"], _cache["ts"] = descubiertas, time.monotonic()
    return {**_cache["apps"], **_apps_usuario(ctx)}  # type: ignore[dict-item]


def resolver_app(ctx, nombre: str) -> tuple[str, str] | None:
    nombre = normalizar(nombre)
    apps = catalogo(ctx)
    if nombre in apps:
        return nombre, apps[nombre]
    # Coincidencia parcial ("code" → "visual studio code")
    parciales = [k for k in apps if nombre in k.split() or k.startswith(nombre)]
    if parciales:
        mejor = min(parciales, key=len)
        return mejor, apps[mejor]
    cercanos = difflib.get_close_matches(nombre, list(apps), n=1, cutoff=0.75)
    if cercanos:
        return cercanos[0], apps[cercanos[0]]
    binario = shutil.which(nombre.replace(" ", "-")) or shutil.which(nombre.replace(" ", ""))
    if binario:
        return nombre, binario
    return None


_CARPETAS = r"descargas|documentos|escritorio|imagenes|musica|videos|inicio|casa"


@comando(
    "abrir_carpeta", "Abre una carpeta conocida del usuario en el explorador de archivos.",
    parametros={"carpeta": {"type": "string", "enum": ["descargas", "documentos", "escritorio", "imagenes", "musica", "videos", "inicio"]}},
    patrones=[rf"(abre|abrir|ve a|muestrame) (la carpeta (de )?|mis |el |la )?(?P<carpeta>{_CARPETAS})"],
    categoria="archivos", ejemplos=["abre descargas"], prioridad=60,
)
def abrir_carpeta(ctx, carpeta: str):
    carpeta = "inicio" if carpeta == "casa" else carpeta
    ruta = ctx.plataforma.carpeta(carpeta)
    if ruta is None or not ruta.exists():
        return f"No encuentro la carpeta {carpeta}."
    ctx.plataforma.abrir(ruta)
    return f"Abriendo {carpeta}."


@comando(
    "abrir_app", "Abre una aplicación instalada por su nombre (p. ej. 'spotify', 'calculadora', 'vs code').",
    parametros={"nombre": "Nombre de la aplicación"},
    patrones=[r"(abre|abrir|inicia|iniciar|lanza|arranca|ejecuta) (el |la |un |una )?(programa |aplicacion |app )?(?P<nombre>.+)"],
    categoria="apps", ejemplos=["abre la calculadora", "abre spotify"], prioridad=30,
)
def abrir_app(ctx, nombre: str):
    encontrado = resolver_app(ctx, nombre)
    if encontrado is None:
        return f"No encuentro ninguna aplicación llamada {nombre}. Puedes añadirla en apps.json."
    etiqueta, destino = encontrado
    if not destino.startswith(("http://", "https://")) and "/" in destino.replace("\\", "/") and not Path(destino).exists():
        return f"La ruta de {etiqueta} no existe: revisa apps.json."
    if destino.startswith(("http://", "https://")):
        ctx.plataforma.abrir_url(destino)
    else:
        ctx.plataforma.lanzar_app(destino)
    return f"Abriendo {etiqueta}."


@comando(
    "listar_apps", "Devuelve los nombres de aplicaciones que Jarvis puede abrir que contienen un texto.",
    parametros={"filtro": "Texto a buscar en el nombre (opcional)"},
    categoria="apps",
)
def listar_apps(ctx, filtro: str = ""):
    nombres = sorted(k for k in catalogo(ctx) if normalizar(filtro) in k)
    if not nombres:
        return "No hay aplicaciones que coincidan."
    return f"{len(nombres)} aplicaciones: " + ", ".join(nombres[:40])


@comando(
    "abrir_ruta", "Abre un archivo o carpeta por su ruta con la aplicación por defecto.",
    parametros={"ruta": "Ruta absoluta del archivo o carpeta"},
    categoria="archivos",
)
def abrir_ruta(ctx, ruta: str):
    p = Path(ruta).expanduser()
    if not p.exists():
        return f"No existe {p}."
    ctx.plataforma.abrir(p)
    return f"Abriendo {p.name}."
