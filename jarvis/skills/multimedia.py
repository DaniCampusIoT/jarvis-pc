"""Control multimedia genérico (cualquier reproductor) y Spotify."""

from __future__ import annotations

import logging
import os
import re
import urllib.parse

from ..core.comandos import comando


@comando(
    "control_multimedia", "Controla el reproductor activo: pausar/reanudar, siguiente o anterior.",
    parametros={"accion": {"type": "string", "enum": ["play_pause", "siguiente", "anterior"]}},
    patrones=[
        r"(?P<accion>pausa|pausar|para la musica|continua|reanuda|play|sigue)( la musica| la cancion)?",
        r"(?P<accion>siguiente|pasa|salta)( cancion| tema| esta)?",
        r"(?P<accion>anterior|atras)( cancion| tema)?",
    ],
    categoria="multimedia", ejemplos=["pausa", "siguiente canción"], prioridad=65,
)
def control_multimedia(ctx, accion: str):
    mapa = {"siguiente": "siguiente", "pasa": "siguiente", "salta": "siguiente", "anterior": "anterior", "atras": "anterior"}
    accion = mapa.get(accion, "play_pause" if accion not in {"siguiente", "anterior"} else accion)
    ctx.plataforma.multimedia(accion)
    return {"play_pause": "Hecho.", "siguiente": "Siguiente.", "anterior": "Anterior."}[accion]


def _spotify(ctx):
    valores = [os.getenv(v, "") for v in ("SPOTIPY_CLIENT_ID", "SPOTIPY_CLIENT_SECRET", "SPOTIPY_REDIRECT_URI")]
    if not all(valores) or any(re.search(r"pega_|_aqui|^tu_|xxxx", v, re.I) for v in valores):
        raise RuntimeError("Faltan las credenciales de Spotify en el archivo .env.")
    import spotipy
    from spotipy.oauth2 import SpotifyOAuth

    cache = ctx.aj.ruta("datos") / ".spotify_cache"
    auth = SpotifyOAuth(scope="user-read-playback-state user-modify-playback-state", cache_path=str(cache), open_browser=True)
    if not cache.exists():
        # La primera autorización espera al navegador: nunca en el hilo que atiende (Telegram, voz) para no bloquearlo.
        import threading

        if not getattr(_spotify, "_autorizando", False):
            _spotify._autorizando = True

            def autorizar():
                try:
                    auth.get_access_token(as_dict=False)
                except Exception as error:
                    logging.warning("Autorización de Spotify sin completar: %s", error)
                finally:
                    _spotify._autorizando = False

            threading.Thread(target=autorizar, name="spotify-auth", daemon=True).start()
        raise RuntimeError("autorizacion pendiente")
    return spotipy.Spotify(auth_manager=auth)


@comando(
    "spotify", "Busca y reproduce en Spotify una canción, artista, álbum o playlist.",
    parametros={
        "consulta": "Qué reproducir",
        "tipo": {"type": "string", "enum": ["track", "artist", "album", "playlist"], "description": "Tipo de búsqueda"},
    },
    patrones=[
        r"(reproduce|reproducir|ponme|pon|escucha|play) (la )?(?P<tipo>playlist|lista) (?P<consulta>.+)",
        r"(reproduce|reproducir|ponme|pon|escucha|play) (?P<tipo>musica de|algo de|canciones de) (?P<consulta>.+)",
        r"(reproduce|reproducir|ponme|pon|escucha|play) (?P<consulta>.+?)( en spotify)?",
    ],
    categoria="multimedia", ejemplos=["pon música de Queen", "reproduce Bohemian Rhapsody"], prioridad=20,
)
def spotify(ctx, consulta: str, tipo: str = ""):
    consulta = re.sub(r"\s+en spotify$", "", consulta.strip(), flags=re.I)
    tipo = {"lista": "playlist", "musica de": "artist", "algo de": "artist", "canciones de": "artist"}.get(tipo, tipo or "track")
    try:
        sp = _spotify(ctx)
        res = sp.search(q=consulta, type=tipo, limit=1, market=ctx.aj.get("spotify.mercado", "ES"))
        items = res.get(f"{tipo}s", {}).get("items", [])
        if not items:
            return f"No he encontrado {consulta} en Spotify."
        item = items[0]
        dispositivos = sp.devices().get("devices", [])
        activo = next((d for d in dispositivos if d["is_active"]), dispositivos[0] if dispositivos else None)
        if activo is None:
            ctx.plataforma.abrir_url("spotify:")
            return "Abre Spotify y reproduce cualquier cosa una vez; después vuelve a pedírmelo."
        if tipo == "track":
            sp.start_playback(device_id=activo["id"], uris=[item["uri"]])
            autores = ", ".join(a["name"] for a in item["artists"])
            return f"Reproduciendo {item['name']}, de {autores}."
        sp.start_playback(device_id=activo["id"], context_uri=item["uri"])
        return f"Reproduciendo {item['name']}."
    except RuntimeError as error:
        if "autorizacion pendiente" in str(error):
            return ("Te he abierto el navegador para que autorices a Jarvis en Spotify (solo la primera vez). "
                    "Cuando aceptes, vuelve a pedírmelo.")
        if "credenciales" not in str(error):
            raise
        ctx.plataforma.abrir_url("spotify:search:" + urllib.parse.quote(consulta))
        return (f"Te he abierto la búsqueda de {consulta} en Spotify. Para que lo reproduzca yo directamente, "
                "añade las credenciales de Spotify en .env.")
    except Exception as error:
        logging.exception("Spotify: %s", error)
        return "No he podido controlar Spotify. Necesitas Premium, la app abierta y la autorización hecha."
