"""
Modo ausente: si bloqueas el PC o no lo tocas en ``ausente.minutos`` (10), Jarvis
deja de hablar y los avisos solo van al móvil (Telegram). Al volver te resume
lo que ha pasado. También a mano: «me voy» / «ya estoy aquí». Sin IA.
"""

from __future__ import annotations

import logging
import threading
import time


class ModoAusente:
    def __init__(self, asistente, intervalo: float = 20):
        self.asistente = asistente
        self.intervalo = intervalo
        self.desde = 0.0
        self.forzado = False
        self.pendientes: list[str] = []
        asistente.ausente = False
        asistente.al_notificar.append(self._apuntar)

    def iniciar(self) -> None:
        threading.Thread(target=self._bucle, name="ausente", daemon=True).start()

    def _apuntar(self, titulo: str, texto: str) -> None:
        if self.asistente.ausente:
            self.pendientes.append(texto)

    def comprobar(self) -> None:
        p = self.asistente.plataforma
        minutos = float(self.asistente.aj.get("ausente.minutos", 10))
        inactivo = p.segundos_inactivo()
        bloqueado = p.pantalla_bloqueada()
        if not self.asistente.ausente:
            if bloqueado or (inactivo is not None and inactivo >= minutos * 60):
                self.entrar()
        elif not bloqueado and inactivo is not None and inactivo < self.intervalo + 5 and \
                (not self.forzado or time.time() - self.desde > 60):
            self.volver()

    def entrar(self, forzado: bool = False) -> None:
        if self.asistente.ausente:
            return
        self.asistente.ausente, self.forzado, self.desde, self.pendientes = True, forzado, time.time(), []
        logging.info("Modo ausente: avisos solo al móvil.")

    def volver(self) -> str:
        if not self.asistente.ausente:
            return ""
        self.asistente.ausente = False
        minutos = round((time.time() - self.desde) / 60)
        pendientes, self.pendientes = self.pendientes, []
        logging.info("De vuelta tras %d min (%d avisos).", minutos, len(pendientes))
        if not pendientes:
            return ""
        texto = (f"Bienvenido. Mientras no estabas ({minutos} min) "
                 + ("ha habido un aviso: " if len(pendientes) == 1 else f"ha habido {len(pendientes)} avisos: ")
                 + " · ".join(pendientes[-5:]))
        self.asistente.decir(texto)
        return texto

    def _bucle(self) -> None:
        while not self.asistente.salir.wait(self.intervalo):
            try:
                self.comprobar()
            except Exception:
                logging.debug("Modo ausente", exc_info=True)
