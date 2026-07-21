import json
import logging
import queue
import time
import wave
from pathlib import Path

import numpy as np
import pyttsx3
import sounddevice as sd
from faster_whisper import WhisperModel
from vosk import KaldiRecognizer, Model

from config import (
    COMMAND_SECONDS,
    INPUT_DEVICE,
    PREFERRED_VOICE_HINTS,
    SAMPLE_RATE,
    SILENCE_RMS_THRESHOLD,
    SILENCE_SECONDS,
    VOSK_MODEL_PATH,
    VOICE_RATE,
    VOICE_VOLUME,
    WAKE_WORDS,
    WHISPER_COMPUTE_TYPE,
    WHISPER_MODEL_SIZE,
)

_audio_queue: queue.Queue = queue.Queue()
_engine = None
_vosk_model = None
_whisper_model = None


def _audio_callback(indata, frames, time_info, status):
    if status:
        logging.warning("Estado del micrófono: %s", status)
    _audio_queue.put(bytes(indata))


def _obtener_motor():
    global _engine
    if _engine is not None:
        return _engine
    _engine = pyttsx3.init()
    _engine.setProperty("rate", VOICE_RATE)
    _engine.setProperty("volume", VOICE_VOLUME)
    for voz in _engine.getProperty("voices"):
        descripcion = f"{voz.name} {voz.id}".lower()
        if any(pista in descripcion for pista in PREFERRED_VOICE_HINTS):
            _engine.setProperty("voice", voz.id)
            break
    return _engine


def hablar(texto: str) -> None:
    logging.info("Jarvis: %s", texto)
    try:
        motor = _obtener_motor()
        motor.say(texto)
        motor.runAndWait()
    except Exception as error:
        logging.exception("Error al hablar: %s", error)


def _obtener_modelo_vosk():
    global _vosk_model
    if _vosk_model is not None:
        return _vosk_model
    ruta = Path(VOSK_MODEL_PATH)
    if not ruta.exists():
        raise FileNotFoundError(f"No encuentro el modelo Vosk en: {ruta}")
    logging.info("Cargando Vosk para la palabra de activación: %s", ruta)
    _vosk_model = Model(str(ruta))
    return _vosk_model


def _obtener_modelo_whisper():
    global _whisper_model
    if _whisper_model is None:
        logging.info(
            "Cargando Whisper (%s, %s). La primera vez puede tardar.",
            WHISPER_MODEL_SIZE,
            WHISPER_COMPUTE_TYPE,
        )
        _whisper_model = WhisperModel(
            WHISPER_MODEL_SIZE,
            device="cpu",
            compute_type=WHISPER_COMPUTE_TYPE,
        )
    return _whisper_model


def vaciar_cola_audio() -> None:
    while not _audio_queue.empty():
        try:
            _audio_queue.get_nowait()
        except queue.Empty:
            break


def _texto_contiene_wake_word(texto: str) -> bool:
    texto = texto.lower().strip()
    return any(palabra in texto for palabra in WAKE_WORDS)


def esperar_palabra_activacion() -> bool:
    """Espera hasta escuchar 'Jarvis', 'oye Jarvis' o 'hey Jarvis'."""
    try:
        modelo = _obtener_modelo_vosk()
    except FileNotFoundError as error:
        logging.error("%s", error)
        hablar("Falta el modelo de reconocimiento de voz.")
        return False

    vaciar_cola_audio()
    gramatica = json.dumps([*WAKE_WORDS, "[unk]"], ensure_ascii=False)
    reconocedor = KaldiRecognizer(modelo, SAMPLE_RATE, gramatica)
    reconocedor.SetWords(False)
    logging.info("Esperando palabra de activación: %s", ", ".join(WAKE_WORDS))

    try:
        with sd.RawInputStream(
            samplerate=SAMPLE_RATE,
            blocksize=4000,
            device=INPUT_DEVICE,
            dtype="int16",
            channels=1,
            callback=_audio_callback,
        ):
            while True:
                datos = _audio_queue.get()
                if not reconocedor.AcceptWaveform(datos):
                    parcial = json.loads(reconocedor.PartialResult())
                    texto = parcial.get("partial", "")
                    if _texto_contiene_wake_word(texto):
                        logging.info("Activación detectada: %s", texto)
                        return True
                else:
                    resultado = json.loads(reconocedor.Result())
                    texto = resultado.get("text", "")
                    if _texto_contiene_wake_word(texto):
                        logging.info("Activación detectada: %s", texto)
                        return True
    except Exception as error:
        logging.exception("Error esperando activación: %s", error)
        return False


def _rms(datos_bytes: bytes) -> float:
    """Calcula el RMS de un bloque de audio PCM int16."""
    muestras = np.frombuffer(datos_bytes, dtype=np.int16).astype(np.float32)
    if muestras.size == 0:
        return 0.0
    return float(np.sqrt(np.mean(muestras ** 2)))


def _grabar_con_vad(max_segundos: int) -> Path:
    """
    Graba audio hasta que se cumple UNO de estos criterios:
      - Se detecta SILENCE_SECONDS de silencio tras haber captado voz.
      - Se alcanza max_segundos (límite de seguridad).

    Umbral de silencio: SILENCE_RMS_THRESHOLD (RMS de PCM int16).
    Devuelve la ruta del WAV temporal.
    """
    blocksize = int(SAMPLE_RATE * 0.1)  # bloques de 100 ms
    bloques: list[bytes] = []
    voz_detectada = False
    ultimo_sonido = time.monotonic()
    inicio = time.monotonic()

    vaciar_cola_audio()

    with sd.RawInputStream(
        samplerate=SAMPLE_RATE,
        blocksize=blocksize,
        device=INPUT_DEVICE,
        dtype="int16",
        channels=1,
        callback=_audio_callback,
    ):
        while time.monotonic() - inicio < max_segundos:
            try:
                datos = _audio_queue.get(timeout=0.15)
            except queue.Empty:
                continue

            bloques.append(datos)
            nivel = _rms(datos)

            if nivel >= SILENCE_RMS_THRESHOLD:
                voz_detectada = True
                ultimo_sonido = time.monotonic()
            elif voz_detectada:
                silencio_actual = time.monotonic() - ultimo_sonido
                if silencio_actual >= SILENCE_SECONDS:
                    logging.info(
                        "Silencio de %.1f s detectado. Fin de la orden.",
                        silencio_actual,
                    )
                    break

    ruta = Path("logs") / "ultima_orden.wav"
    ruta.parent.mkdir(parents=True, exist_ok=True)

    with wave.open(str(ruta), "wb") as archivo:
        archivo.setnchannels(1)
        archivo.setsampwidth(2)
        archivo.setframerate(SAMPLE_RATE)
        archivo.writeframes(b"".join(bloques))

    return ruta


def escuchar_orden(segundos: int = COMMAND_SECONDS) -> str:
    """
    Graba la orden con detección de silencio (VAD manual) y transcribe
    con Whisper multilingüe. Detecta español, inglés y mezclas.
    """
    try:
        modelo = _obtener_modelo_whisper()
        logging.info("Escuchando orden (máx. %s s, VAD activo).", segundos)
        ruta_audio = _grabar_con_vad(segundos)

        segmentos, info = modelo.transcribe(
            str(ruta_audio),
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        texto = " ".join(s.text.strip() for s in segmentos).strip()
        logging.info(
            "Whisper idioma=%s (prob %.2f): %s",
            info.language,
            info.language_probability,
            texto,
        )
        return texto

    except Exception as error:
        logging.exception("Error transcribiendo con Whisper: %s", error)
        hablar("Ha ocurrido un error al escuchar la orden.")
        return ""
