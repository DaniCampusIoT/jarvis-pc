from pathlib import Path

# Carpetas
BASE_DIR = Path(__file__).resolve().parent
LOGS_DIR = BASE_DIR / "logs"
MODELS_DIR = BASE_DIR / "models"

# Reconocimiento local con Vosk
VOSK_MODEL_PATH = MODELS_DIR / "vosk-model-small-es-0.42"
INPUT_DEVICE = None
SAMPLE_RATE = 16000

# Orden después de despertar a Jarvis
COMMAND_SECONDS = 10  # límite máximo de grabación en segundos

# VAD manual: parámetros de detección de silencio
# RMS mínimo para considerar que hay voz (PCM int16, rango 0-32768).
# Ajusta SILENCE_RMS_THRESHOLD si corta antes de tiempo (sube) o
# no corta (baja). Valor típico para micrófono de portátil: 200-500.
SILENCE_RMS_THRESHOLD = 300
SILENCE_SECONDS = 1.2   # segundos de silencio para dar la orden por terminada

# Palabras de activación.
WAKE_WORDS = (
    "jarvis",
    "oye jarvis",
    "hey jarvis",
)

# Evita que Jarvis se reactive con su propia voz
WAKE_WORD_COOLDOWN_SECONDS = 3

# Voz
VOICE_RATE = 175
VOICE_VOLUME = 1.0
PREFERRED_VOICE_HINTS = ("spanish", "español", "helena", "pablo")

# Whisper multilingüe para órdenes completas.
WHISPER_MODEL_SIZE = "small"
WHISPER_COMPUTE_TYPE = "int8"

# Archivos
APPS_FILE = BASE_DIR / "apps.json"
LOG_FILE = LOGS_DIR / "jarvis.log"
