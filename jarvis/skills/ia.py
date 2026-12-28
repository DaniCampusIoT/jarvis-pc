"""Control del orquestador de IA por voz: modo, privacidad, modelos y gasto."""

from __future__ import annotations

from ..core.comandos import Resultado, comando

NOMBRES_MODO = {"auto": "automático", "rapido": "rápido", "potente": "potente", "local": "solo local"}


def _orquestador(ctx):
    from ..ia.orquestador import Orquestador

    return ctx.agente if isinstance(ctx.agente, Orquestador) else None


_SIN_AUTO = Resultado("Eso es del modo con varios modelos: pon «proveedor: auto» en la sección ia de config.yaml.", ok=False)


@comando(
    "modo_ia", "Cambia qué modelos de IA usa Jarvis: automático, rápido, potente o solo local (privado).",
    parametros={"modo": {"type": "string", "enum": ["auto", "automatico", "rapido", "potente", "local", "privado"]}},
    patrones=[r"(pon el |activa el |cambia al? )?modo (?P<modo>local|privado|automatico|auto|rapido|potente)( de (la )?ia)?",
              r"usa (solo |siempre )?(el |la )?(modelo|ia) (?P<modo>local|rapido|potente|automatico)"],
    categoria="ia", para_ia=False, ejemplos=["modo local", "modo automático"], prioridad=74,
)
def modo_ia(ctx, modo: str):
    o = _orquestador(ctx)
    if o is None:
        return _SIN_AUTO
    modo = {"automatico": "auto", "privado": "local"}.get(modo, modo)
    if modo == "local" and not o.cadena(["local"], solo_local=True):
        return Resultado("No hay ningún modelo local en marcha. Arranca Ollama y vuelve a pedírmelo.", ok=False)
    o.contador.modo = modo
    detalle = {"auto": "Elijo el modelo según la petición.",
               "rapido": "Usaré siempre el modelo rápido.",
               "potente": "Usaré siempre el modelo potente, que es más lento y caro.",
               "local": "Nada saldrá de tu ordenador."}[modo]
    return f"Modo {NOMBRES_MODO[modo]}. {detalle}"


@comando(
    "privacidad_ia", "Activa o desactiva la privacidad estricta: lo personal solo lo ve el modelo local.",
    parametros={"accion": {"type": "string", "enum": ["activa", "desactiva"]}},
    patrones=[r"(?P<accion>activa|desactiva|quita|pon|enciende|apaga) (la )?privacidad( estricta)?"],
    categoria="ia", para_ia=False, prioridad=74,
)
def privacidad_ia(ctx, accion: str):
    o = _orquestador(ctx)
    if o is None:
        return _SIN_AUTO
    activar = accion in {"activa", "pon", "enciende"}
    o.contador.fijar_privacidad(activar)
    if not activar:
        return "Privacidad estricta desactivada."
    if not o.cadena(["local"], solo_local=True):
        return ("Privacidad estricta activada, pero no hay modelo local en marcha: lo personal no lo podré "
                "atender hasta que arranques Ollama.")
    return "Privacidad estricta activada: tus correos, documentos y contactos solo los verá el modelo local."


@comando(
    "local_primero", "Pone el modelo local (Ollama) primero para las órdenes cortas, o lo quita.",
    parametros={"accion": {"type": "string", "enum": ["pon", "quita"]}},
    patrones=[r"(?P<accion>pon|usa|quita|deja de usar|no uses) (el )?(modelo |la ia )?local (primero|por delante|delante|"
              r"para (las )?ordenes( cortas)?)"],
    categoria="ia", para_ia=False, ejemplos=["pon el modelo local primero"], prioridad=75,
)
def local_primero(ctx, accion: str):
    o = _orquestador(ctx)
    if o is None:
        return _SIN_AUTO
    poner = accion in {"pon", "usa"}
    o.contador.fijar("local_primero", poner)
    if not poner:
        return "Hecho: las órdenes cortas vuelven a ir primero a los modelos de la nube."
    aviso = "" if o.cadena(["local"], solo_local=True) else " Ahora mismo Ollama no responde, así que usaré la nube hasta que lo arranques."
    return ("Hecho: las órdenes cortas las atiende primero tu modelo local; si no puede, la nube, y lo difícil sigue "
            "yendo a Claude Opus." + aviso)


@comando(
    "repetir_potente", "Vuelve a hacer la última petición con el modelo potente porque la respuesta estaba mal.",
    patrones=[r"(esa |la |tu )?respuesta (esta mal|es incorrecta|no es correcta|no vale|no me sirve)",
              r"(te has equivocado|te equivocas|eso (esta mal|no es (asi|correcto|verdad))|no es correcto)",
              r"(preguntaselo|preguntalo|repitelo|hazlo|intentalo|vuelve a intentarlo|repitelo) (otra vez |de nuevo )?"
              r"(a|con) (opus|claude|el modelo potente|el potente|la ia potente)",
              r"(mejor )?(preguntaselo a|pregunta a|usa) (opus|el modelo potente)( para eso)?"],
    categoria="ia", para_ia=False, ejemplos=["esa respuesta está mal", "pregúntaselo a Opus"], prioridad=76,
)
def repetir_potente(ctx):
    o = _orquestador(ctx)
    if o is None:
        return _SIN_AUTO
    anterior = getattr(ctx, "orden_anterior", None) or {}
    texto = None
    if anterior.get("via") == "ia" and o.ultima and o.ultima["texto"] == anterior.get("texto"):
        texto, quien = o.ultima["texto"], o.ultima["modelo"]
    elif anterior.get("via") == "atajo":
        # Un atajo aprendido de la IA que resultó estar mal: se olvida y se vuelve a preguntar.
        from ..core.comandos import normalizar

        ctx.memoria.borrar_atajo(normalizar(ctx._sin_activacion(anterior["texto"])))
        texto, quien = anterior["texto"], "un atajo aprendido"
    elif anterior.get("via") in {"regla", "confirmacion"}:
        return Resultado("Eso lo resolví con una orden directa, sin IA. Dime con otras palabras qué querías y lo intento.",
                         ok=False, datos={"repeticion": True})
    if not texto:
        return Resultado("No tengo ninguna respuesta reciente de la IA que repetir.", ok=False, datos={"repeticion": True})
    r = o.repetir_potente(texto, ctx._herramienta_ia, anterior=f"la dio {quien}" if quien else "")
    if r.ok and r.modelo and r.modelo == quien:
        r.texto = "Lo he revisado otra vez. " + r.texto
    return Resultado(r.texto, ok=r.ok, datos={"repeticion": True})


@comando(
    "estado_ia", "Dice qué modelos de IA hay, cuáles están listos y en qué modo está Jarvis.",
    patrones=[r"(que|cuales) (modelos?|ias?)( de ia)? (tienes|estas usando|usas|hay)",
              r"(estado|como esta) (de )?(la )?ia", r"que modo de ia (tienes|usas)"],
    categoria="ia", prioridad=74,
)
def estado_ia(ctx):
    o = _orquestador(ctx)
    if o is None:
        return f"Uso un solo modelo: {ctx.agente.nombre}." if ctx.agente.disponible else "No tengo IA configurada."
    e = o.estado()
    partes = [f"{m['nombre']} {'listo' if m['listo'] else '(' + m['estado'] + ')'}" for m in e["modelos"]]
    extra = (" Privacidad estricta activada." if e["privacidad_estricta"] else "") + (
        " El modelo local va primero para las órdenes cortas." if e["local_primero"] else "")
    return f"Modo {NOMBRES_MODO[e['modo']]}. Modelos: {'; '.join(partes)}.{extra}"


@comando(
    "gasto_ia", "Dice cuánto se ha gastado en IA hoy y este mes, y el presupuesto.",
    patrones=[r"cuanto (llevo gastado|he gastado|gasto|gastamos|me cuesta|me ha costado) (en |de )?(la )?(ia|inteligencia artificial|claude|gemini)( este mes| hoy)?",
              r"(gasto|coste) de (la )?(ia|inteligencia artificial)"],
    categoria="ia", prioridad=74,
)
def gasto_ia(ctx):
    o = _orquestador(ctx)
    if o is None:
        return _SIN_AUTO
    mes, hoy = o.contador.gasto("mes"), o.contador.gasto("hoy")
    texto = f"Este mes llevas {mes:.2f} dólares de IA, {hoy:.2f} hoy."
    filas = sorted(o.contador.por_modelo("mes").items(), key=lambda kv: -kv[1]["coste"])
    if filas:
        texto += " Por modelo: " + ", ".join(f"{n} {f['coste']:.2f} ({f['llamadas']} llamadas)" for n, f in filas[:4]) + "."
    if o.presupuesto:
        texto += f" Presupuesto: {o.presupuesto:g} dólares ({mes / o.presupuesto:.0%})."
    return texto
