"""
Skills de Jarvis. Importar este paquete registra todos los comandos.

Para añadir uno nuevo crea un archivo aquí con funciones decoradas con
``@comando`` y añádelo a la lista de abajo. Los plugins del usuario en
``plugins/*.py`` se cargan automáticamente al arrancar.
"""

from . import (  # noqa: F401
    apps,
    avisos_pc,
    avanzado,
    basico,
    calculo,
    documentos,
    encargos,
    foco,
    escritorio,
    github,
    google,
    ia,
    integraciones,
    mantenimiento,
    memoria,
    multimedia,
    navegador,
    portapapeles,
    productividad,
    resumen,
    rutinas,
    sistema,
    tiempo,
    automejora,
    spotify,
    ventanas,
    web,
)
