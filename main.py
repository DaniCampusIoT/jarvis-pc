import logging
import time

from config import (
    LOG_FILE,
    LOGS_DIR,
    WAKE_WORD_COOLDOWN_SECONDS,
)
from intent import ejecutar_orden
from speech import esperar_palabra_activacion, escuchar_orden, hablar


def configurar_logs() -> None:
    LOGS_DIR.mkdir(parents=True, exist_ok=True)

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(message)s",
        handlers=[
            logging.FileHandler(LOG_FILE, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )


def activar_asistente() -> bool:
    """
    Escucha y ejecuta una orden.
    Devuelve True únicamente si el usuario pide apagar Jarvis.
    """
    hablar("Sí, carri.")

    texto = escuchar_orden()

    if not texto:
        hablar("No te he entendido.")
        return False

    logging.info("Usuario: %s", texto)

    respuesta, apagar = ejecutar_orden(texto)
    hablar(respuesta)

    return apagar


def main() -> None:
    configurar_logs()
    logging.info("Iniciando Jarvis por voz.")

    hablar("Jarvis iniciado. Di oye Jarvis cuando me necesites.")

    try:
        while True:
            detectado = esperar_palabra_activacion()

            if not detectado:
                time.sleep(1)
                continue

            if activar_asistente():
                break

            # Evita que su propia respuesta active Jarvis inmediatamente.
            time.sleep(WAKE_WORD_COOLDOWN_SECONDS)

    except KeyboardInterrupt:
        logging.info("Jarvis detenido desde el teclado.")

    except Exception as error:
        logging.exception("Error no controlado: %s", error)
        hablar("Ha ocurrido un error inesperado.")

    finally:
        logging.info("Jarvis finalizado.")


if __name__ == "__main__":
    main()