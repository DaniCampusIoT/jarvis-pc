"""Notas, tareas, portapapeles, dictado y búsqueda de archivos."""

from __future__ import annotations

import os
import re
import time
from datetime import datetime
from pathlib import Path

from ..core.comandos import Resultado, comando, normalizar


# ── notas ─────────────────────────────────────────────────────────
@comando(
    "nota", "Guarda una nota rápida.",
    parametros={"texto": "Contenido de la nota"},
    patrones=[r"(apunta|anota|toma nota( de)?|nota|guarda una nota)( que)? (?P<texto>.+)"],
    categoria="productividad", ejemplos=["apunta comprar pilas"], prioridad=75,
)
def nota(ctx, texto: str):
    ctx.memoria.nueva_nota(texto)
    ctx.indexar("nota", texto)
    return "Apuntado."


@comando(
    "leer_notas", "Lee las últimas notas guardadas.",
    patrones=[r"(lee|dime|muestrame)( mis| las)? (ultimas )?notas"],
    categoria="productividad", prioridad=75,
)
def leer_notas(ctx, cuantas: int = 5):
    filas = ctx.memoria.notas(cuantas)
    return "Tus notas: " + "; ".join(f["texto"] for f in filas) + "." if filas else "No tienes notas."


# ── tareas ────────────────────────────────────────────────────────
@comando(
    "tarea", "Añade una tarea a la lista de pendientes.",
    parametros={"texto": "La tarea"},
    patrones=[r"(anade|añade|agrega|pon|apunta)( una)? tarea:? (?P<texto>.+)", r"tengo que (?P<texto>.+)"],
    categoria="productividad", ejemplos=["añade tarea enviar el informe"], prioridad=76,
)
def tarea(ctx, texto: str):
    ctx.memoria.nueva_tarea(texto)
    ctx.indexar("tarea", texto)
    return f"Tarea añadida: {texto}."


@comando(
    "ver_tareas", "Lista las tareas pendientes.",
    patrones=[r"(que tareas tengo|mis tareas|lista de tareas|tareas pendientes|que me queda por hacer)"],
    categoria="productividad", ejemplos=["qué tareas tengo"], prioridad=76,
)
def ver_tareas(ctx):
    filas = ctx.memoria.tareas_pendientes()
    if not filas:
        return "No tienes tareas pendientes."
    return f"Tienes {len(filas)}: " + "; ".join(f["texto"] for f in filas[:10]) + "."


@comando(
    "completar_tarea", "Marca como hecha la tarea que contenga el texto indicado.",
    parametros={"texto": "Parte del texto de la tarea"},
    patrones=[r"(he terminado|ya he hecho|completa|marca como hecha|tacha)( la tarea)? (?P<texto>.+)"],
    categoria="productividad", prioridad=76,
)
def completar_tarea(ctx, texto: str):
    hecha = ctx.memoria.completar_tarea(texto)
    return f"¡Bien! Tachada: {hecha}." if hecha else f"No encuentro ninguna tarea con '{texto}'."


# ── portapapeles y escritura ──────────────────────────────────────
@comando(
    "leer_portapapeles", "Devuelve el texto que hay en el portapapeles.",
    patrones=[r"(lee|que hay en)( el)? portapapeles"],
    categoria="productividad",
)
def leer_portapapeles(ctx):
    texto = ctx.plataforma.portapapeles_leer().strip()
    return f"En el portapapeles hay: {texto[:500]}" if texto else "El portapapeles está vacío."


@comando(
    "copiar", "Copia un texto al portapapeles.",
    parametros={"texto": "Texto a copiar"},
    patrones=[r"copia( al portapapeles)? (?P<texto>.+)"],
    categoria="productividad",
)
def copiar(ctx, texto: str):
    ctx.plataforma.portapapeles_escribir(texto)
    return "Copiado al portapapeles."


@comando(
    "dictar", "Escribe un texto con el teclado en la ventana activa, como si lo tecleara el usuario.",
    parametros={"texto": "Texto a escribir"},
    patrones=[r"(escribe|dicta|teclea) (?!(un |una |el |la |le |les )?(correo|email|e-mail|mail|mensaje|whatsapp|tuit|tweet|"
              r"issue|evento|nota|recordatorio|respuesta|carta)\b)(?!(a|al|a la) \w+ (diciendo|que)\b)(?P<texto>.+)"],
    categoria="productividad", ejemplos=["escribe hola, ¿qué tal?"], prioridad=40,
)
def dictar(ctx, texto: str):
    time.sleep(0.4)  # da tiempo a soltar el atajo / volver a la ventana
    ctx.plataforma.escribir_texto(texto)
    return Resultado("Escrito.")


@comando(
    "modo_dictado", "Empieza o termina el modo dictado: lo que el usuario diga se escribe en la ventana activa hasta «fin del dictado».",
    parametros={"accion": {"type": "string", "enum": ["empieza", "termina"]}},
    patrones=[r"(?P<accion>dicta|dictado|modo dictado|activa (el )?(modo )?dictado|empieza a dictar|quiero dictar|vamos a dictar|voy a dictar)",
              r"(?P<accion>fin del dictado|termina (el )?dictado|para (el )?dictado|deja de dictar|desactiva (el )?(modo )?dictado)"],
    categoria="productividad", ejemplos=["dicta", "fin del dictado"], prioridad=45, para_ia=False,
)
def modo_dictado(ctx, accion: str = "empieza"):
    from ..core.dictado import Dictado

    dictado = ctx.servicios.setdefault("dictado", Dictado(ctx))
    if re.match(r"fin|termina|para|deja|desactiva", accion):
        return dictado.terminar() if dictado.activo else "No estaba dictando."
    if dictado.activo:
        return "Ya estoy dictando. Di «fin del dictado» para terminar."
    error = dictado.iniciar()
    if error:
        return Resultado(error, ok=False)
    return "Dictando. Pon el cursor donde quieras escribir y habla; di «fin del dictado» para terminar."


# ── archivos ──────────────────────────────────────────────────────
_EXCLUIR = {".git", "node_modules", "__pycache__", ".cache", "AppData", ".venv", "venv", "$Recycle.Bin", ".local"}


def buscar_archivos(nombre: str, raiz: Path, limite: int = 10, segundos: float = 4.0) -> list[Path]:
    objetivo = normalizar(nombre)
    hallados: list[Path] = []
    fin = time.monotonic() + segundos
    for carpeta, subcarpetas, archivos in os.walk(raiz):
        subcarpetas[:] = [d for d in subcarpetas if d not in _EXCLUIR and not d.startswith(".")]
        for a in archivos:
            if objetivo in normalizar(a):
                hallados.append(Path(carpeta) / a)
                if len(hallados) >= limite:
                    return hallados
        if time.monotonic() > fin:
            break
    return hallados


@comando(
    "buscar_archivo", "Busca archivos por nombre en la carpeta personal y abre el más reciente si se pide.",
    parametros={"nombre": "Parte del nombre del archivo", "abrir": {"type": "boolean", "description": "Abrir el resultado más reciente"}},
    patrones=[r"(busca|encuentra|donde esta)( el)? (archivo|fichero|documento) (?P<nombre>.+)",
              r"(?P<abrir>abre) el (archivo|fichero|documento) (?P<nombre>.+)"],
    categoria="archivos", ejemplos=["busca el archivo presupuesto"], prioridad=62,
)
def buscar_archivo(ctx, nombre: str, abrir: bool = False):
    hallados = buscar_archivos(nombre, Path.home())
    if not hallados:
        return f"No encuentro archivos con '{nombre}'."
    hallados.sort(key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True)
    if abrir:
        ctx.plataforma.abrir(hallados[0])
        return f"Abriendo {hallados[0].name}."
    lista = "; ".join(f"{p.name} en {p.parent.name}" for p in hallados[:5])
    return f"He encontrado {len(hallados)}: {lista}."


_TIPOS = {
    "Imagenes": {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".svg"},
    "Documentos": {".pdf", ".doc", ".docx", ".odt", ".txt", ".md", ".xls", ".xlsx", ".ods", ".ppt", ".pptx", ".csv"},
    "Comprimidos": {".zip", ".rar", ".7z", ".tar", ".gz", ".xz"},
    "Instaladores": {".exe", ".msi", ".deb", ".rpm", ".appimage", ".dmg"},
    "Audio": {".mp3", ".wav", ".flac", ".ogg", ".m4a"},
    "Video": {".mp4", ".mkv", ".avi", ".mov", ".webm"},
    "Codigo": {".py", ".js", ".ts", ".json", ".html", ".css", ".java", ".c", ".cpp", ".sh", ".ipynb"},
}


@comando(
    "ordenar_descargas", "Ordena la carpeta de Descargas en subcarpetas por tipo de archivo.",
    patrones=[r"(ordena|organiza|limpia)( la carpeta de| mis)? descargas"],
    categoria="archivos", peligroso=True, ejemplos=["ordena las descargas"],
)
def ordenar_descargas(ctx):
    carpeta = ctx.plataforma.carpeta("descargas")
    if carpeta is None or not carpeta.exists():
        return "No encuentro la carpeta de descargas."
    movidos = 0
    for archivo in carpeta.iterdir():
        if not archivo.is_file():
            continue
        destino_nombre = next((n for n, ext in _TIPOS.items() if archivo.suffix.lower() in ext), None)
        if destino_nombre is None:
            continue
        destino = carpeta / destino_nombre
        destino.mkdir(exist_ok=True)
        final = destino / archivo.name
        if final.exists():
            final = destino / f"{archivo.stem}_{datetime.now():%H%M%S}{archivo.suffix}"
        archivo.rename(final)
        movidos += 1
    return f"He ordenado {movidos} archivos en Descargas."
