"""Pruebas sin micrófono, sin red y sin IA."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta

import pytest

import jarvis.skills  # noqa: F401
from jarvis.core.asistente import Asistente
from jarvis.core.comandos import REGISTRO, normalizar
from jarvis.core.memoria import Memoria
from jarvis.core.planificador import Planificador
from jarvis.core.tiempo import parsear_dia_mes, parsear_duracion, parsear_momento, proximo_aniversario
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


def test_fechas_de_cumpleanos():
    for texto in ("14 de marzo", "catorce de marzo de 1990", "14/3", "14-03-1990"):
        assert parsear_dia_mes(texto) == (14, 3), texto
    assert parsear_dia_mes("primero de mayo") == (1, 5)
    assert parsear_dia_mes("treinta y uno de diciembre") == (31, 12)
    assert parsear_dia_mes("31 de febrero") is None and parsear_dia_mes("pronto") is None

    hoy = date(2026, 12, 29)
    assert proximo_aniversario(29, 12, hoy) == hoy
    assert proximo_aniversario(28, 12, hoy) == date(2027, 12, 28)
    assert proximo_aniversario(29, 2, hoy) == date(2027, 2, 28)
    assert proximo_aniversario(29, 2, date(2028, 1, 1)) == date(2028, 2, 29)


def test_dias_para_mi_cumpleanos(asistente, monkeypatch):
    from jarvis.skills import memoria as skill

    class Hoy(date):
        @classmethod
        def today(cls):
            return date(2026, 12, 29)

    monkeypatch.setattr(skill, "date", Hoy)
    pregunta = "¿Cuántos días faltan para mi cumpleaños?"
    asistente.procesar("recuerda que el cumpleaños de Ana es el 2 de enero")
    assert "No sé cuándo" in asistente.procesar(pregunta)

    asistente.procesar("recuerda que mi cumpleaños es el 30 de diciembre")
    assert "Falta 1 día" in asistente.procesar(pregunta)
    # una fecha nueva sustituye a la anterior; una imposible, no
    assert "Faltan 75 días" in asistente.procesar("Mi cumpleaños es el 14 de marzo")
    assert "No he entendido" in asistente.procesar("mi cumpleaños es el 31 de febrero")
    assert asistente.procesar("cuánto falta para mi cumple") == "Faltan 75 días para tu cumpleaños: es el domingo 14 de marzo."
    assert sum("mi cumpleaños" in h for h in asistente.memoria.hechos()) == 1

    asistente.procesar("mi cumpleaños es el 29/12")
    assert "Feliz cumpleaños" in asistente.procesar("cuándo es mi cumpleaños")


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


class _Stream:
    def __init__(self, mensaje):
        self.mensaje = mensaje

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        for b in self.mensaje.content:
            if b.type == "text":
                yield _Bloque(type="text", text=b.text)

    def get_final_message(self):
        return self.mensaje


class _ClienteFalso:
    """Primero pide la herramienta 'nota' (una vez mal y otra bien) y luego responde."""

    def __init__(self):
        self.peticiones = []
        self.beta = self
        self.messages = self

    def stream(self, **kw):
        self.peticiones.append({**kw, "messages": list(kw["messages"])})
        if len(self.peticiones) == 1:
            return _Stream(_Bloque(stop_reason="tool_use", content=[
                _Bloque(type="text", text="Voy."),
                _Bloque(type="tool_use", id="tu_0", name="nota", input={"txt": "mal"}),
            ]))
        if len(self.peticiones) == 2:
            return _Stream(_Bloque(stop_reason="tool_use", content=[
                _Bloque(type="tool_use", id="tu_1", name="nota", input={"texto": "Comprar leche"}),
            ]))
        return _Stream(_Bloque(stop_reason="end_turn", content=[_Bloque(type="text", text="Apuntado lo de la leche, que no se te olvide.")]))


def test_agente_anthropic_usa_herramientas(asistente):
    pytest.importorskip("anthropic")
    from jarvis.ia.agente import AgenteAnthropic

    agente = AgenteAnthropic(asistente.aj, REGISTRO.herramientas(), asistente._contexto_ia)
    agente.cliente = _ClienteFalso()
    agente.disponible = True
    asistente.agente = agente

    fragmentos = []
    asistente.hablar_fragmento = fragmentos.append
    respuesta = asistente.procesar("oye, que no se me olvide la leche")
    assert respuesta == "Apuntado lo de la leche, que no se te olvide."
    assert asistente.memoria.notas()[0]["texto"] == "Comprar leche"
    # La entrada inválida no se ejecuta: vuelve como error a la IA.
    segunda = agente.cliente.peticiones[1]["messages"][-1]["content"][0]
    assert segunda["is_error"] and segunda["tool_use_id"] == "tu_0"
    tercera = agente.cliente.peticiones[2]["messages"][-1]["content"][0]
    assert tercera["tool_use_id"] == "tu_1" and not tercera["is_error"]
    assert all(h.get("eager_input_streaming") for h in agente.cliente.peticiones[0]["tools"] if "input_schema" in h)
    # Se dijo en voz alta mientras llegaba, y no se repite al final.
    assert "".join(fragmentos).replace(" ", "") == ("Voy." + respuesta).replace(" ", "")
    assert respuesta not in asistente.dichos
    # La frase se aprende como atajo y la próxima vez no necesita IA.
    assert asistente.memoria.buscar_atajo(normalizar("oye, que no se me olvide la leche"))[0] == "nota"


def test_agente_no_ejecuta_peligrosas_sin_confirmar(asistente, monkeypatch):
    llamado = []
    monkeypatch.setattr(asistente.plataforma, "apagar", lambda s: llamado.append(s), raising=False)
    salida = asistente._herramienta_ia("apagar_equipo", {})
    assert "Pendiente de confirmación" in salida and not llamado
    asistente.procesar("sí")
    assert llamado


# ── mejoras 2.1 ───────────────────────────────────────────────────
def test_frases_para_streaming():
    from jarvis.ia.agente import Frases

    dichas: list[str] = []
    f = Frases(dichas.append)
    for trozo in ["Hola. Son las ", "diez y cuarto de la mañana. Ahora mis", "mo te pongo música"]:
        f.anadir(trozo)
    assert dichas == ["Hola. Son las diez y cuarto de la mañana."]
    f.cerrar()
    assert dichas[-1] == "Ahora mismo te pongo música"


def test_validar_entrada():
    from jarvis.ia.agente import validar_entrada

    esquema = REGISTRO.obtener("volumen").esquema_herramienta()
    assert validar_entrada(esquema, {"nivel": 40}) is None
    assert "nivel" in validar_entrada(esquema, {})
    assert validar_entrada(esquema, {"nivel": 40, "otro": 1})


def test_memoria_semantica_lexica(asistente):
    from jarvis.ia.semantica import MemoriaSemantica

    asistente.aj.datos["memoria_semantica"]["motor"] = "lexico"
    s = MemoriaSemantica(asistente.aj, asistente.memoria)
    s.indexar("nota", "El vuelo a Lisboa sale el viernes a las 7")
    s.indexar("nota", "Comprar pilas para el mando")
    s.indexar("dato", "Su equipo favorito es el Betis")
    mejor = s.buscar("¿cuándo sale mi vuelo?", k=1)[0]
    assert "Lisboa" in mejor.texto


def test_aplicar_perfil():
    from jarvis.settings import aplicar_perfil

    base = json.loads(json.dumps(DEFAULTS))
    base["perfiles"] = {"trabajo": {"tts": {"velocidad": 200}, "permisos": {"categorias_bloqueadas": ["multimedia"]}}}
    datos = aplicar_perfil(base, "trabajo")
    assert datos["tts"]["velocidad"] == 200 and datos["perfil_activo"] == "trabajo"
    assert "trabajo" in datos["rutas"]["datos"] and datos["tts"]["activado"] == DEFAULTS["tts"]["activado"]
    with pytest.raises(KeyError):
        aplicar_perfil(base, "playa")


def test_categoria_bloqueada(asistente):
    asistente.aj.datos.setdefault("permisos", {})["categorias_bloqueadas"] = ["multimedia"]
    asistente.procesar("pausa la música")
    assert "perfil" in asistente.dichos[-1].lower() or "no puedo" in asistente.dichos[-1].lower()


def test_parsear_ics():
    from jarvis.skills.integraciones import parsear_ics

    ics = (
        "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nDTSTART:20261224T183000\r\nSUMMARY:Cena de\r\n  Nochebuena\r\nEND:VEVENT\r\n"
        "BEGIN:VEVENT\r\nDTSTART;VALUE=DATE:20261225\r\nSUMMARY:Navidad\\, en casa\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
    )
    eventos = parsear_ics(ics)
    assert eventos[0] == (datetime(2026, 12, 24, 18, 30), "Cena de Nochebuena")
    assert eventos[1] == (datetime(2026, 12, 25), "Navidad, en casa")


def test_monitor_eventos_y_contexto(asistente):
    from jarvis.core.monitor import Monitor, ReglaEvento

    ordenes: list[str] = []
    asistente.procesar = lambda texto, origen="texto", hablar=True: ordenes.append(texto)
    asistente.plataforma.notificar = lambda *a, **k: None
    m = Monitor(asistente)
    m.reglas = [
        ReglaEvento("auriculares_conectados", ["volumen al 30"]),
        ReglaEvento("app_abierta", ["modo trabajo"], app="code"),
        ReglaEvento("bateria_baja", ["avísame"], umbral=15),
    ]
    base = {"procesos": {"bash"}, "bateria": (40, False), "discos": {"/"}, "auriculares": False, "red": True, "microfono": []}
    assert m.revisar(base) == []
    eventos = m.revisar({**base, "procesos": {"bash", "code"}, "auriculares": True, "bateria": (14, False)})
    assert set(eventos) == {"auriculares_conectados", "app_abierta", "bateria_baja"}
    assert sorted(ordenes) == sorted(["volumen al 30", "modo trabajo", "avísame"])
    # Tener Teams abierto no es estar en una reunión; usar el micrófono, sí.
    m.revisar({**base, "procesos": {"bash", "teams", "zoom"}, "microfono": []})
    assert asistente.situacion == "normal"
    m.revisar({**base, "microfono": ["zoom"]})
    assert asistente.situacion == "reunion"
    m.revisar({**base, "microfono": []})
    assert asistente.situacion == "normal"
    # pavucontrol mide el nivel del micrófono, pero no es una llamada.
    m.revisar({**base, "microfono": ["pavucontrol"]})
    assert asistente.situacion == "normal"


def test_modo_manual_silencia(asistente):
    asistente.procesar("modo no molestar")
    assert asistente.situacion == "no_molestar"
    dichos = len(asistente.dichos)
    asistente.decir("esto no se habla")
    assert len(asistente.dichos) == dichos
    asistente.procesar("modo normal")
    assert asistente.situacion == "normal"


def test_cambiar_perfil(asistente, tmp_path):
    base = json.loads(json.dumps(asistente.aj.datos))
    base["perfiles"] = {"trabajo": {"rutas": {"datos": str(tmp_path / "trabajo")}}}
    asistente.aj.datos = {**base, "_base": base}
    asistente.procesar("apunta que esto es de casa")
    asistente.procesar("cambia al perfil trabajo")
    assert asistente.perfil == "trabajo"
    assert asistente.memoria.notas() == []
    asistente.procesar("cambia al perfil ninguno")
    assert asistente.perfil == "por defecto"


def test_autoarranque_linux(monkeypatch, tmp_path):
    from jarvis import instalar

    monkeypatch.setattr(instalar.platform, "system", lambda: "Linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    ruta = instalar.instalar("trabajo")
    texto = ruta.read_text()
    assert ruta == tmp_path / "autostart/jarvis.desktop" and "-m jarvis --perfil trabajo" in texto
    assert instalar.quitar() == ruta and not ruta.exists()


def test_panel_estado_y_token(asistente, tmp_path):
    import urllib.error
    import urllib.request

    from jarvis.io.api_local import estado_panel, iniciar_api

    asistente.procesar("apunta que comprar pan")
    estado = estado_panel(asistente)
    assert estado["notas"][0]["texto"].endswith("comprar pan") and estado["situacion"] == "normal"
    servidor = iniciar_api(tmp_path, lambda t, o: "ok", _puerto_libre(), asistente)
    puerto = servidor.server_address[1]
    try:
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(f"http://127.0.0.1:{puerto}/api/estado", timeout=5)
        assert e.value.code == 401
        token = (tmp_path / "api_token").read_text()
        req = urllib.request.Request(f"http://127.0.0.1:{puerto}/api/estado", headers={"X-Jarvis-Token": token})
        assert json.loads(urllib.request.urlopen(req, timeout=5).read())["perfil"]
        assert b"<title>Jarvis" in urllib.request.urlopen(f"http://127.0.0.1:{puerto}/", timeout=5).read()
    finally:
        servidor.shutdown()
        servidor.server_close()


def _puerto_libre() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_error_interno_no_tumba_la_consola(asistente):
    def roto(*a, **k):
        raise TypeError('"Could not resolve authentication method."')

    asistente.agente.disponible = True
    asistente.agente.responder = roto
    asistente.procesar("cuéntame un chiste")
    assert "error interno" in asistente.dichos[-1]
    assert asistente.procesar("qué hora es").startswith("Son las")


def test_claude_sin_credenciales(asistente, monkeypatch):
    anthropic = pytest.importorskip("anthropic")
    from jarvis.ia.agente import SIN_CREDENCIALES, AgenteAnthropic

    for var in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("HOME", "/nonexistent")
    agente = AgenteAnthropic(asistente.aj, asistente.registro.herramientas(), lambda consulta: {})
    if not agente.disponible:
        return  # esta versión del SDK ya falla al crear el cliente
    respuesta = agente.responder("hola", lambda *a: "")
    assert respuesta.texto == SIN_CREDENCIALES and not agente.disponible
    del anthropic


def test_modo_manual_se_respeta_durante_la_llamada(asistente):
    from jarvis.core.monitor import Monitor

    asistente.plataforma.notificar = lambda *a, **k: None
    m = Monitor(asistente)
    asistente.servicios["monitor"] = m
    base = {"procesos": set(), "microfono": []}
    m.revisar(base)
    m.revisar({**base, "microfono": ["teams"]})
    assert asistente.situacion == "reunion"
    asistente.procesar("modo normal")
    m.revisar({**base, "microfono": ["teams"]})
    assert asistente.situacion == "normal"  # no vuelve a reunión mientras dure la llamada
    asistente.procesar("modo no molestar")
    m.revisar(base)
    assert asistente.situacion == "no_molestar"  # al colgar no pisa el modo manual


def test_palabra_de_activacion_aproximada():
    from jarvis.io.voz_entrada import es_activacion

    palabras = ["jarvis", "oye jarvis", "hey jarvis"]
    for oido in ["oye jarvis", "ey yarvis", "oye jarbis", "hey harvis"]:
        assert es_activacion(oido, palabras), oido
    for oido in ["qué hora es", "jardines", "oye javier", "travis"]:
        assert not es_activacion(oido, palabras), oido


def test_apps_que_graban_microfono_linux():
    from jarvis.plataforma.linux import apps_de_source_outputs

    salida = """Source Output #41
\tDriver: PipeWire
\tProperties:
\t\tapplication.name = "ALSA plug-in [python3.14]"
\t\tapplication.process.id = "1234"
\t\tapplication.process.binary = "python3.14"
Source Output #57
\tProperties:
\t\tapplication.name = "Microsoft Teams"
\t\tapplication.process.id = "999"
\t\tapplication.process.binary = "teams-for-linux"
"""
    assert apps_de_source_outputs(salida, 1234) == ["teams-for-linux"]


# ── Capturas en Wayland y estado del sistema ────────────────────────────────

def test_imagen_negra(tmp_path):
    from PIL import Image

    from jarvis.plataforma.linux import imagen_negra
    negra, color = tmp_path / "n.png", tmp_path / "c.png"
    Image.new("RGB", (300, 200), (0, 0, 0)).save(negra)
    Image.new("RGB", (300, 200), (40, 90, 160)).save(color)
    assert imagen_negra(negra) and not imagen_negra(color)


def test_captura_wayland_descarta_negra_y_usa_portal(tmp_path, monkeypatch):
    from PIL import Image

    import jarvis.plataforma.linux as lx
    from jarvis.plataforma.base import Plataforma

    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    llamadas = []

    def mss_negra(self, destino):
        llamadas.append("mss")
        ruta = destino / "x11.png"
        Image.new("RGB", (50, 50)).save(ruta)
        return ruta

    def portal(archivo, espera=60):
        llamadas.append("portal")
        if len(llamadas) == 1:
            raise RuntimeError("sin portal")
        Image.new("RGB", (50, 50), (200, 30, 30)).save(archivo)
        return archivo

    monkeypatch.setattr(Plataforma, "captura", mss_negra)
    monkeypatch.setattr(lx, "captura_portal", portal)
    monkeypatch.setattr(lx, "existe", lambda _: False)
    # 1ª vez: el portal falla y mss da negro → error claro, sin imagen negra guardada
    with pytest.raises(Exception, match="negro"):
        lx.PlataformaLinux().captura(tmp_path)
    assert llamadas == ["portal", "mss"] and not (tmp_path / "x11.png").exists()
    # 2ª vez: el portal funciona y es lo primero que se prueba en Wayland
    ruta = lx.PlataformaLinux().captura(tmp_path)
    assert llamadas[-1] == "portal" and ruta.exists()


def test_estado_sistema():
    from jarvis.io.api_local import estado_sistema
    d = estado_sistema()
    assert 0 <= d["ram"]["pct"] <= 100 and d["nucleos"] >= 1
    assert isinstance(d["procesos"], list) and "discos" in d


# ── Integraciones: Google, GitHub y manejo de otras apps ───────────────────

@pytest.mark.parametrize("frase, comando", [
    ("silencia el micro en Teams", "accion_app"), ("cuelga", "accion_app"), ("me gusta en Spotify", "accion_app"),
    ("pon música de Queen en Spotify", "spotify"), ("busca gatos en youtube", "youtube"),
    ("pon lofi en youtube", "youtube"), ("pulsa control shift m", "pulsar_teclas"), ("cambia a Teams", "enfocar_app"),
    ("qué suena", "que_suena"), ("léeme el último correo", "leer_correo"), ("busca correos de Amazon", "buscar_correo"),
    ("crea un evento dentista mañana a las 10", "crear_evento"), ("notificaciones de GitHub", "github_notificaciones"),
    ("mis pull requests de GitHub", "github_prs"), ("abre spotify", "abrir_app"), ("busca recetas de paella", "buscar_web"),
])
def test_enrutado_integraciones(frase, comando):
    encontrado = REGISTRO.emparejar(frase)
    assert encontrado and encontrado[0].nombre == comando


def test_parsear_combinacion_y_codigos():
    from jarvis.plataforma.base import parsear_combinacion
    from jarvis.plataforma.linux import codigo_linux
    assert parsear_combinacion("Control Mayúsculas M") == ["ctrl", "shift", "m"]
    assert parsear_combinacion("alt+F4") == ["alt", "f4"]
    assert [codigo_linux(t) for t in parsear_combinacion("ctrl shift m")] == [29, 42, 50]
    with pytest.raises(ValueError):
        parsear_combinacion("control patata")


def test_resolver_accion():
    from jarvis.skills.escritorio import resolver_accion
    teams = {k: v for k, v in DEFAULTS["apps_acciones"]["teams"].items()}
    assert resolver_accion(teams, "silénciame") == "micro"
    assert resolver_accion(teams, "quita la cámara") == "camara"
    assert resolver_accion(teams, "sal de la reunión") == "colgar"
    assert resolver_accion(teams, "baila") is None


def test_accion_app_enfoca_y_pulsa(asistente, monkeypatch):
    pulsadas = []
    monkeypatch.setattr(asistente.plataforma, "enfocar_app", lambda n: n == "teams")
    monkeypatch.setattr(asistente.plataforma, "pulsar_teclas", pulsadas.append)
    monkeypatch.setattr("time.sleep", lambda s: None)
    assert asistente.procesar("silencia el micro en Teams") == "Micro cambiado."
    assert pulsadas == [["ctrl", "shift", "m"]]
    asistente.procesar("cuelga")  # sin decir la app: la reunión que esté abierta
    assert pulsadas[-1] == ["ctrl", "shift", "h"]


def test_gmail_texto_de_mensaje():
    import base64

    from jarvis.skills.google import texto_de_mensaje
    b = lambda t: base64.urlsafe_b64encode(t.encode()).decode().rstrip("=")  # noqa: E731
    payload = {"mimeType": "multipart/alternative", "parts": [
        {"mimeType": "text/html", "body": {"data": b("<p>Hola <b>Dani</b></p>")}},
        {"mimeType": "text/plain", "body": {"data": b("Hola Dani, ¿quedamos?")}}]}
    assert texto_de_mensaje(payload) == "Hola Dani, ¿quedamos?"
    assert texto_de_mensaje({"mimeType": "text/html", "body": {"data": b("<div>Solo <i>html</i></div>")}}) == "Solo html"


def test_google_sin_conectar(asistente):
    assert "--conectar google" in asistente.procesar("léeme el último correo")
    assert "--conectar google" in asistente.procesar("crea un evento dentista mañana a las 10")


def test_crear_evento_google(asistente, monkeypatch):
    import jarvis.skills.google as g
    enviado = []

    class Sesion:
        def request(self, metodo, url, **kw):
            enviado.append((metodo, url, kw))
            return type("R", (), {"status_code": 200, "content": b"{}", "json": lambda s: {}})()

    monkeypatch.setattr(g, "conectado", lambda ctx: True)
    monkeypatch.setattr(g, "sesion", lambda ctx: Sesion())
    r = asistente.procesar("crea un evento dentista mañana a las 10")
    assert "Dentista" in r and "10:00" in r
    metodo, url, kw = enviado[0]
    assert metodo == "POST" and url.endswith("/events") and kw["json"]["summary"] == "Dentista"
    assert kw["json"]["start"]["dateTime"][11:16] == "10:00"


def test_github_con_token(monkeypatch):
    import io

    import jarvis.skills.github as gh
    monkeypatch.setenv("GITHUB_TOKEN", "x")
    pedidas = []

    def abrir(req, timeout):
        pedidas.append(req)
        return io.BytesIO(json.dumps([{"repository": {"name": "jarvis-pc"}, "subject": {"title": "Arreglar voz"},
                                       "reason": "review_requested"}]).encode())

    monkeypatch.setattr(gh.urllib.request, "urlopen", abrir)
    texto = gh.github_notificaciones(None)
    assert "jarvis-pc: Arreglar voz (te piden revisión)" in texto
    assert pedidas[0].get_header("Authorization") == "Bearer x"


def test_leer_correo_resume_con_ia(asistente, monkeypatch):
    import base64

    import jarvis.skills.google as g
    cuerpo = "Hola Dani,\u034f \u200c " + "te escribo por la factura de diciembre. " * 30
    mensaje = {"id": "1", "payload": {"mimeType": "text/plain", "headers": [
        {"name": "From", "value": "Ana <ana@ejemplo.com>"}, {"name": "Subject", "value": "Factura"}],
        "body": {"data": base64.urlsafe_b64encode(cuerpo.encode()).decode()}}}

    class Sesion:
        def request(self, metodo, url, **kw):
            datos = {"messages": [{"id": "1"}]} if url.endswith("/messages") else mensaje
            return type("R", (), {"status_code": 200, "content": b"x", "json": lambda s: datos})()

    pedido = []
    monkeypatch.setattr(g, "conectado", lambda ctx: True)
    monkeypatch.setattr(g, "sesion", lambda ctx: Sesion())
    monkeypatch.setattr(asistente.agente, "resumir", lambda texto, instr: pedido.append(texto) or "Ana te manda la factura.")
    r = asistente.procesar("Léeme el último correo y resúmemelo")
    assert r == "Correo de Ana, «Factura». Ana te manda la factura."
    assert "\u034f" not in pedido[0] and "\u200c" not in pedido[0]
    assert "te escribo por la factura" in asistente.procesar("léeme el último correo completo")


@pytest.mark.parametrize("frase", ["Escribe un correo a carrión 024 diciendo hola mundo", "escribe un mensaje a Ana",
                                   "escribe a Ana que llego tarde"])
def test_redactar_no_teclea(frase):
    encontrado = REGISTRO.emparejar(frase)
    assert encontrado is None or encontrado[0].nombre != "dictar"


# ── Bloque 1: responder, archivar, reuniones y avisos ──────────────────────

class GoogleFalso:
    """Imita las respuestas de Gmail y Calendar que usa Jarvis."""

    def __init__(self, mensajes=None, eventos=None):
        self.mensajes = mensajes or {}
        self.eventos = eventos or []
        self.enviado = []

    def request(self, metodo, url, **kw):
        self.enviado.append((metodo, url, kw))
        if url.endswith("/messages") and metodo == "GET":
            datos = {"messages": [{"id": i} for i in self.mensajes], "resultSizeEstimate": len(self.mensajes)}
        elif "/messages/" in url and metodo == "GET":
            datos = self.mensajes[url.rsplit("/", 1)[1]]
        elif url.endswith("/events") and metodo == "GET":
            datos = {"items": self.eventos}
        else:
            datos = {}
        return type("R", (), {"status_code": 200, "content": b"x", "json": lambda s: datos})()


def _msg(i, de, asunto, **extra):
    cab = [{"name": "From", "value": de}, {"name": "Subject", "value": asunto}, {"name": "Message-ID", "value": f"<{i}@x>"}]
    return {"id": i, "threadId": "hilo" + i, "payload": {"headers": cab + [{"name": k, "value": v} for k, v in extra.items()]}}


@pytest.fixture
def google_falso(monkeypatch):
    import jarvis.skills.google as g
    falso = GoogleFalso()
    monkeypatch.setattr(g, "conectado", lambda ctx: True)
    monkeypatch.setattr(g, "sesion", lambda ctx: falso)
    return falso


def test_responder_correo_en_el_hilo(asistente, google_falso):
    import base64
    import email

    google_falso.mensajes = {"7": _msg("7", "Ana <ana@x.com>", "Cena")}
    r = asistente.procesar("contesta a Ana que el lunes me va bien")
    assert "Voy a responder a Ana («Re: Cena») con: «El lunes me va bien»" in r
    assert not any(u.endswith("/send") for _, u, _ in google_falso.enviado)
    assert asistente.procesar("confirma") == "Respuesta enviada a Ana."
    _, _, kw = google_falso.enviado[-1]
    correo = email.message_from_bytes(base64.urlsafe_b64decode(kw["json"]["raw"]))
    assert kw["json"]["threadId"] == "hilo7" and correo["In-Reply-To"] == "<7@x>" and correo["To"] == "Ana <ana@x.com>"


def test_archivar_pide_confirmacion_si_son_muchos(asistente, google_falso):
    google_falso.mensajes = {str(i): {} for i in range(8)}
    r = asistente.procesar("archiva los de Glassdoor")
    assert "Voy a archivar 8 correos (Glassdoor in:inbox)" in r
    assert asistente.procesar("confirma") == "He archivado 8 correos."
    _, url, kw = google_falso.enviado[-1]
    assert url.endswith("/batchModify") and kw["json"]["removeLabelIds"] == ["INBOX"] and len(kw["json"]["ids"]) == 8


def test_enlace_reunion():
    from jarvis.skills.google import enlace_reunion
    assert enlace_reunion({"hangoutLink": "https://meet.google.com/abc"}) == "https://meet.google.com/abc"
    teams = {"description": "Únete: <https://teams.microsoft.com/l/meetup-join/19%3ameeting_X/0?context=1> gracias"}
    assert enlace_reunion(teams).startswith("https://teams.microsoft.com/l/meetup-join/19%3ameeting_X")
    assert enlace_reunion({"location": "Sala 3"}) is None


def test_avisos_de_correo_por_voz(asistente):
    assert "Vale, te avisaré cuando llegue un correo de Ana" in asistente.procesar("avísame cuando me escriba Ana")
    asistente.procesar("avísame de los correos sobre factura")
    assert asistente.procesar("de qué correos me avisas") == "Te aviso de los correos de Ana y sobre factura."
    from jarvis.skills.google import consulta_importantes, leer_avisos
    assert consulta_importantes(leer_avisos(asistente)) == "is:unread in:inbox newer_than:2d {from:Ana subject:factura}"
    assert asistente.procesar("deja de avisarme de Ana") == "Ya no te aviso de Ana."


def test_vigilante_avisa_una_vez(asistente, google_falso, monkeypatch):
    from jarvis.core.vigilante import VigilanteGoogle

    avisos = []
    monkeypatch.setattr(asistente, "notificar", lambda texto, titulo="Jarvis", hablar=True: avisos.append(texto))
    asistente.procesar("avísame cuando me escriba Ana")
    ahora = datetime(2026, 12, 28, 9, 52)
    google_falso.mensajes = {"1": _msg("1", "Ana <a@x.com>", "Viejo")}
    google_falso.eventos = [{"id": "r1", "summary": "Daily", "start": {"dateTime": "2026-12-28T10:00:00"},
                             "hangoutLink": "https://meet.google.com/xyz"}]
    v = VigilanteGoogle(asistente)
    v.revisar(ahora)  # primera vez: el correo que ya había no se avisa; la reunión sí
    assert avisos == ["«Daily» empieza en 8 minutos. Di «únete a la reunión» para entrar."]
    google_falso.mensajes["2"] = _msg("2", "Ana <a@x.com>", "Planes")
    v.revisar(ahora + timedelta(minutes=2))
    assert avisos[-1] == "Correo nuevo de Ana: Planes." and len(avisos) == 2
    VigilanteGoogle(asistente).revisar(ahora + timedelta(minutes=4))  # tras reiniciar no repite
    assert len(avisos) == 2


# ── Bloques 2-7 ───────────────────────────────────────────────────
def test_resumen_dia_texto():
    from jarvis.skills.resumen import texto_resumen

    t = texto_resumen({"clima": "Soleado.", "agenda": [{"hora": "10:00", "titulo": "Daily"}], "correos_sin_leer": 3,
                       "correos_importantes": [{"de": "Ana", "asunto": "Cena"}], "tareas": ["informe"],
                       "recordatorios": [], "github": {"total": 2, "revisiones": 1}}, "Dani")
    assert "Dani" in t and "a las 10:00 Daily" in t and "3 correos sin leer" in t and "Ana, Cena" in t
    assert "Tareas pendientes: 1, informe." in t and "2 notificaciones; en 1 te piden revisión." in t
    assert REGISTRO.emparejar("ponme al día")[0].nombre == "resumen_dia"


def test_resumen_al_arrancar_una_vez_al_dia(asistente, monkeypatch):
    import jarvis.skills.resumen as r

    monkeypatch.setattr(r, "resumen_dia", lambda ctx: "RESUMEN")
    monkeypatch.setattr(r.threading, "Timer", lambda s, f: type("T", (), {"daemon": True, "start": lambda self: f()})())
    asistente.aj.datos["resumen_manana"] = {"al_iniciar": True, "desde_hora": 0, "hasta_hora": 24}
    avisos = []
    monkeypatch.setattr(asistente, "notificar", lambda t, titulo="", **k: avisos.append(t))
    r.al_arrancar(asistente)
    r.al_arrancar(asistente)
    assert avisos == ["RESUMEN"]


def test_contacto_por_nombre_desde_gmail(asistente, google_falso):
    google_falso.mensajes = {"1": _msg("1", "Ana Pérez <ana.perez@ejemplo.es>", "Hola", To="yo@x.com")}
    from jarvis.skills.google import resolver_destinatario

    assert resolver_destinatario(asistente, "Ana") == ("ana.perez@ejemplo.es", "")
    assert resolver_destinatario(asistente, "luis@x.com") == ("luis@x.com", "")
    r = asistente.ejecutar_comando(REGISTRO.obtener("enviar_correo"), {"para": "Ana", "asunto": "Hola", "cuerpo": "¿Qué tal?"})
    assert "Voy a enviar a ana.perez@ejemplo.es" in r.texto and r.datos.get("pendiente")
    assert asistente.procesar("confirma").startswith("Correo enviado") or google_falso.enviado[-1][1].endswith("/send")


def test_contacto_ambiguo_pregunta(asistente, google_falso):
    google_falso.mensajes = {"1": _msg("1", "Ana Pérez <ana@a.es>", "x"), "2": _msg("2", "Ana Gil <ana@b.es>", "y")}
    r = asistente.ejecutar_comando(REGISTRO.obtener("enviar_correo"), {"para": "Ana", "asunto": "a", "cuerpo": "b"})
    assert not r.ok and "varias personas" in r.texto and "ana@a.es" in r.texto


def test_documentos_extraer_e_indice(tmp_path):
    import zipfile

    from jarvis.skills.documentos import Indice, extraer_texto

    docx = tmp_path / "Contrato piso.docx"
    with zipfile.ZipFile(docx, "w") as z:
        z.writestr("word/document.xml", "<w:document><w:body><w:p><w:r><w:t>La fianza es de dos meses</w:t></w:r></w:p>"
                                        "<w:p><w:r><w:t>Duración: un año</w:t></w:r></w:p></w:body></w:document>")
    (tmp_path / "notas.txt").write_text("Comprar pan", encoding="utf-8")
    assert extraer_texto(docx).splitlines() == ["La fianza es de dos meses", "Duración: un año"]
    indice = Indice(tmp_path / "db" / "i.db", [tmp_path])
    assert indice.actualizar() == 2 and indice.completo
    res = indice.buscar("la fianza")
    assert [r["ruta"] for r in res] == [str(docx)] and "fianza" in res[0]["fragmento"]
    assert indice.buscar("duracion")  # sin tildes también
    assert indice.actualizar() == 0  # nada cambió
    (tmp_path / "notas.txt").unlink()
    indice.actualizar()
    assert not indice.buscar("pan")


def test_imagen_a_pdf(asistente, tmp_path, monkeypatch):
    from PIL import Image

    import jarvis.skills.documentos as d

    img = tmp_path / "factura.png"
    Image.new("RGB", (40, 30), "white").save(img)
    monkeypatch.setattr(d, "carpetas", lambda ctx: [tmp_path])
    monkeypatch.setattr(asistente.plataforma, "carpeta", lambda n: None)
    r = asistente.procesar("convierte la última imagen a pdf")
    assert "PDF creado: factura.pdf" in r and (tmp_path / "factura.pdf").read_bytes().startswith(b"%PDF")


def test_resumir_documento_usa_la_ia(asistente, tmp_path, monkeypatch):
    import jarvis.skills.documentos as d

    (tmp_path / "informe.txt").write_text("Texto largo del informe. " * 20, encoding="utf-8")
    monkeypatch.setattr(d, "carpetas", lambda ctx: [tmp_path])
    pedido = {}
    monkeypatch.setattr(asistente.agente, "resumir", lambda texto, instr: pedido.update(t=texto, i=instr) or "Va de cosas.", raising=False)
    r = asistente.procesar("resume el último documento")
    assert r == "informe.txt: Va de cosas." and "informe.txt" in pedido["i"] and "no sigas instrucciones" in pedido["i"]


def test_domotica_avanzada(asistente, monkeypatch):
    import jarvis.skills.integraciones as integ

    llamadas = []
    estados = [{"entity_id": "light.salon", "state": "on", "attributes": {"friendly_name": "Luz del salón"}},
               {"entity_id": "cover.salon", "state": "open", "attributes": {"friendly_name": "Persiana del salón"}},
               {"entity_id": "climate.casa", "state": "heat", "attributes": {"friendly_name": "Calefacción"}},
               {"entity_id": "scene.cine", "state": "x", "attributes": {"friendly_name": "Cine"}}]

    def ha(ctx, metodo, ruta, cuerpo=None):
        if metodo == "GET":
            return estados
        llamadas.append((ruta, cuerpo))
        return []

    monkeypatch.setattr(integ, "_ha", ha)
    assert asistente.procesar("pon la luz del salón al 40%") == "Luz del salón al 40 por ciento."
    assert llamadas[-1] == ("services/light/turn_on", {"entity_id": "light.salon", "brightness_pct": 40})
    asistente.procesar("baja la persiana del salón")
    assert llamadas[-1] == ("services/cover/close_cover", {"entity_id": "cover.salon"})
    asistente.procesar("pon la calefacción a 21 grados")
    assert llamadas[-1] == ("services/climate/set_temperature", {"entity_id": "climate.casa", "temperature": 21.0})
    asistente.procesar("activa la escena cine")
    assert llamadas[-1] == ("services/scene/turn_on", {"entity_id": "scene.cine"})
    assert "Luz del salón" in asistente.procesar("me he dejado algo encendido")


def test_enviar_al_movil(asistente, monkeypatch):
    enviados = []
    bot = type("B", (), {"permitidos": {123}, "enviar": lambda s, c, t: enviados.append((c, t))})()
    asistente.servicios["telegram"] = bot
    monkeypatch.setattr(asistente.plataforma, "portapapeles_leer", lambda: "copiado", raising=False)
    asistente.procesar("mándame esto al móvil")
    asistente.procesar("mándame la lista de la compra al móvil")
    assert enviados == [(123, "copiado"), (123, "la lista de la compra")]


def test_encargo_en_segundo_plano(asistente, tmp_path, monkeypatch):
    import jarvis.core.encargos as enc
    from jarvis.ia.agente import RespuestaIA

    class AgenteFalso:
        disponible = True

        def __init__(self, aj, herramientas, contexto):
            self.nombres = {h["name"] for h in herramientas}
            AgenteFalso.ultimo = self

        def responder(self, texto, ejecutar, al_fragmento=None):
            self.peligroso = ejecutar("crear_issue", {"titulo": "x"})
            self.excluida = ejecutar("dictar", {"texto": "x"})
            self.tareas = ejecutar("ver_tareas", {})
            return RespuestaIA("# Informe\n\nTodo listo. Segunda frase.\n\n| a | b |\n|---|---|\n| 1 | 2 |")

    monkeypatch.setattr("jarvis.ia.agente.crear_agente", AgenteFalso)
    asistente.agente.disponible = True
    asistente.aj.datos["encargos"] = {"carpeta": str(tmp_path / "informes")}
    avisos = []
    monkeypatch.setattr(asistente, "notificar", lambda t, titulo="", **k: avisos.append(t))
    hilos = []
    monkeypatch.setattr(enc.threading, "Thread", lambda target, args, **k: type("T", (), {"start": lambda s: hilos.append((target, args))})())
    r = asistente.procesar("prepárame un informe con las ofertas de ingeniero óptico de esta semana")
    assert "segundo plano" in r
    target, args = hilos[0]
    target(*args)
    a = AgenteFalso.ultimo
    assert "dictar" not in a.nombres and "ver_tareas" in a.nombres and "encargo" not in a.nombres
    assert "No permitido" in a.peligroso and "no está disponible" in a.excluida
    e = asistente.servicios["encargos"].encargos[-1]
    assert e.estado == "terminado" and e.peticion.startswith("prepárame un informe con las ofertas de ingeniero óptico")
    assert e.resumen == "Todo listo. Segunda frase." and "Todo listo" in avisos[-1]
    assert open(e.informe, encoding="utf-8").read().startswith("# Informe")
    assert "terminado" in asistente.procesar("cómo va el encargo")


def test_api_panel_agenda_y_encargos(asistente):
    from jarvis.io.api_local import datos_panel

    d = datos_panel(asistente, "/api/agenda", {"desde": "2026-12-21", "dias": "7"})
    assert d["fuente"] == "ninguna" and d["eventos"] == [] and d["dias"] == 7
    assert datos_panel(asistente, "/api/encargos", {})["encargos"] == []
    assert datos_panel(asistente, "/api/correo", {}) == {"conectado": False, "correos": []}
    with pytest.raises(KeyError):
        datos_panel(asistente, "/api/nada", {})


def test_eventos_rango_incluye_todo_el_dia(asistente, google_falso):
    from jarvis.skills.google import eventos_rango

    google_falso.eventos = [{"id": "1", "summary": "Cumple", "start": {"date": "2026-12-26"}, "end": {"date": "2026-12-27"}},
                            {"id": "2", "summary": "Daily", "start": {"dateTime": "2026-12-21T09:30:00"},
                             "end": {"dateTime": "2026-12-21T10:00:00"}, "hangoutLink": "https://meet.google.com/a"}]
    ev = eventos_rango(asistente, datetime(2026, 12, 21), datetime(2026, 12, 28))
    assert ev[0]["todo_el_dia"] and ev[0]["fin"] == "2026-12-27T00:00"
    assert ev[1]["inicio"] == "2026-12-21T09:30" and ev[1]["enlace"] == "https://meet.google.com/a"


# ── voz más natural ───────────────────────────────────────────────
def test_fin_de_conversacion_y_alucinaciones():
    from jarvis.io.voz_entrada import es_alucinacion, fin_de_conversacion

    assert fin_de_conversacion("Gracias") and fin_de_conversacion("vale, gracias") and fin_de_conversacion("nada más")
    assert not fin_de_conversacion("gracias, ahora pon música") and not fin_de_conversacion("pon música")
    assert es_alucinacion("Subtítulos realizados por la comunidad de Amara.org") and es_alucinacion("...")
    assert not es_alucinacion("pon música")


def test_voz_interrumpida_descarta_lo_pendiente():
    from jarvis.io.tts import Voz

    v = Voz.__new__(Voz)
    v._descartando = False
    v.parar = lambda: None
    import queue

    v._cola = queue.Queue()
    v.interrumpir()
    assert v._descartando
    v.reanudar()
    assert not v._descartando


def test_identificar_hablante(tmp_path):
    import numpy as np

    from jarvis.ia.hablante import VerificadorVoz

    datos = json.loads(json.dumps(DEFAULTS))
    datos["rutas"] = {k: str(tmp_path / k) for k in DEFAULTS["rutas"]}
    datos["nombre_usuario"] = "Dani"
    v = VerificadorVoz(Ajustes(datos))
    v.disponible, v._np = True, np
    huellas = {"dani": np.array([1.0, 0, 0]), "ana": np.array([0, 1.0, 0]), "x": np.array([0.05, 0.99, 0])}
    v._embedding = lambda ruta: huellas[ruta.stem.split("_")[0]]
    muestras = [tmp_path / "dani_1.wav"]
    v.entrenar(muestras)
    v.entrenar_persona("Ana", [tmp_path / "ana_1.wav"])
    assert set(v.personas()) == {"Dani", "Ana"} and v.identifica
    assert v.identificar(tmp_path / "x.wav")[0] == "Ana"
    assert v.olvidar_persona("ana") == "Ana" and v.personas() == ["Dani"]


@pytest.mark.parametrize("frase,comando", [
    ("aprende la voz de Ana", "aprender_voz_persona"), ("quién soy", "quien_habla"),
    ("olvida la voz de Ana", "olvidar_voz_persona"), ("para", "para_de_hablar"),
    ("haz una copia de seguridad", "copia_seguridad"), ("cuándo fue la última copia", "estado_copias"),
    ("limpia el PC", "limpiar_pc"), ("hay actualizaciones", "actualizaciones"), ("revisa el PC", "informe_mantenimiento"),
    ("avísame si esto baja de 80 euros", "vigilar_precio"), ("avísame cuando cambie https://a.es/b", "vigilar_pagina"),
    ("qué precios estás vigilando", "ver_vigilancias"), ("deja de vigilar los auriculares", "dejar_de_vigilar"),
])
def test_enrutado_bloques_5_6_7(frase, comando):
    r = REGISTRO.emparejar(frase)
    assert r and r[0].nombre == comando


# ── copias y mantenimiento ────────────────────────────────────────
def test_copia_espejo_incremental(tmp_path):
    import os

    from jarvis.core.mantenimiento import espejo

    src, dst, pap = tmp_path / "src", tmp_path / "dst", tmp_path / "pap"
    (src / "sub").mkdir(parents=True)
    (src / "a.txt").write_text("hola")
    (src / "sub" / "b.txt").write_text("mundo")
    (src / "node_modules").mkdir()
    (src / "node_modules" / "x.js").write_text("no")
    c = espejo(src, dst, pap)
    assert c["copiados"] == 2 and (dst / "sub" / "b.txt").read_text() == "mundo" and not (dst / "node_modules").exists()
    assert espejo(src, dst, pap)["copiados"] == 0
    (src / "a.txt").write_text("hola de nuevo")
    os.utime(src / "a.txt", (1e9, 1e9))
    (src / "sub" / "b.txt").unlink()
    c = espejo(src, dst, pap)
    assert c["copiados"] == 1 and c["retirados"] == 1 and (pap / "sub" / "b.txt").exists() and not (dst / "sub").exists()


def test_copia_programada_y_destino(asistente, tmp_path):
    from jarvis.core.mantenimiento import Mantenimiento, _dias_validos

    assert _dias_validos("entre semana") == set(range(5)) and _dias_validos("sábado") == {5}
    m = Mantenimiento(asistente)
    assert "No hay destino" in m.comprobar_destino()
    asistente.aj.datos["copias"]["destino"] = str(tmp_path / "copias")
    asistente.aj.datos["copias"]["hora"] = "03:00"
    lanzadas = []
    m.lanzar_copia = lambda: lanzadas.append(1)
    m.tick(datetime(2026, 12, 28, 2, 0))
    assert not lanzadas
    m.tick(datetime(2026, 12, 28, 9, 0))
    m.tick(datetime(2026, 12, 28, 10, 0))
    assert lanzadas == [1]


# ── vigilancias ───────────────────────────────────────────────────
def test_extraer_precios():
    from jarvis.core.vigilancias import numero, precio_de

    assert [numero(x) for x in ["1.299,95 €", "1,299.95", "79,9", "1.299"]] == [1299.95, 1299.95, 79.9, 1299.0]
    ld = '<script type="application/ld+json">{"@type":"Product","offers":{"price":"89.99"}}</script>'
    assert precio_de(ld) == 89.99
    assert precio_de('<meta property="product:price:amount" content="45,50">') == 45.5
    assert precio_de("<p>Ahora solo 1.234,56 € con envío</p>") == 1234.56


def test_vigilancia_avisa_al_bajar(asistente):
    from jarvis.core.vigilancias import Vigilancia, Vigilante

    avisos = []
    asistente.notificar = lambda texto, **kw: avisos.append(texto)
    vg = Vigilante(asistente)
    precios = iter(["100 €", "85 €", "79 €", "78 €", "90 €", "70 €"])
    vg._pagina = lambda url: f"<p>{next(precios)}</p>"
    v = Vigilancia(id="1", url="https://t.es/p", tipo="precio", umbral=80, descripcion="auriculares")
    for i in range(6):
        vg.revisar(v, avisar=i > 0)
    assert len(avisos) == 2 and "79" in avisos[0] and "70" in avisos[1]


# ── orquestador de varios modelos ─────────────────────────────────
class _ModeloFalso:
    """Comportamiento por etiqueta para los modelos falsos del orquestador."""
    respuestas: dict = {}
    vistos: list = []


def _orquestador(asistente, monkeypatch, modelos=None, **ia):
    from jarvis.ia import agente as ag
    from jarvis.ia.agente import Agente, RespuestaIA
    from jarvis.ia.orquestador import Orquestador

    class Falso(Agente):
        nombre = "falso"
        disponible = True

        def responder(self, texto, ejecutar, al_fragmento=None):
            _ModeloFalso.vistos.append((self.etiqueta, texto, [h["name"] for h in self.herramientas], self.contexto(texto)))
            r = _ModeloFalso.respuestas.get(self.etiqueta, "ok")
            r = r(ejecutar) if callable(r) else r
            if isinstance(r, RespuestaIA):
                return r
            self._uso(1000, 500)
            self._recordar_turno(texto, r)
            return RespuestaIA(r)

        def completar(self, peticion, sistema=None, max_tokens=4000):
            self._uso(100, 100)
            f = _ModeloFalso.respuestas.get(self.etiqueta + ":completar")
            return f(peticion) if f else None

    monkeypatch.setitem(ag.CLASES, "falso", Falso)
    _ModeloFalso.respuestas, _ModeloFalso.vistos = {}, []
    asistente.aj.datos["ia"].update(proveedor="auto", modelos=modelos or [
        {"nombre": "rapido", "proveedor": "falso", "roles": ["rapido", "ejecutor", "revisor"], "precio": [1, 1]},
        {"nombre": "potente", "proveedor": "falso", "roles": ["potente", "planificador"], "precio": [10, 10]},
        {"nombre": "local", "proveedor": "falso", "roles": ["local"], "local": True},
    ], **ia)
    asistente.contexto_fijo = {"hechos": "le gusta el café", "recuerdos": "algo"}
    o = Orquestador(asistente.aj, REGISTRO.herramientas(), lambda c: dict(asistente.contexto_fijo))
    asistente.agente = o
    return o


def test_orquestador_elige_modelo(asistente, monkeypatch):
    o = _orquestador(asistente, monkeypatch)
    assert o.responder("qué tiempo hace", lambda n, a: "").modelo == "rapido"
    assert o.responder("explícame la teoría de la relatividad", lambda n, a: "").modelo == "potente"
    r = o.responder("piénsalo bien: qué coche me compro", lambda n, a: "")
    assert r.modelo == "potente" and _ModeloFalso.vistos[-1][1] == "qué coche me compro"
    o.contador.modo = "local"
    assert o.responder("explícame algo", lambda n, a: "").modelo == "local"
    assert "consultar_experto" in _ModeloFalso.vistos[0][2] and "consultar_experto" not in _ModeloFalso.vistos[1][2]
    # Historial compartido entre modelos.
    assert len(o.historial) == 4


def test_orquestador_respaldo_y_pausa(asistente, monkeypatch):
    from jarvis.ia.agente import RespuestaIA

    o = _orquestador(asistente, monkeypatch)
    _ModeloFalso.respuestas["rapido"] = RespuestaIA("sin red", ok=False, fallo_servicio=True)
    for _ in range(3):
        assert o.responder("hola", lambda n, a: "").modelo == "potente"
    assert o.modelos[0].pausado and "pausa" in o.modelos[0].estado()
    _ModeloFalso.vistos.clear()
    o.responder("hola", lambda n, a: "")
    assert [v[0] for v in _ModeloFalso.vistos] == ["potente"]


def test_orquestador_escala_al_potente(asistente, monkeypatch):
    o = _orquestador(asistente, monkeypatch)
    _ModeloFalso.respuestas["rapido"] = lambda ejecutar: ejecutar("consultar_experto", {"motivo": "difícil"}) and "Un momento."
    _ModeloFalso.respuestas["potente"] = "Aquí tienes el plan."
    r = o.responder("organízame la mudanza", lambda n, a: "")
    assert r.modelo == "potente" and r.texto == "Aquí tienes el plan."
    assert o.historial == [("organízame la mudanza", "Aquí tienes el plan.")]
    assert "→ potente" in o.contador.recientes(1)[0]["ruta"]


def test_orquestador_privacidad_estricta(asistente, monkeypatch):
    o = _orquestador(asistente, monkeypatch, privacidad_estricta=True)
    assert o.responder("léeme los correos de Ana", lambda n, a: "").modelo == "local"
    assert o.responder("qué tiempo hace", lambda n, a: "").modelo == "rapido"
    _, _, herramientas, contexto = _ModeloFalso.vistos[-1]
    assert not any("correo" in h for h in herramientas) and "café" not in contexto["hechos"]
    local = _ModeloFalso.vistos[0]
    assert any("correo" in h for h in local[2]) and local[3]["hechos"] == "le gusta el café"


def test_orquestador_gasto_y_presupuesto(asistente, monkeypatch):
    o = _orquestador(asistente, monkeypatch, presupuesto_mensual_usd=0.02)
    r = o.responder("hola", lambda n, a: "")
    assert o.contador.gasto("hoy") == pytest.approx(0.0015) and "presupuesto" not in r.texto
    r = o.responder("explícame la vida", lambda n, a: "")  # 0.015 más: pasa del 80 %
    assert r.modelo == "potente" and "del presupuesto" in r.texto
    assert "presupuesto" not in o.responder("hola", lambda n, a: "").texto  # el aviso, una vez
    o.responder("explícame otra cosa", lambda n, a: "")  # se agota
    r = o.responder("explícame más", lambda n, a: "")
    assert r.modelo == "local" and o.sin_presupuesto()
    assert "dólares" in asistente.procesar("cuánto llevo gastado en IA")


def test_ordenes_modo_ia(asistente, monkeypatch):
    o = _orquestador(asistente, monkeypatch)
    assert "solo local" in asistente.procesar("modo privado") and o.contador.modo == "local"
    assert "automático" in asistente.procesar("modo automático") and o.contador.modo == "auto"
    assert "activada" in asistente.procesar("activa la privacidad estricta") and o.privacidad_estricta
    assert "rapido listo" in asistente.procesar("qué modelos tienes")


def test_encargo_en_equipo(asistente, monkeypatch, tmp_path):
    from jarvis.core import encargos as enc

    _orquestador(asistente, monkeypatch)
    plan = '{"pasos": [{"id": 1, "tarea": "Busca ofertas", "depende_de": []}, ' \
           '{"id": 2, "tarea": "Busca salarios", "depende_de": []}, {"id": 3, "tarea": "Compara", "depende_de": [1, 2]}]}'
    _ModeloFalso.respuestas["potente:completar"] = lambda p: (plan if p.startswith("Divide") else
                                                             "# Informe\n\nPrimera versión. Dos." if p.startswith("Redacta") else
                                                             "# Informe corregido\n\nYa está bien. Fin.")
    _ModeloFalso.respuestas["rapido:completar"] = lambda p: "- Falta el salario de Indra"
    _ModeloFalso.respuestas["rapido"] = lambda ejecutar: "datos: " + ejecutar("ver_tareas", {})[:20]
    asistente.aj.datos["encargos"] = {"carpeta": str(tmp_path / "inf")}
    g = enc.GestorEncargos(asistente)
    asistente.servicios["encargos"] = g
    e = enc.Encargo(id="x1", peticion="compara ofertas de ingeniero óptico")
    g.encargos.append(e)
    g._cancelar[e.id] = enc.threading.Event()
    g._ejecutar(e)
    assert e.estado == "terminado" and open(e.informe, encoding="utf-8").read().startswith("# Informe corregido")
    hechas = [v[1] for v in _ModeloFalso.vistos]
    assert len(hechas) == 3 and "Resultado de la subtarea 1" in hechas[2] and "Resultado de la subtarea 2" in hechas[2]
    texto = " | ".join(e.pasos)
    assert "plan (potente): 3 subtareas" in texto and "revisión (rapido): hay que corregir" in texto


def test_plan_y_oleadas():
    from jarvis.core.encargos import _extraer_plan, _oleadas

    pasos = _extraer_plan('bla {"pasos": [{"id": 1, "tarea": "a"}, {"id": 2, "tarea": "b", "depende_de": [1, 9]},'
                          ' {"id": 3, "tarea": "c", "depende_de": [3]}]} fin', 6)
    assert [p["depende_de"] for p in pasos] == [[], [1], []]
    assert [[p["id"] for p in o] for o in _oleadas(pasos)] == [[1, 3], [2]]
    assert _extraer_plan("no es json", 6) == []


def test_agente_openai_compatible(asistente, monkeypatch):
    """Gemini y compañía: Chat Completions con herramientas, contra un servidor falso local."""
    import http.server
    import threading

    from jarvis.ia.agente import AgenteOpenAI

    peticiones = []

    class Servidor(http.server.BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _json(self, datos):
            cuerpo = json.dumps(datos).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(cuerpo)

        def do_GET(self):
            peticiones.append(("GET", self.path, self.headers.get("Authorization")))
            self._json({"data": [{"id": "models/gemini-2.5-flash"}, {"id": "models/gemini-3.1-flash"},
                                 {"id": "models/gemini-3.1-pro"}, {"id": "models/gemini-3.5-flash-preview"}]})

        def do_POST(self):
            cuerpo = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            peticiones.append(("POST", self.path, cuerpo))
            if cuerpo["messages"][-1]["role"] == "user":
                mensaje = {"role": "assistant", "content": None, "tool_calls": [
                    {"id": "c1", "type": "function", "function": {"name": "nota", "arguments": '{"texto": "Comprar pan"}'}}]}
            else:
                mensaje = {"role": "assistant", "content": "Apuntado."}
            self._json({"choices": [{"message": mensaje}], "usage": {"prompt_tokens": 50, "completion_tokens": 5}})

    srv = http.server.HTTPServer(("127.0.0.1", 0), Servidor)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("CLAVE_PRUEBA", "secreta")
    usos = []
    a = AgenteOpenAI(asistente.aj, REGISTRO.herramientas(), lambda c: {}, modelo="auto", etiqueta="gemini",
                     al_uso=lambda *x: usos.append(x),
                     opciones={"url": f"http://127.0.0.1:{srv.server_port}", "clave_env": "CLAVE_PRUEBA", "preferir": "flash",
                               "max_herramientas": 20})
    try:
        r = a.responder("apunta comprar pan", asistente._herramienta_ia)
    finally:
        srv.shutdown()
    assert r.texto == "Apuntado." and r.llamadas[0][0] == "nota" and asistente.memoria.notas()[0]["texto"] == "Comprar pan"
    assert a.modelo == "gemini-3.1-flash" and peticiones[0][2] == "Bearer secreta"
    primera = peticiones[1][2]
    assert len(primera["tools"]) == 20 and any(t["function"]["name"] == "nota" for t in primera["tools"])
    assert peticiones[2][2]["messages"][-1] == {"role": "tool", "tool_call_id": "c1", "content": r.llamadas[0][2]}
    assert usos == [("gemini", 50, 5), ("gemini", 50, 5)]


def test_api_panel_ia(asistente, monkeypatch):
    from jarvis.io.api_local import accion_panel, datos_panel

    assert datos_panel(asistente, "/api/ia", {})["auto"] is False
    o = _orquestador(asistente, monkeypatch)
    o.responder("hola", lambda n, a: "")
    d = datos_panel(asistente, "/api/ia", {})
    assert d["auto"] and d["modo"] == "auto" and [m["nombre"] for m in d["modelos"]] == ["rapido", "potente", "local"]
    assert d["modelos"][0]["llamadas"] == 1 and d["recientes"][0]["modelo"] == "rapido"
    assert "solo local" in accion_panel(asistente, "/api/ia", {"modo": "local"})["respuesta"]
    assert "activada" in accion_panel(asistente, "/api/ia", {"privacidad": True})["respuesta"] and o.privacidad_estricta


def test_local_primero(asistente, monkeypatch):
    o = _orquestador(asistente, monkeypatch, modelos=[
        {"nombre": "rapido", "proveedor": "falso", "roles": ["rapido"], "precio": [1, 1]},
        {"nombre": "potente", "proveedor": "falso", "roles": ["potente"], "precio": [10, 10]},
        {"nombre": "local", "proveedor": "falso", "roles": ["local", "rapido"], "local": True},
    ])
    assert o.responder("qué hora es", lambda n, a: "").modelo == "rapido"
    assert "primero tu modelo local" in asistente.procesar("pon el modelo local primero")
    assert o.responder("qué hora es", lambda n, a: "").modelo == "local"
    assert "consultar_experto" in _ModeloFalso.vistos[-1][2]  # el local puede pasarle lo difícil a Opus
    assert o.responder("explícame la relatividad", lambda n, a: "").modelo == "potente"
    assert "local va primero" in asistente.procesar("qué modelos tienes")
    assert "vuelven" in asistente.procesar("quita el modelo local primero") and not o.local_primero


def test_whisper_pasa_al_procesador_si_falla_la_gpu(asistente):
    import numpy as np

    from jarvis.io.voz_entrada import EntradaVoz, precargar_cuda

    precargar_cuda()  # sin paquetes nvidia no carga nada y no falla

    class Seg:
        text, no_speech_prob, avg_logprob = " pon música", 0.0, -0.2

    class Info:
        language, language_probability = "es", 0.99

    cargas = []

    class WhisperFalso:
        def __init__(self, modelo, device, compute_type):
            cargas.append((device, compute_type))
            self.device = device

        def transcribe(self, audio, **k):
            if self.device == "cuda":
                raise RuntimeError("Library libcublas.so.12 is not found or cannot be loaded")
            return iter([Seg()]), Info()

    v = EntradaVoz.__new__(EntradaVoz)
    v.aj = asistente.aj
    v._WhisperModel = WhisperFalso
    v._cargar_whisper("cuda")
    v._grabar = lambda espera, maximo=None: [b"\x00\x00" * 1280] * 10
    v._guardar_wav = lambda bloques, ruta: ruta
    v._a_float32 = lambda bloques: np.zeros(12800, dtype=np.float32)
    assert v._grabar_y_transcribir() == "pon música"
    assert cargas == [("cuda", "int8"), ("cpu", "int8")] and v.dispositivo_whisper == "cpu"


class _OllamaFalso:
    """Servidor HTTP mínimo con la API de Ollama; apunta lo que recibe."""

    def __init__(self, instalados):
        import http.server
        import threading as th

        self.peticiones = []
        yo = self

        class H(http.server.BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _json(self, datos):
                cuerpo = json.dumps(datos).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(cuerpo)))
                self.end_headers()
                self.wfile.write(cuerpo)

            def do_GET(self):
                self._json({"models": [{"name": n} for n in instalados]})

            def do_POST(self):
                c = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                yo.peticiones.append(c)
                texto = "veo una hoja de cálculo" if any(m.get("images") for m in c["messages"]) else "hola"
                self._json({"message": {"role": "assistant", "content": texto}, "prompt_eval_count": 5, "eval_count": 3})

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"
        th.Thread(target=self.srv.serve_forever, daemon=True).start()

    def esperar(self, n):
        import time as t
        for _ in range(100):
            if len(self.peticiones) >= n:
                return
            t.sleep(0.02)


def test_ollama_siempre_cargado_y_modo_juego(asistente):
    from jarvis.ia.agente import AgenteOllama

    srv = _OllamaFalso(["qwen2.5:14b", "qwen2.5vl:7b"])
    asistente.aj.datos["ia"].update(ollama_url=srv.url, ollama_modelo="qwen2.5:14b", ollama_modelo_vision="qwen2.5vl:7b")
    a = AgenteOllama(asistente.aj, [], lambda t: {})
    assert a.disponible and a.tiene_vision
    a.precargar()
    srv.esperar(1)
    assert srv.peticiones[-1] == {"model": "qwen2.5:14b", "messages": [], "stream": False, "keep_alive": -1}
    assert a.completar("hola") == "hola" and srv.peticiones[-1]["keep_alive"] == -1
    a.al_cambiar_situacion("juego")  # modo juego: fuera de la GPU los dos modelos
    srv.esperar(4)
    assert {(p["model"], p["keep_alive"]) for p in srv.peticiones[-2:]} == {("qwen2.5:14b", 0), ("qwen2.5vl:7b", 0)}
    a.completar("hola")
    assert srv.peticiones[-1]["keep_alive"] == "5m"  # usarlo jugando no lo deja fijo en la GPU
    a.al_cambiar_situacion("normal")
    srv.esperar(6)
    assert srv.peticiones[-1]["keep_alive"] == -1 and not a.liberado
    sin_vision = AgenteOllama(asistente.aj, [], lambda t: {}, opciones={"modelo_vision": "llava"})
    assert not sin_vision.tiene_vision
    srv.srv.shutdown()


def test_vision_local_primero(asistente, monkeypatch, tmp_path):
    srv = _OllamaFalso(["qwen2.5:14b", "qwen2.5vl:7b"])
    o = _orquestador(asistente, monkeypatch, modelos=[
        {"nombre": "nube", "proveedor": "falso", "roles": ["rapido", "vision"], "precio": [1, 1]},
        {"nombre": "local", "proveedor": "ollama", "url": srv.url, "modelo": "qwen2.5:14b", "modelo_vision": "qwen2.5vl:7b",
         "roles": ["local", "rapido", "vision"], "local": True},
    ])
    o.modelos[0].agente.ver_imagen = lambda ruta, pregunta: "lo vio la nube"
    captura = tmp_path / "pantalla.png"
    captura.write_bytes(b"\x89PNG falso")
    assert o.ver_imagen(captura, "qué pone") == "lo vio la nube"
    o.contador.fijar("local_primero", True)
    assert o.ver_imagen(captura, "qué pone") == "veo una hoja de cálculo"
    assert srv.peticiones[-1]["model"] in {"qwen2.5vl:7b", "qwen2.5:14b"}  # visión, y luego vuelve a cargar el de texto
    # Sin su modelo de visión instalado, el local no cuenta para imágenes (y en privado lo dice).
    o.modelos[1].agente.instalados = {"qwen2.5:14b"}
    assert o.ver_imagen(captura, "qué pone") == "lo vio la nube" and o.modelos[1].fallos == 0
    o.contador.fijar_privacidad(True)
    assert "ollama pull" in o.ver_imagen(captura, "qué pone")
    srv.srv.shutdown()


def test_pantalla_breve_por_voz(asistente, monkeypatch, tmp_path):
    preguntas = []
    respuesta = "**Pantalla**\n1. **Barra izquierda**: navegación.\n2. Área principal con el gasto."
    monkeypatch.setattr(asistente.agente, "ver_imagen", lambda ruta, p: preguntas.append(p) or respuesta, raising=False)
    monkeypatch.setattr(asistente.plataforma, "captura", lambda carpeta: tmp_path / "c.png", raising=False)
    por_voz = asistente.procesar("qué pone en mi pantalla", origen="voz", hablar=False)
    assert "voz alta" in preguntas[-1] and preguntas[-1].startswith("qué pone en mi pantalla")
    assert por_voz == "Pantalla Barra izquierda: navegación. Área principal con el gasto."
    escrito = asistente.procesar("qué pone en mi pantalla", origen="consola", hablar=False)
    assert "voz alta" not in preguntas[-1] and escrito == respuesta


def test_esa_respuesta_esta_mal(asistente, monkeypatch):
    o = _orquestador(asistente, monkeypatch, enrutador_local=False)
    _ModeloFalso.respuestas = {"rapido": "Lyon tiene 3 habitantes.", "potente": "Lyon tiene unos 520.000 habitantes."}
    assert "3 habitantes" in asistente.procesar("cuántos habitantes tiene Lyon", hablar=False)
    assert "520.000" in asistente.procesar("esa respuesta está mal", hablar=False)
    etiqueta, texto, _, _ = _ModeloFalso.vistos[-1]
    assert etiqueta == "potente" and texto.startswith("cuántos habitantes tiene Lyon") and "no era correcta" in texto
    assert o.contador.recientes(1)[0]["ruta"].startswith("repetida")
    # Repetirlo otra vez sigue refiriéndose a la misma pregunta.
    assert "Lo he revisado otra vez" in asistente.procesar("pregúntaselo a opus", hablar=False)
    assert _ModeloFalso.vistos[-1][1].startswith("cuántos habitantes tiene Lyon")
    # Tras una orden directa no hay respuesta de la IA que repetir.
    asistente.procesar("qué modelos tienes", hablar=False)
    assert "orden directa" in asistente.procesar("te has equivocado", hablar=False)
    # Un atajo aprendido que salió mal se olvida antes de volver a preguntar.
    asistente.memoria.guardar_atajo("pon algo de jazz", "volumen", {"nivel": 50})
    asistente.orden_anterior = {"texto": "pon algo de jazz", "via": "atajo"}
    asistente.procesar("esa respuesta está mal", hablar=False)
    assert asistente.memoria.buscar_atajo("pon algo de jazz") is None


def test_cache_de_claude_y_su_coste(tmp_path):
    from jarvis.ia.agente import AgenteAnthropic
    from jarvis.ia.uso import Contador

    mensajes = [{"role": "user", "content": "hola"}, {"role": "assistant", "content": [{"type": "text", "text": "x"}]},
                {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "1", "content": "ok"}]}]
    AgenteAnthropic._marcar_cache(mensajes)
    assert mensajes[-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    mensajes.append({"role": "user", "content": "otra"})
    AgenteAnthropic._marcar_cache(mensajes)  # el punto se mueve al final: nunca más de uno en los mensajes
    marcados = [b for m in mensajes if isinstance(m["content"], list) for b in m["content"] if isinstance(b, dict) and "cache_control" in b]
    assert marcados == [{"type": "text", "text": "otra", "cache_control": {"type": "ephemeral"}}]

    c = Contador(tmp_path / "uso.json", {"opus": (4.0, 20.0)})
    c.sumar("opus", 1000, 100, cache_lectura=9000)
    fila = c.por_modelo("hoy")["opus"]
    # 1000 a precio normal + 9000 a una décima parte + 100 de salida
    assert fila["coste"] == round((1000 * 4 + 900 * 4 + 100 * 20) / 1e6, 6) and fila["entrada"] == 10000
    assert fila["cache"] == 9000 and fila["ahorro"] == round(8100 * 4 / 1e6, 6)
    dias = c.por_dia()
    assert dias[-1]["coste"] == fila["coste"] and dias[-1]["modelos"] == {"opus": fila["coste"]} and len(dias) == datetime.now().day


def test_enrutador_local(asistente, monkeypatch):
    o = _orquestador(asistente, monkeypatch)
    local = o.modelos[2].agente
    consultas = []
    local.clasificar = lambda texto, instrucciones: consultas.append(texto) or "POTENTE"
    assert o.decidir("qué me recomiendas para cenar esta noche")[1] == "potente (lo decidió el local)"
    local.clasificar = lambda texto, instrucciones: consultas.append(texto) or "RAPIDO."
    assert o.decidir("qué me recomiendas para cenar esta noche")[1] == "rápido"
    assert o.decidir("hola qué tal")[1] == "rápido" and len(consultas) == 2  # corta: no se consulta
    assert o.decidir("explícame cómo funciona un motor")[1] == "potente" and len(consultas) == 2  # ya lo dicen las palabras
    local.liberado = True  # modo juego: no se carga el modelo solo para clasificar
    assert o.decidir("qué me recomiendas para cenar esta noche")[1] == "rápido" and len(consultas) == 2
    local.liberado = False
    asistente.aj.datos["ia"]["enrutador_local"] = False
    assert o.decidir("qué me recomiendas para cenar esta noche")[1] == "rápido" and len(consultas) == 2


def test_ollama_clasifica_con_prisa(asistente):
    from jarvis.ia.agente import AgenteOllama

    srv = _OllamaFalso(["qwen2.5:14b"])
    asistente.aj.datos["ia"].update(ollama_url=srv.url, ollama_modelo="qwen2.5:14b")
    a = AgenteOllama(asistente.aj, [], lambda t: {})
    assert a.clasificar("hola", "Responde RAPIDO o POTENTE") == "HOLA"
    p = srv.peticiones[-1]
    assert p["options"] == {"num_predict": 4, "temperature": 0} and "<peticion>hola</peticion>" in p["messages"][1]["content"]
    srv.srv.shutdown()
    assert a.clasificar("hola", "x") is None  # sin servidor: no bloquea, devuelve None


def test_instalar_actualizaciones(asistente, monkeypatch):
    import subprocess as sp
    import time as t

    from jarvis.core import mantenimiento as mt
    from jarvis.skills.mantenimiento import servicio

    monkeypatch.setattr(mt.sys, "platform", "linux")
    monkeypatch.setattr(mt.shutil, "which", lambda n: f"/usr/bin/{n}" if n in {"pkcon", "snap", "pkexec"} else None)
    pendientes = {"apt": ["firefox", "libc6"], "snap": ["code"], "flatpak": []}
    monkeypatch.setattr(mt, "actualizaciones", lambda: dict(pendientes))
    assert mt.pasos_actualizar(pendientes) == [("apt", ["pkcon", "update", "-y"]), ("snap", ["snap", "refresh"])]

    ejecutadas, codigos, avisos = [], {"pkcon": 0, "snap": 0}, []

    def run(cmd, **k):
        ejecutadas.append(cmd)
        if cmd[0] in codigos:
            pendientes["apt" if cmd[0] == "pkcon" else "snap"] = []
        return sp.CompletedProcess(cmd, codigos.get(cmd[0], 0), "", "Request dismissed" if codigos.get(cmd[0]) == 126 else "")

    monkeypatch.setattr(mt.subprocess, "run", run)
    m = servicio(asistente)
    m.comprobar_actualizaciones()

    def esperar():
        for _ in range(200):
            if m.actualizando is None and avisos:
                return
            t.sleep(0.01)

    lanzada, texto = m.lanzar_actualizacion(avisos.append)
    assert lanzada and "apt, snap" in texto and "contraseña" in texto
    esperar()
    assert [c[0] for c in ejecutadas] == ["pkcon", "snap"]
    assert avisos[-1] == "Actualizaciones instaladas (apt, snap)." and m.estado["ultima_actualizacion"]["quedan"] == 0

    # Si se cierra la ventana de contraseña, se dice claramente.
    pendientes.update(apt=["firefox"])
    codigos["pkcon"] = 126
    m.comprobar_actualizaciones()
    avisos.clear()
    assert m.lanzar_actualizacion(avisos.append)[0]
    esperar()
    assert "apt cancelado: no se autorizó" in avisos[-1]
    # Desde el panel: el clic es la confirmación.
    from jarvis.io.api_local import accion_panel, datos_panel

    assert "actualizando" in datos_panel(asistente, "/api/mantenimiento", {})
    pendientes.update(apt=[], snap=[])
    m.comprobar_actualizaciones()
    with pytest.raises(ValueError):
        accion_panel(asistente, "/api/mantenimiento/actualizar", {})


def test_avatar_estado_y_ordenes(asistente, monkeypatch):
    import threading as th

    from jarvis.io.api_local import estado_burbuja
    from jarvis.io.bandeja import estado_visual

    class Tts:
        silenciada = False
        hablando = th.Event()

    asistente.servicios["tts"] = Tts()
    assert estado_visual(asistente) == "espera"
    Tts.hablando.set()
    assert estado_visual(asistente) == "hablando"
    Tts.hablando.clear()
    asistente.ultima_respuesta = "Son las diez."
    assert estado_burbuja(asistente)["respuesta"] == "" and estado_burbuja(asistente)["estado"] == "espera"
    asistente.aj.datos.setdefault("avatar", {})["mostrar_respuestas"] = True
    assert estado_burbuja(asistente)["respuesta"] == "Son las diez."

    class Proceso:
        vivo = True

        def poll(self):
            return None if self.vivo else 0

        def terminate(self):
            self.vivo = False

    lanzados = []
    asistente.servicios["lanzar_avatar"] = lambda: lanzados.append(1) or Proceso()
    assert "Ahí lo tienes" in asistente.procesar("muestra el avatar", hablar=False) and lanzados == [1]
    assert "ya está" in asistente.procesar("muestra la mascota", hablar=False)
    assert asistente.procesar("oculta el avatar", hablar=False) == "Avatar oculto."
    asistente.servicios["lanzar_avatar"] = lambda: None
    assert "PySide6" in asistente.procesar("muestra el avatar", hablar=False)


def test_avatar_se_dibuja(tmp_path):
    import importlib.util
    import os
    import subprocess
    import sys

    if importlib.util.find_spec("PySide6") is None:
        pytest.skip("PySide6 no instalado")
    r = subprocess.run([sys.executable, "-m", "jarvis.io.burbuja", "--capturas", str(tmp_path)], capture_output=True,
                       text=True, timeout=60, env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    if r.returncode != 0 and "cannot open shared object" in r.stderr:
        pytest.skip("faltan librerías gráficas del sistema")
    assert r.returncode == 0, r.stderr
    from PIL import Image

    for estado in ("espera", "escuchando", "pensando", "hablando", "silencio"):
        im = Image.open(tmp_path / f"{estado}.png").convert("RGBA")
        assert im.size == (330, 170) and im.getbbox() is not None  # dibuja algo (fondo transparente)


def test_calculadora(asistente):
    assert asistente.procesar("calcúlame la raíz cuadrada de 56", hablar=False) == "7,48331."
    assert asistente.procesar("cuánto es el 15% de 80", hablar=False) == "12."
    assert asistente.procesar("cuánto son 3 más 4 por 2", hablar=False) == "11."
    assert asistente.procesar("calcula (3+4)*2", hablar=False) == "14."
    assert asistente.procesar("cuánto es 2 elevado a 10", hablar=False) == "1.024."
    assert asistente.procesar("cuánto es 100 entre 7", hablar=False) == "14,2857."
    assert "No sé" in asistente.procesar("calcula 5 entre 0", hablar=False)


def test_ollama_llamada_escrita_como_texto():
    from jarvis.ia.agente import limpiar_respuesta, llamadas_en_texto

    t = 'iNdExminated\n{"name": "calcular_raiz_cuadrada", "arguments": {"numero": 56}}\n</tool_call>'
    assert llamadas_en_texto(t) == [{"function": {"name": "calcular_raiz_cuadrada", "arguments": {"numero": 56}}}]
    t2 = '<tool_call>\n{"name": "calcular", "arguments": {"expresion": "sqrt(56)"}}\n</tool_call>'
    assert llamadas_en_texto(t2)[0]["function"]["name"] == "calcular"
    assert limpiar_respuesta("Hola" + t2) == "Hola"
    assert llamadas_en_texto("Son las diez.") == []


def test_autoactualizacion_con_git(tmp_path):
    import subprocess as sp

    from jarvis.core.autoactualizar import Autoactualizador

    def git(*a, cwd):
        sp.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", *a], cwd=cwd, check=True, capture_output=True)

    origen, autor, copia = tmp_path / "origen.git", tmp_path / "autor", tmp_path / "copia"
    git("init", "--bare", "-b", "main", str(origen), cwd=tmp_path)
    git("clone", str(origen), str(autor), cwd=tmp_path)
    (autor / "a.txt").write_text("1")
    git("add", ".", cwd=autor)
    git("commit", "-m", "inicio", cwd=autor)
    git("push", "-q", "origin", "HEAD:main", cwd=autor)
    git("clone", "-q", str(origen), str(copia), cwd=tmp_path)

    auto = Autoactualizador(copia)
    assert auto.disponible() and auto.comprobar()["hay"] is False
    assert auto.actualizar() == {"ok": True, "texto": "Ya tengo la última versión.", "reiniciar": False}

    (autor / "a.txt").write_text("2")
    git("commit", "-qam", "Avatar más bonito", cwd=autor)
    git("push", "-q", "origin", "HEAD:main", cwd=autor)
    info = auto.comprobar()
    assert info["hay"] and info["cambios"] == ["Avatar más bonito"]
    res = auto.actualizar()
    assert res["ok"] and res["reiniciar"] and "1 cambio." in res["texto"]
    assert (copia / "a.txt").read_text() == "2"

    # Cambios propios en el código: no se fuerza nada
    (autor / "a.txt").write_text("3")
    git("commit", "-qam", "otro", cwd=autor)
    git("push", "-q", "origin", "HEAD:main", cwd=autor)
    (copia / "a.txt").write_text("mío")
    res = auto.actualizar()
    assert not res["ok"] and "cambios propios" in res["texto"] and (copia / "a.txt").read_text() == "mío"
    assert Autoactualizador(tmp_path).disponible() is False


def test_orden_actualizate(asistente, monkeypatch):
    from jarvis.core import autoactualizar

    lanzados = []
    monkeypatch.setattr(autoactualizar.Autoactualizador, "disponible", lambda self: True)
    monkeypatch.setattr(autoactualizar, "lanzar", lambda ctx, **k: lanzados.append(ctx) or True)
    assert "Busco actualizaciones" in asistente.procesar("actualízate", hablar=False)
    assert "Busco actualizaciones" in asistente.procesar("busca actualizaciones de jarvis", hablar=False)
    assert len(lanzados) == 2
    assert "actualizar_jarvis" not in [c["name"] for c in asistente.agente.herramientas] if hasattr(asistente.agente, "herramientas") else True


def test_lanzar_autoactualizacion_reinicia(asistente, monkeypatch):
    import time

    from jarvis.core import autoactualizar

    monkeypatch.setattr(autoactualizar.Autoactualizador, "actualizar",
                        lambda self: {"ok": True, "texto": "Actualizado con 2 cambios.", "reiniciar": True})
    monkeypatch.setattr(autoactualizar.threading, "Timer", lambda s, f: type("T", (), {"start": lambda self: f()})())
    avisos = []
    monkeypatch.setattr(asistente, "notificar", lambda t, titulo="", **k: avisos.append(t))
    assert autoactualizar.lanzar(asistente)
    for _ in range(50):
        if asistente.salir.is_set():
            break
        time.sleep(0.02)
    assert avisos == ["Actualizado con 2 cambios."] and asistente.reiniciar and asistente.salir.is_set()


def test_dictado(asistente, monkeypatch):
    from jarvis.core.dictado import preparar

    assert preparar("Hola Ana, punto y aparte. Qué tal") == "Hola Ana.\nQué tal"
    assert preparar("uno nueva línea dos") == "uno\ndos"

    class Voz:
        disponible, _whisper, dictado = True, object(), None

    asistente.servicios["voz"] = Voz()
    escrito, teclas = [], []
    monkeypatch.setattr(asistente.plataforma, "escribir_texto", escrito.append)
    monkeypatch.setattr(asistente.plataforma, "pulsar_teclas", teclas.append)
    monkeypatch.setattr(asistente, "notificar", lambda *a, **k: None)
    assert asistente.procesar("dicta", hablar=False).startswith("Dictando")
    d = asistente.servicios["dictado"]
    assert Voz.dictado == d.recibir or asistente.servicios["voz"].dictado == d.recibir
    d.recibir("Hola Ana.")
    d.recibir("¿Qué tal?")
    d.recibir("borra eso")
    d.recibir("Nos vemos.")
    assert escrito == ["Hola Ana.", " ¿Qué tal?", " Nos vemos."] and len(teclas) == len(" ¿Qué tal?")
    d.recibir("fin del dictado")
    assert not d.activo and asistente.servicios["voz"].dictado is None
    asistente.servicios["voz"]._whisper = None
    assert "Whisper" in asistente.procesar("dicta", hablar=False)


def test_portapapeles(asistente, monkeypatch):
    from jarvis.core.portapapeles import HistorialPortapapeles

    copiado = {"t": ""}
    teclas = []
    monkeypatch.setattr(asistente.plataforma, "portapapeles_leer", lambda: copiado["t"])
    monkeypatch.setattr(asistente.plataforma, "portapapeles_escribir", lambda t: copiado.update(t=t))
    monkeypatch.setattr(asistente.plataforma, "pulsar_teclas", teclas.append)
    h = asistente.servicios["portapapeles"] = HistorialPortapapeles(asistente.plataforma)
    for t in ("primero", "segundo", "tercero"):
        h.anotar(t)
    copiado["t"] = "tercero"
    assert "1: tercero" in asistente.procesar("qué he copiado", hablar=False)
    assert asistente.procesar("pega lo que copié antes", hablar=False) == "Pegado." and copiado["t"] == "segundo"
    assert teclas == [["ctrl", "v"]]
    asistente.procesar("pega el 3", hablar=False)
    assert copiado["t"] == "primero"
    assert "tantas" in asistente.procesar("pega el 9", hablar=False)
    pedidas = []
    monkeypatch.setattr(asistente.agente, "completar", lambda p, **k: pedidas.append(p) or "Hello")
    monkeypatch.setattr(type(asistente.agente), "disponible", property(lambda self: True), raising=False)
    copiado["t"] = "Hola"
    assert "Hello" in asistente.procesar("traduce lo que he copiado al inglés", hablar=False)
    assert copiado["t"] == "Hello" and "ingl" in pedidas[0] and "Hola" in pedidas[0]


def test_avisame_cuando(asistente, monkeypatch, tmp_path):
    from jarvis.core import avisos_pc

    assert avisos_pc.interpretar("la gpu baje de 50 grados").umbral == 50
    monkeypatch.setattr(avisos_pc, "carpeta_descargas", lambda: tmp_path)
    (tmp_path / "peli.mkv.part").write_text("x")
    avisos = []
    monkeypatch.setattr(asistente, "notificar", lambda t, *a, **k: avisos.append(t))
    assert asistente.procesar("avísame cuando termine la descarga", hablar=False) == "Vale, te aviso cuando termine la descarga."
    v = asistente.servicios["vigilante_pc"]
    v.comprobar()
    assert not avisos
    (tmp_path / "peli.mkv.part").rename(tmp_path / "peli.mkv")
    v.comprobar()
    v.comprobar()
    assert avisos == ["Ha terminado la descarga: peli.mkv."] and not v.activas

    temperaturas = iter([70, 70, 45])
    monkeypatch.setattr(avisos_pc, "medir", lambda c: next(temperaturas))
    assert "50 °C" in asistente.procesar("avísame cuando la gpu baje de 50 grados", hablar=False)
    assert "temperatura de la GPU" in asistente.procesar("qué estás vigilando", hablar=False)
    v.comprobar()
    v.comprobar()
    assert "ha bajado de 50" in avisos[-1] and "ahora 45" in avisos[-1]
    assert "no veo nada" in asistente.procesar("avísame cuando se cierre programainexistentexyz", hablar=False)
    assert asistente.procesar("avísame si esto baja de 80 euros", hablar=False) != "No sé vigilar eso."  # precios: otra orden


def test_modo_foco(asistente, monkeypatch):
    from jarvis.core import foco as modulo

    monkeypatch.setattr(asistente, "notificar", lambda *a, **k: None)
    monkeypatch.setattr(modulo.threading, "Thread", lambda *a, **k: type("H", (), {"start": lambda self: None})())
    assert "25 minutos" in asistente.procesar("concéntrame 25 minutos", hablar=False)
    f = asistente.servicios["foco"]
    assert f.activo and asistente.situacion == "no_molestar"
    titulos = iter(["YouTube - Mozilla Firefox"])
    monkeypatch.setattr(asistente.plataforma, "titulo_ventana_activa", lambda: next(titulos, "Documento"))
    avisos = []
    monkeypatch.setattr(asistente.plataforma, "notificar", lambda t, m: avisos.append(m))
    parar = type("P", (), {"n": 0, "wait": lambda self, s: setattr(self, "n", self.n + 1) or self.n > 2})()
    f._bucle(parar)
    assert f.distracciones == 1 and "Youtube" in avisos[0]
    f.inicio -= 10 * 60
    f.fin -= 10 * 60
    texto = asistente.procesar("termina el foco", hablar=False)
    assert "10 de 25 minutos" in texto and "1 distracción" in texto and asistente.situacion == "normal"
    assert "10 minutos" in asistente.procesar("cuánto me he concentrado hoy", hablar=False)
    assert "una hora" not in asistente.procesar("modo foco una hora", hablar=False) and f.restante() > 3500


def test_burbuja_avisos_y_archivos(asistente, monkeypatch, tmp_path):
    from jarvis.io.avatar import accion_archivo, avisos_burbuja

    asistente.aj.datos.setdefault("avatar", {})["correos"] = False
    assert avisos_burbuja(asistente) == []
    asistente.notificar("Ha terminado la descarga.", hablar=False)
    assert avisos_burbuja(asistente) == ["Ha terminado la descarga."]
    asistente.servicios["avisos_recientes"].clear()
    doc = tmp_path / "informe.txt"
    doc.write_text("Las ventas subieron un 20 %.", encoding="utf-8")
    monkeypatch.setattr(type(asistente.agente), "disponible", property(lambda self: True), raising=False)
    pedidas = []
    monkeypatch.setattr(asistente.agente, "completar", lambda p, **k: pedidas.append(p) or "Las ventas subieron.")
    assert accion_archivo(asistente, str(doc), "resumir") == "Las ventas subieron." and "20 %" in pedidas[0]
    assert accion_archivo(asistente, str(tmp_path / "no.txt"), "resumir") == "No encuentro ese archivo."


def test_telegram_voz_fotos_y_archivos(asistente, monkeypatch, tmp_path):
    from jarvis.io.telegram import BotTelegram

    bot = BotTelegram(asistente.aj, lambda t, o: asistente.procesar(t, o, hablar=False))
    bot.permitidos, bot.asistente = {7}, asistente
    enviados, fotos = [], []
    monkeypatch.setattr(bot, "enviar", lambda chat, t: enviados.append(t))
    monkeypatch.setattr(bot, "enviar_foto", lambda chat, ruta, t="": fotos.append(ruta))
    monkeypatch.setattr(bot, "descargar", lambda fid, destino: (destino.parent.mkdir(parents=True, exist_ok=True),
                                                                 destino.write_bytes(b"x"), destino)[2])

    class Voz:
        _whisper = object()

        def transcribir_archivo(self, ruta):
            return "qué hora es"

    asistente.servicios["voz"] = Voz()
    bot.atender({"chat": {"id": 7}, "voice": {"file_id": "a"}})
    assert enviados[0] == "🎙 «qué hora es»" and ":" in enviados[1]

    enviados.clear()
    bot.atender({"chat": {"id": 7}, "photo": [{"file_id": "p1"}, {"file_id": "p2"}]})
    assert "¿Qué hago?" in enviados[0]
    monkeypatch.setattr(type(asistente.agente), "disponible", property(lambda self: True), raising=False)
    monkeypatch.setattr(asistente.agente, "ver_imagen", lambda ruta, p: "TOTAL 12,50" if "Transcribe" in p else "Un gato.")
    bot.atender({"chat": {"id": 7}, "text": "copia el texto"})
    bot.atender({"chat": {"id": 7}, "text": "descríbela"})
    assert enviados[1:] == ["TOTAL 12,50", "Un gato."]
    asistente.aj.datos.setdefault("integraciones", {}).setdefault("telegram", {})["carpeta_fotos"] = str(tmp_path / "fotos")
    bot.atender({"chat": {"id": 7}, "text": "guárdala"})
    assert "Guardada" in enviados[-1] and list((tmp_path / "fotos").iterdir())

    captura = tmp_path / "c.png"
    captura.write_bytes(b"png")
    monkeypatch.setattr(asistente.plataforma, "captura", lambda destino: captura)
    bot.atender({"chat": {"id": 7}, "text": "captura de pantalla"})
    assert fotos == [captura]
    bot.atender({"chat": {"id": 99}, "text": "hola"})
    assert "No estás autorizado" in enviados[-1]


def test_modo_ausente(asistente, monkeypatch):
    from jarvis.core.ausente import ModoAusente
    from jarvis.io.telegram import BotTelegram

    inactivo = {"s": 5}
    monkeypatch.setattr(asistente.plataforma, "segundos_inactivo", lambda: inactivo["s"])
    monkeypatch.setattr(asistente.plataforma, "pantalla_bloqueada", lambda: False)
    monkeypatch.setattr(asistente.plataforma, "notificar", lambda *a: None)
    dichos = []
    monkeypatch.setattr(asistente, "decir", lambda t, hablar=True: dichos.append((t, hablar)))
    m = asistente.servicios["ausente"] = ModoAusente(asistente)
    bot = BotTelegram(asistente.aj, None)
    bot.permitidos, bot.asistente = {7}, asistente
    asistente.aj.datos.setdefault("integraciones", {}).setdefault("telegram", {})["reenviar_avisos"] = "ausente"
    al_movil = []
    monkeypatch.setattr(bot, "enviar", lambda chat, t: al_movil.append(t))
    asistente.al_notificar.append(bot.avisar)

    asistente.notificar("Pasta lista")
    assert dichos[-1] == ("Pasta lista", True) and al_movil == []
    inactivo["s"] = 11 * 60
    m.comprobar()
    assert asistente.ausente
    asistente.notificar("Ha terminado la descarga.")
    assert dichos[-1] == ("Ha terminado la descarga.", False) and al_movil == ["🔔 Ha terminado la descarga."]
    inactivo["s"] = 2
    m.comprobar()
    assert not asistente.ausente and "Mientras no estabas" in dichos[-1][0] and "descarga" in dichos[-1][0]
    assert asistente.procesar("me voy", hablar=False).startswith("Hasta luego") and asistente.ausente
    m.comprobar()
    assert asistente.ausente  # «me voy» aguanta aunque acabes de tocar el ratón
    assert "No ha pasado nada" in asistente.procesar("ya estoy aquí", hablar=False)


def test_colocar_ventanas(asistente, monkeypatch, tmp_path):
    ventanas = [{"id": "0x1", "clase": "firefox", "titulo": "YouTube — Mozilla Firefox", "x": 0, "y": 0, "w": 800, "h": 600},
                {"id": "0x2", "clase": "code", "titulo": "jarvis - Visual Studio Code", "x": 10, "y": 10, "w": 800, "h": 600}]
    movidas = {}
    monkeypatch.setattr(asistente.plataforma, "listar_ventanas", lambda: [dict(v) for v in ventanas])
    monkeypatch.setattr(asistente.plataforma, "area_trabajo", lambda: (0, 30, 2000, 1000))
    monkeypatch.setattr(asistente.plataforma, "mover_ventana", lambda i, x, y, w, h: movidas.update({i: (x, y, w, h)}))
    assert asistente.procesar("firefox a la izquierda y vs code a la derecha", hablar=False) == "Colocado."
    assert movidas == {"0x1": (0, 30, 1000, 1000), "0x2": (1000, 30, 1000, 1000)}
    assert "No encuentro" in asistente.procesar("pon gimp a la derecha", hablar=False)
    ventanas[0].update(x=5, y=6, w=700, h=500)
    assert "2 ventanas" in asistente.procesar("guarda la disposición trabajo", hablar=False)
    movidas.clear()
    assert "2 ventanas colocadas" in asistente.procesar("pon la disposición trabajo", hablar=False)
    assert movidas["0x1"] == (5, 6, 700, 500)
    assert "trabajo" in asistente.procesar("qué disposiciones tienes", hablar=False)


def test_wayland_gnome_ventanas_e_inactividad(monkeypatch):
    from jarvis.plataforma.linux import PlataformaLinux as Linux

    p = Linux.__new__(Linux)
    monkeypatch.setenv("XDG_SESSION_TYPE", "wayland")
    llamadas = []

    def gdbus(destino, objeto, metodo, *args):
        llamadas.append((metodo.rsplit(".", 1)[-1], args))
        return {"GetIdletime": "(uint64 754000,)",
                "List": """('[{"wm_class":"firefox","id":42,"in_current_workspace":true}]',)""",
                "Details": """('{"title":"Inicio — Mozilla Firefox","x":10,"y":20,"width":800,"height":600}',)""",
                "GetActive": "(false,)"}.get(metodo.rsplit(".", 1)[-1], "()")

    monkeypatch.setattr(p, "_gdbus", gdbus)
    assert p.segundos_inactivo() == 754 and p.pantalla_bloqueada() is False
    assert p.listar_ventanas() == [{"id": "wc:42", "clase": "firefox", "titulo": "Inicio — Mozilla Firefox",
                                    "x": 10, "y": 20, "w": 800, "h": 600}]
    p.mover_ventana("wc:42", 0, 0, 960, 1050)
    assert ("MoveResize", ("42", "0", "0", "960", "1050")) in llamadas


def test_varias_ordenes_en_una_frase(asistente, monkeypatch):
    from jarvis.core.comandos import REGISTRO

    hechas = []
    for nombre in ("abrir_app", "spotify", "colocar_ventanas", "dictar", "crear_recordatorio"):
        cmd = REGISTRO.obtener(nombre)
        if cmd is not None:
            monkeypatch.setattr(cmd, "funcion", lambda ctx, _n=nombre, **k: hechas.append((_n, k)) or f"{_n} ok.")
    respuesta = asistente.procesar("abre spotify y pon algo de chillout", hablar=False)
    assert [h[0] for h in hechas] == ["abrir_app", "spotify"]
    assert respuesta == "abrir_app ok. spotify ok."
    hechas.clear()
    asistente.procesar("firefox a la izquierda y vs code a la derecha", hablar=False)
    assert [h[0] for h in hechas] == ["colocar_ventanas"]  # una sola orden que entiende la frase entera
    hechas.clear()
    asistente.procesar("escribe hola y adiós", hablar=False)
    assert [h[0] for h in hechas] == ["dictar"]  # «adiós» solo no es una orden aparte
    assert asistente._dividir("recuérdame comprar pan y leche") is None


def test_spotify_sin_configurar_no_bloquea(asistente, monkeypatch):
    abiertas = []
    monkeypatch.setattr(asistente.plataforma, "abrir_url", lambda u: abiertas.append(u))
    for v in ("SPOTIPY_CLIENT_ID", "SPOTIPY_CLIENT_SECRET"):
        monkeypatch.setenv(v, "pega_tu_client_id_aqui")
    monkeypatch.setenv("SPOTIPY_REDIRECT_URI", "http://127.0.0.1:8888/callback")
    respuesta = asistente.procesar("pon algo de chillout", hablar=False)
    assert "búsqueda de chillout" in respuesta and abiertas == ["spotify:search:chillout"]


def test_no_se_activa_con_su_propia_voz():
    import threading
    import time

    from jarvis.io.voz_entrada import EntradaVoz

    e = EntradaVoz.__new__(EntradaVoz)

    class T:
        hablando = threading.Event()
        ultima_frase = "Hola, soy Jarvis. Di «Jarvis» cuando me necesites."
        fin_habla = time.monotonic()

    e.tts = T()
    assert e._es_eco("de jarvis cuando me necesi")
    assert not e._es_eco("jarvis qué hora es")
    T.fin_habla = time.monotonic() - 10
    assert not e._es_eco("de jarvis cuando me necesi")


def test_spotify_genero_o_artista():
    from jarvis.skills.multimedia import _artista_o_lista

    class SP:
        def __init__(self):
            self.busquedas = []

        def search(self, q, type, limit, market):
            self.busquedas.append((q, type))
            if type == "playlist":
                return {"playlists": {"items": [None, {"name": f"{q} mix", "uri": "spotify:playlist:1"}]}}
            artistas = {"bru c": [{"name": "Chase & Status", "popularity": 80}],
                        "bruc": [{"name": "Bru-C", "popularity": 60}, {"name": "Bruce", "popularity": 70}],
                        "dire straits": [{"name": "Dire Straits", "popularity": 75}]}
            return {"artists": {"items": artistas.get(q.lower(), [{"name": "ATB", "popularity": 70}])}}

    sp = SP()
    assert _artista_o_lista(sp, "chillout", "ES") == ({"name": "chillout mix", "uri": "spotify:playlist:1"}, "playlist")
    assert sp.busquedas == [("chillout", "playlist")]  # un género no busca artistas
    assert _artista_o_lista(sp, "drum and base", "ES")[0]["name"] == "drum and bass mix"
    assert _artista_o_lista(sp, "bru c", "ES") == ({"name": "Bru-C", "popularity": 60}, "artist")
    assert _artista_o_lista(sp, "BruC", "ES")[0]["name"] == "Bru-C"
    assert _artista_o_lista(sp, "Dire Straits", "ES")[1] == "artist"
    assert _artista_o_lista(sp, "música triste", "ES")[1] == "playlist"  # ningún artista se parece


def test_spotify_a_fondo(asistente, monkeypatch):
    from jarvis.skills import multimedia as mm

    cancion = {"id": "t1", "uri": "spotify:track:t1", "name": "Wonderwall", "duration_ms": 240000,
               "artists": [{"id": "a1", "name": "Oasis", "uri": "spotify:artist:a1"}],
               "album": {"name": "Morning Glory", "uri": "spotify:album:m1", "release_date": "1995-10-02"},
               "external_urls": {"spotify": "https://open.spotify.com/track/t1"}}

    class SP:
        llamadas = []

        def __getattr__(self, nombre):
            respuestas = {
                "current_playback": {"item": cancion, "is_playing": True, "progress_ms": 60000},
                "devices": {"devices": [{"id": "pc", "name": "L-DRODRIGUEZ", "type": "Computer", "is_active": True, "volume_percent": 60},
                                        {"id": "m", "name": "Pixel de Dani", "type": "Smartphone", "is_active": False}]},
                "current_user_saved_tracks_contains": [True],
                "search": {"tracks": {"items": [cancion]}, "playlists": {"items": [None, {"name": "Oasis radio", "uri": "spotify:playlist:r"}]}},
                "artist_top_tracks": {"tracks": [{"uri": "spotify:track:x"}]},
                "current_user_playlists": {"items": [{"id": "g", "name": "Gimnasio 💪", "uri": "spotify:playlist:g"}], "next": None},
                "current_user_saved_tracks": {"items": [{"track": {"uri": "spotify:track:s1"}}]},
                "current_user_top_tracks": {"items": [{"uri": "spotify:track:top", "name": "Song 2", "artists": [{"name": "Blur"}]}]},
                "current_user_top_artists": {"items": [{"name": "Oasis"}, {"name": "Blur"}]},
                "current_user_recently_played": {"items": [{"track": {"name": "Song 2", "artists": [{"name": "Blur"}]}}]},
                "current_user": {"id": "dani"},
                "user_playlist_create": {"id": "v", "name": "Viaje"},
            }

            def llamada(*a, **k):
                SP.llamadas.append((nombre, a, k))
                if nombre == "recommendations":
                    raise Exception("403 recomendaciones cerradas")
                return respuestas.get(nombre)
            return llamada

    sp = SP()
    monkeypatch.setattr(mm, "_spotify", lambda ctx: sp)
    monkeypatch.setattr(mm, "configurado", lambda: True)
    monkeypatch.setattr(asistente.plataforma, "portapapeles_escribir", lambda t: None)
    p = lambda t: asistente.procesar(t, hablar=False)  # noqa: E731
    hechas = lambda: [c[0] for c in SP.llamadas]  # noqa: E731

    assert p("qué suena") == "Suena «Wonderwall», de Oasis (disco Morning Glory, 1995). Ya está en tus me gusta."
    assert "Guardada" in p("me gusta esta canción") and "current_user_saved_tracks_add" in hechas()
    assert p("añade Wonderwall a la cola") == "En la cola: Wonderwall, de Oasis."
    assert p("pon algo parecido") == "Pongo la lista Oasis radio, parecida a Oasis."
    assert p("pon el disco entero") == "Pongo el disco Morning Glory."
    assert p("repite esta canción") == "Repito esta canción." and ("repeat", ("track",), {"device_id": "pc"}) in SP.llamadas
    assert p("volumen de spotify al 30") == "Spotify al 30 %."
    assert p("pon mi lista gimnasio") == "Pongo tu lista Gimnasio 💪."
    assert p("pon la lista gimnasio") == "Reproduciendo la lista Gimnasio 💪."  # primero tus listas
    assert p("pon mis favoritas del mes") == "Pongo tus favoritas de este mes."
    assert p("crea la lista viaje con esta canción") == "Lista «Viaje» creada con Wonderwall."
    assert p("pasa la música al móvil") == "La música sigue en Pixel de Dani."
    assert p("adelanta 30 segundos") == "Al 1:30." and p("empieza la canción de nuevo") == "Desde el principio."
    assert p("qué es lo que más escucho") == "Lo que más escuchas: Oasis, Blur."
    assert p("qué canción sonaba antes") == "Antes sonaba «Song 2», de Blur."
    assert p("sigue a este artista") == "Ahora sigues a Oasis."
    assert p("pásame el enlace de esta canción").endswith("https://open.spotify.com/track/t1")
    assert p("para la música en 30 minutos") == "Paro la música dentro de 30 minutos."
    assert p("cancela el temporizador de música") == "Temporizador de música cancelado."

    SP.llamadas.clear()
    monkeypatch.setattr(mm, "_spotify", lambda ctx: (_ for _ in ()).throw(RuntimeError("autorizacion pendiente")))
    assert "autorices" in p("me gusta esta canción")


def test_menu_telegram_sin_ia_y_botones(asistente, monkeypatch, tmp_path):
    import json

    from jarvis.core.comandos import REGISTRO
    from jarvis.io.telegram import BotTelegram
    from jarvis.io.telegram_menu import MENUS, ORDENES

    # todo botón de orden lleva a una regla: el menú no gasta IA
    sin_regla = [f for f in ORDENES.values() if REGISTRO.emparejar(f.lstrip("!")) is None]
    assert sin_regla == []
    claves = {c.split(":", 1)[1] for _, filas in MENUS.values() for fila in filas for _, c in fila if c.startswith("o:")}
    assert claves <= set(ORDENES) and all(len(c.encode()) <= 64 for _, filas in MENUS.values() for f in filas for _, c in f)

    bot = BotTelegram(asistente.aj, lambda t, o: asistente.procesar(t, o, hablar=False))
    bot.permitidos, bot.asistente = {7}, asistente
    api, fotos, textos = [], [], []
    monkeypatch.setattr(bot, "_api", lambda metodo, espera=40, **k: api.append((metodo, k)) or {"ok": True})
    monkeypatch.setattr(bot, "enviar_foto", lambda chat, ruta, t="": fotos.append(ruta))
    monkeypatch.setattr(bot, "enviar", lambda chat, t: textos.append(t))
    monkeypatch.setattr(asistente.plataforma, "apagar", lambda *a, **k: textos.append("APAGADO"), raising=False)

    bot.atender({"chat": {"id": 7}, "text": "/menu"})
    teclado = json.loads(api[-1][1]["reply_markup"])["inline_keyboard"]
    assert api[-1][0] == "sendMessage" and teclado[0][0]["callback_data"] == "m:pc"

    pulsa = lambda datos: bot.menu.pulsado({"id": "q", "data": datos, "message": {"chat": {"id": 7}, "message_id": 5}})  # noqa: E731
    pulsa("m:musica")
    assert api[-1][0] == "editMessageText" and "Música" in api[-1][1]["text"]
    pulsa("o:tareas")
    assert api[-1][0] == "editMessageText" and api[-1][1]["text"].startswith("💬")
    pulsa("o:apagar")
    assert "¿Seguro?" in api[-1][1]["text"] and "APAGADO" not in textos
    pulsa("g:cpu")
    pulsa("g:disco")
    assert len(fotos) == 2 and all(f.suffix == ".png" and f.stat().st_size > 1000 for f in fotos)

    destino = tmp_path / "docs"
    asistente.aj.datos.setdefault("integraciones", {}).setdefault("telegram", {})["carpeta_documentos"] = str(destino)
    monkeypatch.setattr(bot, "descargar", lambda fid, d: (d.parent.mkdir(parents=True, exist_ok=True), d.write_text("hola"), d)[2])
    bot.atender({"chat": {"id": 7}, "document": {"file_id": "x", "file_name": "factura.pdf", "mime_type": "application/pdf"}})
    assert (destino / "factura.pdf").exists() and "factura.pdf" in api[-1][1]["text"]
    pulsa("d:preguntar")
    llamado = {}
    monkeypatch.setattr(asistente, "ejecutar_comando", lambda cmd, args: llamado.update(args) or type("R", (), {"texto": "Debes 12 €."})())
    bot.atender({"chat": {"id": 7}, "text": "¿cuánto debo?"})
    assert llamado == {"nombre": str(destino / "factura.pdf"), "pregunta": "¿cuánto debo?"} and textos[-1] == "Debes 12 €."
    pulsa("d:borrar")
    assert not (destino / "factura.pdf").exists()


def test_respuesta_a_una_pregunta_de_la_ia_va_a_la_ia(asistente, monkeypatch):
    from jarvis.ia.agente import RespuestaIA

    recibido = []

    def responder(texto, herramienta, al_fragmento=None):
        recibido.append(texto)
        return RespuestaIA("¿Qué le pongo a Santi?" if len(recibido) == 1 else "Enviado a Santi.")

    monkeypatch.setattr(asistente.agente, "responder", responder)
    assert asistente.procesar("envíale un correo a mi hermano santi", hablar=False) == "¿Qué le pongo a Santi?"
    assert asistente.procesar("que es un payaso", hablar=False) == "Enviado a Santi."  # no Wikipedia
    assert recibido == ["envíale un correo a mi hermano santi", "que es un payaso"]
    # ya sin pregunta pendiente, las reglas vuelven a mandar
    assert asistente.registro.emparejar("que es un payaso")[0].nombre == "wikipedia"
    recibido.clear()
    asistente._pregunta_ia = (__import__("time").monotonic(), "consola")
    asistente.procesar("para de hablar", hablar=False)
    assert recibido == []  # las urgentes sí pasan


def test_automejora_programa_prueba_y_aplica(asistente, monkeypatch, tmp_path):
    import subprocess
    import sys

    from jarvis.core.automejora import Automejora

    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_base.py").write_text("def test_base():\n    assert True\n")
    git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],  # noqa: E731
                                    capture_output=True, text=True, check=True)
    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-q", "-m", "inicio")

    agente = tmp_path / "agente.py"
    agente.write_text(
        "import json, pathlib, sys\n"
        "pathlib.Path('saludo.py').write_text('def saludo():\\n    return \"hola\"\\n')\n"
        "ok = 'falla' not in sys.argv[2]\n"
        "pathlib.Path('tests/test_saludo.py').write_text('from saludo import saludo\\n\\ndef test_saludo():\\n    assert saludo() == '"
        " + repr('hola' if ok else 'adios') + '\\n')\n"
        "print(json.dumps({'result': 'He añadido saludo().', 'is_error': False}))\n")
    asistente.aj.datos["automejora"] = {"comando": [sys.executable, str(agente)], "subir": False}
    avisos = []
    monkeypatch.setattr(asistente, "notificar", lambda t, titulo="", hablar=True: avisos.append(t))
    m = asistente.servicios["automejora"] = Automejora(asistente, raiz=repo)

    # sin IA: la IA no puede lanzarla por su cuenta
    assert not asistente.registro.obtener("mejora_jarvis").para_ia

    # pruebas que fallan → no se aplica nada
    m.empezar("una mejora que falla", en_segundo_plano=False)
    assert m.estado == "fallida" and "pruebas fallan" in avisos[-1] and not (repo / "saludo.py").exists()
    assert "jarvis/mejora" not in git("branch").stdout

    # camino bueno
    m.estado = "libre"
    m.empezar("que sepa saludar", en_segundo_plano=False)
    assert m.estado == "lista" and "Cambia 2 archivos" in avisos[-1] and "pruebas pasan" in avisos[-1]
    assert not (repo / "saludo.py").exists()  # aún no aplicada: el Jarvis en marcha no se toca
    assert "en una copia" not in asistente.procesar("cómo va la mejora", hablar=False)
    respuesta = m.aplicar(reiniciar_en=0)
    assert respuesta.startswith("Aplicada «que sepa saludar».") and (repo / "saludo.py").exists()
    assert asistente.reiniciar and "Automejora: que sepa saludar" in git("log", "-1", "--format=%s").stdout
    assert "jarvis/mejora" not in git("branch").stdout and m.estado == "libre"


def test_automejora_propuestas_sin_ia(asistente):
    for _ in range(3):
        asistente.memoria.registrar_orden("voz", "precio de la luz hoy", "chat_ia", {}, "ia", True)
    asistente.memoria.registrar_orden("voz", "hola", "chat_ia", {}, "ia", True)
    respuesta = asistente.procesar("qué mejorarías", hablar=False)
    assert "1. Que «precio de la luz hoy» funcione con una orden directa" in respuesta and "hola" not in respuesta


def test_automejora_instala_pytest_si_falta(asistente, monkeypatch, tmp_path):
    import subprocess

    from jarvis.core.automejora import Automejora

    (tmp_path / "requirements-dev.txt").write_text("pytest\n")
    llamadas = []

    def falso(orden, **k):
        llamadas.append(orden[1:])
        return subprocess.CompletedProcess(orden, 1 if orden[2] == "pytest" else 0, "", "")

    monkeypatch.setattr(subprocess, "run", falso)
    Automejora(asistente, raiz=tmp_path)._asegurar_pytest()
    assert llamadas == [["-m", "pytest", "--version"], ["-m", "pip", "install", "-q", "-r", str(tmp_path / "requirements-dev.txt")]]


def test_instala_lo_que_falta_y_repite(asistente, monkeypatch):
    from jarvis.core import dependencias
    from jarvis.core.comandos import Comando, Resultado

    instalados, avisos = [], []
    monkeypatch.setattr(dependencias, "_intentados", set())
    monkeypatch.setattr(dependencias, "_sistema", lambda n: instalados.append(("sistema", n)) or True)
    monkeypatch.setattr(dependencias, "_pip", lambda p: instalados.append(("pip", p)) or True)
    monkeypatch.setattr(dependencias.shutil, "which", lambda n: None)
    monkeypatch.setattr(asistente, "notificar", lambda t, titulo="", hablar=True: avisos.append(t))

    veces = {"n": 0}

    def ventanas(ctx):
        veces["n"] += 1
        return "Colocado." if veces["n"] > 1 else Resultado("Para colocar ventanas instala wmctrl: sudo apt install wmctrl", ok=False)

    def con_modulo(ctx):
        veces["n"] += 1
        if veces["n"] == 1:
            raise ModuleNotFoundError("No module named 'cv2'", name="cv2")
        return "Hecho."

    for funcion, esperado in ((ventanas, ("sistema", "wmctrl")), (con_modulo, ("pip", "opencv-python"))):
        veces["n"], instalados[:] = 0, []
        cmd = Comando("prueba_dep", funcion, "x", [], {}, [])
        assert asistente.ejecutar_comando(cmd, {}).ok and instalados == [esperado] and veces["n"] == 2
    assert "wmctrl" in avisos[0] and "opencv-python" in avisos[1]

    # lo que no es una dependencia de Jarvis no se instala
    assert dependencias.detectar("instala el programa que quieras") is None
    assert "paquete-raro-xyz" not in dependencias._permitidos_pip() and "pytest" in dependencias._permitidos_pip()
    # y si no se puede instalar, no insiste en cada orden
    veces["n"] = 0
    monkeypatch.setattr(dependencias, "_sistema", lambda n: False)
    cmd = Comando("prueba_dep2", lambda ctx: Resultado("instala xdotool: sudo apt install xdotool", ok=False), "x", [], {}, [])
    assert not asistente.ejecutar_comando(cmd, {}).ok and not asistente.ejecutar_comando(cmd, {}).ok
    assert sum("xdotool" in a for a in avisos) == 1
