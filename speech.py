import json
import logging
import queue
import time
import wave
from pathlib import Path

import pyttsx3
import sounddevice as sd
from faster_whisper import WhisperModel
from vosk import KaldiRecognizer, Model

from config import (
    COMMAND_SECONDS,
    INPUT_DEVICE,
    PREFERRED_VOICE_HINTS,
    SAMPLE_RATE,
    VOSK_MODEL_PATH,
    VOICE_RATE,
    VOICE_VOLUME,
    WAKE_WORDS,
    WHISPER_COMPUTE_TYPE,
    WHISPER_MODEL_SIZE,
)

_audio_queue = queue.Queue()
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
        raise FileNotFoundError(
            f"No encuentro el modelo Vosk en: {ruta}"
        )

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


def _grabar_orden(segundos: int) -> Path:
    """Graba una orden de voz temporal en WAV mono PCM de 16 bits."""
    audio = sd.rec(
        int(segundos * SAMPLE_RATE),
        samplerate=SAMPLE_RATE,
        channels=1,
        dtype="int16",
        device=INPUT_DEVICE,
    )
    sd.wait()

    ruta = Path("logs") / "ultima_orden.wav"
    ruta.parent.mkdir(parents=True, exist_ok=True)

    with wave.open(str(ruta), "wb") as archivo:
        archivo.setnchannels(1)
        archivo.setsampwidth(2)
        archivo.setframerate(SAMPLE_RATE)
        archivo.writeframes(audio.tobytes())

    return ruta


def escuchar_orden(segundos: int = COMMAND_SECONDS) -> str:
    """
    Graba la orden y usa Whisper multilingüe.
    No obligues idioma: detecta español, inglés y mezclas.
    """
    try:
        modelo = _obtener_modelo_whisper()

        logging.info("Grabando orden durante %s segundos.", segundos)
        ruta_audio = _grabar_orden(segundos)

        segmentos, info = modelo.transcribe(
            str(ruta_audio),
            beam_size=5,
            vad_filter=True,
            condition_on_previous_text=False,
        )

        texto = " ".join(segmento.text.strip() for segmento in segmentos).strip()

        logging.info(
            "Whisper detectó idioma=%s (probabilidad %.2f): %s",
            info.language,
            info.language_probability,
            texto,
        )

        return texto

    except Exception as error:
        logging.exception("Error transcribiendo con Whisper: %s", error)
        hablar("Ha ocurrido un error al escuchar la orden.")
        return ""