"""Pruebas sin micrófono, sin red y sin IA."""

from __future__ import annotations

import json
from datetime import datetime, timedelta

import pytest

import jarvis.skills  # noqa: F401
from jarvis.core.asistente import Asistente
from jarvis.core.comandos import REGISTRO, normalizar
from jarvis.core.memoria import Memoria
from jarvis.core.planificador import Planificador
from jarvis.core.tiempo import parsear_duracion, parsear_momento
from jarvis.ia.habitos import Habitos
from jarvis.settings import DEFAULTS, Ajustes


# ── enrutado de frases ────────────────────────────────────────────
@pytest.mark.parametrize(
    "frase, comando, args",
    [
        ("¿Qué hora es?", "hora", {}),
        ("Pon un temporizador de 5 minutos", "temporizador", {"duracion": "5 minutos"}),
        ("temporizador de 10 minutos para la pasta", "temporizador", {"duracion": "10 minutos", "etiqueta": "la pasta"}),
        ("avísame en 10 minutos", "temporizador", {"duracion": "10 minutos"}),
        ("recuérdame mañana a las 9 llamar a Ana", "recordatorio", {"cuando": "manana a las 9", "texto": "llamar a Ana"}),
        ("recuérdame en 20 minutos sacar la ropa", "recordatorio", {"cuando": "en 20 minutos", "texto": "sacar la ropa"}),
        ("recuérdame llamar a mamá a las 18:30", "recordatorio", {"cuando": "a las 18:30", "texto": "llamar a mamá"}),
        ("Abre Spotify", "abrir_app", {"nombre": "spotify"}),
        ("abre la calculadora", "abrir_app", {"nombre": "calculadora"}),
        ("abre descargas", "abrir_carpeta", {"carpeta": "descargas"}),
        ("abre github.com", "abrir_web", {"url": "github.com"}),
        ("pon música de Queen", "spotify", {"tipo": "musica de", "consulta": "Queen"}),
        ("reproduce Bohemian Rhapsody", "spotify", {"consulta": "Bohemian Rhapsody"}),
        ("pon el volumen al 40", "volumen", {"nivel": "40"}),
        ("sube el volumen", "ajustar_volumen", {"accion": "sube"}),
        ("siguiente canción", "control_multimedia", {"accion": "siguiente"}),
        ("apaga el PC", "apagar_equipo", {}),
        ("cancela el apagado", "cancelar_apagado", {}),
        ("cierra Jarvis", "salir", {}),
        ("cierra chrome", "cerrar_programa", {"nombre": "chrome"}),
        ("busca recetas de paella", "buscar_web", {"consulta": "recetas de paella"}),
        ("quién fue Cervantes", "wikipedia", {"tema": "Cervantes"}),
        ("qué tiempo hace en Madrid", "clima", {"ciudad": "madrid"}),
        ("apunta comprar pilas", "nota", {"texto": "comprar pilas"}),
        ("añade tarea enviar el informe", "tarea", {"texto": "enviar el informe"}),
        ("recuerda que mi color favorito es el verde", "recordar_dato", {"dato": "mi color favorito es el verde"}),
        ("olvida la conversación", "nueva_conversacion", {}),
        ("automatiza noticias a las 8:30 entre semana", "automatizar", {"orden": "noticias", "hora": "a las 8:30", "dias": "entre semana"}),
    ],
)
def test_enrutado(frase, comando, args):
    encontrado = REGISTRO.emparejar(frase)
    assert encontrado is not None, frase
    cmd, obtenidos = encontrado
    assert cmd.nombre == comando, f"{frase!r} → {cmd.nombre}"
    assert obtenidos == args


def test_frase_desconocida_no_encaja():
    assert REGISTRO.emparejar("explícame la teoría de la relatividad en dos frases") is None


def test_herramientas_validas():
    herramientas = REGISTRO.herramientas()
    nombres = [h["name"] for h in herramientas]
    assert len(nombres) == len(set(nombres))
    for h in herramientas:
        assert h["input_schema"]["type"] == "object"
        assert set(h["input_schema"]["required"]) <= set(h["input_schema"]["properties"])
    json.dumps(herramientas)


# ── tiempo ────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    "texto, segundos",
    [("5 minutos", 300), ("media hora", 1800), ("1 hora y 30 minutos", 5400), ("treinta y cinco segundos", 35),
     ("dos horas", 7200), ("90 segundos", 90), ("10", 600), ("un minuto", 60), ("hora y media", 5400)],
)
def test_duracion(texto, segundos):
    assert parsear_duracion(texto) == segundos


def test_momento():
    base = datetime(2026, 12, 24, 10, 0)  # jueves
    assert parsear_momento("en 20 minutos", base) == base + timedelta(minutes=20)
    assert parsear_momento("a las 18:30", base) == datetime(2026, 12, 24, 18, 30)
    assert parsear_momento("manana a las 9", base) == datetime(2026, 12, 25, 9, 0)
    assert parsear_momento("a las 7 de la tarde", base) == datetime(2026, 12, 24, 19, 0)
    assert parsear_momento("a las 8", base) == datetime(2026, 12, 24, 20, 0)
    assert parsear_momento("el lunes a las 8 y media", base) == datetime(2026, 12, 28, 8, 30)
    assert parsear_momento("algún día", base) is None


# ── asistente ─────────────────────────────────────────────────────
@pytest.fixture
def asistente(tmp_path):
    datos = json.loads(json.dumps(DEFAULTS))
    datos["rutas"] = {k: str(tmp_path / k) for k in DEFAULTS["rutas"]}
    datos["ia"]["proveedor"] = "ninguno"
    dichos: list[str] = []
    a = Asistente(Ajustes(datos), Memoria(":memory:"), salida=dichos.append, con_ia=False)
    a.servicios["planificador"] = Planificador(a)
    a.dichos = dichos
    return a


def test_confirmacion_peligrosa(asistente, monkeypatch):
    llamado = []
    monkeypatch.setattr(asistente.plataforma, "apagar", lambda s: llamado.append(s), raising=False)
    respuesta = asistente.procesar("apaga el ordenador")
    assert "Confirmas" in respuesta and not llamado
    asistente.procesar("confirma")
    assert llamado == [30]


def test_cancelar_peligrosa(asistente, monkeypatch):
    llamado = []
    monkeypatch.setattr(asistente.plataforma, "apagar", lambda s: llamado.append(s), raising=False)
    asistente.procesar("apaga el pc")
    assert asistente.procesar("cancela") == "Cancelado."
    assert not llamado


def test_palabra_activacion_se_ignora(asistente):
    assert asistente.procesar("oye jarvis qué hora es").startswith("Son las")


def test_temporizadores_y_notas(asistente):
    assert "iniciado" in asistente.procesar("temporizador de 2 minutos para el té")
    assert "el té" in asistente.procesar("cuánto queda")
    asistente.procesar("apunta comprar pan")
    assert "comprar pan" in asistente.procesar("lee mis notas")
    asistente.procesar("añade tarea llamar al fontanero")
    assert "fontanero" in asistente.procesar("qué tareas tengo")
    assert "Tachada" in asistente.procesar("he terminado fontanero")


def test_recordatorio_persistente(asistente):
    asistente.procesar("recuérdame en 1 minuto beber agua")
    pendientes = asistente.memoria.recordatorios_pendientes()
    assert len(pendientes) == 1 and pendientes[0]["texto"] == "beber agua"
    asistente.servicios["planificador"].tick(datetime.now() + timedelta(minutes=2))
    assert any("beber agua" in d for d in asistente.dichos)


def test_sin_ia_responde_con_ayuda(asistente):
    assert "no tengo ninguna IA" in asistente.procesar("cuéntame un chiste de programadores")


def test_atajo_aprendido(asistente):
    asistente.memoria.guardar_atajo(normalizar("dime cómo va el equipo"), "estado_sistema", {})
    cmd = asistente.registro.obtener("estado_sistema")
    original = cmd.funcion
    cmd.funcion = lambda ctx: "todo bien"
    try:
        assert asistente.procesar("dime cómo va el equipo") == "todo bien"
    finally:
        cmd.funcion = original


# ── hábitos ───────────────────────────────────────────────────────
def _fila(ts: datetime, comando: str, args: dict | None = None, origen: str = "voz"):
    return {"ts": ts.isoformat(timespec="seconds"), "comando": comando, "ok": 1, "origen": origen,
            "argumentos": json.dumps(args or {}, sort_keys=True)}


def test_habito_horario_y_secuencia():
    filas = []
    lunes = datetime(2026, 11, 2, 9, 0)
    for d in range(5):  # lunes a viernes
        dia = lunes + timedelta(days=d)
        filas.append(_fila(dia + timedelta(minutes=d), "abrir_app", {"nombre": "spotify"}))
        filas.append(_fila(dia + timedelta(minutes=d + 2), "volumen", {"nivel": 30}))
        filas.append(_fila(dia.replace(hour=18), "clima", {}))
    h = Habitos(min_dias=3, min_conf=0.6, min_apariciones=3)
    h.entrenar(filas)

    comandos = {x.accion.comando for x in h.habitos}
    assert {"abrir_app", "volumen", "clima"} <= comandos
    habito = next(x for x in h.habitos if x.accion.comando == "abrir_app")
    assert habito.laborable and habito.hora_media.startswith("09:0")

    siguiente = h.siguiente_probable("abrir_app", {"nombre": "spotify"})
    assert siguiente is not None and siguiente[0].comando == "volumen"

    assert h.habitos_para(datetime(2026, 11, 9, 9, 5))  # otro lunes a la misma hora
    assert not h.habitos_para(datetime(2026, 11, 8, 9, 5))  # domingo
    assert "spotify" in h.resumen()


def test_habitos_ignoran_automatizaciones():
    filas = [_fila(datetime(2026, 11, 2 + d, 8, 30), "noticias", origen="automatizacion") for d in range(5)]
    h = Habitos()
    h.entrenar(filas)
    assert not h.habitos


# ── bucle de herramientas de la IA (cliente simulado, sin red) ────
class _Bloque:
    def __init__(self, **kw):
        self.__dict__.update(kw)


class _ClienteFalso:
    """Primero pide la herramienta 'nota' y luego responde con texto."""

    def __init__(self):
        self.peticiones = []
        self.beta = self
        self.messages = self

    def create(self, **kw):
        self.peticiones.append(kw)
        if len(self.peticiones) == 1:
            return _Bloque(stop_reason="tool_use", content=[
                _Bloque(type="text", text="Voy."),
                _Bloque(type="tool_use", id="tu_1", name="nota", input={"texto": "Comprar leche"}),
            ])
        return _Bloque(stop_reason="end_turn", content=[_Bloque(type="text", text="Apuntado lo de la leche.")])


def test_agente_anthropic_usa_herramientas(asistente):
    pytest.importorskip("anthropic")
    from jarvis.ia.agente import AgenteAnthropic

    agente = AgenteAnthropic(asistente.aj, REGISTRO.herramientas(), asistente._contexto_ia)
    agente.cliente = _ClienteFalso()
    agente.disponible = True
    asistente.agente = agente

    respuesta = asistente.procesar("oye, que no se me olvide la leche")
    assert respuesta == "Apuntado lo de la leche."
    assert asistente.memoria.notas()[0]["texto"] == "Comprar leche"
    segunda = agente.cliente.peticiones[1]["messages"]
    assert segunda[-1]["content"][0]["type"] == "tool_result"
    assert segunda[-1]["content"][0]["tool_use_id"] == "tu_1"
    # La frase se aprende como atajo y la próxima vez no necesita IA.
    assert asistente.memoria.buscar_atajo(normalizar("oye, que no se me olvide la leche"))[0] == "nota"


def test_agente_no_ejecuta_peligrosas_sin_confirmar(asistente, monkeypatch):
    llamado = []
    monkeypatch.setattr(asistente.plataforma, "apagar", lambda s: llamado.append(s), raising=False)
    salida = asistente._herramienta_ia("apagar_equipo", {})
    assert "Pendiente de confirmación" in salida and not llamado
    asistente.procesar("sí")
    assert llamado
