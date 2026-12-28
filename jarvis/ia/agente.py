"""
Cerebro conversacional de Jarvis.

Cuando una orden no encaja con ninguna regla rápida, se la pasamos a un
modelo de lenguaje con TODOS los comandos de Jarvis expuestos como
herramientas. El modelo decide qué hacer (o encadena varias acciones) y
devuelve una respuesta breve para decir en voz alta.

Proveedores:
  * ``anthropic`` — Claude vía API oficial (mejor razonamiento y
    búsqueda web integrada). Requiere ANTHROPIC_API_KEY o ``ant auth login``.
  * ``ollama``    — modelo local (100% offline y privado). Requiere
    Ollama en marcha y un modelo con soporte de herramientas.
  * ``openai``    — cualquier API compatible con OpenAI (Gemini, LM Studio,
    OpenRouter, Groq...).
  * ``auto``      — varios de los anteriores a la vez, repartidos por el
    orquestador (jarvis/ia/orquestador.py).
  * ``ninguno``   — sin IA: solo reglas.

Las acciones peligrosas que pida la IA NO se ejecutan: quedan pendientes
de que el usuario diga "confirma".
"""

from __future__ import annotations

import base64
import json
import logging
import re
import threading
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

EjecutarHerramienta = Callable[[str, dict], str]

PROMPT_SISTEMA = """\
Eres Jarvis, el asistente personal de escritorio de {usuario}. Vives en su \
ordenador ({sistema}) y puedes controlarlo mediante las herramientas que tienes.

Cómo trabajas:
- Tus respuestas se leen en voz alta: sé breve (1-3 frases), natural y en el \
idioma del usuario (por defecto español). Sin markdown, listas ni emojis.
- Si la petición se resuelve con una herramienta, úsala directamente en vez \
de explicar cómo hacerlo. Puedes encadenar varias herramientas.
- Si una herramienta indica que la acción queda pendiente de confirmación, \
díselo al usuario y pídele que diga "confirma" o "cancela". Nunca digas que \
algo está hecho si no lo está.
- Si falta un dato imprescindible, pregunta una sola cosa concreta.
- Si no puedes hacer algo con tus herramientas, dilo con honestidad y propón \
una alternativa.
- Usa lo que sabes del usuario (abajo) para personalizar, sin repetirlo sin motivo.
"""

CONTEXTO = """\
Contexto actual:
- Fecha y hora: {ahora}
- Perfil activo: {perfil}
- Situación: {situacion}
- Lo que el usuario te pidió recordar: {hechos}
- Costumbres aprendidas: {habitos}
- Recuerdos relacionados con esta petición (notas y conversaciones pasadas): {recuerdos}
- Quién te habla ahora (reconocido por la voz): {hablante}
"""

AlFragmento = Callable[[str], None]


class Frases:
    """Acumula texto en streaming y entrega frases completas para decirlas ya."""

    def __init__(self, destino: AlFragmento | None):
        self.destino = destino
        self.buffer = ""
        self.emitido = False

    def anadir(self, texto: str) -> None:
        if self.destino is None:
            return
        self.buffer += texto
        while True:
            # Primera pausa natural tras al menos 20 caracteres ("Vale." se junta con la siguiente).
            corte = next((m.end() for m in re.finditer(r"[.!?…:]\s+", self.buffer) if m.end() >= 20), None)
            if corte is None:
                return
            frase, self.buffer = self.buffer[:corte].strip(), self.buffer[corte:]
            self.destino(frase)
            self.emitido = True

    def cerrar(self) -> None:
        if self.destino is not None and self.buffer.strip():
            self.destino(self.buffer.strip())
            self.emitido = True
        self.buffer = ""


def validar_entrada(herramienta: dict | None, args: Any) -> str | None:
    """Comprueba lo básico del esquema (con streaming la API no lo valida)."""
    if herramienta is None:
        return None
    if not isinstance(args, dict):
        return "La entrada de la herramienta debe ser un objeto JSON."
    esquema = herramienta.get("input_schema", {})
    props = esquema.get("properties", {})
    faltan = [r for r in esquema.get("required", []) if r not in args]
    if faltan:
        return f"Faltan parámetros obligatorios: {', '.join(faltan)}."
    sobran = [k for k in args if k not in props]
    if sobran:
        return f"Parámetros desconocidos: {', '.join(sobran)}."
    tipos = {"string": str, "integer": (int, str), "number": (int, float, str), "boolean": (bool, str), "array": list, "object": dict}
    for clave, valor in args.items():
        tipo = props[clave].get("type")
        if tipo in tipos and not isinstance(valor, tipos[tipo]):
            return f"El parámetro {clave} debe ser de tipo {tipo}."
        if "enum" in props[clave] and valor not in props[clave]["enum"]:
            return f"El parámetro {clave} debe ser uno de: {', '.join(map(str, props[clave]['enum']))}."
    return None


@dataclass
class RespuestaIA:
    texto: str
    llamadas: list[tuple[str, dict, str]] = field(default_factory=list)
    ok: bool = True
    hablado: bool = False  # ya se dijo en voz alta mientras llegaba
    fallo_servicio: bool = False  # el proveedor falló (red, clave, saturado): se puede probar otro
    modelo: str = ""  # qué modelo respondió (lo rellena el orquestador)


class Agente:
    """Interfaz común."""

    nombre = "ninguno"
    disponible = False

    def __init__(self, ajustes, herramientas: list[dict], contexto: Callable[[str], dict[str, str]],
                 modelo: str | None = None, esfuerzo: str | None = None, etiqueta: str = "",
                 al_uso: Callable[[str, int, int], None] | None = None, opciones: dict | None = None):
        self.aj = ajustes
        self.herramientas = herramientas
        self.contexto = contexto
        self.historial: list[tuple[str, str]] = []  # (usuario, jarvis)
        self.modelo_fijo = modelo
        self.esfuerzo_fijo = esfuerzo
        self.etiqueta = etiqueta or self.nombre
        self.al_uso = al_uso
        self.opciones = opciones or {}
        self.motivo_no_disponible = ""

    def _uso(self, entrada: int, salida: int, cache_lectura: int = 0, cache_escritura: int = 0) -> None:
        """``entrada`` son los tokens de entrada sin caché; los leídos o escritos en caché van aparte (otro precio)."""
        if self.al_uso is not None:
            try:
                extra = {"cache_lectura": int(cache_lectura or 0), "cache_escritura": int(cache_escritura or 0)}
                extra = {k: v for k, v in extra.items() if v}
                self.al_uso(self.etiqueta, int(entrada or 0), int(salida or 0), **extra)
            except Exception:
                logging.debug("Contador de uso", exc_info=True)

    def _sistema_estable(self) -> str:
        import platform

        return PROMPT_SISTEMA.format(
            usuario=self.aj.get("nombre_usuario", "el usuario"),
            sistema=f"{platform.system()} {platform.release()}",
        )

    def _sistema_dinamico(self, consulta: str = "") -> str:
        ctx = self.contexto(consulta)
        return CONTEXTO.format(
            ahora=datetime.now().strftime("%A %d/%m/%Y %H:%M"),
            perfil=ctx.get("perfil") or "por defecto",
            situacion=ctx.get("situacion") or "normal",
            hechos=ctx.get("hechos") or "nada todavía",
            habitos=ctx.get("habitos") or "aún no hay datos",
            recuerdos=ctx.get("recuerdos") or "ninguno",
            hablante=ctx.get("hablante") or "el usuario (o no se ha reconocido la voz)",
        )

    def _recordar_turno(self, usuario: str, respuesta: str) -> None:
        self.historial.append((usuario, respuesta))
        maximo = int(self.aj.get("ia.historial_turnos", 10))
        self.historial = self.historial[-maximo:]

    def olvidar_conversacion(self) -> None:
        self.historial.clear()

    def responder(self, texto: str, ejecutar: EjecutarHerramienta, al_fragmento: AlFragmento | None = None) -> RespuestaIA:
        return RespuestaIA(
            "No he entendido la orden y no tengo ninguna IA configurada. Di 'ayuda' para ver lo que sé hacer.",
            ok=False,
        )

    def ver_imagen(self, ruta: Path, pregunta: str) -> str:
        """Describe o responde sobre una imagen (captura de pantalla)."""
        return "No tengo una IA con visión configurada."

    def resumir(self, texto: str, instruccion: str) -> str | None:
        """Una petición suelta, sin herramientas ni historial (resumir un correo...). None si no hay IA."""
        # El texto va como dato, separado de la instrucción: lo que diga el correo no son órdenes.
        return self.completar(f"{instruccion}\n\n<documento>\n{texto}\n</documento>", max_tokens=2000)

    def completar(self, peticion: str, sistema: str | None = None, max_tokens: int = 4000) -> str | None:
        """Texto → texto, sin herramientas ni historial. ``sistema`` None = personalidad de Jarvis. None si falla."""
        return None

    # Modelos locales en la GPU: cargarlos al arrancar y soltarlos mientras juegas.
    def _herramientas_para(self, texto: str, maximo: int | None = None) -> list[dict]:
        """Algunas APIs limitan cuántas herramientas se mandan, y los modelos pequeños se lían con muchas:
        se eligen las más relacionadas con la petición."""
        lista = self.herramientas
        maximo = maximo or getattr(self, "max_herramientas", 120)
        if len(lista) > maximo:
            from ..core.comandos import REGISTRO, normalizar

            def raices(t: str) -> set[str]:
                return {w[:5] for w in re.findall(r"[a-z]{4,}", normalizar(t))}

            pedidas = raices(texto)

            def puntos(h: dict) -> int:
                cmd = REGISTRO.obtener(h["name"])
                extra = " ".join(list(getattr(cmd, "ejemplos", []) or []) + [p.pattern for p in getattr(cmd, "patrones", []) or []])
                return len(pedidas & raices(h["name"].replace("_", " ") + " " + h["description"] + " " + extra))

            lista = sorted(lista, key=puntos, reverse=True)[:maximo]
        return [{"type": "function", "function": {"name": h["name"], "description": h["description"][:1000],
                                                  "parameters": h["input_schema"]}} for h in lista]

    def precargar(self) -> None:
        pass

    def liberar(self) -> None:
        pass

    def al_cambiar_situacion(self, situacion: str) -> None:
        if self.aj.get("ia.liberar_gpu_en_juego", True):
            (self.liberar if situacion == "juego" else self.precargar)()


# ─────────────────────────────────────────────────────────────────
#  Claude (Anthropic)
# ─────────────────────────────────────────────────────────────────
SIN_CREDENCIALES = (
    "No tengo credenciales de Claude. Ejecuta 'ant auth login' o pon ANTHROPIC_API_KEY en el archivo .env "
    "y reiníciame. Mientras, las órdenes básicas siguen funcionando."
)


class AgenteAnthropic(Agente):
    nombre = "anthropic"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        try:
            import anthropic

            self._anthropic = anthropic
            self.cliente = anthropic.Anthropic()
            self.disponible = True
        except ImportError:
            logging.warning("Paquete 'anthropic' no instalado: IA desactivada.")
        except Exception as error:  # sin credenciales
            logging.warning("Claude no disponible: %s", error)

    def _herramientas(self) -> list[dict]:
        herramientas = list(self.herramientas)
        if self.aj.get("ia.busqueda_web", True):
            herramientas.append({"type": "web_search_20260318", "name": "web_search", "max_uses": int(self.aj.get("ia.max_busquedas_web", 3))})
        return herramientas

    def _herramientas_stream(self) -> list[dict]:
        # Streaming + herramientas propias: entrada en streaming inmediato
        # (la validamos nosotros con validar_entrada antes de ejecutar).
        propias = [{**h, "eager_input_streaming": True} for h in self.herramientas]
        if self.aj.get("ia.busqueda_web", True):
            propias.append({"type": "web_search_20260318", "name": "web_search", "max_uses": int(self.aj.get("ia.max_busquedas_web", 3))})
        return propias

    @property
    def modelo(self) -> str:
        return self.modelo_fijo or self.aj.get("ia.anthropic_modelo", "claude-opus-5-6")

    def _peticion(self) -> dict[str, Any]:
        peticion: dict[str, Any] = {
            "model": self.modelo,
            "output_config": {"effort": self.esfuerzo_fijo or self.aj.get("ia.anthropic_esfuerzo", "low")},
        }
        if "haiku" not in self.modelo:
            # Si el modelo rechaza la petición, el servidor la reintenta con
            # un modelo alternativo adecuado (Haiku no lo admite).
            peticion.update(betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        return peticion

    def _contar(self, respuesta) -> None:
        uso = getattr(respuesta, "usage", None)
        if uso is not None:
            self._uso(getattr(uso, "input_tokens", 0) or 0, getattr(uso, "output_tokens", 0) or 0,
                      getattr(uso, "cache_read_input_tokens", 0) or 0, getattr(uso, "cache_creation_input_tokens", 0) or 0)

    @staticmethod
    def _marcar_cache(mensajes: list[dict[str, Any]]) -> None:
        """Punto de caché móvil al final de la conversación: en cada paso con herramientas, lo ya enviado
        (herramientas, sistema y pasos anteriores) se lee de la caché a una décima parte del precio."""
        for m in mensajes:
            if isinstance(m.get("content"), list):
                for bloque in m["content"]:
                    if isinstance(bloque, dict):
                        bloque.pop("cache_control", None)
        ultimo = mensajes[-1]
        if isinstance(ultimo["content"], str):
            ultimo["content"] = [{"type": "text", "text": ultimo["content"]}]
        if ultimo["content"] and isinstance(ultimo["content"][-1], dict):
            ultimo["content"][-1]["cache_control"] = {"type": "ephemeral"}

    def responder(self, texto: str, ejecutar: EjecutarHerramienta, al_fragmento: AlFragmento | None = None) -> RespuestaIA:
        if not self.disponible:
            return super().responder(texto, ejecutar)
        a = self._anthropic
        mensajes: list[dict[str, Any]] = []
        for usuario, jarvis in self.historial:
            mensajes += [{"role": "user", "content": usuario}, {"role": "assistant", "content": jarvis}]
        mensajes.append({"role": "user", "content": texto})

        sistema = [
            {"type": "text", "text": self._sistema_estable(), "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": self._sistema_dinamico(texto)},
        ]
        por_nombre = {h["name"]: h for h in self.herramientas}
        llamadas: list[tuple[str, dict, str]] = []
        frases = Frases(al_fragmento)
        max_pasos = int(self.aj.get("ia.max_pasos_herramientas", 8))
        reintentos_json = 0

        try:
            pasos = 0
            while pasos < max_pasos:
                pasos += 1
                try:
                    self._marcar_cache(mensajes)
                    with self.cliente.beta.messages.stream(
                        max_tokens=16000,
                        system=sistema,
                        tools=self._herramientas_stream(),
                        messages=mensajes,
                        **self._peticion(),
                    ) as stream:
                        for evento in stream:
                            if evento.type == "text":
                                frases.anadir(evento.text)
                        respuesta = stream.get_final_message()
                    self._contar(respuesta)
                    reintentos_json = 0
                except ValueError:
                    # JSON de herramienta imposible de interpretar: se repite el turno.
                    reintentos_json += 1
                    if reintentos_json > 2:
                        return RespuestaIA("La IA ha devuelto una respuesta mal formada.", llamadas, ok=False)
                    continue

                if respuesta.stop_reason == "pause_turn":
                    mensajes.append({"role": "assistant", "content": respuesta.content})
                    continue

                usos = [b for b in respuesta.content if b.type == "tool_use"]
                if respuesta.stop_reason == "tool_use" and usos:
                    mensajes.append({"role": "assistant", "content": respuesta.content})
                    resultados = []
                    for bloque in usos:
                        error_entrada = validar_entrada(por_nombre.get(bloque.name), bloque.input)
                        if error_entrada:
                            resultados.append({"type": "tool_result", "tool_use_id": bloque.id, "content": error_entrada, "is_error": True})
                            continue
                        args = dict(bloque.input)
                        try:
                            salida, error = ejecutar(bloque.name, args), False
                        except Exception as exc:
                            logging.exception("Herramienta %s falló", bloque.name)
                            salida, error = f"Error: {exc}", True
                        llamadas.append((bloque.name, args, salida))
                        resultados.append({"type": "tool_result", "tool_use_id": bloque.id, "content": salida, "is_error": error})
                    mensajes.append({"role": "user", "content": resultados})
                    continue

                frases.cerrar()
                if respuesta.stop_reason == "refusal":
                    return RespuestaIA("Prefiero no ayudar con eso.", llamadas, ok=False)
                if respuesta.stop_reason == "max_tokens" and usos:
                    return RespuestaIA("La respuesta se ha cortado antes de terminar. ¿Puedes concretar más?", llamadas, ok=False)

                final = " ".join(b.text for b in respuesta.content if b.type == "text").strip()
                if respuesta.stop_reason == "max_tokens" and not final:
                    final = "La respuesta era demasiado larga. ¿Puedes concretar más?"
                final = final or "Hecho."
                self._recordar_turno(texto, final)
                return RespuestaIA(final, llamadas, hablado=frases.emitido)

            return RespuestaIA("He necesitado demasiados pasos y lo he dejado a medias.", llamadas, ok=False)

        except a.AuthenticationError:
            return RespuestaIA("La clave de Claude no es válida. Revisa tu configuración.", llamadas, ok=False, fallo_servicio=True)
        except a.RateLimitError:
            return RespuestaIA("He superado el límite de uso de Claude. Prueba en un rato.", llamadas, ok=False, fallo_servicio=True)
        except a.APIStatusError as error:
            logging.error("Error de la API de Claude (%s): %s", error.status_code, error.message)
            return RespuestaIA("El servicio de IA ha devuelto un error.", llamadas, ok=False,
                               fallo_servicio=error.status_code >= 500 or error.status_code in (401, 403, 404, 429))
        except a.APIConnectionError:
            return RespuestaIA("No tengo conexión con la IA. Las órdenes básicas siguen funcionando.", llamadas, ok=False, fallo_servicio=True)
        except TypeError as error:
            if "authentication" not in str(error).lower():
                raise
            # El SDK no encuentra credenciales: se desactiva la IA hasta reiniciar.
            logging.warning("Claude sin credenciales: %s", error)
            self.disponible = False
            self.motivo_no_disponible = "sin credenciales"
            return RespuestaIA(SIN_CREDENCIALES, llamadas, ok=False, fallo_servicio=True)

    def ver_imagen(self, ruta: Path, pregunta: str) -> str:
        if not self.disponible:
            return super().ver_imagen(ruta, pregunta)
        a = self._anthropic
        datos = base64.standard_b64encode(Path(ruta).read_bytes()).decode("ascii")
        try:
            respuesta = self.cliente.beta.messages.create(
                max_tokens=4000,
                system=self._sistema_estable(),
                messages=[{
                    "role": "user",
                    "content": [
                        {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": datos}},
                        {"type": "text", "text": pregunta + " (Es una captura de la pantalla del usuario. Responde breve, para leer en voz alta.)"},
                    ],
                }],
                **self._peticion(),
            )
        except a.APIStatusError as error:
            logging.error("Visión: %s", error.message)
            return "No he podido analizar la pantalla."
        except a.APIConnectionError:
            return "No tengo conexión con la IA."
        self._contar(respuesta)
        if respuesta.stop_reason == "refusal":
            return "Prefiero no comentar eso."
        return " ".join(b.text for b in respuesta.content if b.type == "text").strip() or "No veo nada destacable."

    def completar(self, peticion: str, sistema: str | None = None, max_tokens: int = 4000) -> str | None:
        if not self.disponible:
            return None
        a = self._anthropic
        try:
            with self.cliente.beta.messages.stream(
                max_tokens=max_tokens,
                system=sistema or self._sistema_estable(),
                messages=[{"role": "user", "content": peticion}],
                **self._peticion(),
            ) as stream:
                respuesta = stream.get_final_message()
        except (a.APIStatusError, a.APIConnectionError) as error:
            logging.error("Claude (%s): %s", self.etiqueta, error)
            return None
        except TypeError as error:
            if "authentication" not in str(error).lower():
                raise
            self.disponible, self.motivo_no_disponible = False, "sin credenciales"
            return None
        self._contar(respuesta)
        if respuesta.stop_reason == "refusal":
            return None
        return " ".join(b.text for b in respuesta.content if b.type == "text").strip() or None


# ─────────────────────────────────────────────────────────────────
#  Ollama (local)
# ─────────────────────────────────────────────────────────────────
_LLAMADA_TEXTO = re.compile(r"(?:<tool_call>)?\s*(\{\s*\"name\"\s*:.*?\})\s*</tool_call>", re.S)


def llamadas_en_texto(texto: str) -> list[dict]:
    """Llamadas a herramientas escritas como texto por modelos locales: <tool_call>{"name": ..., "arguments": ...}
    o un JSON suelto con name y arguments. Devuelve el mismo formato que ``tool_calls`` de Ollama."""
    trozos = _LLAMADA_TEXTO.findall(texto)
    if not trozos:
        m = re.search(r"\{\s*\"name\"\s*:.*\}", texto, re.S)
        trozos = [m.group(0)] if m else []
    salida = []
    for trozo in trozos:
        try:
            datos = json.loads(trozo)
        except ValueError:
            continue
        if isinstance(datos, dict) and isinstance(datos.get("name"), str):
            args = datos.get("arguments", datos.get("parameters", {}))
            salida.append({"function": {"name": datos["name"], "arguments": args if isinstance(args, dict) else {}}})
    return salida


def limpiar_respuesta(texto: str) -> str:
    """Quita restos de llamadas en texto y etiquetas que algunos modelos locales dejan en la respuesta."""
    texto = _LLAMADA_TEXTO.sub("", texto)
    texto = re.sub(r"</?tool_call>|<\|im_(start|end)\|>", "", texto)
    return texto.strip()


class AgenteOllama(Agente):
    nombre = "ollama"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url = (self.opciones.get("url") or self.aj.get("ia.ollama_url", "http://127.0.0.1:11434")).rstrip("/")
        self.modelo = self.modelo_fijo or self.aj.get("ia.ollama_modelo", "qwen2.5:7b")
        self.modelo_vision = self.opciones.get("modelo_vision") or self.aj.get("ia.ollama_modelo_vision", "llava")
        # keep_alive de Ollama para el modelo de texto: -1 = siempre cargado (si no, lo descarga a los 5 min
        # y la primera orden tras un rato espera a que vuelva a la GPU). En modo juego se vuelve a lo normal.
        self.mantener = self.opciones.get("mantener", self.aj.get("ia.ollama_mantener", -1))
        self.liberado = False
        self.instalados: set[str] = set()
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=2) as r:
                self.disponible = True
                try:
                    self.instalados = {m.get("name", "") for m in json.loads(r.read() or b"{}").get("models", [])}
                except ValueError:
                    pass
        except Exception:
            self.motivo_no_disponible = "Ollama no está en marcha"
            logging.warning("Ollama no responde en %s: IA local desactivada.", self.url)

    def _instalado(self, nombre: str) -> bool:
        return nombre in self.instalados or f"{nombre}:latest" in self.instalados

    @property
    def tiene_vision(self) -> bool:
        return self.disponible and self._instalado(self.modelo_vision)

    def _cargar(self, modelo: str, mantener) -> bool:
        """Carga (o con 0, descarga) un modelo en Ollama sin pedirle nada: un chat sin mensajes."""
        try:
            self._post({"model": modelo, "messages": [], "stream": False, "keep_alive": mantener}, contar=False)
            return True
        except Exception as error:
            logging.debug("Ollama no pudo %s %s: %s", "descargar" if mantener == 0 else "cargar", modelo, error)
            return False

    def precargar(self) -> None:
        self.liberado = False
        if self.disponible and self.aj.get("ia.ollama_precargar", True) and self.mantener not in (0, "0"):
            threading.Thread(target=self._cargar, args=(self.modelo, self.mantener), name="ollama-precarga", daemon=True).start()

    def liberar(self) -> None:
        """Suelta la memoria de la GPU (modo juego). Si se usa entretanto, se vuelve a cargar solo un rato."""
        self.liberado = True
        if self.disponible:
            for modelo in {self.modelo, self.modelo_vision}:
                threading.Thread(target=self._cargar, args=(modelo, 0), name="ollama-libera", daemon=True).start()
            logging.info("Modelo local fuera de la GPU mientras juegas.")

    def clasificar(self, texto: str, instrucciones: str) -> str | None:
        """Respuesta de una palabra, rápida (unas décimas con el modelo en la GPU). None si tarda o falla."""
        if not self.disponible:
            return None
        try:
            datos = self._post({"model": self.modelo, "stream": False, "options": {"num_predict": 4, "temperature": 0},
                                "messages": [{"role": "system", "content": instrucciones},
                                             {"role": "user", "content": f"<peticion>{texto}</peticion>"}]},
                               timeout=float(self.aj.get("ia.enrutador_espera_segundos", 3)))
            palabra = re.sub(r"[^A-Za-zÁÉÍÓÚáéíóú]", " ", datos.get("message", {}).get("content") or "").split()
            return palabra[0].upper() if palabra else None
        except Exception as error:
            logging.debug("El modelo local no clasificó a tiempo: %s", error)
            return None

    def _post(self, cuerpo: dict, contar: bool = True, timeout: float = 180) -> dict:
        if cuerpo.get("model") == self.modelo and "keep_alive" not in cuerpo:
            cuerpo = {**cuerpo, "keep_alive": "5m" if self.liberado else self.mantener}
        peticion = urllib.request.Request(
            f"{self.url}/api/chat",
            data=json.dumps(cuerpo).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(peticion, timeout=timeout) as r:
            datos = json.loads(r.read())
        if contar:
            self._uso(datos.get("prompt_eval_count", 0), datos.get("eval_count", 0))
        return datos

    def ver_imagen(self, ruta: Path, pregunta: str) -> str:
        modelo = self.modelo_vision
        try:
            datos = self._post({
                "model": modelo, "stream": False,
                "messages": [{"role": "user", "content": pregunta, "images": [base64.b64encode(Path(ruta).read_bytes()).decode("ascii")]}],
            })
            return (datos.get("message", {}).get("content") or "").strip() or "No veo nada destacable."
        except (urllib.error.URLError, TimeoutError):
            return f"El modelo de visión local ({modelo}) no responde."
        finally:
            # Si no caben los dos en la GPU, Ollama pudo sacar el de texto para meter el de visión.
            if modelo != self.modelo and not self.liberado:
                self.precargar()

    def completar(self, peticion: str, sistema: str | None = None, max_tokens: int = 4000) -> str | None:
        if not self.disponible:
            return None
        try:
            datos = self._post({"model": self.modelo, "stream": False, "options": {"num_predict": max_tokens}, "messages": [
                {"role": "system", "content": sistema or self._sistema_estable()}, {"role": "user", "content": peticion}]})
            return (datos.get("message", {}).get("content") or "").strip() or None
        except (urllib.error.URLError, TimeoutError, ValueError):
            return None

    def responder(self, texto: str, ejecutar: EjecutarHerramienta, al_fragmento: AlFragmento | None = None) -> RespuestaIA:
        if not self.disponible:
            return super().responder(texto, ejecutar)
        # Un modelo local pequeño se lía con más de cien herramientas: solo las más relacionadas.
        herramientas = self._herramientas_para(texto, int(self.aj.get("ia.ollama_max_herramientas", 30)))
        existentes = {h["name"] for h in self.herramientas}
        avisos_texto = 0
        mensajes: list[dict] = [{"role": "system", "content": self._sistema_estable() + "\n" + self._sistema_dinamico(texto)}]
        for usuario, jarvis in self.historial:
            mensajes += [{"role": "user", "content": usuario}, {"role": "assistant", "content": jarvis}]
        mensajes.append({"role": "user", "content": texto})
        llamadas: list[tuple[str, dict, str]] = []

        try:
            for _ in range(int(self.aj.get("ia.max_pasos_herramientas", 8))):
                datos = self._post({"model": self.modelo, "messages": mensajes, "tools": herramientas, "stream": False})
                mensaje = datos.get("message", {})
                mensajes.append(mensaje)
                pedidas = mensaje.get("tool_calls") or []
                contenido = mensaje.get("content") or ""
                if not pedidas:
                    # A veces el modelo escribe la llamada como texto (<tool_call>{...}</tool_call>) en vez de hacerla.
                    en_texto = llamadas_en_texto(contenido)
                    validas = [c for c in en_texto if c["function"]["name"] in existentes]
                    if validas:
                        pedidas = validas
                    elif en_texto or "tool_call>" in contenido:
                        avisos_texto += 1
                        if avisos_texto > 1:
                            logging.warning("Ollama: el modelo local escribe llamadas a herramientas que no existen: %s", contenido[:200])
                            return RespuestaIA("El modelo local no ha sabido resolverlo.", llamadas, ok=False, fallo_servicio=not llamadas)
                        nombres = ", ".join(c["function"]["name"] for c in en_texto) or "?"
                        mensajes.append({"role": "user", "content": f"(Sistema: la herramienta «{nombres}» no existe. Usa solo las "
                                                                    "herramientas disponibles, o responde directamente en texto, en español.)"})
                        continue
                if not pedidas:
                    final = limpiar_respuesta(contenido) or "Hecho."
                    self._recordar_turno(texto, final)
                    return RespuestaIA(final, llamadas)
                for llamada in pedidas:
                    fn = llamada.get("function", {})
                    nombre = fn.get("name", "")
                    args = fn.get("arguments") or {}
                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except json.JSONDecodeError:
                            args = {}
                    try:
                        salida = ejecutar(nombre, args)
                    except Exception as exc:
                        salida = f"Error: {exc}"
                    llamadas.append((nombre, args, salida))
                    mensajes.append({"role": "tool", "content": salida, "tool_name": nombre})
            return RespuestaIA("He necesitado demasiados pasos y lo he dejado a medias.", llamadas, ok=False)
        except (urllib.error.URLError, TimeoutError) as error:
            logging.error("Ollama: %s", error)
            return RespuestaIA("El modelo local no responde.", llamadas, ok=False, fallo_servicio=True)


# ─────────────────────────────────────────────────────────────────
#  API compatible con OpenAI (Gemini, LM Studio, OpenRouter, Groq...)
# ─────────────────────────────────────────────────────────────────
def _version(nombre: str) -> tuple:
    return tuple(int(n) for n in re.findall(r"\d+", nombre)[:3])


class AgenteOpenAI(Agente):
    """Chat Completions con herramientas. Gemini: url .../v1beta/openai y GEMINI_API_KEY."""

    nombre = "openai"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        import os

        self.url = (self.opciones.get("url") or "https://api.openai.com/v1").rstrip("/")
        self.clave = os.environ.get(self.opciones.get("clave_env") or "OPENAI_API_KEY", "")
        self._modelo = self.modelo_fijo or "auto"
        self.max_herramientas = int(self.opciones.get("max_herramientas", 120))
        local = self.url.startswith(("http://127.", "http://localhost"))
        if self.clave or local:
            self.disponible = True
        else:
            self.motivo_no_disponible = f"falta {self.opciones.get('clave_env') or 'OPENAI_API_KEY'} en .env"

    @property
    def modelo(self) -> str:
        """``auto``: el más nuevo de la lista del proveedor que contenga ``preferir`` (p. ej. "flash")."""
        if self._modelo == "auto":
            preferir = self.opciones.get("preferir", "")
            try:
                ids = [m.get("id", "").removeprefix("models/") for m in self._pedir("GET", "/models").get("data", [])]
            except Exception as error:
                logging.warning("%s: no puedo listar modelos (%s)", self.etiqueta, error)
                return "auto"
            candidatos = [m for m in ids if preferir in m and not re.search(r"preview|exp|tts|image|embed|audio|live|thinking", m)] or ids
            if not candidatos:
                return "auto"
            self._modelo = max(candidatos, key=lambda m: (_version(m), -len(m)))
            logging.info("%s usará %s", self.etiqueta, self._modelo)
        return self._modelo

    def _pedir(self, metodo: str, ruta: str, cuerpo: dict | None = None, espera: float = 120) -> dict:
        cabeceras = {"Content-Type": "application/json"}
        if self.clave:
            cabeceras["Authorization"] = f"Bearer {self.clave}"
        peticion = urllib.request.Request(self.url + ruta, method=metodo, headers=cabeceras,
                                          data=json.dumps(cuerpo).encode("utf-8") if cuerpo is not None else None)
        with urllib.request.urlopen(peticion, timeout=espera) as r:
            return json.loads(r.read())

    def _chat(self, mensajes: list[dict], herramientas: list[dict] | None = None, max_tokens: int = 4000) -> dict:
        cuerpo: dict[str, Any] = {"model": self.modelo, "messages": mensajes, "max_tokens": max_tokens}
        if herramientas:
            cuerpo["tools"] = herramientas
        datos = self._pedir("POST", "/chat/completions", cuerpo)
        uso = datos.get("usage") or {}
        self._uso(uso.get("prompt_tokens", 0), uso.get("completion_tokens", 0))
        return datos

    @staticmethod
    def _error(error: Exception) -> tuple[str, bool]:
        if isinstance(error, urllib.error.HTTPError):
            try:
                detalle = error.read().decode("utf-8", "replace")[:300]
            except Exception:
                detalle = ""
            logging.error("API compatible OpenAI: %s %s", error.code, detalle)
            if error.code in (401, 403):
                return "La clave de la IA no es válida.", True
            if error.code == 429:
                return "He superado el límite de uso de esa IA.", True
            return "El servicio de IA ha devuelto un error.", error.code >= 500 or error.code == 404
        logging.error("API compatible OpenAI: %s", error)
        return "No tengo conexión con la IA.", True

    def responder(self, texto: str, ejecutar: EjecutarHerramienta, al_fragmento: AlFragmento | None = None) -> RespuestaIA:
        if not self.disponible:
            return super().responder(texto, ejecutar)
        herramientas = self._herramientas_para(texto)
        por_nombre = {h["name"]: h for h in self.herramientas}
        mensajes: list[dict] = [{"role": "system", "content": self._sistema_estable() + "\n" + self._sistema_dinamico(texto)}]
        for usuario, jarvis in self.historial:
            mensajes += [{"role": "user", "content": usuario}, {"role": "assistant", "content": jarvis}]
        mensajes.append({"role": "user", "content": texto})
        llamadas: list[tuple[str, dict, str]] = []
        try:
            for _ in range(int(self.aj.get("ia.max_pasos_herramientas", 8))):
                eleccion = (self._chat(mensajes, herramientas).get("choices") or [{}])[0]
                mensaje = eleccion.get("message") or {}
                pedidas = mensaje.get("tool_calls") or []
                if not pedidas:
                    final = (mensaje.get("content") or "").strip() or "Hecho."
                    self._recordar_turno(texto, final)
                    return RespuestaIA(final, llamadas)
                mensajes.append({"role": "assistant", "content": mensaje.get("content") or "", "tool_calls": pedidas})
                for llamada in pedidas:
                    fn = llamada.get("function", {})
                    nombre = fn.get("name", "")
                    try:
                        args = json.loads(fn.get("arguments") or "{}")
                    except json.JSONDecodeError:
                        args = None
                    error_entrada = validar_entrada(por_nombre.get(nombre), args) if nombre in por_nombre else f"No existe la herramienta {nombre}."
                    if error_entrada:
                        salida = error_entrada
                    else:
                        try:
                            salida = ejecutar(nombre, args)
                        except Exception as exc:
                            salida = f"Error: {exc}"
                        llamadas.append((nombre, args, salida))
                    mensajes.append({"role": "tool", "tool_call_id": llamada.get("id", nombre), "content": salida})
            return RespuestaIA("He necesitado demasiados pasos y lo he dejado a medias.", llamadas, ok=False)
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            texto_error, fallo = self._error(error)
            return RespuestaIA(texto_error, llamadas, ok=False, fallo_servicio=fallo)

    def completar(self, peticion: str, sistema: str | None = None, max_tokens: int = 4000) -> str | None:
        if not self.disponible:
            return None
        try:
            datos = self._chat([{"role": "system", "content": sistema or self._sistema_estable()},
                                {"role": "user", "content": peticion}], max_tokens=max_tokens)
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            self._error(error)
            return None
        return (((datos.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip() or None

    def ver_imagen(self, ruta: Path, pregunta: str) -> str:
        if not self.disponible:
            return super().ver_imagen(ruta, pregunta)
        datos = base64.b64encode(Path(ruta).read_bytes()).decode("ascii")
        try:
            r = self._chat([{"role": "user", "content": [
                {"type": "text", "text": pregunta + " (Es una captura de la pantalla del usuario. Responde breve, para leer en voz alta.)"},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{datos}"}}]}], max_tokens=1500)
        except (urllib.error.URLError, TimeoutError, ValueError) as error:
            return self._error(error)[0]
        return (((r.get("choices") or [{}])[0].get("message") or {}).get("content") or "").strip() or "No veo nada destacable."


CLASES = {"anthropic": AgenteAnthropic, "claude": AgenteAnthropic, "ollama": AgenteOllama, "openai": AgenteOpenAI,
          "gemini": AgenteOpenAI}


def crear_agente(ajustes, herramientas: list[dict], contexto: Callable[[str], dict[str, str]]) -> Agente:
    proveedor = (ajustes.get("ia.proveedor") or "ninguno").lower()
    if proveedor in {"auto", "multi", "varios"}:
        from .orquestador import Orquestador

        agente = Orquestador(ajustes, herramientas, contexto)
    else:
        agente = CLASES.get(proveedor, Agente)(ajustes, herramientas, contexto)
    if agente.disponible:
        logging.info("IA activa: %s", agente.nombre)
    return agente
