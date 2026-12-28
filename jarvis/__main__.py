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
import os
import signal
import sys
import threading
import warnings
from logging.handlers import RotatingFileHandler
from pathlib import Path

from . import __version__
from .settings import BASE_DIR, cargar_ajustes


def _configurar_logs(ajustes, verbose: bool) -> None:
    carpeta = ajustes.ruta("logs")
    carpeta.mkdir(parents=True, exist_ok=True)
    manejadores: list[logging.Handler] = [
        RotatingFileHandler(carpeta / "jarvis.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    ]
    if sys.stderr is not None:  # con pythonw no hay consola
        consola = logging.StreamHandler()
        consola.setLevel(logging.DEBUG if verbose else logging.WARNING)
        manejadores.append(consola)
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s | %(levelname)s | %(threadName)s | %(message)s",
        handlers=manejadores,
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
        ("openwakeword", "palabra de activación neuronal"), ("piper", "voz neuronal Piper"),
        ("resemblyzer", "verificación de tu voz"), ("fastembed", "memoria semántica"),
        ("pystray", "icono en la bandeja"), ("icalendar", "calendario con recurrencias"),
    ]:
        print(f"  {ok(modulo)} {modulo:15} {uso}")
    vosk = ajustes.ruta(ajustes.get("voz.vosk_modelo"))
    print(f"\nModelo Vosk: {'✔' if vosk.exists() else '✘'} {vosk}")
    print(f"Config:      {'✔' if (BASE_DIR / 'config.yaml').exists() else '· (por defecto)'} config.yaml")
    print(f"Rutinas:     {'✔' if ajustes.ruta('rutinas').exists() else '·'} {ajustes.ruta('rutinas')}")
    piper = ajustes.ruta(ajustes.get("tts.piper_modelo"))
    print(f"Voz Piper:   {'✔' if piper.exists() else '·'} {piper}")
    print(f"IA:          {ajustes.get('ia.proveedor')}")
    print(f"Perfil:      {ajustes.get('perfil_activo') or 'por defecto'} · disponibles: {', '.join(ajustes.get('perfiles') or {}) or 'ninguno'}")


def probar_voz(ajustes) -> int:
    """Prueba cada motor de voz por separado y dice qué falla."""
    from .io.tts import MotorPiper, MotorPyttsx3

    funciona = False
    for clase in (MotorPiper, MotorPyttsx3):
        try:
            motor = clase(ajustes)
            print(f"{clase.nombre}: hablando…", flush=True)
            motor.decir(f"Hola, soy Jarvis. Esta es la voz {clase.nombre}.")
            print(f"  ✔ {clase.nombre} ha terminado. Si no has oído nada, revisa la salida de audio del sistema.")
            funciona = True
        except Exception as error:
            print(f"  ✘ {clase.nombre}: {type(error).__name__}: {error}")
    preferido = ajustes.get("tts.motor", "auto")
    print(f"Motor configurado (tts.motor): {preferido}. En auto se usa Piper si funciona; si no, pyttsx3.")
    return 0 if funciona else 1


def _silenciar_gtk() -> None:
    """GTK 3 avisa en consola si GTK_MODULES pide «atk-bridge», que ya trae integrado: se quita de la lista."""
    modulos = [m for m in os.environ.get("GTK_MODULES", "").split(":") if m and m != "atk-bridge"]
    if modulos:
        os.environ["GTK_MODULES"] = ":".join(modulos)
    else:
        os.environ.pop("GTK_MODULES", None)
    os.environ.setdefault("NO_AT_BRIDGE", "1")


def main(argv: list[str] | None = None) -> int:
    _silenciar_gtk()
    parser = argparse.ArgumentParser(prog="jarvis", description="Asistente de escritorio por voz y teclado.")
    parser.add_argument("--solo-texto", action="store_true", help="sin micrófono ni voz")
    parser.add_argument("--sin-voz", action="store_true", help="no hablar (solo texto en pantalla)")
    parser.add_argument("--sin-ia", action="store_true", help="solo reglas locales")
    parser.add_argument("--perfil", help="perfil de config.yaml (trabajo, casa...)")
    parser.add_argument("--enviar", metavar="ORDEN", help="envía una orden a un Jarvis en marcha")
    parser.add_argument("--diagnostico", action="store_true", help="comprueba la instalación")
    parser.add_argument("--probar-voz", action="store_true", help="dice una frase de prueba por los altavoces")
    parser.add_argument("--instalar-autoarranque", action="store_true", help="arrancar Jarvis al iniciar sesión")
    parser.add_argument("--quitar-autoarranque", action="store_true")
    parser.add_argument("--conectar", choices=["google", "github"], help="conecta una cuenta (abre el navegador)")
    parser.add_argument("--navegador", nargs="?", const="https://www.google.com", metavar="URL",
                        help="abre el navegador de Jarvis para que inicies sesión en tus webs")
    parser.add_argument("--config", type=Path, help="ruta a config.yaml")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    ajustes = cargar_ajustes(args.config, args.perfil)
    if args.diagnostico:
        diagnostico(ajustes)
        return 0
    if args.probar_voz:
        return probar_voz(ajustes)
    if args.conectar == "google":
        from .skills.google import conectar

        print(conectar(ajustes.ruta("datos")))
        return 0
    if args.navegador:
        from .core.navegador import Navegador, SinNavegador

        try:
            Navegador(ajustes).sesion_manual(args.navegador)
        except SinNavegador as error:
            print(error)
            return 1
        print("Sesiones guardadas en data/navegador_sesion.json (solo en tu equipo).")
        return 0
    if args.conectar == "github":
        import shutil
        import subprocess

        if shutil.which("gh"):
            return subprocess.call(["gh", "auth", "login", "--web"])
        print("Instala GitHub CLI (https://cli.github.com) y repite, o pon GITHUB_TOKEN=... en .env.")
        return 1
    if args.instalar_autoarranque or args.quitar_autoarranque:
        from . import instalar

        if args.instalar_autoarranque:
            print(f"Autoarranque instalado: {instalar.instalar(args.perfil or '')}")
        else:
            ruta = instalar.quitar()
            print(f"Autoarranque quitado: {ruta}" if ruta else "No estaba instalado.")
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
    # onnxruntime avisa de que no hay GPU (CUDA) aunque use la CPU sin problema.
    warnings.filterwarnings("ignore", message=".*CUDAExecutionProvider.*")
    logging.info("Iniciando Jarvis %s (perfil: %s)", __version__, ajustes.get("perfil_activo") or "por defecto")

    from . import skills  # noqa: F401  (registra comandos)
    from .core.asistente import Asistente
    from .core.memoria import Memoria
    from .core.monitor import Monitor
    from .core.planificador import Planificador
    from .io import teclado
    from .io.tts import Voz
    from .skills.rutinas import cargar_rutinas

    _cargar_plugins(BASE_DIR / "plugins")

    tts = Voz(ajustes, activada=ajustes.get("tts.activado", True) and not (args.solo_texto or args.sin_voz))

    def salida(texto: str) -> None:
        print(f"\rJarvis › {texto}\n", flush=True)
        tts.decir(texto)

    def mostrar(texto: str) -> None:
        print(f"\rJarvis › {texto}\n", flush=True)

    memoria = Memoria(ajustes.ruta("datos") / "jarvis.db")
    asistente = Asistente(ajustes, memoria, salida=salida, con_ia=not args.sin_ia, mostrar=mostrar)
    asistente.servicios["tts"] = tts
    if tts.activada and ajustes.get("tts.streaming", True):
        asistente.hablar_fragmento = tts.decir

    planificador = Planificador(asistente)
    asistente.servicios["planificador"] = planificador
    monitor = Monitor(asistente)
    asistente.servicios["monitor"] = monitor
    from .core.vigilante import VigilanteGoogle

    vigilante = VigilanteGoogle(asistente)
    asistente.servicios["vigilante_google"] = vigilante

    # Memoria semántica (en segundo plano: el modelo puede tardar en cargar)
    if ajustes.get("memoria_semantica.activada", True):
        def _cargar_semantica():
            from .ia.semantica import MemoriaSemantica

            try:
                semantica = MemoriaSemantica(asistente.aj, asistente.memoria)
                asistente.servicios["memoria_semantica"] = semantica
                n = semantica.sincronizar()
                logging.info("Memoria semántica lista (%d textos nuevos indexados).", n)
            except Exception:
                logging.exception("Memoria semántica no disponible")

        threading.Thread(target=_cargar_semantica, name="semantica", daemon=True).start()

    def recargar_perfil(_perfil: str) -> None:
        cargar_rutinas(asistente)
        asistente.agente.herramientas = asistente.registro.herramientas()

    asistente.al_cambiar_perfil.append(recargar_perfil)
    recargar_perfil(asistente.perfil)
    planificador.iniciar()
    if ajustes.get("eventos.activados", True):
        monitor.iniciar()
    vigilante.iniciar()  # no hace nada hasta que conectes Google
    if ajustes.get("ausente.activado", True):
        from .core.ausente import ModoAusente

        asistente.servicios["ausente"] = ModoAusente(asistente)
        asistente.servicios["ausente"].iniciar()
    if ajustes.get("portapapeles.historial", True):
        from .core.portapapeles import HistorialPortapapeles

        asistente.servicios["portapapeles"] = HistorialPortapapeles(asistente.plataforma)
        asistente.servicios["portapapeles"].iniciar()
    from .skills.resumen import al_arrancar

    al_arrancar(asistente)
    from .skills.documentos import indexar_en_segundo_plano

    indexar_en_segundo_plano(asistente)
    from .skills.mantenimiento import servicio as mantenimiento

    mantenimiento(asistente).iniciar()
    from .skills.navegador import vigilante as vigilancias

    vigilancias(asistente).iniciar()

    from .io.voz_entrada import fin_de_conversacion

    def recibir(texto: str, origen: str) -> None:
        por_voz = origen in {"voz", "atajo", "seguimiento"}
        if por_voz and voz is not None:
            identificador = asistente.servicios.get("verificador_voz")
            anterior = asistente.hablante
            if identificador is not None and identificador.identifica and voz.ultimo_audio is not None:
                try:
                    asistente.hablante = identificador.identificar(voz.ultimo_audio)[0]
                except Exception:
                    logging.exception("Identificando la voz")
                    asistente.hablante = None
                # En la conversación continua solo se sigue a quien estaba hablando
                # (la tele o alguien de fondo no cuela órdenes sin palabra de activación).
                if origen == "seguimiento" and anterior and asistente.hablante != anterior:
                    logging.info("Seguimiento ignorado: habla %s y la conversación era con %s.", asistente.hablante, anterior)
                    asistente.hablante = anterior
                    return
        if por_voz:
            quien = asistente.hablante if asistente.hablante and asistente.hablante != ajustes.get("nombre_usuario") else "tú"
            print(f"\r{quien} (voz) › {texto}", flush=True)
        if por_voz and origen == "seguimiento" and fin_de_conversacion(texto):
            asistente.decir("De nada." if "gracias" in texto.lower() else "Vale.")
            return
        asistente.procesar(texto, origen)
        if voz is not None and por_voz and not fin_de_conversacion(texto):
            voz.abrir_seguimiento()

    # Voz
    voz = None
    if not args.solo_texto and ajustes.get("voz.activada", True):
        from .io.voz_entrada import EntradaVoz

        voz = EntradaVoz(ajustes, tts, recibir, al_activar=lambda: tts.decir("¿Sí?"))
        if voz.preparar():
            voz.iniciar()
            asistente.servicios["voz"] = voz
            from .ia.hablante import VerificadorVoz

            asistente.servicios["verificador_voz"] = VerificadorVoz(ajustes)
        else:
            voz = None

    # Atajos globales
    def silenciar():
        tts.silenciada = not tts.silenciada
        tts.parar()

    acciones = {
        "escuchar": (voz.escuchar_ya if voz else lambda: teclado.pedir_texto(recibir)),
        "escribir": lambda: teclado.pedir_texto(recibir),
        "silenciar": silenciar,
        "panel": lambda: asistente.procesar("abre el panel", "avatar", hablar=False),
        "actualizar": lambda: asistente.procesar("actualízate", "avatar"),
        "dictar": lambda: asistente.procesar("dicta", "avatar"),
        "fin_dictado": lambda: asistente.procesar("fin del dictado", "avatar"),
    }
    asistente.servicios["acciones"] = acciones
    teclado.iniciar_atajos(ajustes, acciones)

    # API local y panel
    if ajustes.get("api.activada", True):
        from .io.api_local import iniciar_api

        iniciar_api(ajustes.ruta("datos"), lambda t, o: asistente.procesar(t, o), int(ajustes.get("api.puerto", 8765)), asistente)

    # Telegram
    from .io.telegram import BotTelegram

    bot = BotTelegram(ajustes, lambda t, o: asistente.procesar(t, o, hablar=False))
    bot.asistente = asistente
    asistente.servicios["telegram"] = bot
    if bot.iniciar():
        asistente.al_notificar.append(bot.avisar)
        asistente.servicios["telegram"] = bot

    # Bandeja
    bandeja = None
    if ajustes.get("bandeja.activada", True):
        from .io.bandeja import Bandeja

        bandeja = Bandeja(asistente, acciones)
        if not bandeja.iniciar():
            bandeja = None

    # Avatar flotante (burbuja con la mascota): proceso aparte que lee el estado de la API local.
    avatar = None
    if ajustes.get("avatar.activado", True) and ajustes.get("api.activada", True):
        from .io.avatar import lanzar_avatar

        avatar = lanzar_avatar(ajustes)
        asistente.servicios["avatar"] = avatar
        asistente.servicios["lanzar_avatar"] = lambda: lanzar_avatar(ajustes)

    nombre = ajustes.get("nombre_usuario")
    aviso = f"Jarvis listo, {nombre}."
    if voz and voz.wake_disponible:
        aviso += " Di 'oye Jarvis' cuando me necesites."
    asistente.decir(aviso)
    print(f"Atajos: escuchar {ajustes.get('atajos.escuchar')} · escribir {ajustes.get('atajos.escribir')} · silenciar {ajustes.get('atajos.silenciar')}")

    def al_interrumpir(*_):
        if asistente.salir.is_set():  # segundo Ctrl+C: salida inmediata
            os._exit(130)
        print("\nCerrando Jarvis… (Ctrl+C otra vez para forzar)", flush=True)
        asistente.salir.set()

    signal.signal(signal.SIGINT, al_interrumpir)
    try:
        if teclado.hay_terminal():
            hilo = threading.Thread(target=teclado.bucle_consola, args=(recibir, asistente.salir), name="consola", daemon=True)
            hilo.start()
        while not asistente.salir.wait(0.5):
            pass
    finally:
        tts.esperar(timeout=3)
        planificador.detener()
        monitor.detener()
        vigilante.detener()
        bot.detener()
        if bandeja:
            bandeja.detener()
        avatar = asistente.servicios.get("avatar")
        if avatar is not None and avatar.poll() is None:
            avatar.terminate()
        if voz:
            voz.detener()
        asistente.memoria.cerrar()
        logging.info("Jarvis finalizado.")
        logging.shutdown()
        sys.stdout.flush()
        if asistente.reiniciar:
            from .core.autoactualizar import reiniciar_proceso

            reiniciar_proceso()
        # Algunas librerías (bandeja, audio) dejan hilos vivos que impedirían
        # cerrar el proceso y dejarían ocupado el puerto de la API.
        os._exit(0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
