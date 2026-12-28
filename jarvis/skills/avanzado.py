"""Visión de pantalla, voz del usuario, modos de contexto, perfiles y memoria semántica."""

from __future__ import annotations

import re

from ..core.comandos import Resultado, comando


# ── pantalla ──────────────────────────────────────────────────────
ORIGENES_VOZ = {"voz", "atajo", "seguimiento"}
# El modelo de visión (sobre todo el local) no recibe la personalidad de Jarvis: se le dice aquí cómo contestar.
BREVE_VOZ = ("Responde en español en dos o tres frases cortas, sin listas, títulos ni negritas: se va a leer en voz alta. "
             "Contesta a lo que se pregunta; no describas toda la pantalla si no hace falta ni añadas conclusiones.")
CENTRADO = "Responde en español y céntrate en lo que se pregunta."


def sin_formato(texto: str) -> str:
    """Quita el Markdown que se cuele (negritas, títulos, viñetas) para que la voz no lo lea."""
    texto = re.sub(r"\*\*|__|`", "", texto)
    texto = re.sub(r"(?m)^\s*(#+\s*|[-*•]\s+|\d+[.)]\s+)", "", texto)
    return re.sub(r"\s*\n+\s*", " ", texto).strip()


@comando(
    "ver_pantalla", "Hace una captura de la pantalla y la analiza con IA para responder una pregunta sobre lo que se ve "
    "(qué pone, resumir la página abierta, explicar un error, traducir...).",
    parametros={"pregunta": "Qué quiere saber el usuario sobre la pantalla"},
    patrones=[
        r"(?P<pregunta>(que (pone|hay|ves|sale) (aqui|en (la|mi) pantalla)|que estoy viendo|describe (la|mi) pantalla).*)",
        r"(?P<pregunta>(resume|resumeme|explica|explicame|traduce|traduceme|lee|leeme) (esta|la) (pagina|pantalla|ventana|web|error|mensaje).*)",
    ],
    categoria="ia", ejemplos=["¿qué pone aquí?", "resume esta página"], prioridad=72,
)
def ver_pantalla(ctx, pregunta: str = "Describe lo que hay en la pantalla"):
    ruta = ctx.plataforma.captura(ctx.aj.ruta("datos") / "capturas")
    por_voz = getattr(ctx, "origen_actual", "") in ORIGENES_VOZ
    try:
        respuesta = ctx.agente.ver_imagen(ruta, f"{pregunta}\n\n{BREVE_VOZ if por_voz else CENTRADO}")
        return sin_formato(respuesta) if por_voz else respuesta
    finally:
        if not ctx.aj.get("ia.guardar_capturas", False):
            ruta.unlink(missing_ok=True)


# ── voz del usuario ───────────────────────────────────────────────
@comando(
    "entrenar_voz", "Aprende la voz del usuario para que solo él pueda confirmar acciones sensibles por voz.",
    patrones=[r"(aprende|entrena|registra|memoriza) mi voz"],
    categoria="seguridad", para_ia=False, ejemplos=["aprende mi voz"],
)
def entrenar_voz(ctx):
    muestras = _grabar_muestras(ctx, "Di en voz alta")
    if isinstance(muestras, Resultado):
        return muestras
    ctx.servicios["verificador_voz"].entrenar(muestras)
    for m in muestras:
        m.unlink(missing_ok=True)
    return "Listo, ya reconozco tu voz. Solo tú podrás confirmar acciones sensibles hablando."


def _grabar_muestras(ctx, inicio: str):
    verificador = ctx.servicios.get("verificador_voz")
    voz = ctx.servicios.get("voz")
    if verificador is None or not verificador.disponible:
        return Resultado("Necesito el paquete resemblyzer para aprender voces (pip install resemblyzer).", ok=False)
    if voz is None or ctx.origen_actual not in {"voz", "atajo", "seguimiento"}:
        return Resultado("Pídemelo por voz para que pueda escuchar.", ok=False)
    tts = ctx.servicios["tts"]
    frases = [
        f"{inicio}: Jarvis, enciende las luces del salón.",
        "Ahora: mañana tengo una reunión a las nueve.",
        "Y por último: me gusta escuchar música mientras trabajo.",
    ]
    muestras = []
    for i, frase in enumerate(frases):
        tts.decir(frase)
        ruta = voz.grabar_muestra(ctx.aj.ruta("datos") / f"muestra_voz_{i}.wav")
        if ruta is None:
            return Resultado("No he oído bien. Probemos otra vez más tarde.", ok=False)
        muestras.append(ruta)
    return muestras


@comando(
    "aprender_voz_persona", "Aprende la voz de otra persona de casa para saber quién habla.",
    parametros={"persona": "Nombre de la persona"},
    patrones=[r"(aprende|entrena|registra|memoriza) la voz de (?P<persona>.+)"],
    categoria="seguridad", para_ia=False, ejemplos=["aprende la voz de Ana"], prioridad=76,
)
def aprender_voz_persona(ctx, persona: str):
    nombre = persona.strip().rstrip(".").title()
    muestras = _grabar_muestras(ctx, f"{nombre}, di en voz alta")
    if isinstance(muestras, Resultado):
        return muestras
    ctx.servicios["verificador_voz"].entrenar_persona(nombre, muestras)
    for m in muestras:
        m.unlink(missing_ok=True)
    return f"Encantado, {nombre}. Ya reconozco tu voz."


@comando(
    "quien_habla", "Dice de quién es la voz que acaba de hablar y qué voces conoce.",
    patrones=[r"(quien soy|quien esta hablando|quien te habla|me reconoces|sabes quien soy)",
              r"(que voces conoces|a quien conoces|que personas conoces)"],
    categoria="seguridad", para_ia=False, prioridad=75,
)
def quien_habla(ctx):
    verificador = ctx.servicios.get("verificador_voz")
    if verificador is None or not verificador.disponible or not verificador.personas():
        return "Aún no conozco ninguna voz. Di «aprende mi voz» o «aprende la voz de Ana»."
    conocidas = verificador.personas()
    lista = ", ".join(conocidas)
    if ctx.origen_actual not in {"voz", "atajo", "seguimiento"}:
        return f"Conozco {len(conocidas)} voces: {lista}."
    if ctx.hablante:
        return f"Eres {ctx.hablante}." if ctx.hablante != verificador.nombre_duenyo else f"Eres tú, {ctx.hablante}."
    return f"No reconozco tu voz. Conozco a: {lista}."


@comando(
    "olvidar_voz_persona", "Olvida la voz de otra persona.",
    parametros={"persona": "Nombre de la persona"},
    patrones=[r"(olvida|borra) la voz de (?P<persona>.+)"],
    categoria="seguridad", para_ia=False, prioridad=76,
)
def olvidar_voz_persona(ctx, persona: str):
    verificador = ctx.servicios.get("verificador_voz")
    olvidada = verificador.olvidar_persona(persona.strip().rstrip(".")) if verificador is not None and verificador.disponible else None
    return f"He olvidado la voz de {olvidada}." if olvidada else f"No conocía la voz de {persona}."


@comando(
    "para_de_hablar", "Corta lo que está diciendo Jarvis.",
    patrones=[r"(para|calla|vale para|para ya|ya vale|basta|stop|para de hablar|deja de hablar)( jarvis)?"],
    categoria="basico", para_ia=False, prioridad=79,
)
def para_de_hablar(ctx):
    tts = ctx.servicios.get("tts")
    if tts is not None:
        tts.interrumpir()
        tts.reanudar()
    return Resultado("", datos={"silencioso": True})


@comando(
    "olvidar_voz", "Borra la huella de voz del usuario.",
    patrones=[r"(olvida|borra) mi voz"],
    categoria="seguridad", para_ia=False, prioridad=75,
)
def olvidar_voz(ctx):
    verificador = ctx.servicios.get("verificador_voz")
    if verificador is not None:
        verificador.borrar()
    return "He borrado tu huella de voz."


# ── modos de contexto ─────────────────────────────────────────────
@comando(
    "modo", "Cambia el modo de Jarvis: normal, no molestar, reunión (no habla ni escucha la palabra de activación) o juego.",
    parametros={"modo": {"type": "string", "enum": ["normal", "no_molestar", "reunion", "juego"]}},
    patrones=[r"(activa el |pon el |modo )?(?P<modo>no molestar|reunion|juego|normal)( activado)?",
              r"(activa el |pon el )?modo (?P<modo>no molestar|reunion|juego|normal)"],
    categoria="contexto", ejemplos=["modo no molestar"], prioridad=78,
)
def modo(ctx, modo: str):
    modo = modo.replace(" ", "_")
    monitor = ctx.servicios.get("monitor")
    if monitor is not None:
        monitor.fijar_situacion(modo, manual=True)
    else:
        ctx.situacion = modo
    textos = {
        "normal": "Modo normal.",
        "no_molestar": "No molestar activado: solo notificaciones, sin voz.",
        "reunion": "Modo reunión: no hablaré ni escucharé la palabra de activación. Usa el atajo si me necesitas.",
        "juego": "Modo juego: nada de sugerencias hasta que termines.",
    }
    return textos[modo]


# ── perfiles ──────────────────────────────────────────────────────
@comando(
    "cambiar_perfil", "Cambia de perfil (p. ej. trabajo o casa): cada uno tiene sus ajustes, rutinas, memoria y permisos.",
    parametros={"perfil": "Nombre del perfil, o 'ninguno' para el perfil por defecto"},
    patrones=[r"(cambia al|cambia a|usa el|activa el|pasa al) perfil (de )?(?P<perfil>.+)", r"perfil (de )?(?P<perfil>.+)"],
    categoria="contexto", para_ia=False, ejemplos=["cambia al perfil trabajo"], prioridad=79,
)
def cambiar_perfil(ctx, perfil: str):
    return ctx.cambiar_perfil(perfil)


@comando(
    "ver_perfiles", "Lista los perfiles disponibles y el activo.",
    patrones=[r"(que perfiles (hay|tengo)|mis perfiles|en que perfil estoy|perfil actual)"],
    categoria="contexto", prioridad=80,
)
def ver_perfiles(ctx):
    perfiles = list((ctx.aj.get("_base", {}) or {}).get("perfiles", {}) or {})
    lista = ", ".join(perfiles) if perfiles else "ninguno definido"
    return f"Perfil activo: {ctx.perfil}. Disponibles: {lista}."


# ── memoria semántica ─────────────────────────────────────────────
@comando(
    "buscar_recuerdos", "Busca por significado en las notas, datos recordados y conversaciones pasadas con el usuario.",
    parametros={"consulta": "Qué buscar"},
    patrones=[r"(que te dije|que hablamos|que apunte|busca en mis notas|busca en tu memoria|te acuerdas de lo) (sobre |de |del |de la )?(?P<consulta>.+)"],
    categoria="memoria", ejemplos=["¿qué te dije sobre el viaje?"], prioridad=71,
)
def buscar_recuerdos(ctx, consulta: str):
    semantica = ctx.servicios.get("memoria_semantica")
    if semantica is None:
        return "La memoria semántica está desactivada."
    hallados = semantica.buscar(consulta, k=4, minimo=0.15)
    if not hallados:
        return f"No recuerdo nada sobre {consulta}."
    nombres = {"nota": "nota", "dato": "dato", "conversacion": "conversación", "tarea": "tarea"}
    return "Esto es lo que tengo: " + "; ".join(f"({nombres.get(r.tipo, r.tipo)}) {r.texto}" for r in hallados) + "."


# ── panel ─────────────────────────────────────────────────────────
@comando(
    "abrir_panel", "Abre el panel web de Jarvis (historial, hábitos, rutinas, tareas).",
    patrones=[r"(abre|muestrame|ensename) (el |tu )?(panel|dashboard|configuracion de jarvis)"],
    categoria="basico", ejemplos=["abre el panel"], prioridad=77,
)
def abrir_panel(ctx):
    from ..io.api_local import url_panel

    if not ctx.aj.get("api.activada", True):
        return "El panel está desactivado (api.activada en config.yaml)."
    ctx.plataforma.abrir_url(url_panel(ctx.aj.ruta("datos"), int(ctx.aj.get("api.puerto", 8765))))
    return "Abriendo el panel."


# ── avatar flotante ───────────────────────────────────────────────
@comando(
    "avatar", "Muestra u oculta el avatar flotante de Jarvis (la burbuja con la mascota).",
    parametros={"accion": {"type": "string", "enum": ["muestra", "oculta"]}},
    patrones=[r"(?P<accion>muestra|ensena|saca|pon|oculta|esconde|quita) (el |la |tu )?(avatar|burbuja|mascota|muneco)"],
    categoria="sistema", ejemplos=["muestra el avatar", "oculta el avatar"], prioridad=72,
)
def avatar(ctx, accion: str):
    actual = ctx.servicios.get("avatar")
    vivo = actual is not None and actual.poll() is None
    if accion in {"oculta", "esconde", "quita"}:
        if vivo:
            actual.terminate()
        return "Avatar oculto." if vivo else "El avatar ya estaba oculto."
    if vivo:
        return "El avatar ya está en pantalla."
    lanzar = ctx.servicios.get("lanzar_avatar")
    nuevo = lanzar() if lanzar else None
    if nuevo is None:
        return Resultado("No puedo mostrar el avatar: hace falta un escritorio y PySide6 "
                         "(.venv/bin/pip install PySide6-Essentials).", ok=False)
    ctx.servicios["avatar"] = nuevo
    return "Ahí lo tienes. Clic para hablar, arrástralo para moverlo, doble clic abre el panel."


# ── actualizarse a sí mismo ───────────────────────────────────────
@comando(
    "actualizar_jarvis", "Busca una versión nueva de Jarvis en GitHub y, si la hay, la descarga, la instala y se reinicia.",
    patrones=[r"actualizate", r"actualiza(te)? (a )?jarvis", r"(busca|comprueba|hay) (si hay )?(alguna |una )?(nueva version|actualizacion(es)?) (de jarvis|tuya|tuyas|del asistente)",
              r"(hay|tienes) (una )?(nueva )?version nueva( de jarvis)?", r"tienes actualizaciones"],
    categoria="sistema", ejemplos=["actualízate", "busca actualizaciones de Jarvis"], prioridad=74, para_ia=False,
)
def actualizar_jarvis(ctx):
    from ..core.autoactualizar import Autoactualizador, lanzar

    auto = ctx.servicios.setdefault("autoactualizador", Autoactualizador())
    if not auto.disponible():
        return Resultado("Esta copia de Jarvis no se instaló con git, así que no puedo actualizarla sola.", ok=False)
    if not lanzar(ctx):
        return "Ya me estoy actualizando."
    return "Busco actualizaciones. Si hay una versión nueva, la instalo y me reinicio."
