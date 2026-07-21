import re
import unicodedata

from commands import abrir_programa, buscar_spotify, buscar_web, buscar_youtube
from system_actions import (
    bloquear_pc,
    cancelar_accion_pendiente,
    cancelar_temporizador,
    confirmar_accion_pendiente,
    obtener_fecha,
    obtener_hora,
    obtener_estado_sistema,
    solicitar_apagado,
    solicitar_reinicio,
    suspender_pc,
    iniciar_temporizador,
)


def normalizar(texto: str) -> str:
    texto = texto.lower().strip()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(
        letra for letra in texto if unicodedata.category(letra) != "Mn"
    )
    texto = re.sub(r"\s+", " ", texto)
    return texto


def quitar_prefijo(texto: str, prefijos: tuple[str, ...]) -> str:
    for prefijo in prefijos:
        if texto.startswith(prefijo):
            return texto[len(prefijo):].strip()
    return ""


def _parsear_tiempo(texto: str) -> int | None:
    """
    Intenta extraer una duración en segundos desde frases como:
      '5 minutos', '30 segundos', '1 hora', '90 segundos',
      '2 horas y 30 minutos', 'un minuto'.
    Devuelve los segundos totales o None si no puede parsear.
    """
    texto = texto.strip()
    reemplazos = {
        "un ": "1 ", "una ": "1 ", "dos ": "2 ", "tres ": "3 ",
        "cuatro ": "4 ", "cinco ": "5 ", "diez ": "10 ",
        "quince ": "15 ", "veinte ": "20 ", "treinta ": "30 ",
        "cuarenta ": "40 ", "cincuenta ": "50 ",
    }
    for palabra, numero in reemplazos.items():
        texto = texto.replace(palabra, numero)

    total = 0
    encontrado = False

    m = re.search(r"(\d+)\s*hora", texto)
    if m:
        total += int(m.group(1)) * 3600
        encontrado = True

    m = re.search(r"(\d+)\s*minuto", texto)
    if m:
        total += int(m.group(1)) * 60
        encontrado = True

    m = re.search(r"(\d+)\s*segundo", texto)
    if m:
        total += int(m.group(1))
        encontrado = True

    # número suelto sin unidad → asumir minutos
    if not encontrado:
        m = re.search(r"^(\d+)$", texto.strip())
        if m:
            total = int(m.group(1)) * 60
            encontrado = True

    return total if encontrado and total > 0 else None


def ejecutar_orden(texto: str) -> tuple[str, bool]:
    orden = normalizar(texto)

    if not orden:
        return "No he entendido nada.", False

    # ── Salida ─────────────────────────────────────────────────────
    if orden in {
        "apagate", "apaga jarvis", "detente",
        "cierra jarvis", "hasta luego", "adios",
    }:
        return "Hasta luego, carri.", True

    # ── Confirmación / cancelación pendiente ───────────────────────
    if orden in {"confirma", "si confirmo", "confirmar", "adelante", "si"}:
        return confirmar_accion_pendiente(), False

    if orden in {"cancela", "cancelar", "no", "olvida"}:
        return cancelar_accion_pendiente(), False

    # ── Hora y fecha ───────────────────────────────────────────────
    if orden in {
        "que hora es", "dime la hora", "hora",
        "que hora tienes", "que horas son",
    }:
        return obtener_hora(), False

    if orden in {
        "que dia es hoy", "que fecha es hoy", "fecha",
        "dime la fecha", "que dia es",
    }:
        return obtener_fecha(), False

    # ── Estado del sistema ─────────────────────────────────────────
    if orden in {
        "estado del sistema", "como esta el pc", "como va el pc",
        "memoria", "cpu", "cuanta memoria hay", "estado del pc",
    }:
        return obtener_estado_sistema(), False

    # ── Bloqueo ────────────────────────────────────────────────────
    if orden in {
        "bloquea el pc", "bloquea el equipo", "bloquear",
        "bloquea la pantalla", "bloquear pc",
    }:
        return bloquear_pc(), False

    # ── Suspender ─────────────────────────────────────────────────
    if orden in {
        "suspende el pc", "suspende el equipo", "suspender",
        "modo suspension", "suspender pc",
    }:
        return suspender_pc(), False

    # ── Apagado / reinicio ─────────────────────────────────────────
    if orden in {
        "apaga el pc", "apaga el equipo", "apagar el pc",
        "apagar el equipo", "apagar",
    }:
        return solicitar_apagado(), False

    if orden in {
        "reinicia el pc", "reinicia el equipo", "reiniciar el pc",
        "reiniciar el equipo", "reiniciar",
    }:
        return solicitar_reinicio(), False

    if orden in {
        "cancela el apagado", "cancela apagado",
        "cancela el reinicio", "no apagues",
    }:
        return cancelar_accion_pendiente(), False

    # ── Temporizadores ─────────────────────────────────────────────
    cancelar_timer = quitar_prefijo(
        orden,
        ("cancela el temporizador", "para el temporizador",
         "cancela temporizador", "quita el temporizador"),
    )
    if cancelar_timer is not None and orden.startswith(
        ("cancela el temporizador", "para el temporizador",
         "cancela temporizador", "quita el temporizador")
    ):
        return cancelar_temporizador(), False

    prefijos_timer = (
        "pon un temporizador de ",
        "pon temporizador de ",
        "temporizador de ",
        "ponme un temporizador de ",
        "activa un temporizador de ",
        "inicia un temporizador de ",
        "cuenta atras de ",
        "cuenta regresiva de ",
        "avísame en ",
        "avisame en ",
    )
    duracion_texto = quitar_prefijo(orden, prefijos_timer)
    if duracion_texto:
        segundos = _parsear_tiempo(duracion_texto)
        if segundos:
            return iniciar_temporizador(segundos, duracion_texto), False
        return "No he entendido la duración del temporizador.", False

    # ── Web directos ───────────────────────────────────────────────
    if orden in {
        "abre google", "abre el google",
        "abre navegador", "abre el navegador",
    }:
        return buscar_web(""), False

    if orden in {"abre youtube", "abre el youtube"}:
        return buscar_youtube(""), False

    if orden in {"abre spotify", "abre el spotify"}:
        return abrir_programa("spotify"), False

    # ── YouTube ────────────────────────────────────────────────────
    video = quitar_prefijo(
        orden,
        ("busca en youtube ", "pon en youtube ",
         "busca youtube ", "youtube "),
    )
    if video:
        return buscar_youtube(video), False

    # ── Spotify ────────────────────────────────────────────────────
    cancion = quitar_prefijo(
        orden,
        ("reproduce ", "reproducir ", "ponme ", "pon ", "escucha ",
         "play "),
    )
    if cancion:
        return buscar_spotify(cancion), False

    # ── Búsqueda web ───────────────────────────────────────────────
    consulta = quitar_prefijo(
        orden,
        ("busca en google ", "busca ", "buscar ",
         "que es ", "quien es "),
    )
    if consulta:
        return buscar_web(consulta), False

    # ── Abrir aplicaciones ─────────────────────────────────────────
    objetivo = quitar_prefijo(
        orden,
        ("abre ", "abrir ", "inicia ", "iniciar "),
    )
    if objetivo:
        return abrir_programa(objetivo), False

    # ── Saludos / ayuda ────────────────────────────────────────────
    if orden in {"hola", "hola jarvis"}:
        return "Hola, carri. Estoy listo.", False

    if orden in {"que puedes hacer", "que sabes hacer", "ayuda"}:
        return (
            "Puedo decirte la hora, fecha y estado del PC. "
            "Puedo bloquear, suspender o apagar el equipo. "
            "Poner temporizadores. Abrir apps, buscar en Google, "
            "YouTube y reproducir música en Spotify."
        ), False

    return (
        "No he entendido la orden. Prueba: 'qué hora es', "
        "'temporizador de 5 minutos', 'bloquea el PC' "
        "o 'reproduce algo en Spotify'."
    ), False
