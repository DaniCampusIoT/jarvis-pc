"""Colocar ventanas por voz y disposiciones guardadas."""

from __future__ import annotations

from ..core.comandos import Resultado, comando
from ..plataforma.base import NoSoportado


def _v(ctx):
    from ..core.ventanas import Ventanas

    return ctx.servicios.setdefault("ventanas", Ventanas(ctx.plataforma, ctx.aj.ruta("datos")))


@comando(
    "colocar_ventanas", "Coloca ventanas en la pantalla: izquierda, derecha, arriba, abajo, esquinas, centro, tercios o "
                        "pantalla completa. Ej.: 'firefox a la izquierda y vs code a la derecha'.",
    parametros={"frase": "qué ventana va dónde, en palabras"},
    patrones=[r"(?P<frase>(pon |mueve |coloca |manda |lleva )?.+ (a la |al |en la |en el |en )?(parte de )?((arriba|abajo) (a la )?)?"
              r"(izquierda|derecha|arriba|abajo|centro|pantalla completa|maximizad[ao]|tercio (izquierdo|central|derecho)))"],
    categoria="escritorio", ejemplos=["firefox a la izquierda y vs code a la derecha", "pon la terminal abajo"], prioridad=35,
)
def colocar_ventanas(ctx, frase: str):
    from ..core.ventanas import interpretar

    pares = interpretar(frase)
    if not pares:
        return Resultado("No he entendido qué ventana va dónde.", ok=False)
    try:
        hechas, faltan = _v(ctx).colocar(pares)
    except (RuntimeError, NoSoportado) as error:
        return Resultado(str(error), ok=False)
    if not hechas:
        import os

        vistas = sorted({v["clase"] for v in (ctx.plataforma.listar_ventanas() or []) if v["clase"]})
        texto = f"No encuentro abierta: {', '.join(faltan)}."
        if os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland":
            texto += (" Estás en Wayland: solo veo las ventanas que van por XWayland"
                      f"{' (' + ', '.join(vistas) + ')' if vistas else ''}. Para colocar todas, instala la extensión de GNOME "
                      "«Window Calls» o entra en la sesión «Ubuntu sobre Xorg».")
        elif vistas:
            texto += f" Veo: {', '.join(vistas)}."
        return Resultado(texto, ok=False)
    return "Colocado." + (f" No encuentro: {', '.join(faltan)}." if faltan else "")


@comando(
    "disposicion_ventanas", "Guarda la colocación actual de las ventanas con un nombre, o la recupera.",
    parametros={"accion": {"type": "string", "enum": ["guarda", "pon"]}, "nombre": "nombre de la disposición"},
    patrones=[r"(?P<accion>guarda|memoriza|recuerda) (la |esta )?(disposicion|colocacion)( de (las )?ventanas)?( como| llamada)? (?P<nombre>.+)",
              r"(?P<accion>pon|carga|recupera|restaura|aplica) (la )?(disposicion|colocacion)( de (las )?ventanas)? (?P<nombre>.+)",
              r"(?P<accion>que) disposiciones (tienes|hay)( guardadas)?"],
    categoria="escritorio", ejemplos=["guarda la disposición trabajo", "pon la disposición trabajo"], prioridad=60,
)
def disposicion_ventanas(ctx, accion: str, nombre: str = ""):
    v = _v(ctx)
    try:
        if accion == "que":
            nombres = v.nombres()
            return "Tengo guardadas: " + ", ".join(nombres) + "." if nombres else "No hay disposiciones guardadas."
        if accion in {"guarda", "memoriza", "recuerda"}:
            n = v.guardar(nombre)
            return f"Guardada «{nombre}» con {n} ventanas."
        res = v.cargar(nombre)
    except (RuntimeError, NoSoportado) as error:
        return Resultado(str(error), ok=False)
    if res is None:
        return Resultado(f"No tengo ninguna disposición «{nombre}».", ok=False)
    colocadas, faltan = res
    return f"Disposición «{nombre}»: {colocadas} ventanas colocadas." + (f" Sin abrir: {', '.join(faltan)}." if faltan else "")
