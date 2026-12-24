"""
Ejemplo de plugin. Cualquier archivo .py en plugins/ se carga al arrancar.

Cada función decorada con @comando queda disponible por voz/teclado
(si encaja con un patrón) y como herramienta para la IA.
"""

import random

from jarvis.core.comandos import comando


@comando(
    "lanzar_dado",
    "Lanza un dado de N caras y dice el resultado.",
    parametros={"caras": {"type": "integer", "description": "Número de caras", "minimum": 2}},
    patrones=[r"(lanza|tira) (un )?dado( de (?P<caras>\d+)( caras)?)?"],
    categoria="diversion",
    ejemplos=["tira un dado"],
)
def lanzar_dado(ctx, caras: int = 6):
    return f"Ha salido un {random.randint(1, caras)}."
