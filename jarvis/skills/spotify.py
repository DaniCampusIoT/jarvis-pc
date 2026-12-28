"""
Spotify a fondo por su API, todo por reglas (sin IA): qué suena, me gusta, cola, algo parecido, aleatorio y
repetir, volumen, tus listas y favoritas, añadir a una lista o crearla, cambiar de dispositivo, adelantar,
lo que más escuchas, lo de antes, seguir al artista, el disco o más del artista, temporizador de sueño y
el enlace para compartir.
"""

from __future__ import annotations

import difflib
import logging
import random
import re
import threading

from ..core.comandos import Resultado, comando, normalizar
from . import multimedia as mm

_AUTORIZA = "Te he abierto el navegador para que autorices a Jarvis en Spotify. Cuando aceptes, vuelve a pedírmelo."


class _SinDispositivo(Exception):
    pass


def _con(ctx, fn):
    """Ejecuta fn(sp) y traduce los fallos típicos de Spotify a frases."""
    try:
        return fn(mm._spotify(ctx))
    except RuntimeError as error:
        if "autorizacion pendiente" in str(error):
            return _AUTORIZA
        if "credenciales" in str(error):
            return Resultado("Para eso tengo que estar conectado a Spotify: pon tus credenciales en el archivo .env.", ok=False)
        return Resultado(str(error), ok=False)
    except _SinDispositivo:
        ctx.plataforma.abrir_url("spotify:")
        return Resultado("Te abro Spotify: dale al play una vez y vuelve a pedírmelo.", ok=False)
    except Exception as error:
        estado = getattr(error, "http_status", None)
        motivo = str(getattr(error, "reason", "") or error)
        if estado == 404 or "NO_ACTIVE_DEVICE" in motivo:
            ctx.plataforma.abrir_url("spotify:")
            return Resultado("No hay ningún Spotify activo. Te lo abro: dale al play y vuelve a pedírmelo.", ok=False)
        if estado == 403 or "PREMIUM" in motivo:
            return Resultado("Eso necesita Spotify Premium.", ok=False)
        logging.exception("Spotify: %s", error)
        return Resultado("Spotify no me ha dejado hacerlo ahora.", ok=False)


def _dispositivo(sp, exigir: bool = True):
    ds = sp.devices().get("devices", [])
    d = next((d for d in ds if d.get("is_active")), ds[0] if ds else None)
    if d is None and exigir:
        raise _SinDispositivo
    return d


def _actual(sp):
    ahora = sp.current_playback() or {}
    item = ahora.get("item")
    if not item:
        raise RuntimeError("Ahora mismo no suena nada en Spotify.")
    return item, ahora


def _autores(item) -> str:
    return ", ".join(a["name"] for a in item.get("artists", []))


def _parecido(a: str, b: str) -> float:
    c = lambda t: re.sub(r"[^a-z0-9]", "", normalizar(t))  # noqa: E731
    a, b = c(a), c(b)
    return 1.0 if a and a == b else difflib.SequenceMatcher(None, a, b).ratio() + (0.2 if a and a in b else 0)


def _mis_listas(sp, maximo: int = 200) -> list[dict]:
    listas, desde = [], 0
    while desde < maximo:
        pagina = sp.current_user_playlists(limit=50, offset=desde)
        listas += [x for x in pagina.get("items", []) if x]
        if not pagina.get("next"):
            break
        desde += 50
    return listas


def mi_lista_parecida(sp, nombre: str, minimo: float = 0.8):
    try:
        listas = _mis_listas(sp)
    except Exception:
        return None
    mejor = max(listas, key=lambda x: _parecido(nombre, x["name"]), default=None)
    return mejor if mejor and _parecido(nombre, mejor["name"]) >= minimo else None


def _reproducir(sp, uris=None, contexto=None, aleatorio=None):
    d = _dispositivo(sp)
    if aleatorio is not None:
        sp.shuffle(aleatorio, device_id=d["id"])
    if contexto:
        sp.start_playback(device_id=d["id"], context_uri=contexto)
    else:
        sp.start_playback(device_id=d["id"], uris=uris)


def _buscar_cancion(sp, consulta: str, mercado: str = "ES"):
    items = sp.search(q=consulta, type="track", limit=5, market=mercado).get("tracks", {}).get("items", [])
    return next((i for i in items if i), None)


def ahora_suena_texto(ctx) -> str | None:
    """Para «¿qué suena?»: con Spotify conectado da canción, artista, disco y si está en tus me gusta."""
    if not mm.configurado():
        return None
    try:
        sp = mm._spotify(ctx)
        item, ahora = _actual(sp)
    except Exception:
        return None
    disco = item.get("album", {})
    anio = (disco.get("release_date") or "")[:4]
    texto = f"Suena «{item['name']}», de {_autores(item)}" + (f" (disco {disco['name']}, {anio})" if disco.get("name") else "") + "."
    try:
        if sp.current_user_saved_tracks_contains([item["id"]])[0]:
            texto += " Ya está en tus me gusta."
    except Exception:
        pass
    return texto if ahora.get("is_playing", True) else texto.replace("Suena", "Está en pausa", 1)


# ── órdenes ──────────────────────────────────────────────────────────────────

@comando(
    "spotify_me_gusta", "Guarda en tus me gusta de Spotify la canción que suena, o la quita.",
    parametros={"accion": {"type": "string", "enum": ["guarda", "quita"]}},
    patrones=[r"(?P<accion>me gusta|guarda|guardame|dale (a )?me gusta( a)?|añade a (mis )?(favoritos|me gusta)|anade a (mis )?(favoritos|me gusta)) "
              r"(esta|la|esa) cancion( que suena)?",
              r"(?P<accion>me gusta esta|me encanta esta( cancion)?|dale like|like a esta( cancion)?|guarda esta en (mis )?me gusta)",
              r"(?P<accion>quita|borra|elimina) (esta cancion |esta |la cancion )?de (mis )?(me gusta|favoritos)",
              r"(?P<accion>ya no me gusta)( esta cancion)?"],
    categoria="multimedia", ejemplos=["me gusta esta canción", "quita esta canción de me gusta"], prioridad=70,
)
def spotify_me_gusta(ctx, accion: str):
    quitar = accion.startswith(("quita", "borra", "elimina", "ya no"))

    def hacer(sp):
        item, _ = _actual(sp)
        if quitar:
            sp.current_user_saved_tracks_delete([item["id"]])
            return f"Quitada de tus me gusta: {item['name']}."
        sp.current_user_saved_tracks_add([item["id"]])
        return f"Guardada en tus me gusta: {item['name']}, de {_autores(item)}."
    return _con(ctx, hacer)


@comando(
    "spotify_cola", "Añade una canción a la cola de Spotify, sin cortar la que suena.",
    parametros={"consulta": "canción (y artista) que añadir"},
    patrones=[r"(añade|anade|mete|pon|agrega) (?P<consulta>.+?) (a|en) la cola",
              r"(pon|reproduce) (despues|a continuacion|luego|al acabar esta|cuando acabe esta) (?P<consulta>.+)"],
    categoria="multimedia", ejemplos=["añade Wonderwall a la cola", "pon después Bohemian Rhapsody"], prioridad=70,
)
def spotify_cola(ctx, consulta: str):
    def hacer(sp):
        item = _buscar_cancion(sp, consulta, ctx.aj.get("spotify.mercado", "ES"))
        if item is None:
            return Resultado(f"No encuentro {consulta} en Spotify.", ok=False)
        sp.add_to_queue(item["uri"], device_id=_dispositivo(sp)["id"])
        return f"En la cola: {item['name']}, de {_autores(item)}."
    return _con(ctx, hacer)


@comando(
    "spotify_parecido", "Pone música parecida a la que suena (o más del mismo artista o del mismo disco).",
    parametros={"que": {"type": "string", "enum": ["parecido", "artista", "disco"]}},
    patrones=[r"(pon |ponme )?(?P<que>algo|musica|canciones) (parecid[ao]s?|similar(es)?|del (mismo )?estilo|como (esto|esta))( a (esto|esta( cancion)?))?",
              r"(pon |ponme )?(mas )?(?P<que>radio)( de (esta cancion|esto))?|mas como (esto|esta)",
              r"(pon |ponme )?mas (canciones )?de (?P<que>este artista|esta artista|este grupo|esta banda|este cantante|esta cantante)",
              r"(pon |ponme )?(el |todo el )?(?P<que>disco|album)( entero| completo)?( de esta cancion| de esto)?"],
    categoria="multimedia", ejemplos=["pon algo parecido", "pon más de este artista", "pon el disco entero"], prioridad=70,
)
def spotify_parecido(ctx, que: str = "parecido"):
    def hacer(sp):
        item, _ = _actual(sp)
        artista = item["artists"][0]
        if que in {"disco", "album"}:
            _reproducir(sp, contexto=item["album"]["uri"], aleatorio=False)
            return f"Pongo el disco {item['album']['name']}."
        if que.startswith(("este", "esta")):
            top = sp.artist_top_tracks(artista["id"], country=ctx.aj.get("spotify.mercado", "ES")).get("tracks", [])
            _reproducir(sp, uris=[t["uri"] for t in top] or None, contexto=None if top else artista["uri"])
            return f"Pongo lo mejor de {artista['name']}."
        try:  # recomendaciones: Spotify las cerró a las apps nuevas, así que hay plan B
            uris = [t["uri"] for t in sp.recommendations(seed_tracks=[item["id"]], limit=30).get("tracks", [])]
        except Exception:
            uris = []
        if uris:
            _reproducir(sp, uris=uris)
            return f"Pongo música parecida a {item['name']}."
        listas = sp.search(q=f"{artista['name']} radio", type="playlist", limit=5).get("playlists", {}).get("items", [])
        lista = next((x for x in listas if x), None)
        if lista:
            _reproducir(sp, contexto=lista["uri"], aleatorio=True)
            return f"Pongo la lista {lista['name']}, parecida a {artista['name']}."
        _reproducir(sp, contexto=artista["uri"], aleatorio=True)
        return f"Pongo más de {artista['name']}."
    return _con(ctx, hacer)


@comando(
    "spotify_modo", "Aleatorio y repetición en Spotify.",
    parametros={"accion": {"type": "string", "enum": ["aleatorio", "sin aleatorio", "repite cancion", "repite lista", "sin repetir"]}},
    patrones=[r"(activa|pon|mezcla) (el |en )?(modo )?(?P<accion>aleatorio)|(?P<accion2>mezcla) (la musica|las canciones)",
              r"(quita|desactiva) (el )?(modo )?(?P<accion3>aleatorio)",
              r"(?P<accion4>repite|repetir|pon en bucle|bucle) (esta|la) cancion|repite esta",
              r"(?P<accion5>repite|repetir) (la lista|el disco|todo|la playlist)",
              r"(quita|desactiva) (la )?(?P<accion6>repeticion|el bucle)|no repitas|deja de repetir"],
    categoria="multimedia", ejemplos=["activa el aleatorio", "repite esta canción", "quita la repetición"], prioridad=70,
)
def spotify_modo(ctx, accion: str = "", accion2: str = "", accion3: str = "", accion4: str = "", accion5: str = "", accion6: str = ""):
    if accion3:
        modo = "sin aleatorio"
    elif accion or accion2:
        modo = "aleatorio"
    elif accion4:
        modo = "repite cancion"
    elif accion5:
        modo = "repite lista"
    else:
        modo = "sin repetir"

    def hacer(sp):
        d = _dispositivo(sp)["id"]
        if "aleatorio" in modo:
            sp.shuffle(modo == "aleatorio", device_id=d)
            return "Aleatorio activado." if modo == "aleatorio" else "Aleatorio desactivado."
        sp.repeat({"repite cancion": "track", "repite lista": "context"}.get(modo, "off"), device_id=d)
        return {"repite cancion": "Repito esta canción.", "repite lista": "Repito la lista."}.get(modo, "Sin repetición.")
    return _con(ctx, hacer)


@comando(
    "spotify_volumen", "Cambia el volumen de Spotify (no el del sistema).",
    parametros={"nivel": "0-100, o sube/baja"},
    patrones=[r"(pon )?(el )?volumen de spotify (al |a |en )?(?P<nivel>\d{1,3})( por ciento|%)?",
              r"spotify al (?P<nivel>\d{1,3})( por ciento|%)?",
              r"(?P<nivel>sube|baja) (el volumen de )?spotify"],
    categoria="multimedia", ejemplos=["volumen de spotify al 30", "baja spotify"], prioridad=70,
)
def spotify_volumen(ctx, nivel: str):
    def hacer(sp):
        d = _dispositivo(sp)
        if nivel.isdigit():
            n = int(nivel)
        else:
            n = (d.get("volume_percent") or 50) + (15 if nivel == "sube" else -15)
        n = max(0, min(100, n))
        sp.volume(n, device_id=d["id"])
        return f"Spotify al {n} %."
    return _con(ctx, hacer)


@comando(
    "spotify_mis_listas", "Pone una de tus listas de Spotify, tus me gusta o tus más escuchadas.",
    parametros={"nombre": "nombre de tu lista, o 'me gusta', 'favoritas del mes', 'favoritas de siempre'"},
    patrones=[r"(pon|ponme|reproduce) (mi|la mia) (lista|playlist) (?P<nombre>.+)",
              r"(pon|ponme|reproduce) (?P<nombre>mis me gusta|mis canciones (guardadas|favoritas)|mis favoritas|"
              r"mis favoritas (de este mes|del mes|de siempre|de este ano)|lo que mas escucho|mis mas escuchadas)",
              r"(?P<nombre>que listas tengo|cuales son mis listas|mis listas)( de spotify)?"],
    categoria="multimedia", ejemplos=["pon mi lista Gimnasio", "pon mis me gusta", "pon mis favoritas del mes"], prioridad=70,
)
def spotify_mis_listas(ctx, nombre: str):
    def hacer(sp):
        if "listas" in nombre:
            listas = _mis_listas(sp, 100)
            return ("Tus listas: " + ", ".join(x["name"] for x in listas[:15]) + ("…" if len(listas) > 15 else "") + "."
                    if listas else "No tienes listas en Spotify.")
        if "me gusta" in nombre or "guardadas" in nombre:
            uris = [x["track"]["uri"] for x in sp.current_user_saved_tracks(limit=50).get("items", []) if x.get("track")]
            if not uris:
                return "Aún no tienes canciones en me gusta."
            random.shuffle(uris)
            _reproducir(sp, uris=uris)
            return "Pongo tus me gusta, mezcladas."
        if nombre.startswith(("mis favoritas", "lo que mas", "mis mas")):
            plazo = "short_term" if "mes" in nombre else "long_term" if "siempre" in nombre else "medium_term"
            uris = [t["uri"] for t in sp.current_user_top_tracks(limit=40, time_range=plazo).get("items", [])]
            if not uris:
                return "Spotify aún no sabe cuáles son tus favoritas."
            _reproducir(sp, uris=uris)
            return {"short_term": "Pongo tus favoritas de este mes.", "long_term": "Pongo tus favoritas de siempre."}.get(
                plazo, "Pongo tus más escuchadas.")
        lista = mi_lista_parecida(sp, nombre, 0.6)
        if lista is None:
            return Resultado(f"No tienes ninguna lista que se parezca a «{nombre}».", ok=False)
        _reproducir(sp, contexto=lista["uri"])
        return f"Pongo tu lista {lista['name']}."
    return _con(ctx, hacer)


@comando(
    "spotify_a_lista", "Añade la canción que suena a una de tus listas, o crea una lista nueva.",
    parametros={"accion": {"type": "string", "enum": ["añade", "crea"]}, "nombre": "nombre de la lista"},
    patrones=[r"(?P<accion>añade|anade|mete|guarda|agrega) (esta cancion|esto|la cancion|esta) (a|en) (la |mi )?(lista|playlist) (?P<nombre>.+)",
              r"(?P<accion>crea|crear|haz) (una |la )?(nueva )?(playlist|lista de (reproduccion|spotify|musica))( llamada| que se llame)? (?P<nombre>.+?)"
              r"(?P<con> con esta( cancion)?)?",
              r"(?P<accion>crea|crear|haz) (una |la )?(nueva )?lista( llamada| que se llame)? (?P<nombre>.+?)(?P<con> con esta( cancion)?)"],
    categoria="multimedia", ejemplos=["añade esta canción a la lista Gimnasio", "crea la lista Viaje con esta canción"], prioridad=70,
)
def spotify_a_lista(ctx, accion: str, nombre: str, con: str = ""):
    crear = accion in {"crea", "crear", "haz"}

    def hacer(sp):
        if crear:
            yo = sp.current_user()["id"]
            lista = sp.user_playlist_create(yo, nombre.strip().capitalize(), public=False, description="Creada por Jarvis")
            if con:
                item, _ = _actual(sp)
                sp.playlist_add_items(lista["id"], [item["uri"]])
                return f"Lista «{lista['name']}» creada con {item['name']}."
            return f"Lista «{lista['name']}» creada."
        lista = mi_lista_parecida(sp, nombre, 0.6)
        if lista is None:
            return Resultado(f"No tienes ninguna lista «{nombre}». Di «crea la lista {nombre} con esta canción».", ok=False)
        item, _ = _actual(sp)
        sp.playlist_add_items(lista["id"], [item["uri"]])
        return f"Añadida {item['name']} a {lista['name']}."
    return _con(ctx, hacer)


_TIPOS = {"movil": "smartphone", "telefono": "smartphone", "ordenador": "computer", "pc": "computer", "portatil": "computer",
          "altavoz": "speaker", "tele": "tv", "television": "tv", "tablet": "tablet", "coche": "automobile", "consola": "gameconsole"}


@comando(
    "spotify_dispositivo", "Pasa la música de Spotify a otro dispositivo (móvil, altavoz, tele...) o dice cuáles hay.",
    parametros={"disp": "nombre o tipo del dispositivo"},
    patrones=[r"(pasa|pon|cambia|lleva|manda|mueve) (la musica|spotify|esto|la cancion) (a|al|en) (el |la |mi )?(?P<disp>.+)",
              r"(escuchar?|sigue|seguir) (la musica |escuchando )?en (el |la |mi )?(?P<disp>movil|telefono|ordenador|pc|portatil|altavoz|tele|television|tablet|coche|consola)",
              r"(?P<disp>que dispositivos|en que dispositivos|donde puedo poner la musica)( de spotify)?( hay| tengo)?"],
    categoria="multimedia", ejemplos=["pasa la música al móvil", "pon spotify en el altavoz del salón"], prioridad=66,
)
def spotify_dispositivo(ctx, disp: str):
    def hacer(sp):
        ds = sp.devices().get("devices", [])
        if "dispositivos" in disp or disp.startswith("donde"):
            return ("Spotify está en: " + ", ".join(d["name"] + (" (sonando)" if d.get("is_active") else "") for d in ds) + "."
                    if ds else "No veo ningún dispositivo con Spotify abierto.")
        tipo = _TIPOS.get(disp.split()[0])
        d = max(ds, key=lambda d: (_parecido(disp, d["name"]) + (1 if tipo and d.get("type", "").lower() == tipo else 0)), default=None)
        if d is None or (_parecido(disp, d["name"]) < 0.5 and not (tipo and d.get("type", "").lower() == tipo)):
            nombres = ", ".join(x["name"] for x in ds)
            return Resultado(f"No veo «{disp}» con Spotify abierto." + (f" Tengo: {nombres}." if nombres else ""), ok=False)
        sp.transfer_playback(d["id"], force_play=True)
        return f"La música sigue en {d['name']}."
    return _con(ctx, hacer)


_NUM = {"un": 1, "uno": 1, "medio": 0.5, "dos": 2, "tres": 3, "cinco": 5, "diez": 10, "quince": 15, "veinte": 20, "treinta": 30,
        "cuarenta": 40, "cuarenta y cinco": 45, "sesenta": 60, "noventa": 90}


def _cantidad(n: str) -> float:
    return float(n) if n.replace(".", "", 1).isdigit() else _NUM.get(n, 0)


@comando(
    "spotify_saltar", "Adelanta o retrocede en la canción que suena, o la vuelve a empezar.",
    parametros={"sentido": {"type": "string", "enum": ["adelanta", "retrocede", "principio"]}, "n": "cantidad", "unidad": "segundos/minutos"},
    patrones=[r"(?P<sentido>adelanta|avanza|salta|retrocede|atrasa|vuelve( atras)?|rebobina) (?P<n>\d+|un|uno|medio|dos|tres|cinco|diez|quince|veinte|treinta|cuarenta|sesenta|noventa)"
              r" (?P<unidad>segundos?|minutos?)( atras)?",
              r"(?P<sentido>vuelve al principio|desde el principio|empieza (la cancion )?de nuevo|otra vez esta( cancion)?|desde el inicio)"],
    categoria="multimedia", ejemplos=["adelanta 30 segundos", "vuelve 10 segundos", "empieza la canción de nuevo"], prioridad=70,
)
def spotify_saltar(ctx, sentido: str, n: str = "0", unidad: str = "segundos"):
    def hacer(sp):
        item, ahora = _actual(sp)
        if not n or n == "0" or not unidad or sentido.startswith(("vuelve al", "desde", "empieza", "otra")):
            sp.seek_track(0)
            return "Desde el principio."
        ms = int(_cantidad(n) * (60000 if unidad.startswith("minuto") else 1000))
        atras = sentido.startswith(("retrocede", "atrasa", "vuelve", "rebobina"))
        pos = max(0, min(item["duration_ms"] - 1000, (ahora.get("progress_ms") or 0) + (-ms if atras else ms)))
        sp.seek_track(pos)
        return f"Al {pos // 60000}:{pos // 1000 % 60:02d}."
    return _con(ctx, hacer)


@comando(
    "spotify_estadisticas", "Lo que más escuchas en Spotify (artistas o canciones) y lo que sonó antes.",
    parametros={"que": {"type": "string", "enum": ["artistas", "canciones", "recientes", "antes"]}},
    patrones=[r"(que es )?lo que mas escucho|que (?P<que>artistas|canciones) (es lo que mas )?escucho( mas)?|"
              r"mis (?P<que2>artistas|canciones) (favorit[oa]s|mas escuchad[oa]s)",
              r"(?P<recientes>que (he escuchado|ha sonado) (hoy|ultimamente)|lo ultimo que he escuchado)",
              r"(?P<antes>(cual|que) (era|fue) la cancion (de antes|anterior)|que (cancion )?sonaba antes)"],
    categoria="multimedia", ejemplos=["¿qué es lo que más escucho?", "¿qué canción sonaba antes?"], prioridad=66,
)
def spotify_estadisticas(ctx, que: str = "", que2: str = "", recientes: str = "", antes: str = ""):
    modo = "antes" if antes else "recientes" if recientes else (que or que2 or "artistas")

    def hacer(sp):
        if modo in {"antes", "recientes"}:
            items = sp.current_user_recently_played(limit=10).get("items", [])
            if not items:
                return "Spotify no tiene nada reciente."
            if modo == "antes":
                t = items[0]["track"]
                return f"Antes sonaba «{t['name']}», de {_autores(t)}."
            vistos = list(dict.fromkeys(f"{x['track']['name']} ({x['track']['artists'][0]['name']})" for x in items))
            return "Últimamente: " + "; ".join(vistos[:6]) + "."
        if modo == "canciones":
            top = sp.current_user_top_tracks(limit=5, time_range="short_term").get("items", [])
            return ("Tus canciones del último mes: " + "; ".join(f"{t['name']} ({t['artists'][0]['name']})" for t in top) + "."
                    if top else "Spotify aún no tiene tus estadísticas.")
        top = sp.current_user_top_artists(limit=5, time_range="medium_term").get("items", [])
        return "Lo que más escuchas: " + ", ".join(a["name"] for a in top) + "." if top else "Spotify aún no tiene tus estadísticas."
    return _con(ctx, hacer)


@comando(
    "spotify_seguir", "Sigue en Spotify al artista que suena.",
    patrones=[r"(sigue|seguir|empieza a seguir) a (este|esta|ese|esa) (artista|grupo|banda|cantante)|sigue a quien canta"],
    categoria="multimedia", ejemplos=["sigue a este artista"], prioridad=70,
)
def spotify_seguir(ctx):
    def hacer(sp):
        item, _ = _actual(sp)
        artista = item["artists"][0]
        sp.user_follow_artists([artista["id"]])
        return f"Ahora sigues a {artista['name']}."
    return _con(ctx, hacer)


@comando(
    "spotify_compartir", "Da el enlace de Spotify de la canción que suena (y lo copia al portapapeles).",
    patrones=[r"(pasame|dame|copia|mandame|comparte|envia(me)?) (el )?(enlace|link)( de spotify)? (de )?(esta|la) cancion|comparte esta cancion"],
    categoria="multimedia", ejemplos=["pásame el enlace de esta canción"], prioridad=70,
)
def spotify_compartir(ctx):
    def hacer(sp):
        item, _ = _actual(sp)
        enlace = item.get("external_urls", {}).get("spotify", "")
        try:
            ctx.plataforma.portapapeles_escribir(enlace)
        except Exception:
            pass
        return f"«{item['name']}», de {_autores(item)}: {enlace}"
    return _con(ctx, hacer)


@comando(
    "spotify_sueno", "Para la música de Spotify dentro de N minutos (temporizador de sueño), bajando el volumen al final.",
    parametros={"minutos": "minutos"},
    patrones=[r"(para|apaga|pausa|quita) (la musica|spotify) (en|dentro de) (?P<minutos>\d+|cinco|diez|quince|veinte|treinta|cuarenta|sesenta|noventa) minutos?",
              r"temporizador de (sueno|musica|spotify) (de )?(?P<minutos>\d+|cinco|diez|quince|veinte|treinta|cuarenta|sesenta|noventa)( minutos?)?",
              r"(?P<minutos2>no pares) la musica"],
    categoria="multimedia", ejemplos=["para la música en 30 minutos"], prioridad=70,
)
def spotify_sueno(ctx, minutos: str = "", minutos2: str = ""):
    minutos = "cancela" if minutos2 else minutos
    anterior = ctx.servicios.pop("spotify_sueno", None)
    if anterior:
        anterior.set()
    if minutos == "cancela":
        return "Temporizador de música cancelado." if anterior else "No había temporizador de música."
    espera = _cantidad(minutos) * 60
    if espera <= 0:
        return Resultado("¿En cuántos minutos?", ok=False)
    cancelar = ctx.servicios["spotify_sueno"] = threading.Event()

    def bajar_y_parar():
        if cancelar.wait(max(0, espera - 60)):
            return
        try:
            sp = mm._spotify(ctx)
            d = _dispositivo(sp, exigir=False)
            inicial = (d or {}).get("volume_percent") or 50
            for paso in range(1, 7):  # el último minuto, bajando poco a poco
                if cancelar.wait(10):
                    return
                sp.volume(max(0, inicial - inicial * paso // 6))
            sp.pause_playback()
            sp.volume(inicial)
        except Exception as error:
            logging.warning("Temporizador de música: %s", error)
        finally:
            ctx.servicios.pop("spotify_sueno", None)

    threading.Thread(target=bajar_y_parar, name="spotify-sueno", daemon=True).start()
    return f"Paro la música dentro de {int(espera // 60)} minutos."
