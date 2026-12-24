"""Visión de pantalla, voz del usuario, modos de contexto, perfiles y memoria semántica."""

from __future__ import annotations

from ..core.comandos import Resultado, comando


# ── pantalla ──────────────────────────────────────────────────────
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
    try:
        return ctx.agente.ver_imagen(ruta, pregunta)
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
    verificador = ctx.servicios.get("verificador_voz")
    voz = ctx.servicios.get("voz")
    if verificador is None or not verificador.disponible:
        return Resultado("Necesito el paquete resemblyzer para aprender tu voz.", ok=False)
    if voz is None or ctx.origen_actual not in {"voz", "atajo", "seguimiento"}:
        return Resultado("Pídemelo por voz para que pueda escucharte.", ok=False)
    tts = ctx.servicios["tts"]
    frases = [
        "Di en voz alta: Jarvis, enciende las luces del salón.",
        "Ahora: mañana tengo una reunión a las nueve.",
        "Y por último: me gusta escuchar música mientras trabajo.",
    ]
    muestras = []
    for i, frase in enumerate(frases):
        tts.decir(frase)
        ruta = voz.grabar_muestra(ctx.aj.ruta("datos") / f"muestra_voz_{i}.wav")
        if ruta is None:
            return Resultado("No te he oído bien. Probemos otra vez más tarde.", ok=False)
        muestras.append(ruta)
    verificador.entrenar(muestras)
    for m in muestras:
        m.unlink(missing_ok=True)
    return "Listo, ya reconozco tu voz. Solo tú podrás confirmar acciones sensibles hablando."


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
