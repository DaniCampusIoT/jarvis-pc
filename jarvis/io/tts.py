"""
Síntesis de voz en un hilo propio.

pyttsx3 debe usarse siempre desde el mismo hilo, así que todas las
frases pasan por una cola. Mientras habla, ``hablando`` está activo
para que el micrófono ignore la propia voz de Jarvis.
"""

from __future__ import annotations

import logging
import queue
import threading


class Voz:
    def __init__(self, ajustes, activada: bool = True):
        self.ajustes = ajustes
        self.activada = activada
        self.silenciada = False
        self.hablando = threading.Event()
        self._cola: queue.Queue[str | None] = queue.Queue()
        self._motor = None
        self._hilo = threading.Thread(target=self._bucle, name="tts", daemon=True)
        self._hilo.start()

    def _iniciar_motor(self):
        if not self.activada:
            return None
        try:
            import pyttsx3

            motor = pyttsx3.init()
            motor.setProperty("rate", self.ajustes.get("tts.velocidad", 175))
            motor.setProperty("volume", self.ajustes.get("tts.volumen", 1.0))
            pistas = [p.lower() for p in self.ajustes.get("tts.pistas_voz", [])]
            for voz in motor.getProperty("voices"):
                descripcion = f"{voz.name} {voz.id} {getattr(voz, 'languages', '')}".lower()
                if any(p in descripcion for p in pistas):
                    motor.setProperty("voice", voz.id)
                    break
            return motor
        except Exception as error:
            logging.warning("TTS no disponible (%s). Solo mostraré texto.", error)
            return None

    def _bucle(self) -> None:
        self._motor = self._iniciar_motor()
        while True:
            texto = self._cola.get()
            if texto is None:
                break
            if self._motor is None or self.silenciada:
                continue
            self.hablando.set()
            try:
                self._motor.say(texto)
                self._motor.runAndWait()
            except Exception as error:
                logging.exception("Error al hablar: %s", error)
            finally:
                if self._cola.empty():
                    self.hablando.clear()

    def decir(self, texto: str) -> None:
        if texto:
            self._cola.put(texto)

    def esperar(self, timeout: float = 30) -> None:
        """Bloquea hasta que termine de hablar."""
        import time

        limite = time.monotonic() + timeout
        time.sleep(0.05)
        while (not self._cola.empty() or self.hablando.is_set()) and time.monotonic() < limite:
            time.sleep(0.05)

    def parar(self) -> None:
        try:
            if self._motor:
                self._motor.stop()
        except Exception:
            pass

    def cerrar(self) -> None:
        self._cola.put(None)
