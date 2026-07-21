import logging
import time
from pathlib import Path

from config import LOG_FILE, LOGS_DIR, WAKE_WORD_COOLDOWN_SECONDS
from intent import ejecutar_orden
from speech import esperar_palabra_activacion, escuchar_orden, hablar
from system_actions import registrar_callback_timer


# ─── Logging ──────────────────────────────────────────────────────
LOGS_DIR.mkdir(parents=True, exist_ok=True)
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
    handlers=[
        logging.FileHandler(LOG_FILE, encoding="utf-8"),
        logging.StreamHandler(),
    ],
)


def _timer_disparado(mensaje: str) -> None:
    """Callback invocado por system_actions cuando un temporizador termina."""
    hablar(mensaje)


def main() -> None:
    logging.info("Iniciando Jarvis por voz.")
    hablar("Jarvis iniciado. Di oye Jarvis cuando me necesites.")

    registrar_callback_timer(_timer_disparado)

    ultimo_comando = 0.0

    while True:
        try:
            detectado = esperar_palabra_activacion()

            if not detectado:
                continue

            ahora = time.monotonic()
            if ahora - ultimo_comando < WAKE_WORD_COOLDOWN_SECONDS:
                continue

            hablar("Sí, carri.")
            texto = escuchar_orden()

            if not texto:
                hablar("No te he escuchado. Inténtalo de nuevo.")
                continue

            logging.info("Usuario: %s", texto)
            respuesta, salir = ejecutar_orden(texto)
            hablar(respuesta)
            ultimo_comando = time.monotonic()

            if salir:
                logging.info("Jarvis finalizado.")
                break

        except KeyboardInterrupt:
            hablar("Hasta luego, carri.")
            logging.info("Jarvis interrumpido por el usuario.")
            break
        except Exception as error:
            logging.exception("Error no controlado: %s", error)
            hablar("Ha ocurrido un error inesperado.")


if __name__ == "__main__":
    main()
