"""
Rutinas (macros) y automatizaciones definidas por el usuario en
``rutinas.yaml``. Ver ``rutinas.example.yaml``.

* Una rutina es una lista de órdenes que se lanza con una frase
  ("modo trabajo" → abre VS Code, pon música lofi, volumen al 30).
* Una automatización ejecuta órdenes o una rutina a una hora y días
  concretos ("de lunes a viernes a las 8:30: tiempo y noticias").
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from ..core.comandos import REGISTRO, Comando, Resultado, comando, normalizar
from ..core.planificador import DIAS, Automatizacion
from ..core.tiempo import parsear_momento

_PREFIJO = "rutina_"


def _leer(ruta: Path) -> dict:
    if not ruta.exists():
        return {}
    import yaml

    return yaml.safe_load(ruta.read_text(encoding="utf-8")) or {}


def _guardar(ruta: Path, datos: dict) -> None:
    import yaml

    ruta.write_text(yaml.safe_dump(datos, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _dias(valor) -> set[int]:
    if not valor or valor in ("todos", "diario", "todos los dias"):
        return set(range(7))
    if valor in ("laborables", "entre semana"):
        return {0, 1, 2, 3, 4}
    if valor in ("fin de semana", "finde"):
        return {5, 6}
    if isinstance(valor, str):
        valor = re.split(r"[,\s]+", valor)
    return {DIAS[normalizar(d)] for d in valor if normalizar(d) in DIAS}


def ejecutar_ordenes(ctx, ordenes: list[str]) -> str:
    respuestas = []
    for orden in ordenes:
        respuestas.append(ctx.procesar(orden, origen="rutina", hablar=False))
    return " ".join(r for r in respuestas if r)


def cargar_rutinas(ctx) -> int:
    """(Re)registra las rutinas como comandos y carga las automatizaciones."""
    for nombre in [c.nombre for c in REGISTRO if c.nombre.startswith(_PREFIJO)]:
        REGISTRO._comandos.pop(nombre, None)

    try:
        datos = _leer(ctx.aj.ruta("rutinas"))
    except Exception as error:
        logging.error("rutinas.yaml no es válido: %s", error)
        return 0

    rutinas = datos.get("rutinas") or {}
    for nombre, definicion in rutinas.items():
        ordenes = list(definicion.get("ordenes") or [])
        frases = [normalizar(f) for f in (definicion.get("frases") or [nombre])]
        patrones = [re.compile(r"(activa |pon |inicia |ejecuta |lanza )?(el |la |modo )?" + re.escape(f)) for f in frases]

        def fn(ctx_, _ordenes=ordenes, _nombre=nombre):
            return Resultado(ejecutar_ordenes(ctx_, _ordenes) or f"Rutina {_nombre} lista.")

        REGISTRO.registrar(
            Comando(
                nombre=_PREFIJO + re.sub(r"\W+", "_", normalizar(nombre)),
                funcion=fn,
                descripcion=f"Rutina del usuario '{nombre}': " + "; ".join(ordenes),
                patrones=patrones,
                parametros={},
                requeridos=[],
                categoria="rutinas",
                ejemplos=[frases[0]],
                prioridad=95,
            )
        )

    plan = ctx.servicios.get("planificador")
    if plan is not None:
        plan.automatizaciones = []
        for auto in datos.get("automatizaciones") or []:
            ordenes = list(auto.get("ordenes") or [])
            if auto.get("rutina"):
                ordenes.append(str(auto["rutina"]))
            if not auto.get("hora") or not ordenes:
                continue
            plan.automatizaciones.append(
                Automatizacion(auto.get("nombre", ordenes[0]), str(auto["hora"]), _dias(auto.get("dias")), ordenes)
            )
    monitor = ctx.servicios.get("monitor")
    if monitor is not None:
        from ..core.monitor import ReglaEvento

        monitor.reglas = []
        for ev in datos.get("eventos") or []:
            ordenes = list(ev.get("ordenes") or [])
            if ev.get("rutina"):
                ordenes.append(str(ev["rutina"]))
            if ev.get("evento") and ordenes:
                monitor.reglas.append(ReglaEvento(
                    evento=str(ev["evento"]), ordenes=ordenes, app=str(ev.get("app", "")),
                    umbral=int(ev.get("umbral", 20)), nombre=str(ev.get("nombre", ev["evento"])),
                ))
    logging.info("Rutinas cargadas: %d", len(rutinas))
    return len(rutinas)


@comando(
    "recargar_rutinas", "Vuelve a leer rutinas.yaml.",
    patrones=[r"(recarga|actualiza)( las)? rutinas"],
    categoria="rutinas", para_ia=False,
)
def recargar_rutinas(ctx):
    n = cargar_rutinas(ctx)
    ctx.agente.herramientas = REGISTRO.herramientas()
    return f"He cargado {n} rutinas."


@comando(
    "crear_rutina", "Crea o reemplaza una rutina: un nombre y la lista de órdenes que ejecuta.",
    parametros={
        "nombre": "Nombre/frase que lanzará la rutina, p. ej. 'modo trabajo'",
        "ordenes": {"type": "array", "items": {"type": "string"}, "description": "Órdenes en lenguaje natural, en orden"},
    },
    categoria="rutinas",
)
def crear_rutina(ctx, nombre: str, ordenes: list):
    ruta = ctx.aj.ruta("rutinas")
    datos = _leer(ruta)
    datos.setdefault("rutinas", {})[nombre] = {"frases": [nombre], "ordenes": list(ordenes)}
    _guardar(ruta, datos)
    recargar_rutinas(ctx)
    return f"Rutina '{nombre}' guardada con {len(ordenes)} pasos."


@comando(
    "automatizar", "Programa una orden para que se ejecute sola a una hora, todos los días, entre semana o el fin de semana.",
    parametros={
        "orden": "Orden en lenguaje natural o nombre de rutina",
        "hora": "Hora HH:MM",
        "dias": {"type": "string", "description": "'todos', 'laborables', 'fin de semana' o lista de días separados por comas"},
    },
    patrones=[r"automatiza (?P<orden>.+?) (?P<hora>a las? .+?)( (?P<dias>todos los dias|entre semana|laborables|el fin de semana|fin de semana))?"],
    categoria="rutinas", ejemplos=["automatiza noticias a las 8:30 entre semana"], prioridad=90,
)
def automatizar(ctx, orden: str, hora: str, dias: str = "todos"):
    if re.fullmatch(r"\d{1,2}:\d{2}", hora.strip()):
        hhmm = hora.strip()
    else:
        momento = parsear_momento(hora if hora.startswith("a l") else f"a las {hora}")
        if momento is None:
            return f"No he entendido la hora '{hora}'."
        hhmm = f"{momento:%H:%M}"
    ruta = ctx.aj.ruta("rutinas")
    datos = _leer(ruta)
    dias_txt = (dias or "todos").replace("el fin de semana", "fin de semana")
    datos.setdefault("automatizaciones", []).append(
        {"nombre": orden, "hora": hhmm, "dias": dias_txt, "ordenes": [orden]}
    )
    _guardar(ruta, datos)
    cargar_rutinas(ctx)
    return f"Hecho: {orden} a las {hhmm} ({dias_txt})."


@comando(
    "ver_automatizaciones", "Lista las automatizaciones programadas.",
    patrones=[r"(que automatizaciones (hay|tengo)|mis automatizaciones|que tienes programado)"],
    categoria="rutinas",
)
def ver_automatizaciones(ctx):
    plan = ctx.servicios.get("planificador")
    autos = plan.automatizaciones if plan else []
    monitor = ctx.servicios.get("monitor")
    if not autos and not (monitor and monitor.reglas):
        return "No hay automatizaciones programadas."
    texto = "Programado: " + "; ".join(f"{a.nombre} a las {a.hora}" for a in autos) + "."
    monitor = ctx.servicios.get("monitor")
    if monitor is not None and monitor.reglas:
        texto += " Eventos: " + "; ".join(f"{r.nombre} ({r.evento.replace('_', ' ')})" for r in monitor.reglas) + "."
    return texto
