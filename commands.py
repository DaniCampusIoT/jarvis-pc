import json
import logging
import subprocess
import urllib.parse
import webbrowser
import os

import spotipy
from dotenv import load_dotenv
from spotipy.oauth2 import SpotifyOAuth

from config import APPS_FILE, BASE_DIR

load_dotenv(BASE_DIR / ".env")

from pathlib import Path

from config import APPS_FILE


def cargar_apps() -> dict:
    """Carga la lista de programas autorizados."""
    try:
        with APPS_FILE.open("r", encoding="utf-8") as archivo:
            apps = json.load(archivo)

        if not isinstance(apps, dict):
            raise ValueError("apps.json debe contener un objeto JSON.")

        return {nombre.lower().strip(): ruta for nombre, ruta in apps.items()}

    except FileNotFoundError:
        logging.error("No existe apps.json.")
        return {}
    except (json.JSONDecodeError, ValueError) as error:
        logging.error("apps.json no es válido: %s", error)
        return {}


def abrir_programa(nombre: str) -> str:
    """Abre solo programas incluidos en apps.json."""
    apps = cargar_apps()
    nombre = nombre.lower().strip()

    if nombre not in apps:
        return f"No tengo autorizado abrir {nombre}."

    ruta = Path(apps[nombre])

    if not ruta.exists():
        logging.error("No existe la ruta de %s: %s", nombre, ruta)
        return f"No encuentro la instalación de {nombre}."

    try:
        subprocess.Popen([str(ruta)])
        logging.info("Programa abierto: %s", nombre)
        return f"Abriendo {nombre}."
    except OSError as error:
        logging.exception("No se pudo abrir %s: %s", nombre, error)
        return f"No he podido abrir {nombre}."


def buscar_web(consulta: str) -> str:
    consulta = consulta.strip()

    if not consulta:
        webbrowser.open("https://www.google.com", new=2)
        logging.info("Google abierto.")
        return "Abriendo Google."

    url = "https://www.google.com/search?q=" + urllib.parse.quote_plus(consulta)
    webbrowser.open(url, new=2)
    logging.info("Búsqueda web: %s", consulta)
    return f"Buscando {consulta}."


def buscar_youtube(consulta: str) -> str:
    consulta = consulta.strip()

    if not consulta:
        webbrowser.open("https://www.youtube.com", new=2)
        logging.info("YouTube abierto.")
        return "Abriendo YouTube."

    url = "https://www.youtube.com/results?search_query="
    webbrowser.open(url + urllib.parse.quote_plus(consulta), new=2)
    logging.info("Búsqueda YouTube: %s", consulta)
    return f"Buscando {consulta} en YouTube."

def _cliente_spotify() -> spotipy.Spotify:
    client_id = os.getenv("SPOTIPY_CLIENT_ID")
    client_secret = os.getenv("SPOTIPY_CLIENT_SECRET")
    redirect_uri = os.getenv("SPOTIPY_REDIRECT_URI")

    if not all((client_id, client_secret, redirect_uri)):
        raise RuntimeError(
            "Faltan las credenciales de Spotify en el archivo .env."
        )

    auth_manager = SpotifyOAuth(
        client_id=client_id,
        client_secret=client_secret,
        redirect_uri=redirect_uri,
        scope=(
            "user-read-playback-state "
            "user-modify-playback-state"
        ),
        cache_path=str(BASE_DIR / ".spotify_cache"),
        open_browser=True,
    )

    return spotipy.Spotify(auth_manager=auth_manager)


def buscar_spotify(cancion: str) -> str:
    """
    Busca la mejor coincidencia y la reproduce en Spotify Desktop.
    Requiere Spotify Premium y un dispositivo activo.
    """
    cancion = cancion.strip()

    if not cancion:
        return "Dime qué canción quieres reproducir."

    try:
        spotify = _cliente_spotify()

        resultados = spotify.search(
            q=cancion,
            type="track",
            limit=5,
            market="ES",
        )

        pistas = resultados.get("tracks", {}).get("items", [])

        if not pistas:
            return f"No he encontrado {cancion} en Spotify."

        pista = pistas[0]
        titulo = pista["name"]
        artistas = ", ".join(artista["name"] for artista in pista["artists"])

        dispositivos = spotify.devices().get("devices", [])
        dispositivo_activo = next(
            (dispositivo for dispositivo in dispositivos if dispositivo["is_active"]),
            None,
        )

        if dispositivo_activo is None:
            return (
                "Abre Spotify Desktop y reproduce o pausa cualquier "
                "canción una vez. Luego vuelve a pedírmelo."
            )

        spotify.start_playback(uris=[pista["uri"]])

        logging.info(
            "Reproducción Spotify: %s — %s | URI: %s",
            titulo,
            artistas,
            pista["uri"],
        )

        return f"Reproduciendo {titulo}, de {artistas}."

    except Exception as error:
        logging.exception("Error controlando Spotify: %s", error)

        return (
            "No he podido controlar Spotify. Comprueba que tienes "
            "Premium, Spotify Desktop abierto y la autorización hecha."
        )