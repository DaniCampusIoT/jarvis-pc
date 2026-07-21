"""
system_actions.py
=================
Acciones del sistema operativo para Jarvis.

Reglas de seguridad:
  - Bloqueo: inmediato, sin confirmación.
  - Suspensión: inmediata, sin confirmación.
  - Apagado / reinicio: devuelven una frase de confirmación pendiente;
    la acción real solo se ejecuta al llamar a apagar_confirmado() /
    reiniciar_confirmado().
  - Cancelar apagado: inmediato.
  - Temporizadores: uno activo por sesión; reemplazable.
  - Hora / fecha / estado: solo lectura, sin riesgo.
"""

import ctypes
import logging
import subprocess
import threading
from datetime import datetime

# ─── Estado interno ───────────────────────────────────────────────
_confirmacion_pendiente: str | None = None  # "apagar" | "reiniciar" | None
_timer_activo: threading.Timer | None = None
_timer_callback = None  # se inyecta desde main.py


def registrar_callback_timer(fn) -> None:
    """Permite que main.py reciba la notificación del temporizador."""
    global _timer_callback
    _timer_callback = fn


# ─── Hora y fecha ─────────────────────────────────────────────────

def obtener_hora() -> str:
    ahora = datetime.now()
    return f"Son las {ahora.strftime('%H:%M')}."


def obtener_fecha() -> str:
    ahora = datetime.now()
    dias = [
        "lunes", "martes", "miércoles", "jueves",
        "viernes", "sábado", "domingo",
    ]
    meses = [
        "", "enero", "febrero", "marzo", "abril", "mayo", "junio",
        "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre",
    ]
    dia_semana = dias[ahora.weekday()]
    return (
        f"Hoy es {dia_semana}, {ahora.day} de {meses[ahora.month]} "
        f"de {ahora.year}."
    )


# ─── Estado del sistema ───────────────────────────────────────────

def obtener_estado_sistema() -> str:
    """Devuelve uso de CPU, RAM y disco principal."""
    try:
        import psutil
        cpu = psutil.cpu_percent(interval=0.5)
        ram = psutil.virtual_memory()
        disco = psutil.disk_usage("/")
        return (
            f"CPU al {cpu:.0f} por ciento. "
            f"RAM: {ram.percent:.0f} por ciento usado de "
            f"{ram.total // (1024**3)} gigabytes. "
            f"Disco: {disco.percent:.0f} por ciento ocupado."
        )
    except ImportError:
        return "Instala psutil para consultar el estado del sistema."
    except Exception as error:
        logging.exception("Error leyendo estado del sistema: %s", error)
        return "No he podido leer el estado del sistema."


# ─── Bloqueo y energía ────────────────────────────────────────────

def bloquear_pc() -> str:
    """Bloquea la pantalla inmediatamente."""
    ctypes.windll.user32.LockWorkStation()
    logging.info("PC bloqueado.")
    return "Bloqueando el equipo."


def suspender_pc() -> str:
    """Suspende el equipo inmediatamente."""
    try:
        subprocess.run(
            ["rundll32.exe", "powrprof.dll,SetSuspendState", "0", "1", "0"],
            check=True,
        )
        logging.info("PC suspendido.")
        return "Suspendiendo el equipo."
    except Exception as error:
        logging.exception("Error al suspender: %s", error)
        return "No he podido suspender el equipo."


def solicitar_apagado() -> str:
    """Devuelve frase de confirmación sin ejecutar nada todavía."""
    global _confirmacion_pendiente
    _confirmacion_pendiente = "apagar"
    return "¿Seguro que quieres apagar el equipo? Di confirma o cancela."


def solicitar_reinicio() -> str:
    """Devuelve frase de confirmación sin ejecutar nada todavía."""
    global _confirmacion_pendiente
    _confirmacion_pendiente = "reiniciar"
    return "¿Seguro que quieres reiniciar el equipo? Di confirma o cancela."


def confirmar_accion_pendiente() -> str:
    """Ejecuta la acción de apagado/reinicio si hay una pendiente."""
    global _confirmacion_pendiente
    accion = _confirmacion_pendiente
    _confirmacion_pendiente = None

    if accion == "apagar":
        try:
            subprocess.run(["shutdown", "/s", "/t", "30"], check=True)
            logging.info("Apagado programado en 30 s.")
            return "Apagando en 30 segundos. Di cancela el apagado si cambias de opinión."
        except Exception as error:
            logging.exception("Error al apagar: %s", error)
            return "No he podido programar el apagado."

    elif accion == "reiniciar":
        try:
            subprocess.run(["shutdown", "/r", "/t", "30"], check=True)
            logging.info("Reinicio programado en 30 s.")
            return "Reiniciando en 30 segundos. Di cancela el apagado si cambias de opinión."
        except Exception as error:
            logging.exception("Error al reiniciar: %s", error)
            return "No he podido programar el reinicio."

    return "No hay ninguna acción pendiente de confirmar."


def cancelar_accion_pendiente() -> str:
    """Cancela la confirmación pendiente o el apagado programado por shutdown."""
    global _confirmacion_pendiente
    _confirmacion_pendiente = None
    # Intenta también cancelar un shutdown ya lanzado.
    result = subprocess.run(
        ["shutdown", "/a"],
        capture_output=True,
        text=True,
    )
    if result.returncode == 0:
        logging.info("Apagado/reinicio cancelado.")
        return "Apagado cancelado."
    return "Acción cancelada."


# ─── Temporizadores ───────────────────────────────────────────────

def _disparar_timer(etiqueta: str) -> None:
    global _timer_activo
    _timer_activo = None
    logging.info("Temporizador '%s' completado.", etiqueta)
    if _timer_callback:
        _timer_callback(f"Temporizador completado: {etiqueta}.")


def iniciar_temporizador(segundos: int, etiqueta: str = "") -> str:
    """Crea un temporizador. Cancela el anterior si existía."""
    global _timer_activo

    if _timer_activo is not None:
        _timer_activo.cancel()
        _timer_activo = None
        logging.info("Temporizador anterior cancelado.")

    if not etiqueta:
        etiqueta = f"{segundos} segundos"

    _timer_activo = threading.Timer(
        segundos, _disparar_timer, args=(etiqueta,)
    )
    _timer_activo.daemon = True
    _timer_activo.start()

    # Frase legible de duración
    if segundos >= 3600:
        h = segundos // 3600
        m = (segundos % 3600) // 60
        duracion = f"{h} hora{'s' if h > 1 else ''}"
        if m:
            duracion += f" y {m} minutos"
    elif segundos >= 60:
        m = segundos // 60
        s = segundos % 60
        duracion = f"{m} minuto{'s' if m > 1 else ''}"
        if s:
            duracion += f" y {s} segundos"
    else:
        duracion = f"{segundos} segundo{'s' if segundos != 1 else ''}"

    logging.info("Temporizador iniciado: %s s (%s).", segundos, etiqueta)
    return f"Temporizador de {duracion} iniciado."


def cancelar_temporizador() -> str:
    global _timer_activo
    if _timer_activo is not None:
        _timer_activo.cancel()
        _timer_activo = None
        logging.info("Temporizador cancelado manualmente.")
        return "Temporizador cancelado."
    return "No hay ningún temporizador activo."
