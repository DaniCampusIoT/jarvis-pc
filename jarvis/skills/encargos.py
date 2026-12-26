"""Órdenes del modo agente (ver jarvis/core/encargos.py)."""

from __future__ import annotations

from pathlib import Path

from ..core.comandos import Resultado, comando

_ESTADOS = {"en_curso": "en marcha", "terminado": "terminado", "fallido": "fallido", "cancelado": "cancelado"}


def gestor(ctx):
    from ..core.encargos import GestorEncargos

    if "encargos" not in ctx.servicios:
        ctx.servicios["encargos"] = GestorEncargos(ctx)
    return ctx.servicios["encargos"]


@comando(
    "encargo", "Lanza un ENCARGO en segundo plano: una tarea larga de varios pasos (investigar, recopilar correos, "
    "comparar, preparar un informe...) que la IA hace sola mientras el usuario sigue con lo suyo; avisa al terminar "
    "y guarda un informe. Úsalo cuando la petición requiera mucho trabajo o el usuario diga 'encárgate', 'investiga', "
    "'prepárame un informe'.",
    parametros={"peticion": "La tarea completa, con todos los detalles que dio el usuario"},
    patrones=[r"(encargate de|encargate|ocupate de|haz en segundo plano|en segundo plano,?) (?P<peticion>.+)",
              r"(?P<peticion>(preparame|prepara|hazme|haz|redactame|elabora|elaborame) (un |una )?(informe|resumen semanal|dosier|dossier|comparativa|investigacion|estudio) .+)",
              r"(?P<peticion>investiga (sobre |a fondo |un poco )?.+)"],
    categoria="ia", ejemplos=["prepárame un informe con las ofertas de ingeniero óptico de esta semana a partir de mis correos",
                              "encárgate de buscar vuelos baratos a Roma en marzo"], prioridad=74,
)
def encargo(ctx, peticion: str):
    try:
        e = gestor(ctx).lanzar(peticion)
    except RuntimeError as error:
        return Resultado(str(error), ok=False)
    return Resultado("Hecho, me pongo con ello en segundo plano. Te aviso cuando lo tenga.", datos={"encargo": e.id})


@comando(
    "estado_encargos", "Dice cómo van los encargos en segundo plano.",
    patrones=[r"(como va|como van|que tal va|en que va|que pasa con) (el|los|mi|mis) (encargo|encargos|informe|tarea en segundo plano)s?",
              r"(que encargos tengo|lista de encargos|mis encargos)"],
    categoria="ia", ejemplos=["¿cómo va el encargo?"], prioridad=75,
)
def estado_encargos(ctx):
    g = gestor(ctx)
    if not g.encargos:
        return "No tienes encargos."
    partes = []
    for e in list(reversed(g.encargos))[:4]:
        detalle = f", {len(e.pasos)} pasos" if e.estado == "en_curso" else ""
        partes.append(f"«{e.peticion[:70]}»: {_ESTADOS.get(e.estado, e.estado)}{detalle}")
    return "; ".join(partes) + "."


@comando(
    "cancelar_encargo", "Cancela un encargo en segundo plano (el último si no se dice cuál).",
    parametros={"texto": "Opcional: parte de la petición para elegir cuál"},
    patrones=[r"(cancela|para|deten|olvida) (el|mi) (encargo|informe)( de| sobre)?( (?P<texto>.+))?"],
    categoria="ia", ejemplos=["cancela el encargo"], prioridad=75,
)
def cancelar_encargo(ctx, texto: str = ""):
    g = gestor(ctx)
    activos = [e for e in reversed(g.en_curso()) if not texto or texto.lower() in e.peticion.lower()]
    if not activos:
        return "No hay ningún encargo en marcha" + (f" sobre {texto}." if texto else ".")
    g.cancelar(activos[0])
    return f"Cancelado: «{activos[0].peticion[:70]}»."


@comando(
    "leer_informe", "Lee el resumen del último informe de un encargo o lo abre.",
    parametros={"abrir": {"type": "boolean"}, "texto": "Opcional: parte de la petición"},
    patrones=[r"(?P<abrir>abre|abreme|ensename|muestrame) el (ultimo )?informe( de| sobre)?( (?P<texto>.+))?",
              r"(leeme|lee|que dice|resumeme) el (ultimo )?informe( de| sobre)?( (?P<texto>.+))?"],
    categoria="ia", ejemplos=["abre el informe", "léeme el último informe"], prioridad=75,
)
def leer_informe(ctx, abrir: bool = False, texto: str = ""):
    g = gestor(ctx)
    hechos = [e for e in reversed(g.encargos) if e.estado == "terminado" and e.informe
              and (not texto or texto.lower() in e.peticion.lower())]
    if not hechos:
        return "Aún no hay ningún informe terminado."
    e = hechos[0]
    if abrir and Path(e.informe).exists():
        ctx.plataforma.abrir(Path(e.informe))
        return "Abriendo el informe."
    return f"Informe de «{e.peticion[:70]}»: {e.resumen}"
