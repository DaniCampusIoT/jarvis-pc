"""
Orquestador.

Recibe órdenes de cualquier origen (voz, atajo, consola, API local,
automatizaciones) y las procesa de una en una:

  1. Confirmación pendiente  → "confirma" / "cancela".
  2. Reglas rápidas (regex)   → instantáneo y offline.
  3. Atajos aprendidos        → frases que la IA resolvió antes.
  4. IA con herramientas      → lenguaje natural libre.

Después registra la orden en la memoria (para aprender hábitos) y, si
detecta una secuencia habitual, ofrece el siguiente paso.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from ..ia.agente import Agente, crear_agente
from ..ia.habitos import Habitos
from ..plataforma import obtener_plataforma
from .comandos import REGISTRO, Comando, Resultado, normalizar
from .memoria import Memoria

CONFIRMAR = {"confirma", "confirmo", "si confirmo", "confirmar", "adelante", "si", "vale", "hazlo", "si hazlo", "ok", "yes"}
CANCELAR = {"cancela", "cancelar", "no", "olvidalo", "olvida", "dejalo", "para", "no gracias"}


@dataclass
class Pendiente:
    descripcion: str
    accion: Callable[[], Resultado | str]
    caduca: float
    comando: str = ""
    argumentos: dict | None = None


class Asistente:
    def __init__(self, ajustes, memoria: Memoria, salida: Callable[[str], None] | None = None, con_ia: bool = True):
        self.aj = ajustes
        self.memoria = memoria
        self.plataforma = obtener_plataforma()
        self.registro = REGISTRO
        self._decir = salida or (lambda t: print(f"Jarvis › {t}"))
        self._lock = threading.RLock()
        self.pendiente: Pendiente | None = None
        self.ultima_respuesta = ""
        self.origen_actual = "consola"
        self.salir = threading.Event()
        self.servicios: dict[str, Any] = {}  # temporizadores, scheduler, voz...
        self.al_responder: list[Callable[[str], None]] = []

        self.habitos = Habitos(
            min_dias=int(self.aj.get("habitos.min_dias_para_habito", 3)),
            min_conf=float(self.aj.get("habitos.min_confianza_siguiente", 0.6)),
            min_apariciones=int(self.aj.get("habitos.min_apariciones_siguiente", 3)),
        )
        self.reentrenar_habitos()
        self.agente: Agente = (
            crear_agente(self.aj, self.registro.herramientas(), self._contexto_ia)
            if con_ia
            else Agente(self.aj, [], self._contexto_ia)
        )

    # ── salida ────────────────────────────────────────────────────
    def decir(self, texto: str) -> None:
        if not texto:
            return
        self.ultima_respuesta = texto
        self._decir(texto)
        for fn in self.al_responder:
            try:
                fn(texto)
            except Exception:
                logging.exception("Error en al_responder")

    def notificar(self, texto: str, titulo: str = "Jarvis", hablar: bool = True) -> None:
        """Aviso espontáneo (temporizador, recordatorio, sugerencia)."""
        try:
            self.plataforma.notificar(titulo, texto)
        except Exception:
            logging.debug("Notificación fallida", exc_info=True)
        if hablar:
            self.decir(texto)

    # ── IA y hábitos ──────────────────────────────────────────────
    def _contexto_ia(self) -> dict[str, str]:
        hechos = self.memoria.hechos()
        return {
            "hechos": "; ".join(hechos[-30:]),
            "habitos": self.habitos.resumen(5) if self.aj.get("habitos.activado", True) else "",
        }

    def reentrenar_habitos(self) -> None:
        if self.aj.get("habitos.activado", True):
            self.habitos.entrenar(self.memoria.historial(dias=60))

    # ── confirmaciones ────────────────────────────────────────────
    def pedir_confirmacion(self, descripcion: str, accion: Callable[[], Resultado | str], comando: str = "", argumentos: dict | None = None) -> str:
        segundos = float(self.aj.get("seguridad.segundos_confirmacion", 30))
        self.pendiente = Pendiente(descripcion, accion, time.monotonic() + segundos, comando, argumentos)
        return f"{descripcion} ¿Confirmas? Di confirma o cancela."

    def _resolver_pendiente(self, orden: str) -> Resultado | None:
        if self.pendiente is None:
            return None
        if time.monotonic() > self.pendiente.caduca:
            self.pendiente = None
            return None
        if orden in CONFIRMAR:
            pendiente, self.pendiente = self.pendiente, None
            salida = pendiente.accion()
            res = salida if isinstance(salida, Resultado) else Resultado(str(salida))
            res.datos.setdefault("comando", pendiente.comando)
            res.datos.setdefault("argumentos", pendiente.argumentos or {})
            return res
        if orden in CANCELAR:
            self.pendiente = None
            return Resultado("Cancelado.", datos={"comando": "cancelar"})
        return None

    # ── ejecución de comandos ─────────────────────────────────────
    def ejecutar_comando(self, cmd: Comando, args: dict, desde_ia: bool = False) -> Resultado:
        if cmd.peligroso:
            descripcion = cmd.descripcion.split(".")[0] + (
                f" ({', '.join(str(v) for v in args.values())})." if args else "."
            )
            mensaje = self.pedir_confirmacion(
                descripcion, lambda: cmd.ejecutar(self, **args), cmd.nombre, args
            )
            if desde_ia:
                mensaje = "Pendiente de confirmación del usuario: " + mensaje
            return Resultado(mensaje, datos={"pendiente": True})
        try:
            res = cmd.ejecutar(self, **args)
        except Exception as error:
            logging.exception("Error ejecutando %s", cmd.nombre)
            res = Resultado(f"No he podido completar {cmd.nombre.replace('_', ' ')}: {error}", ok=False)
        if res.confirmar is not None:
            res = Resultado(self.pedir_confirmacion(res.texto, res.confirmar, cmd.nombre, args), datos={"pendiente": True})
        return res

    def _herramienta_ia(self, nombre: str, args: dict) -> str:
        cmd = self.registro.obtener(nombre)
        if cmd is None:
            return f"No existe la herramienta {nombre}."
        res = self.ejecutar_comando(cmd, args, desde_ia=True)
        if not res.datos.get("pendiente"):
            self.memoria.registrar_orden(self.origen_actual, f"[ia] {nombre}", nombre, args, "ia", res.ok)
        return res.texto

    # ── punto de entrada ──────────────────────────────────────────
    def procesar(self, texto: str, origen: str = "consola", hablar: bool = True) -> str:
        """Procesa una orden y devuelve la respuesta (y la dice si ``hablar``)."""
        with self._lock:
            self.origen_actual = origen
            res, via = self._procesar(texto, origen)
            if hablar:
                self.decir(res.texto)
            else:
                self.ultima_respuesta = res.texto
            if res.salir:
                self.salir.set()
            return res.texto

    def _sin_activacion(self, texto: str) -> str:
        """Quita 'oye Jarvis' del principio de la frase."""
        import re

        for palabra in sorted(self.aj.get("voz.palabras_activacion", []), key=len, reverse=True):
            m = re.match(r"^\W*" + r"\W+".join(map(re.escape, palabra.split())) + r"\b[\s,.:!¡?¿]*", texto, re.IGNORECASE)
            if m and m.end() < len(texto):
                return texto[m.end():]
        return texto

    def _procesar(self, texto: str, origen: str) -> tuple[Resultado, str]:
        orden = normalizar(self._sin_activacion(texto))
        if not orden:
            return Resultado("No te he entendido.", ok=False), "vacio"
        logging.info("[%s] Usuario: %s", origen, texto)

        # 1. Confirmación pendiente
        res = self._resolver_pendiente(orden)
        if res is not None:
            cmd_nombre = res.datos.get("comando") or "confirmar"
            self.memoria.registrar_orden(origen, texto, cmd_nombre, res.datos.get("argumentos"), "confirmacion", res.ok)
            return res, "confirmacion"

        # 2. Reglas rápidas
        encontrado = self.registro.emparejar(self._sin_activacion(texto))
        via = "regla"
        # 3. Atajos aprendidos
        if encontrado is None:
            atajo = self.memoria.buscar_atajo(orden)
            if atajo and atajo[0] in self.registro:
                encontrado = (self.registro.obtener(atajo[0]), atajo[1])
                via = "atajo"

        if encontrado is not None:
            cmd, args = encontrado
            res = self.ejecutar_comando(cmd, args)
            if not res.datos.get("pendiente"):
                self.memoria.registrar_orden(origen, texto, cmd.nombre, args, via, res.ok)
                self._sugerir_siguiente(cmd.nombre, args, res)
            return res, via

        # 4. IA
        respuesta = self.agente.responder(texto, self._herramienta_ia)
        if not respuesta.llamadas:
            self.memoria.registrar_orden(origen, texto, "chat_ia", {}, "ia", respuesta.ok)
        elif self.aj.get("ia.aprender_atajos", True):
            self._aprender_atajo(orden, respuesta.llamadas)
        res = Resultado(respuesta.texto, ok=respuesta.ok)
        if len(respuesta.llamadas) == 1:
            nombre, args, _ = respuesta.llamadas[0]
            self._sugerir_siguiente(nombre, args, res)
        return res, "ia"

    def _aprender_atajo(self, orden: str, llamadas: list[tuple[str, dict, str]]) -> None:
        """Si la IA resolvió la frase con UNA acción segura, la memoriza."""
        if len(llamadas) != 1 or len(orden.split()) > 12:
            return
        nombre, args, _ = llamadas[0]
        cmd = self.registro.obtener(nombre)
        if cmd is None or cmd.peligroso or cmd.categoria in {"ia", "memoria"}:
            return
        self.memoria.guardar_atajo(orden, nombre, args)
        logging.info("Atajo aprendido: '%s' → %s %s", orden, nombre, json.dumps(args, ensure_ascii=False))

    def _sugerir_siguiente(self, comando: str, args: dict, res: Resultado) -> None:
        if not (self.aj.get("habitos.activado", True) and self.aj.get("habitos.sugerencias_proactivas", True)):
            return
        if not res.ok or self.pendiente is not None:
            return
        prediccion = self.habitos.siguiente_probable(comando, args)
        if prediccion is None:
            return
        accion, confianza = prediccion
        if self.preparar_sugerencia(accion):
            res.texto += f" Normalmente después sueles pedir {accion.describir()}. ¿Lo hago?"
            logging.info("Sugerencia por secuencia (%.0f%%): %s", confianza * 100, accion.describir())

    def preparar_sugerencia(self, accion) -> bool:
        """Deja una acción sugerida pendiente de un "sí" / "hazlo"."""
        cmd = self.registro.obtener(accion.comando)
        if cmd is None or cmd.peligroso:
            return False
        argumentos = accion.args

        def hacer():
            r = self.ejecutar_comando(cmd, argumentos)
            self.memoria.registrar_orden("sugerencia", accion.describir(), cmd.nombre, argumentos, "sugerencia", r.ok)
            return r

        with self._lock:
            if self.pendiente is not None:
                return False
            self.pendiente = Pendiente(
                accion.describir(), hacer,
                time.monotonic() + max(60.0, float(self.aj.get("seguridad.segundos_confirmacion", 30))),
            )
        return True
