"""Órdenes de mantenimiento del PC (ver jarvis/core/mantenimiento.py)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import threading

from ..core.comandos import Resultado, comando
from ..core.mantenimiento import Mantenimiento, candidatos_limpieza, limpiar, tamano


def servicio(ctx) -> Mantenimiento:
    if "mantenimiento" not in ctx.servicios:
        ctx.servicios["mantenimiento"] = Mantenimiento(ctx)
    return ctx.servicios["mantenimiento"]


@comando(
    "copia_seguridad", "Hace ahora una copia de seguridad incremental de las carpetas configuradas (en segundo plano).",
    patrones=[r"(haz|hazme|lanza|empieza|inicia)( una| la)? copia( de seguridad)?( ahora| ya)?",
              r"(copia de seguridad|backup)( ahora| ya)?"],
    categoria="sistema", ejemplos=["haz una copia de seguridad"], prioridad=72,
)
def copia_seguridad(ctx):
    m = servicio(ctx)
    error = m.comprobar_destino()
    if error:
        return Resultado(error, ok=False)
    if not m.lanzar_copia():
        return "Ya estoy haciendo una copia. Te aviso cuando acabe."
    carpetas = ", ".join(n for n, _ in m.carpetas_copia())
    return f"Empiezo la copia de {carpetas}. Te aviso cuando acabe."


@comando(
    "estado_copias", "Dice cuándo fue la última copia de seguridad y cómo fue.",
    patrones=[r"(cuando fue|cuando hice|como fue|como va) (la )?(ultima )?copia( de seguridad)?",
              r"(estado de las copias|ultima copia( de seguridad)?)"],
    categoria="sistema", ejemplos=["¿cuándo fue la última copia?"], prioridad=73,
)
def estado_copias(ctx):
    m = servicio(ctx)
    if m.copia_en_curso:
        return "Hay una copia en marcha ahora mismo."
    texto = m.texto_copia(m.estado.get("ultima_copia"))
    hora = ctx.aj.get("copias.hora")
    if hora and ctx.aj.get("copias.destino"):
        texto += f" Las copias automáticas son a las {hora}."
    return texto


@comando(
    "limpiar_pc", "Dice cuánto espacio se puede liberar (temporales, miniaturas, cachés, papelera) y lo limpia si el usuario confirma.",
    patrones=[r"(limpia|limpiame|optimiza)( el| mi)? (pc|ordenador|equipo|disco)",
              r"(libera|liberame|haz) (algo de )?espacio( en el disco)?",
              r"(vacia|limpia) (la )?papelera"],
    categoria="sistema", ejemplos=["limpia el PC", "libera espacio"], prioridad=72,
)
def limpiar_pc(ctx):
    candidatos = candidatos_limpieza(int(ctx.aj.get("mantenimiento.dias_temporales", 7)))
    total = sum(c["bytes"] for c in candidatos)
    if not candidatos or (total < 1024 * 1024 and not any(c.get("papelera_windows") for c in candidatos)):
        return "No hay nada que merezca la pena limpiar."
    detalle = "; ".join(f"{c['nombre']}: {tamano(c['bytes'])}" if c["bytes"] else c["nombre"] for c in candidatos)

    def hacer():
        liberado = limpiar(candidatos)
        return f"Listo, he liberado {tamano(liberado)}."

    return Resultado(f"Puedo liberar unos {tamano(total)} ({detalle}). Lo de la papelera no se podrá recuperar.",
                     confirmar=hacer)


@comando(
    "actualizaciones", "Comprueba si hay actualizaciones pendientes del sistema y las apps.",
    patrones=[r"(hay|tengo|busca|comprueba)( alguna)? actualizacion(es)?( pendientes)?",
              r"(esta|estoy) (el pc |el ordenador |todo )?actualizado"],
    categoria="sistema", ejemplos=["¿hay actualizaciones?"], prioridad=72,
)
def ver_actualizaciones(ctx):
    pendientes = servicio(ctx).comprobar_actualizaciones()
    if not pendientes:
        return "No sé comprobar las actualizaciones en este sistema."
    n = sum(len(v) for v in pendientes.values())
    if not n:
        return "Está todo actualizado."
    detalle = "; ".join(f"{k}: {len(v)} ({', '.join(v[:4])}{'…' if len(v) > 4 else ''})" for k, v in pendientes.items() if v)
    pista = " Di «actualiza todo» y lo hago." if sys.platform == "win32" or pendientes.get("flatpak") else ""
    if pendientes.get("apt"):
        pista += " Las de apt necesitan tu contraseña: sudo apt upgrade."
    return f"Hay {n} actualizaciones: {detalle}.{pista}"


@comando(
    "actualizar_todo", "Instala las actualizaciones que no necesitan contraseña de administrador (winget en Windows, Flatpak en Linux).",
    patrones=[r"(actualiza|instala las actualizaciones de) (todo|todas las apps|las apps|el pc|el ordenador)"],
    categoria="sistema", peligroso=True, ejemplos=["actualiza todo"], prioridad=72,
)
def actualizar_todo(ctx):
    if sys.platform == "win32" and shutil.which("winget"):
        cmd = ["winget", "upgrade", "--all", "--silent", "--accept-package-agreements", "--accept-source-agreements"]
    elif shutil.which("flatpak"):
        cmd = ["flatpak", "update", "-y", "--noninteractive"]
    else:
        return Resultado("Aquí las actualizaciones necesitan tu contraseña: sudo apt update && sudo apt upgrade.", ok=False)

    def tarea():
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=3 * 3600)
        ctx.notificar("Actualizaciones instaladas." if r.returncode == 0 else
                      "Alguna actualización ha fallado; mira el detalle en el gestor de software.", titulo="Actualizaciones")

    threading.Thread(target=tarea, name="actualizar", daemon=True).start()
    return "Instalando actualizaciones en segundo plano. Te aviso al terminar."


@comando(
    "informe_mantenimiento", "Informe del estado del PC: espacio en disco, última copia, actualizaciones y lo que se puede limpiar.",
    patrones=[r"(informe|revision|chequeo|estado) (de mantenimiento|del mantenimiento|semanal)( del pc| del ordenador)?",
              r"(revisa|chequea) (el pc|el ordenador|el equipo)",
              r"(mantenimiento|revision) del (pc|ordenador|equipo)"],
    categoria="sistema", ejemplos=["revisa el PC"], prioridad=72,
)
def informe_mantenimiento(ctx):
    return servicio(ctx).informe()
