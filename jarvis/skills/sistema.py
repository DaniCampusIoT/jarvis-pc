"""Estado del equipo, energía, volumen, procesos, red y capturas."""

from __future__ import annotations

import platform
import socket

from ..core.comandos import Resultado, comando


def _gb(b: float) -> str:
    return f"{b / 1024**3:.1f}".replace(".", ",")


@comando(
    "estado_sistema", "Informa del uso de CPU, memoria RAM, disco y batería.",
    patrones=[r"(estado del sistema|como esta el (pc|ordenador|equipo)|como va el (pc|ordenador)|estado del (pc|equipo)|memoria|cpu|cuanta memoria (hay|queda))"],
    categoria="sistema", ejemplos=["estado del sistema"],
)
def estado_sistema(ctx):
    import psutil

    cpu = psutil.cpu_percent(interval=0.5)
    ram = psutil.virtual_memory()
    disco = psutil.disk_usage("C:\\" if platform.system() == "Windows" else "/")
    texto = (
        f"CPU al {cpu:.0f} por ciento. RAM al {ram.percent:.0f} por ciento de {_gb(ram.total)} gigas. "
        f"Disco al {disco.percent:.0f} por ciento, quedan {_gb(disco.free)} gigas libres."
    )
    bateria = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    if bateria:
        texto += f" Batería al {bateria.percent:.0f} por ciento{', cargando' if bateria.power_plugged else ''}."
    from ..core.avisos_pc import TEMPORALES, _nvidia, carpeta_descargas, temperatura_cpu

    t_cpu, t_gpu, uso_gpu = temperatura_cpu(), _nvidia("temperature.gpu"), _nvidia("utilization.gpu")
    if t_cpu:
        texto += f" Procesador a {t_cpu:.0f} grados."
    if t_gpu is not None:
        texto += f" GPU al {uso_gpu or 0:.0f} por ciento y a {t_gpu:.0f} grados."
    try:
        bajando = [p.name for p in carpeta_descargas().iterdir() if p.name.lower().endswith(TEMPORALES)]
    except OSError:
        bajando = []
    if bajando:
        texto += f" Descargando: {', '.join(bajando[:3])}."
    return texto


@comando(
    "procesos_top", "Lista los procesos que más CPU o memoria consumen.",
    patrones=[r"(que (programa|proceso) (consume|gasta|esta usando) (mas|tanto)( cpu| memoria| ram)?|procesos que mas consumen|por que va lento( el (pc|ordenador))?)"],
    categoria="sistema", ejemplos=["qué programa consume más"],
)
def procesos_top(ctx, cuantos: int = 3):
    import time

    import psutil

    procs = list(psutil.process_iter(["name", "memory_percent"]))
    for p in procs:
        try:
            p.cpu_percent(None)
        except Exception:
            pass
    time.sleep(0.5)
    datos = []
    for p in procs:
        try:
            datos.append((p.info["name"], p.cpu_percent(None), p.info["memory_percent"] or 0))
        except Exception:
            continue
    datos.sort(key=lambda d: (d[1], d[2]), reverse=True)
    top = ", ".join(f"{n} con {c:.0f}% de CPU y {m:.0f}% de RAM" for n, c, m in datos[:cuantos])
    return f"Lo que más consume ahora: {top}."


@comando(
    "bloquear", "Bloquea la sesión del equipo.",
    patrones=[r"(bloquea( el (pc|equipo|ordenador)| la pantalla)?|bloquear( pc)?)"],
    categoria="sistema", ejemplos=["bloquea el PC"],
)
def bloquear(ctx):
    ctx.plataforma.bloquear()
    return "Bloqueando el equipo."


@comando(
    "suspender", "Suspende el equipo.",
    patrones=[r"(suspende( el (pc|equipo|ordenador))?|suspender( pc)?|modo suspension)"],
    categoria="sistema", peligroso=True, ejemplos=["suspende el equipo"],
)
def suspender(ctx):
    ctx.plataforma.suspender()
    return "Suspendiendo el equipo."


@comando(
    "apagar_equipo", "Apaga el ordenador con un pequeño retraso.",
    patrones=[r"(apaga|apagar) (el )?(pc|equipo|ordenador)|apagar"],
    categoria="sistema", peligroso=True, ejemplos=["apaga el PC"],
)
def apagar_equipo(ctx):
    retraso = int(ctx.aj.get("seguridad.retraso_apagado_segundos", 30))
    ctx.plataforma.apagar(retraso)
    return f"Apagando en {retraso} segundos. Di 'cancela el apagado' si cambias de opinión."


@comando(
    "reiniciar_equipo", "Reinicia el ordenador con un pequeño retraso.",
    patrones=[r"(reinicia|reiniciar) (el )?(pc|equipo|ordenador)|reiniciar"],
    categoria="sistema", peligroso=True, ejemplos=["reinicia el equipo"],
)
def reiniciar_equipo(ctx):
    retraso = int(ctx.aj.get("seguridad.retraso_apagado_segundos", 30))
    ctx.plataforma.reiniciar(retraso)
    return f"Reiniciando en {retraso} segundos. Di 'cancela el apagado' si cambias de opinión."


@comando(
    "cancelar_apagado", "Cancela un apagado o reinicio programado.",
    patrones=[r"(cancela (el )?(apagado|reinicio)|no apagues|no reinicies)"],
    categoria="sistema", prioridad=70,
)
def cancelar_apagado(ctx):
    return "Apagado cancelado." if ctx.plataforma.cancelar_apagado() else "No había ningún apagado programado."


@comando(
    "volumen", "Fija el volumen del sistema a un porcentaje (0-100).",
    parametros={"nivel": {"type": "integer", "description": "Porcentaje 0-100", "minimum": 0, "maximum": 100}},
    patrones=[r"(pon el |sube el |baja el )?volumen (al?|en) (?P<nivel>\d{1,3})( por ciento|%)?"],
    categoria="multimedia", ejemplos=["volumen al 40"],
)
def volumen(ctx, nivel: int):
    ctx.plataforma.volumen(nivel)
    return f"Volumen al {nivel} por ciento."


@comando(
    "ajustar_volumen", "Sube, baja o silencia el volumen.",
    parametros={"accion": {"type": "string", "enum": ["subir", "bajar", "silenciar"]}},
    patrones=[
        r"(?P<accion>sube|subir) (el )?volumen( un poco)?",
        r"(?P<accion>baja|bajar) (el )?volumen( un poco)?",
        r"(?P<accion>silencia|mutea|quita el sonido|silenciar)( el (audio|sonido|volumen))?",
    ],
    categoria="multimedia", ejemplos=["sube el volumen"],
)
def ajustar_volumen(ctx, accion: str):
    accion = {"sube": "subir", "baja": "bajar", "silencia": "silenciar", "mutea": "silenciar", "quita el sonido": "silenciar"}.get(accion, accion)
    if accion == "subir":
        ctx.plataforma.subir_volumen()
        return "Subo el volumen."
    if accion == "bajar":
        ctx.plataforma.bajar_volumen()
        return "Bajo el volumen."
    ctx.plataforma.silenciar()
    return "Sonido silenciado o reactivado."


@comando(
    "captura_pantalla", "Hace una captura de pantalla y la guarda en la carpeta de datos.",
    patrones=[r"(haz|hazme|toma) (una )?captura( de pantalla)?|captura de pantalla|pantallazo"],
    categoria="sistema", ejemplos=["haz una captura"],
)
def captura_pantalla(ctx):
    ruta = ctx.plataforma.captura(ctx.aj.ruta("datos") / "capturas")
    return Resultado(f"Captura guardada en {ruta.name}.", datos={"ruta": str(ruta)})


@comando(
    "info_red", "Indica la IP local y si hay conexión a Internet.",
    patrones=[r"(cual es mi ip|mi ip|hay internet|tengo internet|estado de la red|estoy conectado)"],
    categoria="sistema", ejemplos=["¿tengo internet?"],
)
def info_red(ctx):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("1.1.1.1", 80))
            ip = s.getsockname()[0]
    except OSError:
        ip = None
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=3).close()
        internet = True
    except OSError:
        internet = False
    texto = f"Tu IP local es {ip}." if ip else "No tengo IP de red."
    return texto + (" Hay conexión a Internet." if internet else " No hay conexión a Internet.")


@comando(
    "cerrar_programa", "Cierra todos los procesos cuyo nombre contenga el texto indicado.",
    parametros={"nombre": "Nombre del programa o proceso, p. ej. 'chrome'"},
    patrones=[r"(cierra|cerrar|mata|termina) (el |la )?(programa |aplicacion |app )?(?P<nombre>.+)"],
    categoria="apps", peligroso=True, ejemplos=["cierra chrome"], prioridad=40,
)
def cerrar_programa(ctx, nombre: str):
    n = ctx.plataforma.cerrar_app(nombre)
    return f"He cerrado {n} proceso{'s' if n != 1 else ''} de {nombre}." if n else f"No encuentro {nombre} abierto."


@comando(
    "ejecutar_shell", "Ejecuta un comando de terminal en el equipo del usuario y devuelve su salida. Solo si el usuario lo pide expresamente.",
    parametros={"comando": "Comando de terminal completo"},
    patrones=[r"(ejecuta|lanza) (el )?comando (?P<comando>.+)"],
    categoria="sistema", peligroso=True,
)
def ejecutar_shell(ctx, comando: str):
    if not ctx.aj.get("seguridad.permitir_shell", False):
        return Resultado("La ejecución de comandos está desactivada en la configuración (seguridad.permitir_shell).", ok=False)
    return ctx.plataforma.ejecutar_shell(comando)

