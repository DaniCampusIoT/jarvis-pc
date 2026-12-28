"""
Registro de comandos.

Cada comando es una función Python que se declara UNA vez con el
decorador ``@comando`` y queda disponible por tres vías:

1. Reglas rápidas (regex) sobre la frase del usuario: sin IA, sin red.
2. Herramienta para la IA (tool calling): la IA elige el comando y
   rellena los parámetros a partir de lenguaje natural libre.
3. Rutinas y automatizaciones del usuario (``rutinas.yaml``).

Un comando ``peligroso`` nunca se ejecuta directamente: el asistente
pide confirmación por voz/teclado antes de ejecutarlo.
"""

from __future__ import annotations

import inspect
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Callable


_SIGNOS = set("¿?¡!\"'«»()")


def normalizar_con_mapa(texto: str) -> tuple[str, list[int]]:
    """
    Minúsculas, sin tildes, sin signos y con espacios simples.

    Devuelve también, para cada carácter del resultado, su posición en el
    texto original: así podemos recuperar "Llamar a Ángela" tal cual
    aunque el patrón se haya aplicado sobre "llamar a angela".
    """
    texto = unicodedata.normalize("NFC", texto or "")
    salida: list[str] = []
    mapa: list[int] = []
    for i, c in enumerate(texto):
        base = "".join(x for x in unicodedata.normalize("NFD", c.lower()) if unicodedata.category(x) != "Mn")
        siguiente = texto[i + 1] if i + 1 < len(texto) else " "
        previo = texto[i - 1] if i > 0 else " "
        if c in _SIGNOS or (c in ".,;:" and (siguiente.isspace() or previo.isspace() or i + 1 == len(texto))):
            base = " "
        for b in base:
            if b.isspace():
                if not salida or salida[-1] == " ":
                    continue
                b = " "
            salida.append(b)
            mapa.append(i)
    while salida and salida[-1] == " ":
        salida.pop()
        mapa.pop()
    return "".join(salida), mapa


def normalizar(texto: str) -> str:
    """Minúsculas, sin tildes, sin signos y con espacios simples."""
    return normalizar_con_mapa(texto)[0]


# Parámetros cuyo valor se toma del texto original (con mayúsculas y tildes).
TEXTO_LIBRE = {"texto", "dato", "etiqueta", "consulta", "tema", "valor", "titulo", "busqueda", "peticion", "pregunta", "persona", "url", "expresion"}


@dataclass
class Resultado:
    """Lo que devuelve un comando."""

    texto: str
    ok: bool = True
    salir: bool = False
    # Acción que requiere confirmación antes de ejecutarse.
    confirmar: Callable[[], "Resultado | str"] | None = None
    datos: dict[str, Any] = field(default_factory=dict)


@dataclass
class Comando:
    nombre: str
    funcion: Callable[..., Any]
    descripcion: str
    patrones: list[re.Pattern]
    parametros: dict[str, dict[str, Any]]
    requeridos: list[str]
    peligroso: bool = False
    categoria: str = "general"
    ejemplos: list[str] = field(default_factory=list)
    # Si es False, no se registra como herramienta para la IA.
    para_ia: bool = True
    prioridad: int = 50

    def esquema_herramienta(self) -> dict[str, Any]:
        return {
            "name": self.nombre,
            "description": self.descripcion
            + (" (Acción sensible: el usuario deberá confirmar.)" if self.peligroso else ""),
            "input_schema": {
                "type": "object",
                "properties": self.parametros,
                "required": self.requeridos,
                "additionalProperties": False,
            },
        }

    def ejecutar(self, ctx: Any, **kwargs: Any) -> Resultado:
        firma = inspect.signature(self.funcion)
        validos = {}
        for k, v in kwargs.items():
            if k not in firma.parameters or v is None:
                continue
            tipo = self.parametros.get(k, {}).get("type")
            try:
                if tipo == "integer" and not isinstance(v, int):
                    v = int(float(str(v).replace(",", ".")))
                elif tipo == "number" and not isinstance(v, (int, float)):
                    v = float(str(v).replace(",", "."))
                elif tipo == "boolean" and not isinstance(v, bool):
                    v = str(v).lower() not in {"", "0", "false", "no"}
            except ValueError:
                return Resultado(texto=f"El valor '{v}' no es válido para {k}.", ok=False)
            validos[k] = v
        salida = self.funcion(ctx, **validos)
        if isinstance(salida, Resultado):
            return salida
        return Resultado(texto=str(salida) if salida is not None else "Hecho.")


class Registro:
    def __init__(self) -> None:
        self._comandos: dict[str, Comando] = {}

    def __contains__(self, nombre: str) -> bool:
        return nombre in self._comandos

    def __iter__(self):
        return iter(self._comandos.values())

    def __len__(self) -> int:
        return len(self._comandos)

    def obtener(self, nombre: str) -> Comando | None:
        return self._comandos.get(nombre)

    def registrar(self, cmd: Comando) -> None:
        self._comandos[cmd.nombre] = cmd

    def por_prioridad(self) -> list[Comando]:
        return sorted(self._comandos.values(), key=lambda c: -c.prioridad)

    def herramientas(self) -> list[dict[str, Any]]:
        # Orden estable (por nombre) para que la caché de prompts funcione.
        return [c.esquema_herramienta() for c in sorted(self, key=lambda c: c.nombre) if c.para_ia]

    def emparejar(self, texto: str) -> tuple[Comando, dict[str, str]] | None:
        """Busca el primer comando cuyo patrón encaja con la frase entera."""
        orden, mapa = normalizar_con_mapa(texto)
        if not orden:
            return None
        original = unicodedata.normalize("NFC", texto)
        for cmd in self.por_prioridad():
            for patron in cmd.patrones:
                m = patron.fullmatch(orden)
                if m:
                    args = {}
                    for nombre, valor in m.groupdict().items():
                        if not valor:
                            continue
                        if nombre in TEXTO_LIBRE:
                            inicio, fin = m.span(nombre)
                            valor = original[mapa[inicio]: mapa[fin - 1] + 1]
                            valor = re.sub(r"[¿?¡!]", "", valor).strip(" .,;:")
                        args[nombre] = valor.strip()
                    return cmd, args
        return None


REGISTRO = Registro()

_TIPOS = {
    str: "string", int: "integer", float: "number", bool: "boolean",
    "str": "string", "int": "integer", "float": "number", "bool": "boolean",
}


def _tipo(anotacion: Any) -> str:
    if isinstance(anotacion, str):
        anotacion = anotacion.split("|")[0].strip()
    return _TIPOS.get(anotacion, "string")


def comando(
    nombre: str,
    descripcion: str,
    patrones: list[str] | tuple[str, ...] = (),
    parametros: dict[str, Any] | None = None,
    peligroso: bool = False,
    categoria: str = "general",
    ejemplos: list[str] | tuple[str, ...] = (),
    para_ia: bool = True,
    prioridad: int = 50,
):
    """
    Declara un comando.

    ``patrones``: expresiones regulares sobre el texto normalizado (sin
    tildes, minúsculas). Los grupos con nombre se pasan como argumentos.
    ``parametros``: ``{"nombre": "descripción"}`` o ``{"nombre": {json schema}}``.
    Si se omite, se deduce de la firma de la función.
    """

    def decorador(fn: Callable[..., Any]):
        firma = inspect.signature(fn)
        props: dict[str, dict[str, Any]] = {}
        requeridos: list[str] = []
        declarados = parametros or {}
        for nombre_p, p in list(firma.parameters.items())[1:]:  # salta ctx
            esquema = declarados.get(nombre_p, {})
            if isinstance(esquema, str):
                esquema = {"description": esquema}
            esquema = dict(esquema)
            esquema.setdefault("type", _tipo(p.annotation))
            props[nombre_p] = esquema
            if p.default is inspect._empty:
                requeridos.append(nombre_p)

        REGISTRO.registrar(
            Comando(
                nombre=nombre,
                funcion=fn,
                descripcion=descripcion,
                patrones=[re.compile(p) for p in patrones],
                parametros=props,
                requeridos=requeridos,
                peligroso=peligroso,
                categoria=categoria,
                ejemplos=list(ejemplos),
                para_ia=para_ia,
                prioridad=prioridad,
            )
        )
        return fn

    return decorador
