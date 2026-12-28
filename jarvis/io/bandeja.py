"""
Icono en la bandeja del sistema (pystray + Pillow).

El color indica el estado:  azul = en espera · verde = escuchando ·
naranja = pensando · violeta = hablando · gris = silencio / reunión.
El menú permite hablar, escribir, silenciar, cambiar de modo, abrir el
panel y salir.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Callable

_COLORES = {
    "espera": (37, 99, 235),
    "escuchando": (22, 163, 74),
    "pensando": (234, 136, 12),
    "hablando": (139, 92, 246),
    "silencio": (120, 128, 140),
}


def estado_visual(asistente) -> str:
    """Qué está haciendo Jarvis ahora: espera, escuchando, pensando, hablando o silencio."""
    voz = asistente.servicios.get("voz")
    tts = asistente.servicios.get("tts")
    if voz is not None and voz.escuchando.is_set():
        return "escuchando"
    if tts is not None and getattr(tts, "hablando", None) is not None and tts.hablando.is_set():
        return "hablando"
    if asistente.ocupado.is_set():
        return "pensando"
    if (tts is not None and getattr(tts, "silenciada", False)) or asistente.situacion in {"reunion", "no_molestar"}:
        return "silencio"
    return "espera"


def _icono(color: tuple[int, int, int]):
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((4, 4, 60, 60), fill=color + (255,))
    d.ellipse((20, 20, 44, 44), outline=(255, 255, 255, 255), width=5)
    return img


class Bandeja:
    def __init__(self, asistente, acciones: dict[str, Callable[[], None]]):
        self.asistente = asistente
        self.acciones = acciones
        self._icono = None
        self._estado = ""
        self._parar = threading.Event()

    def _estado_actual(self) -> str:
        return estado_visual(self.asistente)

    def iniciar(self) -> bool:
        try:
            import pystray
        except Exception as error:  # ImportError o sin entorno gráfico
            logging.info("Bandeja no disponible: %s", error)
            return False

        a = self.asistente

        def modo(nombre):
            return pystray.MenuItem(
                nombre.replace("_", " ").capitalize(),
                lambda: a.procesar(f"modo {nombre.replace('_', ' ')}", "bandeja"),
                checked=lambda _: a.situacion == nombre,
                radio=True,
            )

        menu = pystray.Menu(
            pystray.MenuItem("Hablar", lambda: self.acciones["escuchar"](), default=True),
            pystray.MenuItem("Escribir una orden", lambda: self.acciones["escribir"]()),
            pystray.MenuItem("Dictar en la ventana activa", lambda: a.procesar("dicta", "bandeja")),
            pystray.MenuItem("Silenciar voz", lambda: self.acciones["silenciar"](),
                             checked=lambda _: bool(a.servicios.get("tts") and a.servicios["tts"].silenciada)),
            pystray.MenuItem("Modo", pystray.Menu(*(modo(n) for n in ("normal", "no_molestar", "reunion", "juego")))),
            pystray.MenuItem("Abrir panel", lambda: a.procesar("abre el panel", "bandeja")),
            pystray.MenuItem("Buscar actualizaciones de Jarvis", lambda: a.procesar("actualízate", "bandeja")),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Salir", lambda: a.salir.set()),
        )
        try:
            self._icono = pystray.Icon("jarvis", _icono(_COLORES["espera"]), "Jarvis", menu)
            self._icono.run_detached()
        except Exception as error:
            logging.info("Bandeja no disponible: %s", error)
            return False
        threading.Thread(target=self._actualizar, name="bandeja", daemon=True).start()
        return True

    def _actualizar(self) -> None:
        while not self._parar.wait(0.3):
            estado = self._estado_actual()
            if estado != self._estado and self._icono is not None:
                self._estado = estado
                try:
                    self._icono.icon = _icono(_COLORES[estado])
                    self._icono.title = f"Jarvis · {estado} · {self.asistente.perfil}"
                except Exception:
                    logging.debug("No se pudo actualizar la bandeja", exc_info=True)

    def detener(self) -> None:
        self._parar.set()
        if self._icono is not None:
            # stop() puede tardar segundos en algunos escritorios: no bloquea la salida.
            threading.Thread(target=self._parar_icono, daemon=True).start()
            time.sleep(0.1)

    def _parar_icono(self) -> None:
        try:
            self._icono.stop()
        except Exception:
            pass
