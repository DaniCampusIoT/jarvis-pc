"""
Síntesis de voz en un hilo propio.

Motores:
  * ``piper``   — voz neuronal offline, muy natural (recomendado).
                  pip install piper-tts  + un modelo .onnx de
                  https://huggingface.co/rhasspy/piper-voices (p. ej. es_ES-davefx-medium).
  * ``pyttsx3`` — voces del sistema (SAPI5 en Windows, eSpeak en Linux).

Todas las frases pasan por una cola. Mientras habla, ``hablando`` está
activo para que el micrófono ignore la propia voz de Jarvis (salvo la
palabra de activación, que le interrumpe: ver ``interrumpir``).
"""

from __future__ import annotations

import logging
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path


class MotorPyttsx3:
    nombre = "pyttsx3"

    def __init__(self, ajustes):
        import pyttsx3

        self.motor = pyttsx3.init()
        self.motor.setProperty("rate", ajustes.get("tts.velocidad", 175))
        self.motor.setProperty("volume", ajustes.get("tts.volumen", 1.0))
        pistas = [p.lower() for p in ajustes.get("tts.pistas_voz", [])]
        for voz in self.motor.getProperty("voices"):
            descripcion = f"{voz.name} {voz.id} {getattr(voz, 'languages', '')}".lower()
            if any(p in descripcion for p in pistas):
                self.motor.setProperty("voice", voz.id)
                break

    def decir(self, texto: str) -> None:
        self.motor.say(texto)
        self.motor.runAndWait()

    def parar(self) -> None:
        self.motor.stop()


class MotorPiper:
    nombre = "piper"

    def __init__(self, ajustes):
        modelo = ajustes.ruta(ajustes.get("tts.piper_modelo", "models/es_ES-davefx-medium.onnx"))
        if not modelo.exists():
            raise FileNotFoundError(f"No encuentro el modelo de Piper en {modelo}")
        ejecutable = shutil.which("piper") or str(Path(sys.executable).with_name("piper"))
        if not Path(ejecutable).exists() and not shutil.which(ejecutable):
            raise FileNotFoundError("No encuentro el ejecutable 'piper' (pip install piper-tts)")
        import numpy  # noqa: F401
        import sounddevice  # noqa: F401

        self.ejecutable = ejecutable
        self.modelo = modelo
        self.velocidad = float(ajustes.get("tts.piper_velocidad", 1.0))
        self.volumen = float(ajustes.get("tts.volumen", 1.0))
        self._carpeta = Path(tempfile.mkdtemp(prefix="jarvis_tts_"))

    def decir(self, texto: str) -> None:
        import numpy as np
        import sounddevice as sd

        salida = self._carpeta / "frase.wav"
        subprocess.run(
            [self.ejecutable, "--model", str(self.modelo), "--output_file", str(salida),
             "--length_scale", f"{1 / max(self.velocidad, 0.1):.2f}"],
            input=texto, text=True, capture_output=True, check=True, timeout=60,
        )
        with wave.open(str(salida), "rb") as f:
            audio = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
            frecuencia = f.getframerate()
        sd.play((audio.astype(np.float32) / 32768.0) * self.volumen, frecuencia)
        sd.wait()

    def parar(self) -> None:
        import sounddevice as sd

        sd.stop()


class Voz:
    def __init__(self, ajustes, activada: bool = True):
        self.ajustes = ajustes
        self.activada = activada
        self.silenciada = False
        self.hablando = threading.Event()
        self._cola: queue.Queue[str | None] = queue.Queue()
        self._descartando = False  # tras una interrupción, hasta la siguiente orden
        self._motor = None
        self._hilo = threading.Thread(target=self._bucle, name="tts", daemon=True)
        self._hilo.start()

    def _iniciar_motor(self):
        if not self.activada:
            return None
        preferido = self.ajustes.get("tts.motor", "auto")
        orden = {"piper": [MotorPiper, MotorPyttsx3], "pyttsx3": [MotorPyttsx3]}.get(preferido, [MotorPiper, MotorPyttsx3])
        for clase in orden:
            try:
                motor = clase(self.ajustes)
                logging.info("Voz: %s", motor.nombre)
                return motor
            except Exception as error:
                nivel = logging.WARNING if preferido == clase.nombre else logging.DEBUG
                logging.log(nivel, "Motor de voz %s no disponible: %s", clase.nombre, error)
        logging.warning("Sin motor de voz: solo mostraré texto.")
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
            self.ultima_frase = texto
            try:
                self._motor.decir(texto)
            except Exception as error:
                logging.exception("Error al hablar: %s", error)
            finally:
                self.fin_habla = time.monotonic()
                if self._cola.empty():
                    self.hablando.clear()

    @property
    def motor(self) -> str:
        return self._motor.nombre if self._motor else "ninguno"

    @property
    def ocupada(self) -> bool:
        """Hablando o con frases pendientes."""
        return self.hablando.is_set() or not self._cola.empty()

    def decir(self, texto: str) -> None:
        if texto and not self._descartando:
            self._cola.put(texto)

    def interrumpir(self) -> None:
        """Le cortan («Jarvis…» o el atajo): calla ya y descarta lo que quede de esa respuesta."""
        self._descartando = True
        self.parar()
        logging.info("Voz interrumpida.")

    def reanudar(self) -> None:
        self._descartando = False

    def esperar(self, timeout: float = 30) -> None:
        """Bloquea hasta que termine de hablar."""
        limite = time.monotonic() + timeout
        time.sleep(0.05)
        while (not self._cola.empty() or self.hablando.is_set()) and time.monotonic() < limite:
            time.sleep(0.05)

    def parar(self) -> None:
        """Corta la frase actual y descarta las pendientes."""
        while not self._cola.empty():
            try:
                self._cola.get_nowait()
            except queue.Empty:
                break
        try:
            if self._motor:
                self._motor.parar()
        except Exception:
            pass

    def cerrar(self) -> None:
        self._cola.put(None)
