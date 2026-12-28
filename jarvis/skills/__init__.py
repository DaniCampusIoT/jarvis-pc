"""
Skills de Jarvis. Importar este paquete registra todos los comandos.

Para añadir uno nuevo crea un archivo aquí con funciones decoradas con
``@comando`` y añádelo a la lista de abajo. Los plugins del usuario en
``plugins/*.py`` se cargan automáticamente al arrancar.
"""

from . import (  # noqa: F401
    apps,
    avanzado,
    basico,
    calculo,
    documentos,
    encargos,
    escritorio,
    github,
    google,
    ia,
    integraciones,
    mantenimiento,
    memoria,
    multimedia,
    navegador,
    productividad,
    resumen,
    rutinas,
    sistema,
    tiempo,
    web,
)
