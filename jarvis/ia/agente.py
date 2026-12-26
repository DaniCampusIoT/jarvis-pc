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

import base64
import json
import logging
import re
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


class Agente:
    """Interfaz común."""

    nombre = "ninguno"
    disponible = False

    def __init__(self, ajustes, herramientas: list[dict], contexto: Callable[[str], dict[str, str]]):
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
        return None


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

    def _peticion(self) -> dict[str, Any]:
        return {
            "model": self.aj.get("ia.anthropic_modelo", "claude-opus-5-6"),
            "output_config": {"effort": self.aj.get("ia.anthropic_esfuerzo", "low")},
            # Si el modelo rechaza la petición, el servidor la reintenta con
            # un modelo alternativo adecuado.
            "betas": ["server-side-fallback-2026-07-01"],
            "fallbacks": "default",
        }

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
            return RespuestaIA("La clave de Claude no es válida. Revisa tu configuración.", llamadas, ok=False)
        except a.RateLimitError:
            return RespuestaIA("He superado el límite de uso de Claude. Prueba en un rato.", llamadas, ok=False)
        except a.APIStatusError as error:
            logging.error("Error de la API de Claude (%s): %s", error.status_code, error.message)
            return RespuestaIA("El servicio de IA ha devuelto un error.", llamadas, ok=False)
        except a.APIConnectionError:
            return RespuestaIA("No tengo conexión con la IA. Las órdenes básicas siguen funcionando.", llamadas, ok=False)
        except TypeError as error:
            if "authentication" not in str(error).lower():
                raise
            # El SDK no encuentra credenciales: se desactiva la IA hasta reiniciar.
            logging.warning("Claude sin credenciales: %s", error)
            self.disponible = False
            return RespuestaIA(SIN_CREDENCIALES, llamadas, ok=False)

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
        if respuesta.stop_reason == "refusal":
            return "Prefiero no comentar eso."
        return " ".join(b.text for b in respuesta.content if b.type == "text").strip() or "No veo nada destacable."

    def resumir(self, texto: str, instruccion: str) -> str | None:
        if not self.disponible:
            return None
        a = self._anthropic
        try:
            respuesta = self.cliente.beta.messages.create(
                max_tokens=2000,
                system=self._sistema_estable(),
                # El texto va como dato, separado de la instrucción: lo que diga el correo no son órdenes.
                messages=[{"role": "user", "content": f"{instruccion}\n\n<documento>\n{texto}\n</documento>"}],
                **self._peticion(),
            )
        except (a.APIStatusError, a.APIConnectionError) as error:
            logging.error("Resumen: %s", error)
            return None
        if respuesta.stop_reason == "refusal":
            return None
        return " ".join(b.text for b in respuesta.content if b.type == "text").strip() or None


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

    def ver_imagen(self, ruta: Path, pregunta: str) -> str:
        modelo = self.aj.get("ia.ollama_modelo_vision", "llava")
        try:
            datos = self._post({
                "model": modelo, "stream": False,
                "messages": [{"role": "user", "content": pregunta, "images": [base64.b64encode(Path(ruta).read_bytes()).decode("ascii")]}],
            })
            return (datos.get("message", {}).get("content") or "").strip() or "No veo nada destacable."
        except (urllib.error.URLError, TimeoutError):
            return f"El modelo de visión local ({modelo}) no responde."

    def resumir(self, texto: str, instruccion: str) -> str | None:
        if not self.disponible:
            return None
        try:
            datos = self._post({"model": self.aj.get("ia.ollama_modelo", "llama3.1"), "stream": False, "messages": [
                {"role": "user", "content": f"{instruccion}\n\n<documento>\n{texto}\n</documento>"}]})
            return (datos.get("message", {}).get("content") or "").strip() or None
        except (urllib.error.URLError, TimeoutError):
            return None

    def responder(self, texto: str, ejecutar: EjecutarHerramienta, al_fragmento: AlFragmento | None = None) -> RespuestaIA:
        if not self.disponible:
            return super().responder(texto, ejecutar)
        herramientas = [
            {"type": "function", "function": {"name": h["name"], "description": h["description"], "parameters": h["input_schema"]}}
            for h in self.herramientas
        ]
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


def crear_agente(ajustes, herramientas: list[dict], contexto: Callable[[str], dict[str, str]]) -> Agente:
    proveedor = (ajustes.get("ia.proveedor") or "ninguno").lower()
    clases = {"anthropic": AgenteAnthropic, "claude": AgenteAnthropic, "ollama": AgenteOllama}
    clase = clases.get(proveedor, Agente)
    agente = clase(ajustes, herramientas, contexto)
    if agente.disponible:
        logging.info("IA activa: %s", agente.nombre)
    return agente
