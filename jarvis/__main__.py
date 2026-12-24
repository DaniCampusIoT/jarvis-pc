"""
Arranque de Jarvis.

    python -m jarvis                 # voz + atajos + consola (lo que haya disponible)
    python -m jarvis --solo-texto    # sin micrófono ni voz
    python -m jarvis --sin-ia        # solo reglas locales
    python -m jarvis --enviar "qué hora es"   # manda una orden a un Jarvis en marcha
    python -m jarvis --diagnostico   # comprueba dependencias y configuración
"""

from __future__ import annotations

import argparse
import importlib.util
import logging
import signal
import sys
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from .settings import BASE_DIR, cargar_ajustes


def _configurar_logs(ajustes, verbose: bool) -> None:
    carpeta = ajustes.ruta("logs")
    carpeta.mkdir(parents=True, exist_ok=True)
    manejador = RotatingFileHandler(carpeta / "jarvis.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    consola = logging.StreamHandler()
    consola.setLevel(logging.DEBUG if verbose else logging.WARNING)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s | %(levelname)s | %(threadName)s | %(message)s",
        handlers=[manejador, consola],
    )


def _cargar_plugins(carpeta: Path) -> None:
    """Carga plugins/*.py: cada uno puede declarar comandos con @comando."""
    if not carpeta.is_dir():
        return
    for archivo in sorted(carpeta.glob("*.py")):
        if archivo.name.startswith("_"):
            continue
        try:
            spec = importlib.util.spec_from_file_location(f"jarvis_plugin_{archivo.stem}", archivo)
            modulo = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
            spec.loader.exec_module(modulo)  # type: ignore[union-attr]
            logging.info("Plugin cargado: %s", archivo.name)
        except Exception:
            logging.exception("Error cargando el plugin %s", archivo.name)


def diagnostico(ajustes) -> None:
    from .plataforma import obtener_plataforma

    def ok(nombre: str) -> str:
        return "✔" if importlib.util.find_spec(nombre) else "✘"

    print(f"Jarvis {__version__} · {obtener_plataforma().nombre} · Python {sys.version.split()[0]}\n")
    print("Dependencias:")
    for modulo, uso in [
        ("sounddevice", "micrófono"), ("vosk", "palabra de activación"), ("faster_whisper", "transcripción"),
        ("pyttsx3", "voz"), ("pynput", "atajos de teclado y teclas multimedia"), ("anthropic", "IA Claude"),
        ("psutil", "estado del sistema"), ("yaml", "config y rutinas"), ("pyperclip", "portapapeles"),
        ("mss", "capturas"), ("plyer", "notificaciones"), ("spotipy", "Spotify"),
    ]:
        print(f"  {ok(modulo)} {modulo:15} {uso}")
    vosk = ajustes.ruta(ajustes.get("voz.vosk_modelo"))
    print(f"\nModelo Vosk: {'✔' if vosk.exists() else '✘'} {vosk}")
    print(f"Config:      {'✔' if (BASE_DIR / 'config.yaml').exists() else '· (por defecto)'} config.yaml")
    print(f"Rutinas:     {'✔' if ajustes.ruta('rutinas').exists() else '·'} {ajustes.ruta('rutinas')}")
    print(f"IA:          {ajustes.get('ia.proveedor')}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="jarvis", description="Asistente de escritorio por voz y teclado.")
    parser.add_argument("--solo-texto", action="store_true", help="sin micrófono ni voz")
    parser.add_argument("--sin-voz", action="store_true", help="no hablar (solo texto en pantalla)")
    parser.add_argument("--sin-ia", action="store_true", help="solo reglas locales")
    parser.add_argument("--enviar", metavar="ORDEN", help="envía una orden a un Jarvis en marcha")
    parser.add_argument("--diagnostico", action="store_true", help="comprueba la instalación")
    parser.add_argument("--config", type=Path, help="ruta a config.yaml")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    ajustes = cargar_ajustes(args.config)
    if args.diagnostico:
        diagnostico(ajustes)
        return 0
    if args.enviar:
        from .io.api_local import enviar_orden

        try:
            print(enviar_orden(ajustes.ruta("datos"), args.enviar, int(ajustes.get("api.puerto", 8765))))
            return 0
        except OSError as error:
            print(f"No hay ningún Jarvis en marcha ({error}).", file=sys.stderr)
            return 1

    _configurar_logs(ajustes, args.verbose)
    logging.info("Iniciando Jarvis %s", __version__)

    from . import skills  # noqa: F401  (registra comandos)
    from .core.asistente import Asistente
    from .core.memoria import Memoria
    from .core.planificador import Planificador
    from .io import teclado
    from .io.tts import Voz
    from .skills.rutinas import cargar_rutinas

    _cargar_plugins(BASE_DIR / "plugins")

    tts = Voz(ajustes, activada=ajustes.get("tts.activado", True) and not (args.solo_texto or args.sin_voz))

    def salida(texto: str) -> None:
        print(f"\rJarvis › {texto}\n", flush=True)
        tts.decir(texto)

    memoria = Memoria(ajustes.ruta("datos") / "jarvis.db")
    asistente = Asistente(ajustes, memoria, salida=salida, con_ia=not args.sin_ia)
    asistente.servicios["tts"] = tts

    planificador = Planificador(asistente)
    asistente.servicios["planificador"] = planificador
    cargar_rutinas(asistente)
    asistente.agente.herramientas = asistente.registro.herramientas()
    planificador.iniciar()

    def recibir(texto: str, origen: str) -> None:
        if origen in {"voz", "atajo", "seguimiento"}:
            print(f"\rtú (voz) › {texto}", flush=True)
        asistente.procesar(texto, origen)
        if voz is not None and origen in {"voz", "atajo", "seguimiento"}:
            voz.abrir_seguimiento()

    # Voz
    voz = None
    if not args.solo_texto and ajustes.get("voz.activada", True):
        from .io.voz_entrada import EntradaVoz

        voz = EntradaVoz(ajustes, tts, recibir, al_activar=lambda: tts.decir("¿Sí?"))
        if voz.preparar():
            voz.iniciar()
            asistente.servicios["voz"] = voz
        else:
            voz = None

    # Atajos globales
    def silenciar():
        tts.silenciada = not tts.silenciada
        tts.parar()

    teclado.iniciar_atajos(
        ajustes,
        {
            "escuchar": (voz.escuchar_ya if voz else lambda: teclado.pedir_texto(recibir)),
            "escribir": lambda: teclado.pedir_texto(recibir),
            "silenciar": silenciar,
        },
    )

    # API local
    if ajustes.get("api.activada", True):
        from .io.api_local import iniciar_api

        iniciar_api(ajustes.ruta("datos"), lambda t, o: asistente.procesar(t, o), int(ajustes.get("api.puerto", 8765)))

    nombre = ajustes.get("nombre_usuario")
    aviso = f"Jarvis listo, {nombre}."
    if voz and voz.wake_disponible:
        aviso += " Di 'oye Jarvis' cuando me necesites."
    asistente.decir(aviso)
    print(f"Atajos: escuchar {ajustes.get('atajos.escuchar')} · escribir {ajustes.get('atajos.escribir')} · silenciar {ajustes.get('atajos.silenciar')}")

    signal.signal(signal.SIGINT, lambda *_: asistente.salir.set())
    try:
        if teclado.hay_terminal():
            hilo = threading.Thread(target=teclado.bucle_consola, args=(recibir, asistente.salir), name="consola", daemon=True)
            hilo.start()
        while not asistente.salir.wait(0.5):
            pass
    finally:
        tts.esperar(timeout=5)
        planificador.detener()
        if voz:
            voz.detener()
        memoria.cerrar()
        logging.info("Jarvis finalizado.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
