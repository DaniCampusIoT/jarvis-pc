"""Modo foco: «concéntrame 50 minutos», «termina el foco», «cuánto me he concentrado»."""

from __future__ import annotations

from ..core.comandos import comando
from ..core.tiempo import parsear_duracion


def _foco(ctx):
    from ..core.foco import ModoFoco

    return ctx.servicios.setdefault("foco", ModoFoco(ctx))


@comando(
    "modo_foco", "Empieza una sesión de concentración: no molestar, aviso si abre distracciones y estadísticas al final.",
    parametros={"duracion": "p. ej. '50 minutos', 'una hora' (por defecto 50 minutos)",
                "musica": {"type": "boolean", "description": "poner música para concentrarse"}},
    patrones=[r"(concentrame|modo foco|activa el modo foco|quiero concentrarme|necesito concentrarme|empieza (el|un|una sesion de) foco)"
              r"( (durante|por|de|unos|unas|en))?( (?P<duracion>(\d+|un|una|media|dos|tres|cuatro|cinco|diez|quince|veinte|"
              r"treinta|cuarenta|cincuenta|noventa)( y \w+)? (minutos?|min|horas?|hora)))?(?P<musica> con musica)?"],
    categoria="productividad", ejemplos=["concéntrame 50 minutos", "modo foco una hora con música"], prioridad=70,
)
def modo_foco(ctx, duracion: str = "", musica=False):
    segundos = parsear_duracion(duracion) if duracion else None
    minutos = max(1, min(600, round((segundos or 0) / 60))) if segundos else int(ctx.aj.get("foco.minutos", 50))
    _foco(ctx).iniciar(minutos)
    if musica:
        ctx.procesar(ctx.aj.get("foco.musica", "pon música para concentrarse"), "foco", hablar=False)
    return f"Modo foco: {minutos} minutos. Te aviso si te distraes. ¡A por ello!"


@comando(
    "fin_foco", "Termina la sesión de concentración (modo foco) y dice el resumen.",
    patrones=[r"(termina|para|sal del|cancela|desactiva|acaba|quita)( el)? (modo )?foco", r"deja de concentrarme|fin del foco"],
    categoria="productividad", ejemplos=["termina el foco"], prioridad=70,
)
def fin_foco(ctx):
    return _foco(ctx).terminar(avisar=False)


@comando(
    "estadisticas_foco", "Cuánto tiempo de foco queda o cuánto se ha concentrado el usuario hoy y esta semana.",
    patrones=[r"cuanto (me queda|queda)( de| del)? (modo )?foco", r"cuanto (me he concentrado|tiempo de foco llevo|foco llevo)( hoy| esta semana)?",
              r"estadisticas (de|del) foco"],
    categoria="productividad", ejemplos=["¿cuánto me queda de foco?", "¿cuánto me he concentrado hoy?"], prioridad=70,
)
def estadisticas_foco(ctx):
    f = _foco(ctx)
    e = f.estadisticas()
    texto = f"Te quedan {max(1, e['restante'] // 60)} minutos de foco. " if f.activo else ""
    texto += f"Hoy llevas {e['hoy_min']} minutos de concentración y {e['semana_min']} esta semana"
    if e["racha_dias"] > 1:
        texto += f"; {e['racha_dias']} días seguidos"
    return texto + "."


@comando(
    "ausente", "Modo ausente: el usuario se va (avisos solo al móvil, sin voz) o vuelve (resumen de lo que ha pasado).",
    parametros={"accion": {"type": "string", "enum": ["me voy", "he vuelto"]}},
    patrones=[r"(?P<accion>me voy|me ausento|modo ausente|me marcho|vuelvo (luego|enseguida|en un rato))",
              r"(?P<accion>ya estoy aqui|he vuelto|estoy de vuelta|ya he vuelto|ya estoy)"],
    categoria="contexto", ejemplos=["me voy", "ya estoy aquí"], prioridad=70,
)
def ausente(ctx, accion: str):
    modo = ctx.servicios.get("ausente")
    if modo is None:
        from ..core.ausente import ModoAusente

        modo = ctx.servicios["ausente"] = ModoAusente(ctx)
    if accion.startswith(("ya", "he", "estoy")):
        return modo.volver() or "Bienvenido. No ha pasado nada mientras no estabas."
    modo.entrar(forzado=True)
    return "Hasta luego. Te mando los avisos al móvil."
