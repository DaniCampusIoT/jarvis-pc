"""
Entrada por voz.

Un único hilo es dueño del micrófono:

  1. Espera la palabra de activación — con openWakeWord (modelo neuronal
     "hey jarvis", o uno entrenado con tu voz) o con Vosk (gramática
     cerrada) — o una pulsación del atajo "escuchar" (push-to-talk).
  2. Graba la orden hasta detectar silencio (VAD por energía).
  3. Transcribe con faster-whisper (multilingüe, offline).
  4. Entrega el texto al asistente.

Mientras Jarvis habla sigue atento a la palabra de activación: decir
«Jarvis» (o pulsar el atajo) le corta y te escucha. Tras responder abre una
ventana de conversación (``voz.seguimiento_segundos``) en la que puedes
seguir hablando sin repetir la palabra de activación.

Todas las dependencias pesadas son opcionales: si falta Vosk solo
funciona el push-to-talk; si falta Whisper se desactiva la voz.
"""

from __future__ import annotations

import json
import logging
import queue
import re
import threading
import time
import wave
from pathlib import Path
from typing import Callable


def _fonetica(palabra: str) -> str:
    """Forma aproximada de cómo suena una palabra en español."""
    import unicodedata

    p = "".join(c for c in unicodedata.normalize("NFD", palabra.lower()) if unicodedata.category(c) != "Mn")
    for a, b in (("ll", "j"), ("y", "j"), ("h", ""), ("v", "b"), ("z", "s"), ("ch", "j"), ("g", "j"), ("x", "j")):
        p = p.replace(a, b)
    return p


def es_activacion(texto: str, palabras: list[str], parecido: float = 0.75) -> bool:
    """¿Contiene el texto la palabra de activación, aunque se haya transcrito mal?"""
    from difflib import SequenceMatcher

    objetivos = {_fonetica(p.split()[-1]) for p in palabras if p.strip()}
    for palabra in texto.split():
        f = _fonetica(palabra)
        if len(f) >= 4 and any(SequenceMatcher(None, f, o).ratio() >= parecido for o in objetivos):
            return True
    return False


# Frases que Whisper «oye» en el ruido o el silencio (vienen de subtítulos de vídeos).
_FANTASMAS = ("subtitulos realizados por", "subtitulado por", "amara.org", "gracias por ver", "suscribete",
              "thanks for watching", "thank you for watching", "musica de fondo", "transcripcion")


def es_alucinacion(texto: str, segmentos=()) -> bool:
    import unicodedata

    t = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    if not t.strip(" .,!?¡¿"):
        return True
    if any(f in t for f in _FANTASMAS):
        return True
    segmentos = list(segmentos)
    return bool(segmentos) and all(getattr(s, "no_speech_prob", 0) > 0.6 and getattr(s, "avg_logprob", 0) < -0.8 for s in segmentos)


AYUDA_CUDA = ("Para usar la GPU: .venv/bin/pip install nvidia-cublas-cu12 'nvidia-cudnn-cu12==9.*' "
              "(o pon voz.whisper_device: cpu).")


def precargar_cuda() -> list[str]:
    """Carga cuBLAS y cuDNN instalados con pip (paquetes nvidia-*-cu12) para que faster-whisper los encuentre
    sin tocar LD_LIBRARY_PATH. Devuelve las librerías cargadas."""
    import ctypes
    import sys
    from pathlib import Path

    carpetas = []
    for base in map(Path, sys.path):
        for sub in ("cublas", "cudnn", "cuda_nvrtc", "cuda_runtime"):
            carpeta = base / "nvidia" / sub / "lib"
            if carpeta.is_dir():
                carpetas.append(carpeta)
    pendientes = sorted({f for c in carpetas for f in c.glob("lib*.so*") if not f.name.endswith(".a")},
                        key=lambda f: ("Lt" not in f.name, f.name))  # cublasLt antes que cublas
    cargadas: list[str] = []
    for _ in range(4):  # varias pasadas: unas dependen de otras
        fallidas = []
        for f in pendientes:
            try:
                ctypes.CDLL(str(f), mode=ctypes.RTLD_GLOBAL)
                cargadas.append(f.name)
            except OSError:
                fallidas.append(f)
        if not fallidas or len(fallidas) == len(pendientes):
            break
        pendientes = fallidas
    if cargadas:
        logging.info("Librerías CUDA de pip cargadas: %d", len(cargadas))
    return cargadas


_FIN = re.compile(r"^((vale |perfecto |genial )?(muchas |mil )?gracias( por todo)?|nada mas|eso es todo|ya esta|ya esta bien|"
                  r"adios|hasta luego|nada|no|no gracias)( jarvis)?$")


def fin_de_conversacion(texto: str) -> bool:
    """«Gracias», «nada más», «eso es todo»... cierran la conversación continua."""
    import unicodedata

    t = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if unicodedata.category(c) != "Mn")
    t = re.sub(r"[^\w\s]", "", t).strip()
    return bool(_FIN.match(t)) and len(t.split()) <= 4


class EntradaVoz:
    def __init__(self, ajustes, voz_salida, al_recibir: Callable[[str, str], None], al_activar: Callable[[], None]):
        self.aj = ajustes
        self.tts = voz_salida
        self.al_recibir = al_recibir
        self.al_activar = al_activar
        self.forzar = threading.Event()
        self.seguimiento_hasta = 0.0
        self._parar = threading.Event()
        self._cola: queue.Queue[tuple[bytes, bool]] = queue.Queue()  # (audio, Jarvis hablaba)
        self._vosk = None
        self._oww = None
        self._whisper = None
        self.ultimo_audio: Path | None = None
        self.escuchando = threading.Event()  # grabando una orden (para la bandeja)
        self.pausada = threading.Event()  # sin palabra de activación (modo reunión)
        self._hilo: threading.Thread | None = None
        self.sr = int(self.aj.get("voz.sample_rate", 16000))
        self.disponible = False
        self.wake_disponible = False
        self._cerrojo_whisper = threading.Lock()
        self.dictado: Callable[[str], None] | None = None  # modo dictado: recibe cada frase (o "" si silencio)

    # ── carga de modelos ──────────────────────────────────────────
    def _cargar_whisper(self, dispositivo: str) -> None:
        tipo = self.aj.get("voz.whisper_compute", "int8") if dispositivo != "cpu" else "int8"
        self._whisper = self._WhisperModel(self.aj.get("voz.whisper_modelo", "small"), device=dispositivo, compute_type=tipo)
        self.dispositivo_whisper = dispositivo

    def _transcribir(self, audio):
        segmentos, info = self._whisper.transcribe(audio, beam_size=5, vad_filter=True, condition_on_previous_text=False)
        return list(segmentos), info

    def preparar(self) -> bool:
        try:
            import sounddevice  # noqa: F401
            from faster_whisper import WhisperModel
        except ImportError as error:
            logging.warning("Voz desactivada: falta %s. Usa el teclado.", error.name)
            return False

        logging.info("Cargando Whisper (%s). La primera vez se descarga.", self.aj.get("voz.whisper_modelo"))
        self._WhisperModel = WhisperModel
        dispositivo = str(self.aj.get("voz.whisper_device", "cpu")).lower()
        if dispositivo == "cuda":
            precargar_cuda()
        try:
            self._cargar_whisper(dispositivo)
        except Exception as error:
            if dispositivo == "cpu":
                logging.error("No se pudo cargar Whisper: %s", error)
                return False
            logging.warning("Whisper no arranca en la GPU (%s): uso el procesador. %s", error, AYUDA_CUDA)
            try:
                self._cargar_whisper("cpu")
            except Exception as error2:
                logging.error("No se pudo cargar Whisper: %s", error2)
                return False

        motor = self.aj.get("voz.motor_activacion", "auto")
        if motor in {"auto", "openwakeword"}:
            self._preparar_oww(obligatorio=motor == "openwakeword")
        if motor == "openwakeword" and self._oww is not None:
            self.disponible = True
            return True

        # Vosk entiende "oye Jarvis" en español; el modelo "hey_jarvis" de
        # openWakeWord es inglés. En modo auto se usan los dos a la vez.
        ruta = self.aj.ruta(self.aj.get("voz.vosk_modelo"))
        try:
            from vosk import Model, SetLogLevel

            SetLogLevel(-1)
            if ruta.exists():
                self._vosk = Model(str(ruta))
                self.wake_disponible = True
            elif not self.wake_disponible:
                logging.warning("Sin modelo Vosk en %s: solo push-to-talk.", ruta)
        except ImportError:
            if not self.wake_disponible:
                logging.warning("Vosk no instalado: solo push-to-talk.")
        self.disponible = True
        return True

    def _preparar_oww(self, obligatorio: bool) -> None:
        try:
            import openwakeword
            from openwakeword.model import Model
        except ImportError:
            if obligatorio:
                logging.warning("openWakeWord no instalado (pip install openwakeword); uso Vosk.")
            return
        modelos = [str(self.aj.ruta(m)) if m.endswith((".onnx", ".tflite")) else m
                   for m in self.aj.get("voz.oww_modelos", ["hey_jarvis"])]
        try:
            modelos = self._rutas_oww(openwakeword, modelos)
            try:
                self._oww = Model(wakeword_models=modelos, inference_framework="onnx")
            except TypeError:  # openWakeWord 0.4 usa otro nombre de argumento
                self._oww = Model(wakeword_model_paths=modelos)
            self.wake_disponible = True
            logging.info("Palabra de activación: openWakeWord %s", modelos)
        except Exception as error:
            logging.warning("openWakeWord no se pudo cargar: %s", error)
            self._oww = None

    @staticmethod
    def _rutas_oww(openwakeword, modelos: list[str]) -> list[str]:
        """Convierte nombres ("hey_jarvis") en rutas de los modelos incluidos.

        Según la versión, openWakeWord trae los modelos dentro del paquete
        (0.4/0.5) o hay que descargarlos (0.6+ con utils.download_models).
        """
        nombres = [m for m in modelos if not m.endswith((".onnx", ".tflite"))]
        if not nombres:
            return modelos

        def incluidos() -> list[str]:
            try:
                return list(openwakeword.get_pretrained_model_paths("onnx"))
            except TypeError:
                return list(openwakeword.get_pretrained_model_paths())

        def buscar(nombre: str) -> str | None:
            for ruta in incluidos():
                if Path(ruta).name.startswith(nombre) and Path(ruta).exists():
                    return ruta
            return None

        if any(buscar(n) is None for n in nombres):
            try:
                import openwakeword.utils as utilidades

                if hasattr(utilidades, "download_models"):
                    utilidades.download_models(nombres)
            except Exception as error:
                logging.warning("No se pudieron descargar los modelos de openWakeWord: %s", error)
        rutas = []
        for m in modelos:
            if m in nombres:
                ruta = buscar(m)
                if ruta is None:
                    raise FileNotFoundError(f"modelo de activación '{m}' no encontrado")
                rutas.append(ruta)
            else:
                rutas.append(m)
        return rutas

    def iniciar(self) -> None:
        if not self.disponible:
            return
        self._hilo = threading.Thread(target=self._bucle, name="voz", daemon=True)
        self._hilo.start()

    def detener(self) -> None:
        self._parar.set()
        self.forzar.set()

    def escuchar_ya(self) -> None:
        """Push-to-talk: salta la palabra de activación (y le corta si está hablando)."""
        if self.tts.ocupada:
            self.tts.interrumpir()
        self.forzar.set()

    def _es_eco(self, texto: str) -> bool:
        """¿Es lo que el micrófono ha oído de los altavoces (Jarvis diciendo «Jarvis…»)? Hasta 3 s después de hablar."""
        from ..core.comandos import normalizar

        frase = getattr(self.tts, "ultima_frase", "") or ""
        hablando = self.tts.hablando.is_set() or time.monotonic() - getattr(self.tts, "fin_habla", 0.0) < 3
        if not frase or not hablando:
            return False
        dicho, oido = set(normalizar(frase).split()), normalizar(texto).split()
        return len(oido) >= 2 and sum(p in dicho for p in oido) / len(oido) >= 0.6

    def transcribir_archivo(self, ruta) -> str:
        """Transcribe un audio (p. ej. una nota de voz de Telegram, .ogg) con el mismo Whisper. Necesita ffmpeg."""
        import subprocess

        import numpy as np

        if self._whisper is None:
            return ""
        crudo = subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(ruta), "-f", "s16le", "-ac", "1",
                                "-ar", "16000", "-"], capture_output=True, timeout=120).stdout
        audio = np.frombuffer(crudo, dtype=np.int16).astype(np.float32) / 32768.0
        if not audio.size:
            return ""
        with self._cerrojo_whisper:
            segmentos, _ = self._transcribir(audio)
            return " ".join(s.text.strip() for s in segmentos).strip()

    def _paso_dictado(self) -> None:
        """Modo dictado: cada frase se transcribe y se entrega a ``self.dictado`` (sin palabra de activación)."""
        destino = self.dictado
        self.tts.esperar(timeout=10)
        self.escuchando.set()
        try:
            texto = self._grabar_y_transcribir(espera=8.0, maximo=float(self.aj.get("dictado.max_segundos_frase", 30)))
        finally:
            self.escuchando.clear()
        if destino is not None:
            try:
                destino(texto)
            except Exception:
                logging.exception("Dictado")
                self.dictado = None

    def cerrar_seguimiento(self) -> None:
        self.seguimiento_hasta = 0.0

    def abrir_seguimiento(self) -> None:
        segundos = float(self.aj.get("voz.seguimiento_segundos", 0) or 0)
        if segundos > 0:
            self.seguimiento_hasta = time.monotonic() + segundos

    # ── micrófono ─────────────────────────────────────────────────
    def _callback(self, indata, frames, time_info, status):
        if status:
            logging.debug("Micrófono: %s", status)
        # Se marca lo que se oye mientras Jarvis habla: solo sirve para detectar
        # que le interrumpen, nunca como parte de una orden.
        self._cola.put((bytes(indata), self.tts.hablando.is_set()))

    def _vaciar(self) -> None:
        while not self._cola.empty():
            try:
                self._cola.get_nowait()
            except queue.Empty:
                break

    def _bucle(self) -> None:
        import sounddevice as sd

        bloque = 1280  # 80 ms: el tamaño que espera openWakeWord
        while not self._parar.is_set():
            try:
                with sd.RawInputStream(
                    samplerate=self.sr,
                    blocksize=bloque,
                    device=self.aj.get("voz.dispositivo_entrada"),
                    dtype="int16",
                    channels=1,
                    callback=self._callback,
                ):
                    while not self._parar.is_set():
                        if self.dictado is not None:
                            self._paso_dictado()
                            continue
                        origen = self._esperar_activacion()
                        if origen is None:
                            continue
                        self.tts.reanudar()
                        if origen != "seguimiento":
                            self.al_activar()
                        self.tts.esperar(timeout=5)
                        self.escuchando.set()
                        espera = float(self.aj.get("voz.seguimiento_segundos", 0) or 0) if origen == "seguimiento" else 5.0
                        try:
                            texto = self._grabar_y_transcribir(espera)
                        finally:
                            self.escuchando.clear()
                        if texto:
                            self.al_recibir(texto, origen)
                        cooldown = float(self.aj.get("voz.cooldown_segundos", 2))
                        time.sleep(cooldown if not self.seguimiento_hasta else 0)
            except Exception as error:
                logging.exception("Error de micrófono: %s. Reintento en 5 s.", error)
                time.sleep(5)

    def _esperar_activacion(self) -> str | None:
        """Devuelve 'voz', 'atajo' o 'seguimiento' cuando hay que escuchar."""
        self._vaciar()
        palabras = [p.lower() for p in self.aj.get("voz.palabras_activacion", ["jarvis"])]
        reconocedor = None
        umbral_oww = float(self.aj.get("voz.oww_umbral", 0.5))
        interrumpir = bool(self.aj.get("voz.interrumpir", True))
        # Con su propia voz de fondo se pide más seguridad para no cortarse solo.
        umbral_oww_hablando = max(umbral_oww, float(self.aj.get("voz.oww_umbral_interrupcion", 0.6)))
        seguir = bool(self.seguimiento_hasta)
        limite_seguir = time.monotonic() + 120  # por si se queda hablando sin fin
        if self._oww is not None:
            self._oww.reset()
        if self._vosk is not None:
            from vosk import KaldiRecognizer

            # Sin gramática: "jarvis" puede no estar en el vocabulario español,
            # así que se reconoce libre y se compara por parecido ("yarvis", "jarbis"...).
            reconocedor = KaldiRecognizer(self._vosk, self.sr)

        while not self._parar.is_set():
            if self.forzar.is_set():
                self.forzar.clear()
                return "atajo"
            if seguir and self.seguimiento_hasta and (not self.tts.ocupada or time.monotonic() > limite_seguir):
                # Ya terminó de responder: se abre la conversación sin palabra de activación.
                self.seguimiento_hasta = 0.0
                return "seguimiento"
            if seguir and not self.seguimiento_hasta:
                seguir = False  # alguien cerró la conversación (p. ej. «gracias»)
            try:
                datos, hablaba = self._cola.get(timeout=0.2)
            except queue.Empty:
                continue
            if self.pausada.is_set() or (hablaba and not interrumpir):
                continue
            if self._oww is not None:
                import numpy as np

                puntuaciones = self._oww.predict(np.frombuffer(datos, dtype=np.int16))
                mejor = max(puntuaciones.items(), key=lambda kv: kv[1], default=("", 0.0))
                if mejor[1] >= (umbral_oww_hablando if hablaba else umbral_oww):
                    logging.info("Activación detectada: %s (%.2f)%s", mejor[0], mejor[1], " — interrumpe" if hablaba else "")
                    if hablaba or self.tts.ocupada:
                        self.tts.interrumpir()
                    self.seguimiento_hasta = 0.0
                    return "voz"
            if reconocedor is None:
                continue
            if reconocedor.AcceptWaveform(datos):
                texto = json.loads(reconocedor.Result()).get("text", "")
                final = True
            else:
                texto = json.loads(reconocedor.PartialResult()).get("partial", "")
                final = False
            if texto and es_activacion(texto, palabras, 0.85 if hablaba else 0.75):
                if self._es_eco(texto):
                    logging.debug("Ignoro mi propia voz: %s", texto)
                    reconocedor.Reset()
                    continue
                logging.info("Activación detectada: %s%s", texto, " — interrumpe" if hablaba else "")
                if hablaba or self.tts.ocupada:
                    self.tts.interrumpir()
                self.seguimiento_hasta = 0.0
                return "voz"
            if final and texto:
                logging.debug("Vosk oyó: %s", texto)
        return None

    def _grabar(self, espera_inicio: float = 5.0, maximo: float | None = None) -> list[bytes]:
        """Graba hasta un silencio. Si nadie empieza a hablar en ``espera_inicio`` s, devuelve []."""
        import numpy as np

        umbral = float(self.aj.get("voz.umbral_silencio_rms", 300))
        silencio = float(self.aj.get("voz.segundos_silencio", 1.2))
        maximo = maximo or float(self.aj.get("voz.max_segundos_orden", 10))
        bloques: list[bytes] = []
        voz = False
        inicio = ultimo = empezo = time.monotonic()
        self._vaciar()
        while not self._parar.is_set() and not (voz and time.monotonic() - empezo > maximo):
            try:
                datos, hablaba = self._cola.get(timeout=0.15)
            except queue.Empty:
                continue
            if hablaba:
                continue  # un aviso que dice Jarvis no es parte de tu orden
            if not voz and len(bloques) > 6:
                bloques = bloques[-6:]  # medio segundo antes de empezar a hablar, sin más silencio
            bloques.append(datos)
            muestras = np.frombuffer(datos, dtype=np.int16).astype(np.float32)
            rms = float(np.sqrt(np.mean(muestras**2))) if muestras.size else 0.0
            if rms >= umbral:
                if not voz:
                    empezo = time.monotonic()
                voz, ultimo = True, time.monotonic()
            elif voz and time.monotonic() - ultimo >= silencio:
                break
            elif not voz and time.monotonic() - inicio > espera_inicio:
                break  # nadie habló
        return bloques if voz else []

    def _guardar_wav(self, bloques: list[bytes], ruta: Path) -> Path:
        ruta.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(ruta), "wb") as f:
            f.setnchannels(1)
            f.setsampwidth(2)
            f.setframerate(self.sr)
            f.writeframes(b"".join(bloques))
        return ruta

    def grabar_muestra(self, ruta: Path) -> Path | None:
        """Graba una frase (solo desde el hilo de voz, p. ej. al entrenar tu voz)."""
        if threading.current_thread() is not self._hilo:
            return None
        self.tts.esperar(timeout=10)
        bloques = self._grabar()
        return self._guardar_wav(bloques, ruta) if bloques else None

    def _a_float32(self, bloques: list[bytes]):
        """PCM 16 bits → float32 en [-1, 1] a 16 kHz, como espera Whisper."""
        import numpy as np

        audio = np.frombuffer(b"".join(bloques), dtype=np.int16).astype(np.float32) / 32768.0
        if self.sr != 16000 and len(audio):
            n = int(len(audio) * 16000 / self.sr)
            audio = np.interp(np.linspace(0, len(audio) - 1, n), np.arange(len(audio)), audio).astype(np.float32)
        return audio

    def _grabar_y_transcribir(self, espera: float = 5.0, maximo: float | None = None) -> str:
        bloques = self._grabar(espera, maximo)
        if not bloques:
            return ""
        ruta = self._guardar_wav(bloques, self.aj.ruta("logs") / "ultima_orden.wav")
        self.ultimo_audio = ruta
        try:
            # Se pasa el audio ya decodificado: así faster-whisper no usa PyAV
            # (algunas combinaciones de versiones de PyAV fallan al abrir el WAV).
            audio = self._a_float32(bloques)
            try:
                segmentos, info = self._transcribir(audio)
            except RuntimeError as error:
                # La GPU puede cargar el modelo y fallar al usarlo (faltan cuBLAS/cuDNN): se pasa al procesador.
                if getattr(self, "dispositivo_whisper", "cpu") == "cpu" or not re.search(r"cublas|cudnn|cuda", str(error), re.I):
                    raise
                logging.warning("Whisper falla en la GPU (%s): paso al procesador. %s", error, AYUDA_CUDA)
                self._cargar_whisper("cpu")
                segmentos, info = self._transcribir(audio)
            texto = " ".join(s.text.strip() for s in segmentos).strip()
            logging.info("Whisper [%s %.2f]: %s", info.language, info.language_probability, texto)
            if es_alucinacion(texto, segmentos):
                logging.info("Descartado (ruido o frase fantasma de Whisper).")
                return ""
            return texto
        except Exception as error:
            logging.exception("Error transcribiendo: %s", error)
            return ""
