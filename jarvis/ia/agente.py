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
  * ``ninguno``   — sin IA: solo reglas.

Las acciones peligrosas que pida la IA NO se ejecutan: quedan pendientes
de que el usuario diga "confirma".
"""

from __future__ import annotations

import json
import logging
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime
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
- Lo que el usuario te pidió recordar: {hechos}
- Costumbres aprendidas: {habitos}
"""


@dataclass
class RespuestaIA:
    texto: str
    llamadas: list[tuple[str, dict, str]] = field(default_factory=list)
    ok: bool = True


class Agente:
    """Interfaz común."""

    nombre = "ninguno"
    disponible = False

    def __init__(self, ajustes, herramientas: list[dict], contexto: Callable[[], dict[str, str]]):
        self.aj = ajustes
        self.herramientas = herramientas
        self.contexto = contexto
        self.historial: list[tuple[str, str]] = []  # (usuario, jarvis)

    def _sistema_estable(self) -> str:
        import platform

        return PROMPT_SISTEMA.format(
            usuario=self.aj.get("nombre_usuario", "el usuario"),
            sistema=f"{platform.system()} {platform.release()}",
        )

    def _sistema_dinamico(self) -> str:
        ctx = self.contexto()
        return CONTEXTO.format(
            ahora=datetime.now().strftime("%A %d/%m/%Y %H:%M"),
            hechos=ctx.get("hechos") or "nada todavía",
            habitos=ctx.get("habitos") or "aún no hay datos",
        )

    def _recordar_turno(self, usuario: str, respuesta: str) -> None:
        self.historial.append((usuario, respuesta))
        maximo = int(self.aj.get("ia.historial_turnos", 10))
        self.historial = self.historial[-maximo:]

    def olvidar_conversacion(self) -> None:
        self.historial.clear()

    def responder(self, texto: str, ejecutar: EjecutarHerramienta) -> RespuestaIA:
        return RespuestaIA(
            "No he entendido la orden y no tengo ninguna IA configurada. Di 'ayuda' para ver lo que sé hacer.",
            ok=False,
        )


# ─────────────────────────────────────────────────────────────────
#  Claude (Anthropic)
# ─────────────────────────────────────────────────────────────────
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
            herramientas.append({"type": "web_search_20260318", "name": "web_search", "max_uses": 3})
        return herramientas

    def responder(self, texto: str, ejecutar: EjecutarHerramienta) -> RespuestaIA:
        if not self.disponible:
            return super().responder(texto, ejecutar)
        a = self._anthropic
        mensajes: list[dict[str, Any]] = []
        for usuario, jarvis in self.historial:
            mensajes += [{"role": "user", "content": usuario}, {"role": "assistant", "content": jarvis}]
        mensajes.append({"role": "user", "content": texto})

        sistema = [
            {"type": "text", "text": self._sistema_estable(), "cache_control": {"type": "ephemeral"}},
            {"type": "text", "text": self._sistema_dinamico()},
        ]
        llamadas: list[tuple[str, dict, str]] = []
        max_pasos = int(self.aj.get("ia.max_pasos_herramientas", 8))

        try:
            for _ in range(max_pasos):
                respuesta = self.cliente.beta.messages.create(
                    model=self.aj.get("ia.anthropic_modelo", "claude-opus-5-6"),
                    max_tokens=16000,
                    system=sistema,
                    tools=self._herramientas(),
                    messages=mensajes,
                    output_config={"effort": self.aj.get("ia.anthropic_esfuerzo", "low")},
                    # Si el modelo rechaza la petición, el servidor la reintenta
                    # con un modelo alternativo adecuado.
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                )

                if respuesta.stop_reason == "pause_turn":
                    mensajes.append({"role": "assistant", "content": respuesta.content})
                    continue

                if respuesta.stop_reason == "tool_use":
                    mensajes.append({"role": "assistant", "content": respuesta.content})
                    resultados = []
                    for bloque in respuesta.content:
                        if bloque.type != "tool_use":
                            continue
                        args = bloque.input if isinstance(bloque.input, dict) else {}
                        try:
                            salida = ejecutar(bloque.name, args)
                            error = False
                        except Exception as exc:
                            logging.exception("Herramienta %s falló", bloque.name)
                            salida, error = f"Error: {exc}", True
                        llamadas.append((bloque.name, args, salida))
                        resultados.append(
                            {"type": "tool_result", "tool_use_id": bloque.id, "content": salida, "is_error": error}
                        )
                    mensajes.append({"role": "user", "content": resultados})
                    continue

                if respuesta.stop_reason == "refusal":
                    return RespuestaIA("Prefiero no ayudar con eso.", llamadas, ok=False)

                final = " ".join(b.text for b in respuesta.content if b.type == "text").strip()
                if respuesta.stop_reason == "max_tokens" and not final:
                    final = "La respuesta era demasiado larga. ¿Puedes concretar más?"
                final = final or "Hecho."
                self._recordar_turno(texto, final)
                return RespuestaIA(final, llamadas)

            return RespuestaIA("He necesitado demasiados pasos y lo he dejado a medias.", llamadas, ok=False)

        except a.AuthenticationError:
            return RespuestaIA("La clave de Claude no es válida. Revisa tu configuración.", llamadas, ok=False)
        except a.RateLimitError:
            return RespuestaIA("He superado el límite de uso de Claude. Prueba en un rato.", llamadas, ok=False)
        except a.APIStatusError as error:
            logging.error("Error de la API de Claude (%s): %s", error.status_code, error.message)
            return RespuestaIA("El servicio de IA ha devuelto un error.", llamadas, ok=False)
        except a.APIConnectionError:
            return RespuestaIA("No tengo conexión con la IA. Las órdenes básicas siguen funcionando.", llamadas, ok=False)


# ─────────────────────────────────────────────────────────────────
#  Ollama (local)
# ─────────────────────────────────────────────────────────────────
class AgenteOllama(Agente):
    nombre = "ollama"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.url = self.aj.get("ia.ollama_url", "http://127.0.0.1:11434").rstrip("/")
        self.modelo = self.aj.get("ia.ollama_modelo", "qwen2.5:7b")
        try:
            with urllib.request.urlopen(f"{self.url}/api/tags", timeout=2):
                self.disponible = True
        except Exception:
            logging.warning("Ollama no responde en %s: IA desactivada.", self.url)

    def _post(self, cuerpo: dict) -> dict:
        peticion = urllib.request.Request(
            f"{self.url}/api/chat",
            data=json.dumps(cuerpo).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(peticion, timeout=180) as r:
            return json.loads(r.read())

    def responder(self, texto: str, ejecutar: EjecutarHerramienta) -> RespuestaIA:
        if not self.disponible:
            return super().responder(texto, ejecutar)
        herramientas = [
            {"type": "function", "function": {"name": h["name"], "description": h["description"], "parameters": h["input_schema"]}}
            for h in self.herramientas
        ]
        mensajes: list[dict] = [{"role": "system", "content": self._sistema_estable() + "\n" + self._sistema_dinamico()}]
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
                if not pedidas:
                    final = (mensaje.get("content") or "").strip() or "Hecho."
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
            return RespuestaIA("El modelo local no responde.", llamadas, ok=False)


def crear_agente(ajustes, herramientas: list[dict], contexto: Callable[[], dict[str, str]]) -> Agente:
    proveedor = (ajustes.get("ia.proveedor") or "ninguno").lower()
    clases = {"anthropic": AgenteAnthropic, "claude": AgenteAnthropic, "ollama": AgenteOllama}
    clase = clases.get(proveedor, Agente)
    agente = clase(ajustes, herramientas, contexto)
    if agente.disponible:
        logging.info("IA activa: %s", agente.nombre)
    return agente
