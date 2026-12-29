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
import re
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
    sensible: bool = False  # acción peligrosa: exige verificar la voz si está activado


class Asistente:
    def __init__(
        self,
        ajustes,
        memoria: Memoria,
        salida: Callable[[str], None] | None = None,
        con_ia: bool = True,
        mostrar: Callable[[str], None] | None = None,
    ):
        self.aj = ajustes
        self.memoria = memoria
        self.plataforma = obtener_plataforma()
        self.registro = REGISTRO
        self._decir = salida or (lambda t: print(f"Jarvis › {t}"))
        # Mostrar sin hablar (cuando la respuesta ya se dijo en streaming).
        self._mostrar = mostrar or (lambda t: None)
        # Decir una frase suelta en voz alta mientras la IA sigue respondiendo.
        self.hablar_fragmento: Callable[[str], None] | None = None
        self.situacion = "normal"  # normal | reunion | juego | no_molestar
        self.perfil = self.aj.get("perfil_activo", "") or "por defecto"
        self._lock = threading.RLock()
        self.pendiente: Pendiente | None = None
        self.ultima_respuesta = ""
        self.origen_actual = "consola"
        self.orden_anterior: dict | None = None  # {"texto", "via"} de la última orden atendida
        self.salir = threading.Event()
        self.reiniciar = False
        self._pregunta_ia: tuple[float, str] | None = None  # la IA preguntó algo: la respuesta es para ella
        self.ausente = False  # modo ausente: no habla, los avisos van al móvil  # al salir, arrancar de nuevo (tras actualizarse)
        self.servicios: dict[str, Any] = {}  # temporizadores, scheduler, voz...
        self.hablante: str | None = None  # quién dio la última orden por voz, si se reconoce
        self.al_responder: list[Callable[[str], None]] = []
        self.al_notificar: list[Callable[[str, str], None]] = []
        self.al_cambiar_perfil: list[Callable[[str], None]] = []
        self.al_cambiar_situacion: list[Callable[[str], None]] = []
        self.ocupado = threading.Event()  # procesando una orden (para la bandeja)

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
        if con_ia:
            self.agente.precargar()  # el modelo local a la GPU ya, no en la primera orden
            self.al_cambiar_situacion.append(lambda situacion: self.agente.al_cambiar_situacion(situacion))

    # ── salida ────────────────────────────────────────────────────
    def decir(self, texto: str, hablar: bool = True) -> None:
        if not texto:
            return
        self.ultima_respuesta = texto
        if hablar and self.situacion not in {"reunion", "no_molestar"}:
            self._decir(texto)
        else:
            self._mostrar(texto)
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
        self.decir(texto, hablar=hablar and not self.ausente)
        for fn in self.al_notificar:
            try:
                fn(titulo, texto)
            except Exception:
                logging.exception("Error en al_notificar")

    def indexar(self, tipo: str, texto: str) -> None:
        semantica = self.servicios.get("memoria_semantica")
        if semantica is not None:
            semantica.indexar_async(tipo, texto)

    # ── perfiles ──────────────────────────────────────────────────
    def cambiar_perfil(self, perfil: str) -> str:
        """Cambia ajustes, base de datos, rutinas y permisos al vuelo."""
        from ..core.comandos import normalizar as _n
        from ..settings import aplicar_perfil

        base = self.aj.get("_base") or self.aj.datos
        disponibles = {_n(k): k for k in (base.get("perfiles") or {})}
        clave = _n(perfil)
        if clave in {"ninguno", "por defecto", "normal", "predeterminado"}:
            nombre = ""
        elif clave in disponibles:
            nombre = disponibles[clave]
        else:
            return f"No existe el perfil {perfil}. Tengo: {', '.join(disponibles.values()) or 'ninguno'}."
        import copy

        datos = aplicar_perfil(copy.deepcopy(base), nombre) if nombre else copy.deepcopy(base)
        datos["_base"] = base
        with self._lock:
            self.aj.datos = datos
            self.perfil = nombre or "por defecto"
            self.memoria.cerrar()
            self.memoria = Memoria(self.aj.ruta("datos") / "jarvis.db")
            semantica = self.servicios.get("memoria_semantica")
            if semantica is not None:
                semantica.memoria = self.memoria
                threading.Thread(target=semantica.sincronizar, daemon=True).start()
            self.pendiente = None
            self.agente.olvidar_conversacion()
            self.reentrenar_habitos()
            for fn in self.al_cambiar_perfil:
                fn(self.perfil)
        return f"Perfil {self.perfil} activado."

    # ── IA y hábitos ──────────────────────────────────────────────
    def _contexto_ia(self, consulta: str = "") -> dict[str, str]:
        hechos = self.memoria.hechos()
        recuerdos = ""
        semantica = self.servicios.get("memoria_semantica")
        if semantica is not None and consulta:
            try:
                recuerdos = "; ".join(f"[{r.tipo}] {r.texto}" for r in semantica.buscar(consulta, k=4, minimo=0.35))
            except Exception:
                logging.debug("Memoria semántica no disponible", exc_info=True)
        return {
            "hechos": "; ".join(hechos[-30:]),
            "habitos": self.habitos.resumen(5) if self.aj.get("habitos.activado", True) else "",
            "recuerdos": recuerdos,
            "perfil": self.perfil,
            "situacion": self.situacion,
            "hablante": self.hablante or "",
        }

    def reentrenar_habitos(self) -> None:
        if self.aj.get("habitos.activado", True):
            self.habitos.entrenar(self.memoria.historial(dias=60))

    # ── confirmaciones ────────────────────────────────────────────
    def pedir_confirmacion(
        self,
        descripcion: str,
        accion: Callable[[], Resultado | str],
        comando: str = "",
        argumentos: dict | None = None,
        sensible: bool = False,
    ) -> str:
        segundos = float(self.aj.get("seguridad.segundos_confirmacion", 30))
        self.pendiente = Pendiente(descripcion, accion, time.monotonic() + segundos, comando, argumentos, sensible)
        return f"{descripcion} ¿Confirmas? Di confirma o cancela."

    def _resolver_pendiente(self, orden: str) -> Resultado | None:
        if self.pendiente is None:
            return None
        if time.monotonic() > self.pendiente.caduca:
            self.pendiente = None
            return None
        if orden in CONFIRMAR:
            rechazo = self._verificar_hablante(self.pendiente)
            if rechazo:
                return Resultado(rechazo, ok=False, datos={"comando": "confirmar"})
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

    def _verificar_hablante(self, pendiente: Pendiente) -> str | None:
        """Con verificación de voz activa, solo el dueño confirma por voz."""
        if not pendiente.sensible or self.origen_actual not in {"voz", "atajo", "seguimiento"}:
            return None
        verificador = self.servicios.get("verificador_voz")
        voz = self.servicios.get("voz")
        if verificador is None or not verificador.activo or voz is None:
            return None
        ruta = getattr(voz, "ultimo_audio", None)
        if ruta is None or not verificador.es_usuario(ruta):
            return "No reconozco tu voz. Para esta acción confirma por teclado o repite la confirmación."
        return None

    # ── ejecución de comandos ─────────────────────────────────────
    def ejecutar_comando(self, cmd: Comando, args: dict, desde_ia: bool = False) -> Resultado:
        bloqueadas = set(self.aj.get("permisos.categorias_bloqueadas", []) or [])
        if cmd.categoria in bloqueadas or cmd.nombre in bloqueadas:
            return Resultado(f"En el perfil {self.perfil} no tengo permiso para {cmd.nombre.replace('_', ' ')}.", ok=False)
        if cmd.peligroso:
            descripcion = cmd.descripcion.split(".")[0] + (
                f" ({', '.join(str(v) for v in args.values())})." if args else "."
            )
            mensaje = self.pedir_confirmacion(
                descripcion, lambda: cmd.ejecutar(self, **args), cmd.nombre, args, sensible=True
            )
            if desde_ia:
                mensaje = "Pendiente de confirmación del usuario: " + mensaje
            return Resultado(mensaje, datos={"pendiente": True})
        res = self._ejecutar_instalando(cmd, args)
        if res.confirmar is not None:
            mensaje = self.pedir_confirmacion(res.texto, res.confirmar, cmd.nombre, args,
                                              sensible=bool(res.datos.get("sensible")))
            if desde_ia:
                mensaje = "Pendiente de confirmación del usuario: " + mensaje
            res = Resultado(mensaje, datos={"pendiente": True})
        return res

    def _ejecutar_instalando(self, cmd: Comando, args: dict) -> Resultado:
        """Ejecuta la orden; si falla porque falta un módulo o un programa, lo instala solo y la repite una vez."""
        from . import dependencias

        for intento in range(2):
            falta = None
            try:
                res = cmd.ejecutar(self, **args)
                if not res.ok:
                    falta = dependencias.detectar(res.texto)
            except Exception as error:
                falta = dependencias.falta_de_error(error)
                if falta is None or intento:
                    logging.exception("Error ejecutando %s", cmd.nombre)
                res = Resultado(f"No he podido completar {cmd.nombre.replace('_', ' ')}: {error}", ok=False)
            if falta is None or intento or not self.aj.get("dependencias.autoinstalar", True):
                return res
            if not dependencias.instalar(falta, lambda t: self.notificar(t, "Jarvis", hablar=False)):
                return res
            logging.info("Repito %s tras instalar %s", cmd.nombre, falta[1])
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
    _SEPARADOR = re.compile(r",? (?:y (?:luego |despues |tambien )?|luego |despues |y a continuacion )", re.I)

    def _dividir(self, texto: str) -> list | None:
        """Parte «A y B» si cada trozo es por sí solo una orden conocida (y no peligrosa). None si no."""
        from .comandos import normalizar

        t = normalizar(texto)
        if not self._SEPARADOR.search(t):
            return None
        trozos = [x.strip() for x in self._SEPARADOR.split(t) if x.strip()]
        if len(trozos) < 2 or len(trozos) > 4 or any(len(x.split()) < 2 for x in trozos):
            return None
        partes = []
        for trozo in trozos:
            hallado = self.registro.emparejar(trozo)
            if hallado is None or hallado[0].peligroso:
                return None
            partes.append(hallado)
        entero = self.registro.emparejar(texto)
        if entero is not None and entero[0].nombre == partes[0][0].nombre and all(p[0].nombre == entero[0].nombre for p in partes):
            return None  # una sola orden que ya entiende la frase entera («firefox a la izquierda y code a la derecha»)
        return partes

    def procesar(self, texto: str, origen: str = "consola", hablar: bool = True) -> str:
        """Procesa una orden y devuelve la respuesta (y la dice si ``hablar``)."""
        with self._lock:
            self.origen_actual = origen
            self.ocupado.set()
            try:
                anterior = self.orden_anterior
                res, via = self._procesar(texto, origen, hablar)
                self.orden_anterior = anterior if res.datos.get("repeticion") else {"texto": texto, "via": via}
            except Exception:
                # Un fallo en una orden nunca debe tumbar la consola ni la voz.
                logging.exception("Error procesando %r", texto)
                res = Resultado("Ha habido un error interno con esa orden. Lo tienes en logs/jarvis.log.", ok=False)
            finally:
                self.ocupado.clear()
            self.ultimo_resultado = res  # p. ej. para que Telegram mande el archivo que ha generado la orden
            if not hablar:
                self.ultima_respuesta = res.texto
            elif res.datos.get("hablado"):
                # La IA ya lo dijo en voz alta mientras respondía: solo se muestra,
                # y se dice lo que se añadió después (p. ej. una sugerencia).
                self.ultima_respuesta = res.texto
                self._mostrar(res.texto)
                extra = res.texto[len(res.datos.get("texto_hablado", "")):].strip()
                if extra:
                    self.decir(extra)
                    self.ultima_respuesta = res.texto
            else:
                self.decir(res.texto)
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

    def _procesar(self, texto: str, origen: str, hablar: bool = True) -> tuple[Resultado, str]:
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

        # Si la IA acaba de preguntar («¿qué le pongo a Santi?»), la respuesta es para ella, aunque parezca
        # una orden («que es un payaso» → Wikipedia). Solo pasan las urgentes (para, salir, nueva conversación…).
        a_la_ia = False
        pregunta, self._pregunta_ia = self._pregunta_ia, None
        if pregunta and pregunta[1] == origen and time.monotonic() - pregunta[0] < 300:
            urgente = self.registro.emparejar(self._sin_activacion(texto))
            a_la_ia = urgente is None or urgente[0].prioridad < 75

        # 2. Varias órdenes en una frase («abre spotify y pon algo de chillout»): por reglas, sin IA
        partes = None if a_la_ia else self._dividir(self._sin_activacion(texto))
        if partes:
            resultados = []
            for cmd, args in partes:
                r = self.ejecutar_comando(cmd, args)
                self.memoria.registrar_orden(origen, texto, cmd.nombre, args, "regla", r.ok)
                resultados.append(r)
                if r.datos.get("pendiente") or r.salir:
                    break
            final = resultados[-1]
            final.texto = " ".join(r.texto.strip() for r in resultados if r.texto)
            final.ok = all(r.ok for r in resultados)
            return final, "regla"

        # 3. Reglas rápidas
        encontrado = None if a_la_ia else self.registro.emparejar(self._sin_activacion(texto))
        via = "regla"
        # 4. Atajos aprendidos
        if encontrado is None and not a_la_ia:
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

        # 5. IA
        al_fragmento = None
        if hablar and self.hablar_fragmento is not None and self.situacion not in {"reunion", "no_molestar"}:
            al_fragmento = self.hablar_fragmento
        respuesta = self.agente.responder(texto, self._herramienta_ia, al_fragmento)
        semantica = self.servicios.get("memoria_semantica")
        if semantica is not None and respuesta.ok and not respuesta.llamadas:
            semantica.indexar_async("conversacion", f"{texto} → {respuesta.texto}")
        if not respuesta.llamadas:
            self.memoria.registrar_orden(origen, texto, "chat_ia", {}, "ia", respuesta.ok)
        elif self.aj.get("ia.aprender_atajos", True):
            self._aprender_atajo(orden, respuesta.llamadas)
        if respuesta.ok and (respuesta.texto or "").rstrip().endswith("?"):
            self._pregunta_ia = (time.monotonic(), origen)
        res = Resultado(respuesta.texto, ok=respuesta.ok)
        if respuesta.hablado:
            res.datos.update(hablado=True, texto_hablado=respuesta.texto)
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
        if not res.ok or self.pendiente is not None or self.situacion != "normal":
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
