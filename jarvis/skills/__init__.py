"""
Skills de Jarvis. Importar este paquete registra todos los comandos.

Para añadir uno nuevo crea un archivo aquí con funciones decoradas con
``@comando`` y añádelo a la lista de abajo. Los plugins del usuario en
``plugins/*.py`` se cargan automáticamente al arrancar.
"""

from . import apps, basico, memoria, multimedia, productividad, rutinas, sistema, tiempo, web  # noqa: F401
