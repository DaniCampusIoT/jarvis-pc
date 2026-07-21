import re
import unicodedata

from commands import abrir_programa, buscar_spotify, buscar_web, buscar_youtube


def normalizar(texto: str) -> str:
    texto = texto.lower().strip()
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(
        letra
        for letra in texto
        if unicodedata.category(letra) != "Mn"
    )
    texto = re.sub(r"\s+", " ", texto)
    return texto


def quitar_prefijo(texto: str, prefijos: tuple[str, ...]) -> str:
    for prefijo in prefijos:
        if texto.startswith(prefijo):
            return texto[len(prefijo):].strip()

    return ""


def ejecutar_orden(texto: str) -> tuple[str, bool]:
    orden = normalizar(texto)

    if not orden:
        return "No he entendido nada.", False

    if orden in {
        "apagate",
        "apaga jarvis",
        "detente",
        "cierra jarvis",
        "hasta luego",
        "adios",
    }:
        return "Hasta luego, carri.", True

    # Casos web directos: no son programas en apps.json.
    if orden in {
        "abre google",
        "abre el google",
        "abre navegador",
        "abre el navegador",
    }:
        return buscar_web(""), False

    if orden in {
        "abre youtube",
        "abre el youtube",
    }:
        return buscar_youtube(""), False

    if orden in {
        "abre spotify",
        "abre el spotify",
    }:
        return abrir_programa("spotify"), False

    # YouTube debe comprobarse antes de “busca”.
    video = quitar_prefijo(
        orden,
        (
            "busca en youtube ",
            "pon en youtube ",
            "busca youtube ",
            "youtube ",
        ),
    )
    if video:
        return buscar_youtube(video), False

    cancion = quitar_prefijo(
        orden,
        (
            "reproduce ",
            "reproducir ",
            "ponme ",
            "pon ",
            "escucha ",
        ),
    )
    if cancion:
        return buscar_spotify(cancion), False

    consulta = quitar_prefijo(
        orden,
        (
            "busca en google ",
            "busca ",
            "buscar ",
            "que es ",
            "quien es ",
        ),
    )
    if consulta:
        return buscar_web(consulta), False

    objetivo = quitar_prefijo(
        orden,
        ("abre ", "abrir ", "inicia ", "iniciar "),
    )
    if objetivo:
        return abrir_programa(objetivo), False

    if orden in {"hola", "hola jarvis"}:
        return "Hola, carri. Estoy listo.", False

    if orden in {"que puedes hacer", "que sabes hacer", "ayuda"}:
        return (
            "Puedes pedirme que abra una aplicación, busque algo "
            "en Google, YouTube o Spotify."
        ), False

    return (
        "No he entendido la orden. Puedes decir abre Chrome, "
        "abre Google, busca algo o reproduce una canción."
    ), False