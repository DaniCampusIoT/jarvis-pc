"""
Capa de sistema operativo.

Todo lo que depende de Windows / Linux / macOS está aquí detrás de una
interfaz común (``Plataforma``). Los comandos solo llaman a
``obtener_plataforma()`` y no saben en qué sistema corren.
"""

from __future__ import annotations

import functools
import platform

from .base import Plataforma


@functools.lru_cache(maxsize=1)
def obtener_plataforma() -> Plataforma:
    sistema = platform.system()
    if sistema == "Windows":
        from .windows import PlataformaWindows

        return PlataformaWindows()
    if sistema == "Darwin":
        from .macos import PlataformaMac

        return PlataformaMac()
    from .linux import PlataformaLinux

    return PlataformaLinux()


__all__ = ["Plataforma", "obtener_plataforma"]
