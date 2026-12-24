"""
Configuración de Jarvis.

Los valores por defecto viven aquí. El usuario los sobrescribe en
``config.yaml`` (ver ``config.example.yaml``) sin tocar código. Los
secretos (claves de API) van en ``.env``.
"""

from __future__ import annotations

import copy
import logging
import os
import platform
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent.parent
SISTEMA = platform.system()  # "Windows" | "Linux" | "Darwin"

DEFAULTS: dict[str, Any] = {
    "nombre_usuario": "carri",
    "idioma": "es",
    "rutas": {
        "datos": "data",            # base de datos SQLite, capturas...
        "logs": "logs",
        "modelos": "models",
        "apps": "apps.json",
        "rutinas": "rutinas.yaml",
    },
    "voz": {
        "activada": True,
        "vosk_modelo": "models/vosk-model-small-es-0.42",
        "palabras_activacion": ["jarvis", "oye jarvis", "hey jarvis"],
        "dispositivo_entrada": None,
        "sample_rate": 16000,
        "max_segundos_orden": 10,
        "umbral_silencio_rms": 300,
        "segundos_silencio": 1.2,
        "whisper_modelo": "small",
        "whisper_compute": "int8",
        "whisper_device": "cpu",
        # Tras responder, sigue escuchando unos segundos sin palabra
        # de activación para encadenar órdenes ("modo conversación").
        "seguimiento_segundos": 0,
        "cooldown_segundos": 2,
    },
    "tts": {
        "activado": True,
        "velocidad": 175,
        "volumen": 1.0,
        "pistas_voz": ["spanish", "español", "helena", "pablo", "es"],
    },
    "atajos": {
        "activados": True,
        # Sintaxis de pynput: <ctrl>, <alt>, <shift>, <cmd>
        "escuchar": "<ctrl>+<alt>+j",
        "escribir": "<ctrl>+<alt>+k",
        "silenciar": "<ctrl>+<alt>+m",
    },
    "ia": {
        # anthropic | ollama | ninguno
        "proveedor": "anthropic",
        "anthropic_modelo": "claude-opus-5-6",
        # low | medium | high | xhigh | max. "low" da respuestas rápidas
        # para voz; súbelo para tareas complejas.
        "anthropic_esfuerzo": "low",
        "ollama_url": "http://127.0.0.1:11434",
        "ollama_modelo": "qwen2.5:7b",
        "max_pasos_herramientas": 8,
        "historial_turnos": 10,
        # Guarda como atajo local las frases que la IA resolvió con una
        # sola acción segura, para resolverlas después sin IA.
        "aprender_atajos": True,
        # Búsqueda web integrada de Claude para preguntas de actualidad.
        "busqueda_web": True,
    },
    "habitos": {
        "activado": True,
        "sugerencias_proactivas": True,
        "min_dias_para_habito": 3,
        "min_confianza_siguiente": 0.6,
        "min_apariciones_siguiente": 3,
        "intervalo_revision_minutos": 15,
        # "notificacion" | "voz" | "ambos"
        "canal_sugerencias": "notificacion",
    },
    "seguridad": {
        # Ejecutar comandos de shell arbitrarios (siempre con confirmación).
        "permitir_shell": False,
        "segundos_confirmacion": 30,
        "retraso_apagado_segundos": 30,
    },
    "api": {"activada": True, "puerto": 8765},
    "spotify": {"mercado": "ES"},
    "clima": {"ciudad": ""},
}


def _fusionar(base: dict, extra: dict) -> dict:
    resultado = copy.deepcopy(base)
    for clave, valor in (extra or {}).items():
        if isinstance(valor, dict) and isinstance(resultado.get(clave), dict):
            resultado[clave] = _fusionar(resultado[clave], valor)
        else:
            resultado[clave] = valor
    return resultado


class Ajustes:
    """Acceso por puntos: ``ajustes.get("voz.sample_rate")``."""

    def __init__(self, datos: dict[str, Any]):
        self.datos = datos

    def get(self, ruta: str, defecto: Any = None) -> Any:
        nodo: Any = self.datos
        for parte in ruta.split("."):
            if not isinstance(nodo, dict) or parte not in nodo:
                return defecto
            nodo = nodo[parte]
        return nodo

    def set(self, ruta: str, valor: Any) -> None:
        partes = ruta.split(".")
        nodo = self.datos
        for parte in partes[:-1]:
            nodo = nodo.setdefault(parte, {})
        nodo[partes[-1]] = valor

    def ruta(self, clave: str) -> Path:
        """Resuelve una ruta de ``rutas.*`` o cualquier ruta relativa."""
        valor = self.get(f"rutas.{clave}", clave)
        p = Path(valor).expanduser()
        return p if p.is_absolute() else BASE_DIR / p


def cargar_ajustes(archivo: Path | None = None) -> Ajustes:
    try:
        from dotenv import load_dotenv

        load_dotenv(BASE_DIR / ".env")
    except ImportError:
        pass

    archivo = archivo or Path(os.getenv("JARVIS_CONFIG", BASE_DIR / "config.yaml"))
    extra: dict = {}
    if archivo.exists():
        try:
            import yaml

            extra = yaml.safe_load(archivo.read_text(encoding="utf-8")) or {}
        except ImportError:
            logging.warning("PyYAML no instalado: se ignora %s", archivo)
        except Exception as error:  # YAML inválido
            logging.error("config.yaml no es válido: %s", error)
    return Ajustes(_fusionar(DEFAULTS, extra))
