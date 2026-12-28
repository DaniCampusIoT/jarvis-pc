"""
Historial del portapapeles: recuerda lo último que has copiado para poder
pegarlo después («pega lo que copié antes») o transformarlo con la IA
(«traduce lo que he copiado»).

Solo se guarda en memoria (nunca en disco): lo copiado puede incluir
contraseñas. Desactívalo con ``portapapeles.historial: false``.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import deque


class HistorialPortapapeles:
    def __init__(self, plataforma, maximo: int = 30, intervalo: float = 1.5):
        self.plataforma = plataforma
        self.elementos: deque[dict] = deque(maxlen=maximo)
        self.intervalo = intervalo
        self._parar = threading.Event()
        self._ultimo = None

    def iniciar(self) -> None:
        threading.Thread(target=self._bucle, name="portapapeles", daemon=True).start()

    def detener(self) -> None:
        self._parar.set()

    def _bucle(self) -> None:
        fallos = 0
        while not self._parar.wait(self.intervalo):
            try:
                self.anotar(self.plataforma.portapapeles_leer() or "")
                fallos = 0
            except Exception as error:
                fallos += 1
                if fallos == 3:
                    logging.info("Historial del portapapeles en pausa: %s", error)
                if fallos >= 3:
                    self._parar.wait(30)  # sin xclip / wl-clipboard: se reintenta de vez en cuando

    def anotar(self, texto: str) -> None:
        if texto == self._ultimo:
            return
        self._ultimo = texto
        if not texto.strip():
            return
        texto = texto[:20000]
        for e in list(self.elementos):  # copiado otra vez: pasa al principio
            if e["texto"] == texto:
                self.elementos.remove(e)
        self.elementos.appendleft({"texto": texto, "ts": time.time()})

    def lista(self) -> list[str]:
        return [e["texto"] for e in self.elementos]

    def pegar(self, indice: int) -> str | None:
        """Pone en el portapapeles el elemento ``indice`` (0 = lo último) y lo pega en la ventana activa."""
        lista = self.lista()
        if not 0 <= indice < len(lista):
            return None
        texto = lista[indice]
        self._ultimo = texto  # no lo vuelvas a apuntar como nuevo
        self.plataforma.portapapeles_escribir(texto)
        time.sleep(0.35)
        self.plataforma.pulsar_teclas(["ctrl", "v"])
        return texto
