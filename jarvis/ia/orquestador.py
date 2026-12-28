"""
Orquestador: varios modelos de IA trabajando juntos (``ia.proveedor: auto``).

Cada modelo de ``ia.modelos`` tiene uno o varios papeles:

* ``rapido``  — órdenes y preguntas cortas por voz (barato y veloz).
* ``potente`` — razonamiento, redacción, análisis; y planifica los encargos.
* ``local``   — se ejecuta en tu PC (Ollama): offline y privado.
* ``vision``  — capturas de pantalla y fotos.
* ``revisor`` / ``ejecutor`` — revisan informes y hacen pasos de encargos.

Para cada petición se elige el modelo (reglas gratuitas; el rápido puede
pasarle la petición al potente si se le queda grande), y si un proveedor
falla se prueba el siguiente. Tres fallos seguidos lo apartan 5 minutos.
Con «privacidad estricta», lo personal (correo, documentos, contactos...)
solo lo ve el modelo local, y a los de la nube no les llegan ni esas
herramientas ni tus recuerdos. Se cuenta el gasto y se respeta un
presupuesto mensual.
"""

from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..core.comandos import normalizar
from .agente import CLASES, Agente, AlFragmento, EjecutarHerramienta, RespuestaIA
from .uso import Contador

ESCALAR = "consultar_experto"
HERRAMIENTA_ESCALAR = {
    "name": ESCALAR,
    "description": ("Pasa la petición a un modelo más potente. Úsala SOLO si necesita razonamiento profundo, redactar "
                    "o analizar algo largo, programar o planificar varios pasos complejos. Nunca para órdenes o "
                    "preguntas sencillas: esas resuélvelas tú."),
    "input_schema": {"type": "object", "properties": {"motivo": {"type": "string", "description": "Por qué hace falta"}},
                     "required": []},
}

# Peticiones que piden pensar: van directas al modelo potente.
COMPLEJA = re.compile(
    r"\b(explica(me)?|analiza|compara|redacta|escribe(me)? (un|una)|planifica|plan de|por que|razona|resume|resumen de|"
    r"informe|codigo|programa(r)?|script|depura|calcula|estrategia|ventajas|desventajas|investiga|traduce|"
    r"argumenta|evalua|diferencias?|que opinas|como podria|ayudame a decidir)\b")
FORZAR = [(re.compile(r"^(piensalo bien|piensa bien|a fondo|con calma|en profundidad|razonalo)\b[\s,:.]*"), "potente"),
          (re.compile(r"^(rapido|en corto|resumido)\b[\s,:.]+"), "rapido")]
# Con privacidad estricta, lo que trate de esto no sale del PC.
SENSIBLE = re.compile(
    r"\b(correos?|emails?|mails?|gmail|bandeja|documentos?|pdf|contactos?|telefono de|agenda|calendario|reunion(es)?|"
    r"citas?|notas?|recordatorios?|banco|cuenta bancaria|facturas?|nominas?|salud|medic[oa]s?|contrasenas?|dni|"
    r"pasaporte|direccion de|mis fotos|captura|pantalla|portapapeles|informes?|encargos?|whatsapp|telegram)\b")
HERRAMIENTA_SENSIBLE = re.compile(
    r"correo|bandeja|mensaje|contacto|documento|informe|nota|evento|agenda|calendario|recordatorio|recuerd|hecho|"
    r"memoria|portapapeles|captura|pantalla|telegram|movil|archivo|descarga|resumen|encargo|tarea")
FALLOS_TEXTO = ("No he podido", "No tengo conexión", "No tengo una IA", "El modelo de visión local", "La clave",
                "He superado", "El servicio de IA")
PAUSA_SEGUNDOS = 300
CLASIFICAR = ("Decide qué modelo debe atender la petición de un asistente de voz. Responde solo con una palabra:\n"
              "RAPIDO si es una orden o pregunta sencilla (abrir algo, poner música, la hora, el tiempo, un dato "
              "concreto, una conversación corta).\n"
              "POTENTE si pide razonar, analizar, comparar, redactar, planificar, programar, aconsejar con matices "
              "o varios pasos difíciles.")


@dataclass
class Modelo:
    etiqueta: str
    proveedor: str
    roles: list[str]
    local: bool
    precio: tuple[float, float]
    config: dict
    agente: Agente | None = None
    fallos: int = 0
    pausado_hasta: float = 0.0
    ultimo_error: str = ""
    usos: int = field(default=0)

    @property
    def gratis(self) -> bool:
        return not any(self.precio)

    @property
    def pausado(self) -> bool:
        return time.monotonic() < self.pausado_hasta

    def usable(self) -> bool:
        return self.agente is not None and bool(self.agente.disponible) and not self.pausado

    def estado(self) -> str:
        if self.agente is None or not self.agente.disponible:
            return getattr(self.agente, "motivo_no_disponible", "") or "no disponible"
        if self.pausado:
            return f"en pausa {int(self.pausado_hasta - time.monotonic()) // 60 + 1} min ({self.ultimo_error or 'falla'})"
        return "listo"


def catalogo_por_defecto(aj) -> list[dict]:
    return aj.get("ia.modelos") or [
        {"nombre": "claude", "proveedor": "anthropic", "roles": ["potente", "rapido", "vision"]},
        {"nombre": "local", "proveedor": "ollama", "roles": ["local"], "local": True},
    ]


class Orquestador(Agente):
    nombre = "auto"

    def __init__(self, ajustes, herramientas: list[dict], contexto: Callable[[str], dict[str, str]], **kwargs):
        self._herramientas: list[dict] = []
        self._forzar_disponible: bool | None = None
        super().__init__(ajustes, herramientas, contexto, **kwargs)
        self._lock = threading.Lock()
        self.ultima: dict | None = None  # última petición que respondió la IA (para "esa respuesta está mal")
        self.modelos: list[Modelo] = []
        for entrada in catalogo_por_defecto(ajustes):
            proveedor = str(entrada.get("proveedor", "")).lower()
            if proveedor not in CLASES:
                logging.warning("Modelo %s: proveedor desconocido %r", entrada.get("nombre"), proveedor)
                continue
            precio = entrada.get("precio") or [0, 0]
            self.modelos.append(Modelo(
                etiqueta=str(entrada.get("nombre") or proveedor), proveedor=proveedor,
                roles=list(entrada.get("roles") or ["rapido"]), local=bool(entrada.get("local", proveedor == "ollama")),
                precio=(float(precio[0]), float(precio[1])), config=entrada))
        self.contador = Contador(Path(ajustes.ruta("datos")) / "ia_uso.json", {m.etiqueta: m.precio for m in self.modelos})
        for m in self.modelos:
            m.agente = self._instanciar(m, ajustes)
        listos = [m.etiqueta for m in self.modelos if m.usable()]
        logging.info("Orquestador de IA: %s", ", ".join(f"{m.etiqueta} ({m.estado()})" for m in self.modelos))
        if not listos:
            logging.warning("Ningún modelo de IA disponible.")

    # ── piezas ────────────────────────────────────────────────────
    def _contexto_para(self, m: Modelo) -> Callable[[str], dict[str, str]]:
        def contexto(consulta: str) -> dict[str, str]:
            datos = dict(self.contexto(consulta))
            if not m.local and self.privacidad_estricta:
                for clave in ("hechos", "recuerdos", "habitos"):
                    datos[clave] = "(privacidad estricta: no se comparte con modelos en la nube)"
            return datos
        return contexto

    def _instanciar(self, m: Modelo, ajustes, herramientas: list[dict] | None = None) -> Agente:
        c = m.config
        opciones = {k: v for k, v in c.items() if k in {"url", "clave_env", "preferir", "modelo_vision", "max_herramientas"}}
        try:
            return CLASES[m.proveedor](ajustes, list(herramientas if herramientas is not None else self._herramientas),
                                       self._contexto_para(m), modelo=c.get("modelo"), esfuerzo=c.get("esfuerzo"),
                                       etiqueta=m.etiqueta, al_uso=self.contador.sumar, opciones=opciones)
        except Exception as error:
            logging.warning("Modelo %s no disponible: %s", m.etiqueta, error)
            agente = Agente(ajustes, [], self.contexto, etiqueta=m.etiqueta)
            agente.motivo_no_disponible = str(error)
            return agente

    @property
    def herramientas(self) -> list[dict]:
        return self._herramientas

    @herramientas.setter
    def herramientas(self, valor: list[dict]) -> None:
        self._herramientas = list(valor)

    @property
    def disponible(self) -> bool:  # type: ignore[override]
        if self._forzar_disponible is not None:
            return self._forzar_disponible
        return any(m.usable() for m in getattr(self, "modelos", []))

    @disponible.setter
    def disponible(self, valor: bool) -> None:
        self._forzar_disponible = valor

    @property
    def privacidad_estricta(self) -> bool:
        return self.contador.privacidad(bool(self.aj.get("ia.privacidad_estricta", False)))

    @property
    def local_primero(self) -> bool:
        """Órdenes cortas primero al modelo local (gratis y privado); los de la nube, de respaldo."""
        return bool(self.contador.preferencia("local_primero", bool(self.aj.get("ia.local_primero", False))))

    @property
    def presupuesto(self) -> float:
        return float(self.aj.get("ia.presupuesto_mensual_usd", 0) or 0)

    def sin_presupuesto(self) -> bool:
        return self.presupuesto > 0 and self.contador.gasto("mes") >= self.presupuesto

    # ── decidir ───────────────────────────────────────────────────
    def cadena(self, roles: list[str], solo_local: bool = False, completar: bool = True) -> list[Modelo]:
        """Modelos utilizables, primero los de esos papeles (en ese orden) y luego el resto como respaldo."""
        gratis = self.sin_presupuesto()

        def vale(m: Modelo) -> bool:
            return m.usable() and (m.local or not solo_local) and (m.gratis or not gratis)

        salida: list[Modelo] = []
        for rol in roles:
            del_rol = [m for m in self.modelos if rol in m.roles and vale(m) and m not in salida]
            if rol in {"rapido", "vision"} and self.local_primero:
                del_rol.sort(key=lambda m: not m.local)  # estable: el resto mantiene su orden
            salida += del_rol
        if completar:
            salida += [m for m in self.modelos if vale(m) and m not in salida]
        return salida

    @staticmethod
    def quitar_prefijo(texto: str) -> tuple[str, str | None]:
        norm = normalizar(texto)
        for patron, modo in FORZAR:
            m = patron.match(norm)
            if m:
                # Se quita el mismo número de palabras del texto original.
                palabras = len(m.group(0).split())
                return " ".join(texto.split()[palabras:]) or texto, modo
        return texto, None

    def decidir(self, texto: str, forzado: str | None = None) -> tuple[list[Modelo], str]:
        norm = normalizar(texto)
        modo = self.contador.modo
        if modo == "local":
            return self.cadena(["local"], solo_local=True), "solo local"
        if self.privacidad_estricta and SENSIBLE.search(norm):
            return self.cadena(["local"], solo_local=True), "privado"
        potente = forzado == "potente" or (forzado is None and (modo == "potente" or
                                                             (modo == "auto" and (COMPLEJA.search(norm) or len(norm.split()) > 30))))
        if potente:
            return self.cadena(["potente", "rapido", "local"]), "potente"
        if forzado is None and modo == "auto" and self.clasificar(texto) == "potente":
            return self.cadena(["potente", "rapido", "local"]), "potente (lo decidió el local)"
        return self.cadena(["rapido", "potente", "local"]), "rápido"

    def clasificar(self, texto: str) -> str | None:
        """El modelo local (gratis, privado y en la GPU) decide si la petición necesita el modelo potente,
        cuando las palabras clave no lo dejan claro. None si no se consulta o no responde a tiempo."""
        if not self.aj.get("ia.enrutador_local", True) or len(normalizar(texto).split()) < int(self.aj.get("ia.enrutador_min_palabras", 5)):
            return None
        if not any("rapido" not in m.roles for m in self.cadena(["potente"], completar=False)):
            return None  # no hay un modelo potente distinto al que mandarla
        for m in self.cadena(["local"], solo_local=True, completar=False):
            clasificar = getattr(m.agente, "clasificar", None)
            if clasificar is None or getattr(m.agente, "liberado", False):
                continue  # en modo juego no se carga el modelo solo para esto
            juicio = clasificar(texto, CLASIFICAR)
            if juicio:
                logging.info("IA: el modelo local ve la petición %s", juicio)
                return "potente" if juicio.upper().startswith("POTENTE") else "rapido"
        return None

    def _herramientas_de(self, m: Modelo, escalable: bool) -> list[dict]:
        lista = self._herramientas
        if not m.local and self.privacidad_estricta:
            lista = [h for h in lista if not HERRAMIENTA_SENSIBLE.search(h["name"])]
        return lista + [HERRAMIENTA_ESCALAR] if escalable else list(lista)

    def _fallo(self, m: Modelo, motivo: str) -> None:
        with self._lock:
            m.fallos += 1
            m.ultimo_error = motivo[:80]
            if m.fallos >= 3:
                m.pausado_hasta = time.monotonic() + PAUSA_SEGUNDOS
                m.fallos = 0
                logging.warning("IA: aparto %s %d minutos tras varios fallos (%s)", m.etiqueta, PAUSA_SEGUNDOS // 60, motivo)

    def _exito(self, m: Modelo) -> None:
        with self._lock:
            m.fallos, m.ultimo_error = 0, ""
            m.usos += 1

    def _aviso(self) -> str:
        aviso = self.contador.aviso_pendiente(self.presupuesto)
        return f" {aviso}" if aviso else ""

    # ── interfaz de Agente ────────────────────────────────────────
    def responder(self, texto: str, ejecutar: EjecutarHerramienta, al_fragmento: AlFragmento | None = None) -> RespuestaIA:
        texto_ia, forzado = self.quitar_prefijo(texto)
        return self._responder(texto, texto_ia, forzado, ejecutar, al_fragmento)

    def repetir_potente(self, texto: str, ejecutar: EjecutarHerramienta, anterior: str = "") -> RespuestaIA:
        """Vuelve a hacer una petición con el modelo potente porque la respuesta no convenció al usuario."""
        nota = (f"{texto}\n\n(El usuario dice que la respuesta anterior a esta petición"
                f"{f' ({anterior})' if anterior else ''} no era correcta. Revísalo con cuidado y vuelve a resolverlo.)")
        return self._responder(texto, nota, "potente", ejecutar, None, extra="repetida")

    def _responder(self, texto: str, texto_ia: str, forzado: str | None, ejecutar: EjecutarHerramienta,
                   al_fragmento: AlFragmento | None, extra: str = "") -> RespuestaIA:
        modelos, ruta = self.decidir(texto_ia, forzado)
        ruta = f"{extra}: {ruta}" if extra else ruta
        registro = self.contador.empezar(texto)
        if not modelos:
            self.contador.terminar(registro, "", False, ruta)
            if ruta in {"privado", "solo local"}:
                return RespuestaIA("Eso solo lo puede ver el modelo local y no está disponible: arranca Ollama "
                                   "o di «modo automático».", ok=False)
            if self.sin_presupuesto():
                return RespuestaIA("He agotado el presupuesto de IA de este mes y no tengo ningún modelo gratuito "
                                   "disponible.", ok=False)
            return RespuestaIA("No tengo ninguna IA disponible ahora mismo. Las órdenes básicas siguen funcionando.", ok=False)

        potentes = [m for m in self.cadena(["potente"], completar=False) if "rapido" not in m.roles]
        escalar_a = potentes[0] if ruta == "rápido" and forzado is None and self.contador.modo == "auto" and potentes else None
        respuesta: RespuestaIA | None = None
        usado: Modelo | None = None
        i = 0
        while i < len(modelos):
            m = modelos[i]
            escalable = escalar_a is not None and i == 0 and m is not escalar_a and "rapido" in m.roles
            m.agente.herramientas = self._herramientas_de(m, escalable)
            m.agente.historial = list(self.historial)
            escalado: dict = {}

            def ejecutar_aqui(nombre: str, args: dict, _escalado=escalado) -> str:
                if nombre == ESCALAR:
                    _escalado["motivo"] = args.get("motivo", "")
                    return "De acuerdo, se encarga un modelo más potente. Responde solo «Un momento.» y nada más."
                return ejecutar(nombre, args)

            r = m.agente.responder(texto_ia, ejecutar_aqui, al_fragmento)
            if escalado and escalar_a is not None:
                logging.info("IA: %s pasa la petición a %s (%s)", m.etiqueta, escalar_a.etiqueta, escalado.get("motivo", ""))
                ruta += f" → {escalar_a.etiqueta}"
                modelos = [escalar_a] + [x for x in modelos if x is not escalar_a and x is not m]
                escalar_a, i = None, 0
                continue
            if r.fallo_servicio and not r.llamadas:
                self._fallo(m, r.texto)
                ruta += f" ({m.etiqueta} falló)"
                respuesta, i = r, i + 1
                continue
            self._exito(m)
            self.historial = m.agente.historial
            respuesta, usado = r, m
            break

        assert respuesta is not None
        respuesta.modelo = usado.etiqueta if usado else ""
        self.ultima = {"texto": texto, "modelo": respuesta.modelo, "ruta": ruta}
        self.contador.terminar(registro, respuesta.modelo, respuesta.ok, ruta)
        if usado is not None:
            respuesta.texto += self._aviso()
        return respuesta

    def olvidar_conversacion(self) -> None:
        self.historial.clear()
        for m in self.modelos:
            if m.agente is not None:
                m.agente.historial.clear()

    def _solo_local(self) -> bool:
        return self.contador.modo == "local" or self.privacidad_estricta

    def precargar(self) -> None:
        for m in self.modelos:
            if m.local:
                m.agente.precargar()

    def liberar(self) -> None:
        for m in self.modelos:
            if m.local:
                m.agente.liberar()

    def ver_imagen(self, ruta: Path, pregunta: str) -> str:
        registro = self.contador.empezar(pregunta, "visión")
        solo_local = self._solo_local()
        ultimo = ("No tengo un modelo de visión local instalado (por ejemplo: ollama pull qwen2.5vl:7b)."
                  if solo_local else "No tengo una IA con visión configurada.")
        cadena = self.cadena(["vision"], solo_local=solo_local, completar=False) or self.cadena(["local"], solo_local=True)
        # Un modelo local sin su modelo de visión instalado no cuenta (y no se le apunta un fallo por ello).
        for m in [m for m in cadena if getattr(m.agente, "tiene_vision", True)]:
            texto = m.agente.ver_imagen(ruta, pregunta)
            if not texto.startswith(FALLOS_TEXTO):
                self._exito(m)
                self.contador.terminar(registro, m.etiqueta, True, "visión")
                return texto
            self._fallo(m, texto)
            ultimo = texto
        self.contador.terminar(registro, "", False, "visión")
        return ultimo

    def completar(self, peticion: str, sistema: str | None = None, max_tokens: int = 4000,
                  roles: list[str] | None = None, solo_local: bool | None = None) -> str | None:
        texto, _ = self.completar_con(peticion, sistema, max_tokens, roles, solo_local)
        return texto

    def completar_con(self, peticion: str, sistema: str | None = None, max_tokens: int = 4000,
                      roles: list[str] | None = None, solo_local: bool | None = None,
                      evitar: str = "") -> tuple[str | None, str]:
        """(texto, modelo que respondió). Sin papeles: los baratos primero."""
        local = self._solo_local() if solo_local is None else solo_local
        registro = self.contador.empezar(peticion[:120], "texto")
        cadena = self.cadena(roles or ["rapido", "revisor", "potente", "local"], solo_local=local)
        if evitar:
            cadena = [m for m in cadena if m.etiqueta != evitar] + [m for m in cadena if m.etiqueta == evitar]
        for m in cadena:
            texto = m.agente.completar(peticion, sistema, max_tokens)
            if texto:
                self._exito(m)
                self.contador.terminar(registro, m.etiqueta, True, "/".join(roles or ["barato"]))
                return texto, m.etiqueta
            self._fallo(m, "sin respuesta")
        self.contador.terminar(registro, "", False, "/".join(roles or ["barato"]))
        return None, ""

    def trabajador(self, rol: str, herramientas: list[dict], ajustes=None) -> tuple[Agente, str] | None:
        """Un agente nuevo (historial propio) del mejor modelo para ese papel; para los encargos."""
        for m in self.cadena([rol], solo_local=self._solo_local()):
            lista = [h for h in herramientas if m.local or not self.privacidad_estricta or not HERRAMIENTA_SENSIBLE.search(h["name"])]
            agente = self._instanciar(m, ajustes or self.aj, lista)
            if agente.disponible:
                return agente, m.etiqueta
        return None

    # ── para el panel y las órdenes ───────────────────────────────
    def estado(self) -> dict:
        return {
            "modo": self.contador.modo,
            "privacidad_estricta": self.privacidad_estricta,
            "local_primero": self.local_primero,
            "presupuesto": self.presupuesto,
            "gasto_mes": self.contador.gasto("mes"),
            "gasto_hoy": self.contador.gasto("hoy"),
            "ahorro_cache_mes": round(sum(f.get("ahorro", 0.0) for f in self.contador.por_modelo("mes").values()), 4),
            "diario": self.contador.por_dia(),
            "modelos": [{
                "nombre": m.etiqueta, "proveedor": m.proveedor, "roles": m.roles, "local": m.local, "gratis": m.gratis,
                "modelo": getattr(m.agente, "modelo", "") if m.usable() and m.proveedor != "openai" else m.config.get("modelo", ""),
                "estado": m.estado(), "listo": m.usable(), "usos": m.usos,
                **self.contador.por_modelo("mes").get(m.etiqueta, {"entrada": 0, "salida": 0, "coste": 0.0, "llamadas": 0}),
            } for m in self.modelos],
            "recientes": self.contador.recientes(25),
        }
