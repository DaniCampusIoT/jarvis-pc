"""«Avísame cuando termine la descarga / la compilación / la GPU baje de 50 grados / vuelva internet»."""

from __future__ import annotations

from ..core.comandos import Resultado, comando

_CLAVES = (r"(descarga|termin|acab|finalic|se cierre|cierre|gpu|grafica|nvidia|cpu|procesador|temperatura|enfri|bateria|"
           r"internet|conexion|\bred\b|wifi|compilacion|actualizacion|proceso|programa)")


def _vigilante(ctx):
    from ..core.avisos_pc import VigilantePC

    return ctx.servicios.setdefault("vigilante_pc", VigilantePC(ctx))


@comando(
    "avisame_cuando", "Vigila algo del ordenador y avisa cuando se cumple: termina una descarga, una compilación, una "
                      "actualización o un programa; la GPU o el procesador bajan/suben de una temperatura o uso; la batería "
                      "llega a un porcentaje; vuelve o se cae internet. Pásale la condición en palabras.",
    parametros={"condicion": "Lo que hay que vigilar, p. ej. 'termine la descarga', 'la gpu baje de 50 grados'"},
    patrones=[r"(avisame|dime|notificame) (cuando|si|en cuanto) (?P<condicion>.*" + _CLAVES + r".*)"],
    categoria="sistema", ejemplos=["avísame cuando termine la descarga", "avísame cuando la GPU baje de 50 grados",
                                   "avísame cuando vuelva internet"], prioridad=76,
)
def avisame_cuando(ctx, condicion: str):
    from ..core.avisos_pc import interpretar

    cond = interpretar(condicion)
    if isinstance(cond, str):
        return Resultado(cond, ok=False)
    error = _vigilante(ctx).anadir(cond)
    if error:
        return Resultado(error, ok=False)
    return f"Vale, te aviso cuando {cond.descripcion}."


@comando(
    "vigilancias_pc", "Dice qué está vigilando Jarvis («avísame cuando…») o las cancela.",
    parametros={"accion": {"type": "string", "enum": ["lista", "cancela"]}, "que": "Opcional: cuál cancelar"},
    patrones=[r"(?P<accion>que) (estas vigilando|vigilas|avisos tienes pendientes)",
              r"(?P<accion>cancela|quita|borra) (todos )?(los avisos|las vigilancias|la vigilancia|el aviso)( de (?P<que>.+))?"],
    categoria="sistema", ejemplos=["¿qué estás vigilando?", "cancela el aviso de la descarga"], prioridad=76,
)
def vigilancias_pc(ctx, accion: str = "lista", que: str = ""):
    v = ctx.servicios.get("vigilante_pc")
    activas = list(v.activas) if v else []
    if accion in {"que", "lista"}:
        if not activas:
            return "No estoy vigilando nada del ordenador."
        return "Te aviso cuando " + "; cuando ".join(c.descripcion for c in activas) + "."
    if not activas:
        return "No había nada que cancelar."
    n = v.cancelar(que)
    if not n:
        return Resultado(f"No estoy vigilando «{que}».", ok=False)
    return f"Cancelado{'s' if n > 1 else ''} {n} aviso{'s' if n > 1 else ''}."
